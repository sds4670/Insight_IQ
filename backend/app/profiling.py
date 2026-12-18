"""CSV -> DuckDB raw (VARCHAR) load, column profiling, and unit suggestions.

Casts for the typed view and the failed-conversion count both use DuckDB
TRY_CAST, so the count always matches what the typed `data` view produces.
"""

import re
from pathlib import Path

import duckdb

MONEY_HINTS = ("price", "amount", "cost", "revenue", "total")
PERCENT_HINTS = ("percent", "pct", "rate")
_CHUNK = 1024 * 1024

# C1: category-value sharing. A column is eligible to share its distinct value NAMES
# only when it is short-text with few, short, non-identifying, non-contact values.
MAX_CAT_VALUES = 20
MAX_CAT_LEN = 40
_PERSONAL_HINTS = ("name", "first", "last", "surname", "address")
_EMAIL_RE = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PHONE_RE = re.compile(r"^[+()\-.\s0-9]{7,}$")
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_WS_RE = re.compile(r"\s+")


def sanitize_category_value(s: str) -> str:
    """Strip control characters / newlines / tabs and collapse whitespace."""
    return _WS_RE.sub(" ", _CTRL_RE.sub(" ", s or "")).strip()


def is_personal_name(col: str) -> bool:
    """Name suggests personal data -> the per-column share tick defaults OFF (privacy)."""
    low = col.lower()
    return any(h in low for h in _PERSONAL_HINTS)


def _looks_contact(v: str) -> bool:
    if _EMAIL_RE.search(v):
        return True
    digits = sum(ch.isdigit() for ch in v)
    return digits >= 7 and bool(_PHONE_RE.match(v))


def category_values(duckdb_path: str, col: str, sql_type: str) -> tuple[bool, list[str]]:
    """Return (eligible, values). Eligible = short-text column with <=20 distinct values,
    each <=40 chars, not id-like, and no email/phone-looking value. Values are the distinct
    NAMES sorted by frequency desc then value asc (no counts), sanitised and de-duplicated.
    Ineligible columns return (False, [])."""
    if sql_type != "VARCHAR":
        return False, []
    con = _connect(duckdb_path)
    try:
        c = _q(col)
        nonmiss = con.execute(
            f"SELECT count(*) FROM raw WHERE {_nonmissing(col)}"
        ).fetchone()[0]
        if nonmiss == 0:
            return False, []
        rows = con.execute(
            f"SELECT trim({c}) AS v, count(*) AS n FROM raw WHERE {_nonmissing(col)} "
            f"GROUP BY trim({c}) ORDER BY n DESC, v ASC LIMIT {MAX_CAT_VALUES + 1}"
        ).fetchall()
    finally:
        con.close()
    if len(rows) > MAX_CAT_VALUES:          # more than 20 distinct values
        return False, []
    distinct = len(rows)
    raw_values = [r[0] for r in rows]
    if any(len(v) > MAX_CAT_LEN for v in raw_values):
        return False, []
    low = col.lower().strip()
    name_id = low.endswith("id") and low != "id"
    if name_id or (distinct / nonmiss >= 0.95):   # id-like: name hint or near-unique
        return False, []
    if any(_looks_contact(v) for v in raw_values):
        return False, []
    out: list[str] = []
    for v in raw_values:                    # sanitise, keep frequency order, de-dup
        s = sanitize_category_value(v)
        if s and s not in out:
            out.append(s)
    return True, out

# Candidate strptime formats per date family (date-only and with time). A column
# belongs to a family only when EVERY non-missing value parses under one of them.
_DATE_FMTS: dict[str, tuple[str, ...]] = {
    "iso_datetime": ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"),
    "dmy": ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"),
    "mdy": ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%m/%d/%Y"),
}


def _connect(duckdb_path: str) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(duckdb_path)


def ensure_utf8(csv_path: str) -> tuple[str, str]:
    """DuckDB read_csv is UTF-8 only. Detect encoding by streaming the file;
    if it is not valid UTF-8, transcode latin-1 -> UTF-8 into a sibling file.
    Returns (path_for_duckdb, detected_encoding). Never loads the whole file.
    """
    import codecs

    dec = codecs.getincrementaldecoder("utf-8")()
    try:
        with open(csv_path, "rb") as f:
            while chunk := f.read(_CHUNK):
                dec.decode(chunk)
            dec.decode(b"", final=True)
        return csv_path, "utf-8"
    except UnicodeDecodeError:
        pass
    dst = str(Path(csv_path).with_suffix(".utf8.csv"))
    with open(csv_path, "rb") as fin, open(dst, "w", encoding="utf-8", newline="") as fout:
        while chunk := fin.read(_CHUNK):
            fout.write(chunk.decode("latin-1"))  # every byte is valid latin-1
    return dst, "latin-1"


