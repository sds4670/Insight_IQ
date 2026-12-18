"""P5a: prediction pipeline, verdict caps, job flow, and the no-LLM/embeddings proof."""
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from app import ml, ml_pipeline
from app.catalog import migrate_catalog
from conftest import default_project_id, upload_csv

BACKEND = Path(__file__).resolve().parents[1]


def _toy(n=400, seed=0):
    rng = np.random.default_rng(seed)
    x1, x2 = rng.normal(size=n), rng.normal(size=n)
    cat = rng.choice(["a", "b", "c"], size=n)
    return pd.DataFrame({
        "rid": range(n), "x1": x1, "x2": x2, "cat": cat,
        "y": 3 * x1 - 2 * x2 + rng.normal(scale=0.1, size=n),
        "cls": (x1 + rng.normal(scale=0.1, size=n) > 0).astype(int),
    })


def test_ml_worker_imports_no_llm_or_embeddings():
    code = ("import app.ml_pipeline, app.ml_worker_cli, sys;"
            "print(','.join(m for m in ('app.llm','app.embeddings','app.workflow','torch',"
            "'sentence_transformers','transformers','httpx') if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], cwd=str(BACKEND),
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "", f"forbidden imports reachable: {out.stdout!r}"


def test_id_like_detection():
    df = pd.DataFrame({
        "CustomerID": range(100),                        # name hint + unique
        "order_id": [f"o{i}" for i in range(100)],       # _id hint
        "uniq": [f"u{i}" for i in range(100)],           # text uniqueness 1.0
        "code": [f"c{i % 80}" for i in range(100)],      # 80/100 = 0.8 < 0.95 -> not id
        "amount": np.linspace(0, 1, 100),                # continuous float -> never id
        "count": [i % 5 for i in range(100)],            # low-uniqueness int
    })
    ids = set(ml_pipeline.id_like_columns(df))
    assert {"CustomerID", "order_id", "uniq"} <= ids
    assert ids.isdisjoint({"amount", "count", "code"})


def test_cap_a_test_worse_than_validation_boundary():
    yes = ml_pipeline.verdict_and_caps("regression", 1.0, 0.5, 0.4, None, None, 0.5, 10.0)[0]
    assert yes == "Weakly"                               # 0.5 >= 1.25*0.4 == 0.5
    near = ml_pipeline.verdict_and_caps("regression", 1.0, 0.5, 0.401, None, None, 0.5, 10.0)[0]
    assert near == "Yes"                                 # 1.25*0.401 == 0.50125 > 0.5


def test_cap_b_accuracy_not_better_than_majority():
    # val_err 0.5 so cap (a) cannot fire; isolate cap (b) at the acc == majority boundary.
    eq = ml_pipeline.verdict_and_caps("classification", 1.0, 0.5, 0.5, 0.6, 0.6, None, None)[0]
    assert eq == "Weakly"                                # acc == majority -> cap
    gt = ml_pipeline.verdict_and_caps("classification", 1.0, 0.5, 0.5, 0.61, 0.6, None, None)[0]
    assert gt == "Yes"                                   # acc just above majority -> no cap


def test_cap_c_mae_half_median_boundary_and_skip_when_zero():
    cap = ml_pipeline.verdict_and_caps("regression", 1.0, 0.5, 0.4999, None, None, 0.5, 1.0)[0]
    assert cap == "Weakly"                               # 0.5 >= 0.5 * 1.0
    near = ml_pipeline.verdict_and_caps("regression", 1.0, 0.5, 0.4999, None, None, 0.5, 1.0002)[0]
    assert near == "Yes"                                 # 0.5 < 0.5001
    skip = ml_pipeline.verdict_and_caps("regression", 1.0, 0.5, 0.45, None, None, 100.0, 0.0)[0]
    assert skip == "Yes"                                 # median 0 -> cap (c) skipped


def test_caps_never_downgrade_below_weakly():
    v = ml_pipeline.verdict_and_caps("regression", 1.0, 0.85, 0.1, None, None, 1000.0, 1.0)[0]
    assert v == "Weakly"                                 # base Weakly (15% improvement); caps don't apply


def test_test_set_scored_exactly_once():
    ml_pipeline.TEST_EVALS["n"] = 0
    ml_pipeline.run(_toy(), "regression", "y", features=["x1", "x2", "cat"])
    assert ml_pipeline.TEST_EVALS["n"] == 1


def test_target_in_features_is_rejected():
    with pytest.raises(ValueError):
        ml_pipeline.run(_toy(), "regression", "y", features=["x1", "y"])


def test_leakage_caution_for_copy_and_product():
    df = _toy()
    r1 = ml_pipeline.run(df.assign(copy=df["y"]), "regression", "y", features=["x1", "copy"])
    assert any("leakage" in c.lower() for c in r1["cautions"])
    p = pd.DataFrame({"a": np.arange(1, 401.0), "b": np.linspace(1, 5, 400)})
    p["y2"] = p["a"] * p["b"]
    r2 = ml_pipeline.run(p, "regression", "y2", features=["a", "b"])
    assert any("leakage" in c.lower() for c in r2["cautions"])


def test_split_is_deterministic_60_20_20():
    tr, val, te = ml_pipeline.split_indices(1000, None, "regression")
    assert (len(tr), len(val), len(te)) == (600, 200, 200)
    assert set(tr).isdisjoint(te) and set(val).isdisjoint(te)
    tr2, val2, te2 = ml_pipeline.split_indices(1000, None, "regression")
    assert (te == te2).all() and (tr == tr2).all()


def test_predict_job_end_to_end_and_reopen_no_retrain(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "toy.csv", _toy(300).to_csv(index=False)).json()
    did = ds["id"]
    cols = [{"name": c["name"], "sql_type": c["sql_type"],
             "unit": ("money" if c["name"] == "y" else c["suggested_unit"]),
             "currency": ("GBP" if c["name"] == "y" else c["suggested_currency"]),
             "description": ""} for c in ds["columns"]]
    client.post(f"/api/datasets/{did}/confirm", json={"columns": cols})

    r = client.post(f"/api/datasets/{did}/predict",
                    json={"task": "regression", "target": "y", "features": ["x1", "x2", "cat"]}).json()
    eid = r["experiment_id"]
    st = {"status": "running"}
    for _ in range(80):
        st = client.get(f"/api/experiments/{eid}").json()
        if st["status"] != "running":
            break
        time.sleep(0.5)
    assert st["status"] == "done", st
    assert st["result"]["verdict"] in ("Yes", "Weakly", "No")
    assert len(st["result"]["samples"]) == 5

    before = ml.TRAININGS["n"]
    again = client.get(f"/api/experiments/{eid}").json()
    assert again["result"]["selected_model"]
    assert ml.TRAININGS["n"] == before                   # reopen retrains nothing

    bad = client.post(f"/api/datasets/{did}/predict",
                      json={"task": "regression", "target": "y", "features": ["x1", "y"]})
    assert bad.status_code == 400                         # target in features rejected


def test_predict_on_an_unconfirmed_dataset_is_rejected_with_a_plain_message(client):
    # Before confirm(), only the raw table exists in DuckDB (no typed `data` view) --
    # launching training must be refused up front with a clear 400, not a raw
    # CatalogException from export_current_csv's `SELECT * FROM data`.
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "toy.csv", _toy(50).to_csv(index=False)).json()
    r = client.post(f"/api/datasets/{ds['id']}/predict",
                    json={"task": "regression", "target": "y", "features": ["x1", "x2"]})
    assert r.status_code == 400
    assert "confirm" in r.json()["detail"].lower()
    assert client.get(f"/api/datasets/{ds['id']}/experiments").json() == []  # no row created


