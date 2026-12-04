"""EXT-1 model math (runs only in the isolated ML subprocess: numpy + scikit-learn, never
the LLM or embeddings). Operates on plain numeric arrays prepared by app.timeseries.

Forecast: seasonal-naive baseline (lag = seasonal period) vs Ridge(alpha=1) on
[trend index, period-of-year one-hot]. Holdout = last max(6, round(0.2n)) periods, fit on
the rest, scored once. Verdict by MAE improvement over the baseline (>=30% Yes, >=10%
Weakly, else No). The future 6 periods are a Ridge refit on ALL periods; the interval is
+/-1.28 x holdout-residual std (80%, approximate).

Anomaly: robust z = 0.6745*(x-median)/MAD, flag |z| > 3.5; expected = trailing median of the
previous 6 periods, with a % deviation vs that.
"""
from __future__ import annotations

import numpy as np
from sklearn.linear_model import Ridge

Z = 0.6745
THRESH = 3.5


def holdout_size(n: int) -> int:
    return max(6, round(0.2 * n))


def _design(trend_idx, poy, levels):
    return np.array([[t] + [1.0 if p == lvl else 0.0 for lvl in levels]
                     for t, p in zip(trend_idx, poy)], dtype=float)


def forecast(values, poy, future_poy, seasonal_period):
    v = np.asarray(values, dtype=float)
    n = len(v)
    h = holdout_size(n)
    levels = sorted(set(poy) | set(future_poy))
    idx = list(range(n))
    hold = list(range(n - h, n))

    base_pred = np.array([v[i - seasonal_period] for i in hold])
    base_mae = float(np.mean(np.abs(v[hold] - base_pred)))

    X = _design(idx, poy, levels)
    tr = list(range(0, n - h))
    ridge = Ridge(alpha=1.0).fit(X[tr], v[tr])
    ridge_hold = ridge.predict(X[hold])
    ridge_mae = float(np.mean(np.abs(v[hold] - ridge_hold)))
    resid_std = float(np.std(v[hold] - ridge_hold, ddof=0))

    improvement = (base_mae - ridge_mae) / base_mae if base_mae > 0 else 0.0
    verdict = "Yes" if improvement >= 0.30 else "Weakly" if improvement >= 0.10 else "No"

    refit = Ridge(alpha=1.0).fit(X, v)                         # future line = refit on ALL periods
    fut_idx = list(range(n, n + len(future_poy)))
    fut = refit.predict(_design(fut_idx, future_poy, levels))
    interval = 1.28 * resid_std
    return {
        "holdout": h,
        "baseline_mae": round(base_mae, 4),
        "ridge_mae": round(ridge_mae, 4),
        "improvement": round(improvement, 4),
        "verdict": verdict,
        "interval": round(interval, 4),
        "future": [round(float(x), 4) for x in fut],
        "future_low": [round(float(x - interval), 4) for x in fut],
        "future_high": [round(float(x + interval), 4) for x in fut],
    }


def anomalies(values):
    v = np.asarray(values, dtype=float)
    n = len(v)
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med)))
    flags = []
    if mad > 0:
        z = Z * (v - med) / mad
        for i in range(1, n):
            trailing = float(np.median(v[max(0, i - 6):i]))
            pct = (v[i] - trailing) / trailing * 100 if trailing != 0 else 0.0
            if abs(z[i]) > THRESH:
                flags.append({"index": i, "value": round(float(v[i]), 4),
                              "expected": round(trailing, 4), "z": round(float(z[i]), 3),
                              "pct_dev": round(float(pct), 2)})
    return {"median": round(med, 4), "mad": round(mad, 4), "flags": flags}


def run_job(job: dict) -> dict:
    if job["kind"] == "forecast":
        return forecast(job["values"], job["poy"], job["future_poy"], job["seasonal_period"])
    if job["kind"] == "anomaly":
        return anomalies(job["values"])
    raise ValueError(f"unknown kind {job['kind']!r}")
