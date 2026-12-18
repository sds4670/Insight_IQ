"""P3a.2: the guard must accept EVERY allowlisted function (including the ones
sqlglot's DuckDB dialect renames on date/timestamp inputs), on TIMESTAMP, DATE and
VARCHAR columns, while still rejecting everything off the allowlist."""
import pytest

from app.sql_validator import ALLOWED_CAST_TYPES, ALLOWED_FUNCTIONS, is_valid

# One representative call per allowlisted function. {C} is the column under test.
CALLS = {
    "COUNT": "COUNT({C})", "SUM": "SUM({C})", "AVG": "AVG({C})", "MIN": "MIN({C})",
    "MAX": "MAX({C})", "MEDIAN": "MEDIAN({C})", "STDDEV": "STDDEV({C})",
    "ROUND": "ROUND({C}, 2)", "ABS": "ABS({C})", "CEIL": "CEIL({C})", "FLOOR": "FLOOR({C})",
    "LOWER": "LOWER({C})", "UPPER": "UPPER({C})", "LENGTH": "LENGTH({C})", "TRIM": "TRIM({C})",
    "COALESCE": "COALESCE({C}, {C})", "NULLIF": "NULLIF({C}, {C})",
    "CASE": "CASE WHEN {C} IS NULL THEN 1 ELSE 0 END",
    "TRY_CAST": "TRY_CAST({C} AS VARCHAR)", "CAST": "CAST({C} AS VARCHAR)",
    "DATE_TRUNC": "DATE_TRUNC('month', {C})", "EXTRACT": "EXTRACT(MONTH FROM {C})",
    "STRFTIME": "STRFTIME({C}, '%Y-%m')", "MONTH": "MONTH({C})", "YEAR": "YEAR({C})",
    "DATEDIFF": "DATEDIFF('day', {C}, {C})",
    "LEAST": "LEAST({C}, {C})", "GREATEST": "GREATEST({C}, {C})",
    "TRY_STRPTIME": "TRY_STRPTIME({C}, '%Y-%m-%d')",
    "PERCENTILE_CONT": "QUANTILE_CONT({C}, 0.5)",
    "LAG": "LAG({C}) OVER (ORDER BY {C})", "LEAD": "LEAD({C}) OVER (ORDER BY {C})",
    "ROW_NUMBER": "ROW_NUMBER() OVER (ORDER BY {C})", "RANK": "RANK() OVER (ORDER BY {C})",
}

# Column names standing in for the three input types the dialect renames differ on.
COLUMNS = ["ts", "dt", "s"]


def test_calls_cover_every_allowlisted_function():
    assert set(CALLS) == set(ALLOWED_FUNCTIONS)


@pytest.mark.parametrize("fn", sorted(ALLOWED_FUNCTIONS))
@pytest.mark.parametrize("col", COLUMNS)
def test_every_allowlisted_function_is_accepted(fn, col):
    sql = f"SELECT {CALLS[fn].format(C=col)} AS r FROM data"
    ok, msg = is_valid(sql)
    assert ok, f"{fn} on {col} wrongly rejected: {msg}\n  {sql}"


@pytest.mark.parametrize("t", sorted(ALLOWED_CAST_TYPES))
@pytest.mark.parametrize("kind", ["CAST", "TRY_CAST"])
def test_casts_to_every_allowed_type_accepted(kind, t):
    ok, msg = is_valid(f"SELECT {kind}(ts AS {t}) AS r FROM data")
    assert ok, f"{kind} to {t} wrongly rejected: {msg}"


# ---- safety: the alias map must not let any non-allowlisted function through ----
def test_standalone_if_is_still_rejected():
    # CASE's WHEN branch is an exp.If we skip; a real IF() call must NOT be allowed.
    ok, msg = is_valid("SELECT IF(ts IS NULL, 1, 0) AS r FROM data")
    assert not ok and "if()" in msg.lower()


def test_unlisted_date_function_still_rejected():
    # last_day / date_part are NOT on the allowlist and map to no allowed node.
    for q in ("SELECT LAST_DAY(ts) AS r FROM data",
              "SELECT DATE_PART('month', ts) AS r FROM data",
              "SELECT SQRT(n) AS r FROM data"):
        ok, msg = is_valid(q)
        assert not ok, f"should be rejected: {q}"


def test_unlisted_cast_type_still_rejected():
    # Only TEXT/TIMESTAMPNTZ are mapped back; other renamed types stay rejected.
    ok, _ = is_valid("SELECT CAST(x AS BLOB) AS r FROM data")
    assert not ok


def test_adversarial_set_still_rejected():
    for q in ("DROP TABLE data",
              "UPDATE data SET Quantity = 0",
              "SELECT 1 FROM data; SELECT 2 FROM data",
              "SELECT * FROM read_csv('/etc/passwd')",
              "SELECT * FROM information_schema.tables",
              "SELECT pg_sleep(5) FROM data"):
        ok, _ = is_valid(q)
        assert not ok, f"should be rejected: {q}"
