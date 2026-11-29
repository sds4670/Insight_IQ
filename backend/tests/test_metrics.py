import pytest
from conftest import default_project_id, upload_csv

RETAIL = (
    "InvoiceNo,StockCode,Description,Quantity,InvoiceDate,UnitPrice,CustomerID,Country\n"
    "536365,85123A,WHITE HANGING,6,12/1/2010 8:26,2.55,17850,United Kingdom\n"
    "C536379,D,Discount,-1,12/1/2010 9:41,27.50,14527,United Kingdom\n"
    "536366,22633,HAND WARMER,6,12/1/2010 8:28,1.85,,United Kingdom\n"
)

NET_REVENUE = (
    "SELECT SUM(TRY_CAST(Quantity AS DOUBLE)*TRY_CAST(UnitPrice AS DOUBLE)) "
    "AS net_revenue FROM data"
)


def setup_dataset(client) -> int:
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "retail.csv", RETAIL).json()
    cols = [
        {"name": c["name"], "sql_type": c["sql_type"], "unit": c["suggested_unit"],
         "currency": c["suggested_currency"], "description": ""}
        for c in ds["columns"]
    ]
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    return ds["id"]


def test_metric_crud(client):
    did = setup_dataset(client)
    r = client.post(f"/api/datasets/{did}/metrics",
                    json={"name": "Net revenue", "description": "sales", "sql": NET_REVENUE,
                          "currency": "GBP"})
    assert r.status_code == 200
    mid = r.json()["id"]

    assert len(client.get(f"/api/datasets/{did}/metrics").json()) == 1
    assert client.get(f"/api/metrics/{mid}").json()["currency"] == "GBP"

    upd = client.put(f"/api/metrics/{mid}",
                     json={"name": "Revenue", "description": "x", "sql": NET_REVENUE,
                           "currency": None})
    assert upd.status_code == 200 and upd.json()["name"] == "Revenue"
    assert upd.json()["currency"] is None

    assert client.delete(f"/api/metrics/{mid}").status_code == 200
    assert client.get(f"/api/datasets/{did}/metrics").json() == []


def test_test_run_matches_hand_calc(client):
    did = setup_dataset(client)
    mid = client.post(f"/api/datasets/{did}/metrics",
                      json={"name": "Net revenue", "sql": NET_REVENUE}).json()["id"]
    out = client.post(f"/api/metrics/{mid}/test-run").json()
    # 6*2.55 + (-1*27.50) + 6*1.85 = -1.10
    assert out["columns"] == ["net_revenue"]
    assert abs(out["rows"][0][0] - (-1.10)) < 1e-6


@pytest.mark.parametrize("sql", [
    "DROP TABLE data",
    "UPDATE data SET UnitPrice = 0",
    "SELECT 1 FROM data; SELECT 2 FROM data",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM information_schema.tables",
    "SELECT random() FROM data",
])
def test_dangerous_sql_rejected(client, sql):
    did = setup_dataset(client)
    r = client.post(f"/api/datasets/{did}/metrics", json={"name": "bad", "sql": sql})
    assert r.status_code == 400
    assert "Traceback" not in r.text
    assert r.json()["detail"]  # a plain-English message is present


def test_unknown_dataset_metric_404(client):
    r = client.post("/api/datasets/9999/metrics", json={"name": "x", "sql": NET_REVENUE})
    assert r.status_code == 404
