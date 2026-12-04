"""EXT-1 independent verification (dev-only, 0 provider calls).

- Forecast MODELS on a labelled SYNTHETIC 48-month series (never shown as real data):
  baseline + Ridge MAE must equal an independent sklearn recomputation (same recipe).
- Online Retail (real): monthly sum(UnitPrice) via the app endpoint must equal pandas to 2
  decimals (with the incomplete Dec-2011 period excluded), forecast must REFUSE (12 < 24),
  and anomaly flags must equal an independent numpy MAD computation.
- Refusal cases: too-few periods (Online Retail forecast) and unconfirmed date.

Run from repo root:  backend/.venv/Scripts/python.exe scripts/dev/ext1_verify.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("INSIGHTIQ_CATALOG_PATH", str(Path(tempfile.mkdtemp()) / "ext1.db"))

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient
from sklearn.linear_model import Ridge

from app import db, embeddings, forecast as fc
from app.main import app
from app.settings import settings

settings.catalog_path = os.environ["INSIGHTIQ_CATALOG_PATH"]
db._makers.clear()
embeddings.available = lambda: False


def synthetic_check() -> None:
    rng = np.random.default_rng(0)
    n = 48
    vals = [100 + 3 * i + 20 * np.sin(2 * np.pi * (i % 12) / 12) + rng.normal(0, 2) for i in range(n)]
    poy = [(i % 12) + 1 for i in range(n)]
    fpoy = [((n + k) % 12) + 1 for k in range(6)]
    r = fc.forecast(vals, poy, fpoy, 12)
    h = fc.holdout_size(n)
    levels = sorted(set(poy) | set(fpoy))
    X = np.array([[i] + [1.0 if p == lv else 0.0 for lv in levels] for i, p in zip(range(n), poy)], float)
    v = np.array(vals)
    tr, hold = list(range(0, n - h)), list(range(n - h, n))
    mae = float(np.mean(np.abs(v[hold] - Ridge(alpha=1.0).fit(X[tr], v[tr]).predict(X[hold]))))
    base = float(np.mean(np.abs(v[hold] - np.array([v[i - 12] for i in hold]))))
    print(f"[synthetic] n={n} holdout={h} baseline_mae={r['baseline_mae']} ridge_mae={r['ridge_mae']} "
          f"verdict={r['verdict']}")
    print(f"  indep sklearn ridge={round(mae,4)} baseline={round(base,4)}  "
          f"match={abs(mae-r['ridge_mae'])<1e-3 and abs(base-r['baseline_mae'])<1e-3}")
    assert abs(mae - r["ridge_mae"]) < 1e-3 and abs(base - r["baseline_mae"]) < 1e-3


def _confirm_online_retail(c) -> int:
    pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
    with open(ROOT / "data/online_retail.csv", "rb") as f:
        ds = c.post("/api/datasets/upload", data={"project_id": pid},
                    files={"file": ("online_retail.csv", f, "text/csv")}).json()
    cols = []
    for col in ds["columns"]:
        if col["name"] == "InvoiceDate":
            cols.append({"name": "InvoiceDate", "sql_type": "TIMESTAMP", "unit": "none",
                         "currency": None, "description": "", "date_format": "iso_datetime"})
        else:
            cols.append({"name": col["name"], "sql_type": col["sql_type"], "unit": "none",
                         "currency": None, "description": ""})
    c.post(f"/api/datasets/{ds['id']}/confirm", json={"columns": cols}).raise_for_status()
    return ds["id"]


def online_retail_check() -> None:
    with TestClient(app) as c:
        did = _confirm_online_retail(c)
        body = {"date_column": "InvoiceDate", "value_column": "UnitPrice", "aggregation": "sum",
                "period": "month"}
        anom = c.post(f"/api/datasets/{did}/anomaly", json=body).json()
        fc_resp = c.post(f"/api/datasets/{did}/forecast", json=body)
        # unconfirmed-date refusal: a second dataset left unconfirmed
        pid = next(p["id"] for p in c.get("/api/projects").json() if p["is_default"])
        ds2 = c.post("/api/datasets/upload", data={"project_id": pid},
                     files={"file": ("x.csv", b"InvoiceDate,UnitPrice\n2020-01-01,1\n", "text/csv")}).json()
        unconf = c.post(f"/api/datasets/{ds2['id']}/forecast", json=body)

    df = pd.read_csv(ROOT / "data/online_retail.csv", parse_dates=["InvoiceDate"])
    m = df.groupby(df["InvoiceDate"].dt.to_period("M"))["UnitPrice"].sum()
    maxd = df["InvoiceDate"].max()
    last = m.index[-1]
    if maxd.date() < (last + 1).to_timestamp().date() - pd.Timedelta(days=1):
        m = m.iloc[:-1]                                        # drop incomplete last period
    pandas_vals = [round(float(x), 2) for x in m.values]
    app_vals = [round(float(x), 2) for x in anom["values"]]
    series_match = app_vals == pandas_vals

    v = np.asarray(anom["values"], float)
    med = np.median(v); mad = np.median(np.abs(v - med))
    expected_idx = [i for i in range(1, len(v)) if mad > 0 and abs(0.6745 * (v[i] - med) / mad) > 3.5]
    app_idx = [anom["periods"].index(p) for p in anom["flagged_periods"]]

    print(f"[online retail] series length app={len(anom['values'])} pandas={len(m)}  "
          f"series_match_2dp={series_match}")
    print(f"  forecast refusal: status={fc_resp.status_code} detail={fc_resp.json().get('detail','')[:60]!r}")
    print(f"  unconfirmed-date refusal: status={unconf.status_code} "
          f"detail={unconf.json().get('detail','')[:50]!r}")
    print(f"  anomaly flagged periods app={anom['flagged_periods']}  numpy_idx={expected_idx}  "
          f"match={sorted(app_idx)==expected_idx}")
    assert series_match
    assert fc_resp.status_code == 400 and "at least 24" in fc_resp.json()["detail"]
    assert unconf.status_code == 400 and "confirmed as a date" in unconf.json()["detail"]
    assert sorted(app_idx) == expected_idx


def main() -> int:
    synthetic_check()
    online_retail_check()
    print("\nAll EXT-1 independent checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
