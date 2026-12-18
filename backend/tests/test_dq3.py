"""DQ-3: predictions read the CURRENT dataset data (post-edit), and the sidecar lock's
staleness is a portable timestamp check (no PID), per the stage's explicit corrections.
"""
import io
import json
import os
import time

import pandas as pd

from app import datalock, ml
from conftest import default_project_id, upload_csv


def _toy_csv(n=40):
    rows = ["name,x,y"]
    for i in range(n):
        rows.append(f"P{i % (n // 2)},{i},{i * 2}")   # first half of names duplicated once
    return "\n".join(rows) + "\n"


def _wait_done(client, eid, tries=80):
    st = {"status": "running"}
    for _ in range(tries):
        st = client.get(f"/api/experiments/{eid}").json()
        if st["status"] != "running":
            break
        time.sleep(0.5)
    return st


def test_predict_reports_post_edit_row_count_not_original(client):
    pid = default_project_id(client)
    n = 40
    ds = upload_csv(client, pid, "edit_predict.csv", _toy_csv(n)).json()
    did = ds["id"]
    cols = [{"name": c["name"], "sql_type": c["sql_type"], "unit": "none",
            "currency": None, "description": ""} for c in ds["columns"]]
    client.post(f"/api/datasets/{did}/confirm", json={"columns": cols})
    dedup = pd.read_csv(io.StringIO(_toy_csv(n))).drop_duplicates()
    expected_rows = len(dedup)

    r = client.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"}).json()
    assert r["dataset"]["row_count"] == expected_rows

    pred = client.post(f"/api/datasets/{did}/predict",
                       json={"task": "regression", "target": "y", "features": ["x"]}).json()
    st = _wait_done(client, pred["experiment_id"])
    assert st["status"] == "done", st
    assert st["result"]["n_rows"] == expected_rows   # post-edit count, not the original n
    assert st["content_version"] is not None
    assert st["stale_data"] is False                  # trained on the dataset's current version


def test_experiment_flagged_stale_after_a_later_edit(client):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "stale.csv", _toy_csv(40)).json()
    did = ds["id"]
    cols = [{"name": c["name"], "sql_type": c["sql_type"], "unit": "none",
            "currency": None, "description": ""} for c in ds["columns"]]
    client.post(f"/api/datasets/{did}/confirm", json={"columns": cols})
    pred = client.post(f"/api/datasets/{did}/predict",
                       json={"task": "regression", "target": "y", "features": ["x"]}).json()
    eid = pred["experiment_id"]
    _wait_done(client, eid)

    client.post(f"/api/datasets/{did}/edit/apply", json={"op": "delete_duplicates"})
    after = client.get(f"/api/experiments/{eid}").json()
    assert after["stale_data"] is True
    assert "trained on" not in str(after)  # the message itself is a frontend concern; API flags only


def test_export_removed_after_success_and_after_failure(client, monkeypatch, tmp_path):
    pid = default_project_id(client)
    ds = upload_csv(client, pid, "export.csv", _toy_csv(20)).json()
    did = ds["id"]
    cols = [{"name": c["name"], "sql_type": c["sql_type"], "unit": "none",
            "currency": None, "description": ""} for c in ds["columns"]]
    client.post(f"/api/datasets/{did}/confirm", json={"columns": cols})
    from app.db import get_sessionmaker
    from app.models import Dataset
    with get_sessionmaker()() as s:
        duckdb_path = s.get(Dataset, did).duckdb_path

    seen_paths = []
    real_export = ml.export_current_csv

    def spy_export(path):
        p = real_export(path)
        seen_paths.append(p)
        return p

    monkeypatch.setattr(ml, "export_current_csv", spy_export)
    pred = client.post(f"/api/datasets/{did}/predict",
                       json={"task": "regression", "target": "y", "features": ["x"]}).json()
    st = _wait_done(client, pred["experiment_id"])
    assert st["status"] == "done"
    assert seen_paths and not os.path.exists(seen_paths[0])   # removed after success

    # force a failure AFTER the export (subprocess itself fails) -> still removed
    import subprocess as sp
    real_run = sp.run

    def failing_run(*a, **k):
        raise RuntimeError("simulated training crash")

    monkeypatch.setattr(sp, "run", failing_run)
    pred2 = client.post(f"/api/datasets/{did}/predict",
                        json={"task": "regression", "target": "y", "features": ["x"]}).json()
    st2 = _wait_done(client, pred2["experiment_id"])
    assert st2["status"] == "failed"
    assert len(seen_paths) == 2 and not os.path.exists(seen_paths[1])  # removed after failure


def test_stale_lock_old_timestamp_does_not_block_fresh_one_does(tmp_path):
    path = str(tmp_path / "x.duckdb")
    datalock.acquire(path)
    try:
        datalock.acquire(path)
        raised = False
    except datalock.Locked:
        raised = True
    datalock.release(path)
    assert raised   # a fresh lock blocks

    lp = datalock._lock_path(path)
    lp.write_text(json.dumps({"ts": time.time() - datalock.MAX_AGE_SECONDS - 10}), encoding="utf-8")
    datalock.acquire(path)   # an old (crashed-owner) lock does not block
    datalock.release(path)