def test_plain_worker_error_extracts_and_translates_the_known_case():
    raw = '{"ok": false, "error": "ValueError: dataset too large for a single run"}'
    msg = ml._plain_worker_error(raw)
    assert "{" not in msg and "ValueError" not in msg          # never raw JSON or a class name
    assert "500,000" in msg and "200" in msg                   # states the actual limits


def test_plain_worker_error_falls_back_to_a_plain_message_for_anything_else():
    assert ml._plain_worker_error("Traceback (most recent call last): ...") == "The run failed."
    assert ml._plain_worker_error('{"ok": true, "verdict": "Yes"}') == "The run failed."


def test_fresh_catalog_has_ml_experiments_table(client):
    # The app created the catalog at the current schema with the ml_experiments table.
    body = client.get("/api/health").json()
    assert body["schema_version"] == 11
    ds = upload_csv(client, default_project_id(client), "t.csv", _toy(50).to_csv(index=False)).json()
    assert client.get(f"/api/datasets/{ds['id']}/experiments").json() == []


def test_migration_v3_to_v4_preserves_data():
    p = str(Path(tempfile.mkdtemp()) / "c.db")
    c = sqlite3.connect(p)
    c.executescript(
        "CREATE TABLE schema_version(version INTEGER PRIMARY KEY); INSERT INTO schema_version VALUES(3);"
        "CREATE TABLE columns(id INTEGER PRIMARY KEY, detected_date_format TEXT, date_format TEXT);"
        "CREATE TABLE datasets(id INTEGER PRIMARY KEY, content_version TEXT, row_count INTEGER);"
        "INSERT INTO datasets(content_version, row_count) VALUES('x', 5);")
    c.commit()
    c.close()
    migrate_catalog(p, 4)
    migrate_catalog(p, 4)
    c = sqlite3.connect(p)
    assert c.execute("SELECT version FROM schema_version").fetchone()[0] == 4
    assert c.execute("SELECT row_count FROM datasets").fetchone()[0] == 5
    c.close()
