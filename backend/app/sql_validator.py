"""SQLGlot validator for metric and Ask SQL (P3a extends the P2 validator).

A query must be one read-only SELECT over the single table `data` (plus its own
non-recursive CTEs and self-joins of data). Allowed: the shared function allowlist
(ALLOWED_FUNCTIONS, also rendered into the planner prompt), window functions limited
to LAG/LEAD/ROW_NUMBER/RANK with no frame clause, and casts only to a small set of
target types. Everything else - DDL/DML, multiple statements, file/network functions,
system tables, recursion, extensions - is rejected with a plain-English message.
This is the single source of truth shared by the planner prompt and execution guard.
"""

import sqlglot
from sqlglot import exp

READ_DIALECT = "duckdb"
DATA_TABLE = "data"

# The shared allowlist. The planner prompt renders exactly this set (see prompts.py),
# and tests assert the two never drift apart.
ALLOWED_FUNCTIONS = frozenset({
    "COUNT", "SUM", "AVG", "MIN", "MAX", "MEDIAN", "STDDEV",
    "ROUND", "ABS", "CEIL", "FLOOR", "LOWER", "UPPER", "LENGTH", "TRIM",
    "COALESCE", "NULLIF", "CASE", "TRY_CAST", "CAST",
    "DATE_TRUNC", "EXTRACT", "STRFTIME", "MONTH", "YEAR", "DATEDIFF",
    "LEAST", "GREATEST", "TRY_STRPTIME",
    "LAG", "LEAD", "ROW_NUMBER", "RANK",
})

# Parser-spelling variants SQLGlot may emit, mapped onto a canonical allowlist member.
_ALIASES = {
    "STDDEVSAMP": "STDDEV", "STDDEVPOP": "STDDEV", "CEILING": "CEIL", "LEN": "LENGTH",
    "TRYCAST": "TRY_CAST", "DATETRUNC": "DATE_TRUNC", "TIMESTAMPTRUNC": "DATE_TRUNC",
    "TIMETOSTR": "STRFTIME", "DATE_DIFF": "DATEDIFF", "STRPTIME": "TRY_STRPTIME",
}
_ACCEPT = set(ALLOWED_FUNCTIONS) | set(_ALIASES)

# SQLGlot's DuckDB dialect parses some ALLOWLISTED functions into dedicated nodes
# whose canonical name differs from the allowlisted spelling (e.g. DATE_TRUNC on a
# timestamp -> TimestampTrunc/"TIMESTAMP_TRUNC"; STRFTIME -> TimeToStr/"TIME_TO_STR").
# Map those node classes straight back to their allowlisted member. This does NOT
# widen the allowlist: each node can only come from a function already on the list.
_NODE_ALIASES = {
    exp.TimestampTrunc: "DATE_TRUNC",
    exp.TimeToStr: "STRFTIME",
}
_NODE_ALIAS_TYPES = tuple(_NODE_ALIASES)
assert set(_NODE_ALIASES.values()) <= ALLOWED_FUNCTIONS  # stays in step with the allowlist

WINDOW_FUNCTIONS = {"LAG", "LEAD", "ROW_NUMBER", "RANK"}
ALLOWED_CAST_TYPES = {"VARCHAR", "BIGINT", "DOUBLE", "DATE", "TIMESTAMP", "BOOLEAN"}
# The same dialect renames some cast target types; map them back to the allowed names.
_CAST_TYPE_ALIASES = {"TEXT": "VARCHAR", "TIMESTAMPNTZ": "TIMESTAMP"}

_FORBIDDEN_NODES = (
    exp.Insert, exp.Update, exp.Delete, exp.Drop, exp.Create, exp.Alter,
    exp.Command,   # PRAGMA / COPY / SET / ATTACH / CALL / INSTALL / LOAD / VACUUM
    exp.Into, exp.Merge,
)


class InvalidSQL(ValueError):
    """Raised with a plain-English reason when SQL is rejected."""


def _function_names(node: exp.Func) -> set[str]:
    if isinstance(node, exp.Anonymous):
        return {node.name.upper()} if node.name else set()
    try:
        return {n.upper() for n in node.sql_names()}
    except Exception:
        return set()


