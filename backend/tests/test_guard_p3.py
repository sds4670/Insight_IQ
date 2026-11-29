import re

import pytest

from app import sql_validator as V
from app.prompts import SYSTEM_PROMPT


@pytest.mark.parametrize("sql", [
    "DROP TABLE data",
    "DELETE FROM data",
    "UPDATE data SET UnitPrice = 0",
    "SELECT 1 FROM data; SELECT 2 FROM data",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM sqlite_master",
    "INSTALL httpfs",
    "LOAD httpfs",
    "ATTACH 'x.db' AS y",
    "WITH RECURSIVE t AS (SELECT 1 AS n FROM data) SELECT n FROM t",
    "SELECT SUM(Quantity) OVER (ORDER BY InvoiceNo ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) FROM data",
    "SELECT AVG(UnitPrice) OVER () FROM data",
    "SELECT now() FROM data",
    "SELECT random() FROM data",
    "SELECT CAST(Description AS BLOB) FROM data",
])
def test_blocked(sql):
    ok, msg = V.is_valid(sql)
    assert not ok and msg and "Traceback" not in msg


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM data",
    "SELECT SUM(TRY_CAST(Quantity AS DOUBLE)*TRY_CAST(UnitPrice AS DOUBLE)) AS r FROM data",
    "WITH t AS (SELECT Country, SUM(TRY_CAST(Quantity AS DOUBLE)) q FROM data GROUP BY Country)"
    " SELECT Country FROM t ORDER BY q DESC, Country LIMIT 5",
    "SELECT a.InvoiceNo FROM data a JOIN data b ON a.InvoiceNo = b.InvoiceNo",
    "SELECT InvoiceNo, ROW_NUMBER() OVER (ORDER BY InvoiceNo) rn FROM data",
    "SELECT CAST(InvoiceDate AS DATE) AS d FROM data",
])
def test_allowed(sql):
    ok, msg = V.is_valid(sql)
    assert ok, msg


def test_prompt_and_validator_share_one_allowlist():
    m = re.search(r"Allowed functions ONLY: (.+?)\.", SYSTEM_PROMPT)
    assert m, "prompt must state the allowed functions"
    listed = {x.strip().upper() for x in m.group(1).split(",")}
    assert listed == set(V.ALLOWED_FUNCTIONS)
