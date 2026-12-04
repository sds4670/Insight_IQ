from conftest import default_project_id, upload_csv

CSV = (
    "Name,Qty,UnitPrice,CustomerID,BadInt\n"
    "Widget,5,2.55,17850.0,10\n"
    "Gadget,-3,1.20,17851.0,20\n"
    "Thing,2,,,abc\n"
    "Gizmo,7,3.00,17850.0,30\n"
)


def _cols(ds):
    return {c["name"]: c for c in ds["columns"]}


def test_upload_profiles_and_suggests_but_applies_nothing(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "s.csv", CSV).json()
    assert ds["row_count"] == 4
    c = _cols(ds)
    # types
    assert c["Name"]["sql_type"] == "VARCHAR"
    assert c["Qty"]["sql_type"] == "BIGINT"
    assert c["UnitPrice"]["sql_type"] == "DOUBLE"
    assert c["CustomerID"]["sql_type"] == "DOUBLE"
    assert c["BadInt"]["sql_type"] == "VARCHAR"
    # missing counts
    assert c["UnitPrice"]["missing_count"] == 1
    assert c["CustomerID"]["missing_count"] == 1
    assert c["Name"]["missing_count"] == 0
    # suggestions are prefilled guesses only
    assert c["UnitPrice"]["suggested_unit"] == "money"
    assert c["UnitPrice"]["suggested_currency"] == "GBP"
    assert c["Qty"]["suggested_unit"] == "count"
    # nothing is applied until confirm
    for col in ds["columns"]:
        assert col["confirmed"] is False
        assert col["unit"] == "none"


def test_price_name_alone_is_only_suggested_never_applied(client):
    pid = default_project_id(client)
    # A text column literally named "price" must NOT be auto-flagged money:
    # the rule also requires numeric + mostly-positive, and nothing is applied anyway.
    ds = upload_csv(client, pid, "p.csv", "price\nhello\nworld\n").json()
    c = _cols(ds)["price"]
    assert c["sql_type"] == "VARCHAR"
    assert c["suggested_unit"] == "none"  # not numeric -> not even suggested money
    assert c["unit"] == "none" and c["confirmed"] is False


def test_confirm_applies_units_builds_view_and_makes_revision(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "s.csv", CSV).json()
    did = ds["id"]
    payload = {"columns": [
        {"name": "UnitPrice", "sql_type": "DOUBLE", "unit": "money", "currency": "GBP",
         "description": "Unit price"},
        {"name": "Qty", "sql_type": "BIGINT", "unit": "count", "description": "Quantity"},
    ]}
    out = client.post(f"/api/datasets/{did}/confirm", json=payload).json()
    c = _cols(out)
    assert c["UnitPrice"]["unit"] == "money" and c["UnitPrice"]["confirmed"] is True
    assert out["confirmed"] is True
    # revision kept for an edited column
    revs = client.get(f"/api/columns/{c['Qty']['id']}/revisions").json()
    assert len(revs) == 1 and revs[0]["unit"] == "count"


def test_failed_conversion_counted_and_nulled_in_typed_view(client):
    import duckdb
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "s.csv", CSV).json()
    did = ds["id"]
    # Force BadInt to BIGINT: "abc" must fail.
    out = client.post(f"/api/datasets/{did}/confirm", json={
        "columns": [{"name": "BadInt", "sql_type": "BIGINT", "unit": "none", "description": ""}]
    }).json()
    bad = _cols(out)["BadInt"]
    assert bad["failed_count"] == 1
    # Independent check: read the typed view directly from DuckDB (not via app code).
    path = client.get(f"/api/datasets/{did}").json()
    con = duckdb.connect(_duckdb_path(client, did))
    nulls = con.execute('SELECT count(*) FROM data WHERE "BadInt" IS NULL').fetchone()[0]
    con.close()
    assert nulls == 1  # the "abc" row


def _duckdb_path(client, did):
    from app.db import get_sessionmaker
    from app.models import Dataset
    with get_sessionmaker()() as s:
        return s.get(Dataset, did).duckdb_path


def test_edit_archives_previous_description(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "s.csv", CSV).json()
    cid = _cols(ds)["Name"]["id"]
    client.put(f"/api/columns/{cid}", json={"description": "first"})
    client.put(f"/api/columns/{cid}", json={"description": "second"})
    revs = client.get(f"/api/columns/{cid}/revisions").json()
    # two edits archive the prior ("" then "first"); current is "second"
    assert [r["description"] for r in revs] == ["", "first"]


def test_project_scope_isolates_datasets(client):
    a = default_project_id(client)
    b = client.post("/api/projects", json={"name": "ProjectB"}).json()["id"]
    upload_csv(client, b, "s.csv", CSV)
    assert client.get("/api/datasets", params={"project_id": a}).json() == []
    assert len(client.get("/api/datasets", params={"project_id": b}).json()) == 1


def test_latin1_decoding(client):
    pid = default_project_id(client)
    # "Café" encoded as latin-1 is not valid UTF-8; loader must fall back.
    ds = upload_csv(client, pid, "l.csv", "Name\nCaf\xe9\n".encode("latin-1").decode("latin-1"),
                    encoding="latin-1")
    assert ds.status_code == 200


def test_list_includes_column_count_and_created_at(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "s.csv", CSV).json()
    row = next(d for d in client.get("/api/datasets", params={"project_id": pid}).json()
               if d["id"] == ds["id"])
    assert row["column_count"] == 5
    assert "created_at" in row and row["created_at"]


def test_preview_returns_first_rows_of_typed_view(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "s.csv", CSV).json()
    cols = [{"name": c["name"], "sql_type": c["sql_type"], "unit": c["suggested_unit"],
             "currency": c["suggested_currency"]} for c in ds["columns"]]
    client.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols})
    p = client.get(f"/api/datasets/{ds['id']}/preview", params={"limit": 2}).json()
    assert p["columns"][0] == "Name"
    assert len(p["rows"]) == 2
    assert p["rows"][0][0] == "Widget"