def _cte_names(stmt: exp.Expression) -> set[str]:
    names: set[str] = set()
    for w in stmt.find_all(exp.With):
        names |= {cte.alias_or_name.lower() for cte in w.expressions if cte.alias_or_name}
    return names


def validate(sql: str) -> None:
    """Return None if `sql` is an allowed query, else raise InvalidSQL."""
    text = (sql or "").strip().rstrip(";").strip()
    if not text:
        raise InvalidSQL("The SQL is empty. Write a single SELECT on data.")

    try:
        statements = [s for s in sqlglot.parse(sql, read=READ_DIALECT) if s is not None]
    except Exception:
        raise InvalidSQL("This SQL could not be read. Write one plain SELECT on data.")

    if len(statements) != 1:
        raise InvalidSQL("Enter exactly one SQL statement - multiple statements are not allowed.")

    stmt = statements[0]
    if not isinstance(stmt, exp.Select):
        raise InvalidSQL(
            "Only a single read-only SELECT is allowed (no INSERT, UPDATE, DELETE, "
            "DROP, CREATE, PRAGMA, COPY, INSTALL or similar)."
        )

    for w in stmt.find_all(exp.With):
        if w.args.get("recursive"):
            raise InvalidSQL("Recursive CTEs are not allowed.")

    for _ in stmt.find_all(*_FORBIDDEN_NODES):
        raise InvalidSQL(
            "Only a read-only SELECT is allowed; this query changes data or runs a command."
        )

    allowed_tables = {DATA_TABLE} | _cte_names(stmt)
    for t in stmt.find_all(exp.Table):
        if t.args.get("db") or t.args.get("catalog"):
            raise InvalidSQL(
                "Only the data table may be queried; schema-qualified or system tables "
                "are not allowed."
            )
        if t.name.lower() not in allowed_tables:
            raise InvalidSQL(f"Only the data table may be queried, not {t.name}.")
    if not any(t.name.lower() == DATA_TABLE for t in stmt.find_all(exp.Table)):
        raise InvalidSQL("The query must read FROM data.")

    # Window functions: only the four allowed, and no explicit frame clause.
    for w in stmt.find_all(exp.Window):
        fn = w.this
        names = _function_names(fn) if isinstance(fn, exp.Func) else {type(fn).__name__.upper()}
        if not (names & WINDOW_FUNCTIONS):
            shown = sorted(names)[0].lower() if names else "that"
            raise InvalidSQL(
                f"Window function {shown}() is not allowed; use only "
                "lag, lead, row_number or rank."
            )
        if w.args.get("spec"):
            raise InvalidSQL("Window frame clauses (ROWS/RANGE) are not allowed.")

    # Cast targets restricted to a small, safe set.
    for cast in stmt.find_all(exp.Cast):
        to = cast.to.this.name.upper() if cast.to and cast.to.this else ""
        to = _CAST_TYPE_ALIASES.get(to, to)
        if to not in ALLOWED_CAST_TYPES:
            raise InvalidSQL(
                f"Casting to {to or 'that type'} is not allowed; cast only to "
                "VARCHAR, BIGINT, DOUBLE, DATE, TIMESTAMP or BOOLEAN."
            )

    for fn in stmt.find_all(exp.Func):
        if isinstance(fn, exp.Connector):  # AND / OR etc. are modelled as Func
            continue
        # A WHEN/THEN branch of a CASE is an exp.If with the Case as its parent; that
        # is structural, not a standalone IF() call (which keeps its own parent).
        if isinstance(fn, exp.If) and isinstance(fn.parent, exp.Case):
            continue
        # Dialect node of an allowlisted function (DATE_TRUNC / STRFTIME on a date).
        if isinstance(fn, _NODE_ALIAS_TYPES):
            continue
        names = _function_names(fn)
        if not names:
            continue
        if not (names & _ACCEPT):
            raise InvalidSQL(f"The function {sorted(names)[0].lower()}() is not allowed.")


def is_valid(sql: str) -> tuple[bool, str]:
    try:
        validate(sql)
        return True, ""
    except InvalidSQL as e:
        return False, str(e)