def count_rows(csv_path: str) -> int:
    con = duckdb.connect()
    try:
        return con.execute(
            "SELECT count(*) FROM read_csv(?, all_varchar=true, header=true)",
            [csv_path],
        ).fetchone()[0]
    finally:
        con.close()


def load_raw(con: duckdb.DuckDBPyConnection, csv_path: str) -> list[str]:
    """Create the raw table (all VARCHAR, values exactly as uploaded)."""
    con.execute("DROP TABLE IF EXISTS raw")
    con.execute(
        "CREATE TABLE raw AS SELECT * FROM read_csv(?, all_varchar=true, header=true)",
        [csv_path],
    )
    return [c[0] for c in con.execute("DESCRIBE raw").fetchall()]


def _q(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _nonmissing(col: str) -> str:
    c = _q(col)
    return f"{c} IS NOT NULL AND trim({c}) <> ''"


def _cast_ok(col: str, sql_type: str) -> str:
    c = _q(col)
    return f"TRY_CAST({c} AS {sql_type}) IS NOT NULL"


def _family_ok_expr(col: str, fmts: tuple[str, ...]) -> str:
    c = _q(col)
    parts = ", ".join(f"TRY_STRPTIME({c}, '{f}')" for f in fmts)
    return f"COALESCE({parts}) IS NOT NULL"


# ISO 8601 date-or-datetime: date-only, 'T' or space separator, optional seconds and
# optional fractional seconds (1-9 digits). NO timezone offset or 'Z' (those stay
# not-a-date; DuckDB would otherwise TRY_CAST them, so the regex excludes them).
ISO_DATE_REGEX = r"\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?)?"


def _iso_ok_expr(col: str) -> str:
    c = _q(col)
    return (f"regexp_full_match(trim({c}), '{ISO_DATE_REGEX}') "
            f"AND TRY_CAST({c} AS TIMESTAMP) IS NOT NULL")


def _timestamp_expr(col: str, date_format: str | None) -> str:
    """Cast a text date column to TIMESTAMP using the confirmed family's formats.
    ISO uses TRY_CAST (handles date-only and datetime); d/m/Y and m/d/Y use
    TRY_STRPTIME over their candidate formats. Unparseable values become NULL.
    """
    c = _q(col)
    if date_format in (None, "iso_datetime"):
        return f"TRY_CAST({c} AS TIMESTAMP)"
    fmts = _DATE_FMTS.get(date_format)
    if not fmts:
        return f"TRY_CAST({c} AS TIMESTAMP)"
    parts = ", ".join(f"TRY_STRPTIME({c}, '{f}')" for f in fmts)
    return f"COALESCE({parts})"


def detect_date_format(con, col: str, nonmiss: int) -> str | None:
    """Return the date family ('iso_datetime'/'dmy'/'mdy'/'ambiguous') when every
    non-missing value parses under exactly one family, 'ambiguous' when all parse
    as both d/m/Y and m/d/Y (no token > 12), else None (not a date / mixed)."""
    if nonmiss == 0:
        return None

    def _count(cond: str) -> int:
        return con.execute(
            f"SELECT count(*) FROM raw WHERE {_nonmissing(col)} AND {cond}"
        ).fetchone()[0]

    # ISO is matched by regex + native TRY_CAST (handles 'T', fractional seconds,
    # date-only); offsets/'Z' are excluded by the regex and stay not-a-date.
    if _count(_iso_ok_expr(col)) == nonmiss:
        return "iso_datetime"
    dmy = _count(_family_ok_expr(col, _DATE_FMTS["dmy"])) == nonmiss
    mdy = _count(_family_ok_expr(col, _DATE_FMTS["mdy"])) == nonmiss
    if dmy and mdy:
        return "ambiguous"
    if dmy:
        return "dmy"
    if mdy:
        return "mdy"
    return None


def typed_expr(col: str, sql_type: str, date_format: str | None = None) -> str:
    """The single conversion used by BOTH the typed view and failed_count, so
    they can never disagree. BIGINT is strict: "17850.0" is NOT an integer and
    becomes NULL (a counted failure) rather than being silently truncated.
    TIMESTAMP casts with the confirmed date family's formats.
    """
    c = _q(col)
    if sql_type == "BIGINT":
        return (
            f"CASE WHEN regexp_full_match(trim({c}), '-?[0-9]+') "
            f"THEN TRY_CAST({c} AS BIGINT) ELSE NULL END"
        )
    if sql_type == "DOUBLE":
        return f"TRY_CAST({c} AS DOUBLE)"
    if sql_type == "TIMESTAMP":
        return _timestamp_expr(col, date_format)
    return c


def suggest_type(con, col: str, nonmiss: int) -> str:
    # Integer only when every value is written as a plain integer. DuckDB's
    # TRY_CAST truncates "2.55" -> 2, so a regex (not TRY_CAST) gates BIGINT.
    if nonmiss == 0:
        return "VARCHAR"
    ints = con.execute(
        f"SELECT count(*) FROM raw WHERE {_nonmissing(col)} "
        f"AND regexp_full_match(trim({_q(col)}), '-?[0-9]+')"
    ).fetchone()[0]
    if ints == nonmiss:
        return "BIGINT"
    dbls = con.execute(
        f"SELECT count(*) FROM raw WHERE {_nonmissing(col)} AND {_cast_ok(col, 'DOUBLE')}"
    ).fetchone()[0]
    if dbls == nonmiss:
        return "DOUBLE"
    return "VARCHAR"


def failed_count(con, col: str, sql_type: str, date_format: str | None = None) -> int:
    if sql_type == "VARCHAR":
        return 0
    return con.execute(
        f"SELECT count(*) FROM raw WHERE {_nonmissing(col)} "
        f"AND ({typed_expr(col, sql_type, date_format)}) IS NULL"
    ).fetchone()[0]


def _mostly_positive(con, col: str, nonmiss: int) -> bool:
    if nonmiss == 0:
        return False
    pos = con.execute(
        f"SELECT count(*) FROM raw WHERE {_nonmissing(col)} "
        f"AND TRY_CAST({_q(col)} AS DOUBLE) > 0"
    ).fetchone()[0]
    return pos / nonmiss > 0.9


def suggest_unit(con, col: str, sql_type: str, nonmiss: int) -> tuple[str, str | None]:
    """Prefilled guess only. Never inferred from the name alone."""
    numeric = sql_type in ("BIGINT", "DOUBLE")
    low = col.lower()
    if numeric and any(h in low for h in MONEY_HINTS) and _mostly_positive(con, col, nonmiss):
        return "money", "GBP"
    if numeric and any(h in low for h in PERCENT_HINTS):
        return "percent", None
    if sql_type == "BIGINT":
        return "count", None
    return "none", None


def profile(csv_path: str, duckdb_path: str) -> tuple[int, list[dict]]:
    con = _connect(duckdb_path)
    try:
        cols = load_raw(con, csv_path)
        total = con.execute("SELECT count(*) FROM raw").fetchone()[0]
        out: list[dict] = []
        for i, col in enumerate(cols):
            missing = con.execute(
                f"SELECT count(*) FROM raw WHERE NOT ({_nonmissing(col)})"
            ).fetchone()[0]
            nonmiss = total - missing
            sql_type = suggest_type(con, col, nonmiss)
            unit, currency = suggest_unit(con, col, sql_type, nonmiss)
            # Only plain-text columns can be dates; numerics are already typed.
            date_fmt = detect_date_format(con, col, nonmiss) if sql_type == "VARCHAR" else None
            out.append(
                {
                    "name": col,
                    "ordinal": i,
                    "sql_type": sql_type,
                    "raw_type": "VARCHAR",
                    "missing_count": missing,
                    "failed_count": failed_count(con, col, sql_type),
                    "suggested_unit": unit,
                    "suggested_currency": currency,
                    "is_date_like": date_fmt is not None,
                    "suggested_date_format": date_fmt,
                }
            )
        return total, out
    finally:
        con.close()


def rebuild_typed_view(duckdb_path: str, confirmed: list[dict], con=None) -> None:
    """Typed `data` view: TRY_CAST confirmed columns; others stay VARCHAR. Pass an existing
    connection (DQ-2) to run inside its transaction; the caller then owns closing it."""
    own = con is None
    if own:
        con = _connect(duckdb_path)
    try:
        cols = [c[0] for c in con.execute("DESCRIBE raw").fetchall()]
        by_name = {c["name"]: c for c in confirmed}
        exprs = []
        for col in cols:
            c = _q(col)
            m = by_name.get(col)
            if m and m["confirmed"] and m["sql_type"] != "VARCHAR":
                exprs.append(f"{typed_expr(col, m['sql_type'], m.get('date_format'))} AS {c}")
            else:
                exprs.append(f"{c} AS {c}")
        con.execute(f"CREATE OR REPLACE VIEW data AS SELECT {', '.join(exprs)} FROM raw")
    finally:
        if own:
            con.close()


def recompute_failed(duckdb_path: str, col: str, sql_type: str,
                     date_format: str | None = None) -> int:
    con = _connect(duckdb_path)
    try:
        return failed_count(con, col, sql_type, date_format)
    finally:
        con.close()
