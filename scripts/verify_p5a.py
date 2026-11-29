#!/usr/bin/env python
"""Dev-only P5a verification, independent of the app.

Given the source CSV and an experiment's result.json, this:
  1. reproduces the 60/20/20 seed-42 split with sklearn (not the app) and asserts the
     test indices equal the app's saved test indices;
  2. checks the saved test actuals equal the target at those rows;
  3. recomputes the test metric from the saved predictions and the baseline metric from
     an independent median/most-frequent baseline on the reproduced train split,
     and compares both to the app's saved numbers (tolerance 1e-9).

Usage:  python verify_p5a.py <source_csv> <result_json>
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, mean_absolute_error
from sklearn.model_selection import train_test_split

SEED = 42


def reproduce_split(n: int, y, task: str):
    idx = np.arange(n)
    strat = y if task == "classification" else None

    def ok(labels):
        if labels is None:
            return None
        _, counts = np.unique(labels, return_counts=True)
        return labels if counts.min() >= 2 else None

    tr, rest = train_test_split(idx, test_size=0.4, random_state=SEED, stratify=ok(strat))
    rest_y = y[rest] if strat is not None else None
    val, test = train_test_split(rest, test_size=0.5, random_state=SEED, stratify=ok(rest_y))
    return np.sort(tr), np.sort(val), np.sort(test)


def verify(csv_path: str, result_path: str, tol: float = 1e-9) -> dict:
    res = json.loads(Path(result_path).read_text(encoding="utf-8"))
    df = pd.read_csv(csv_path)
    task, target = res["task"], res["target"]
    if task == "classification":
        y = df[target].astype(str).to_numpy()
    else:
        y = pd.to_numeric(df[target], errors="coerce").to_numpy(dtype=float)

    tr, _val, test = reproduce_split(len(df), y, task)
    split_matches = list(test) == list(res["test_indices"])

    actual = np.array(res["test_actual"])
    pred = np.array(res["test_pred"])
    if task == "classification":
        actuals_match = list(y[test].astype(str)) == list(actual.astype(str))
        test_err = 1.0 - accuracy_score(actual.astype(str), pred.astype(str))
        vals, counts = np.unique(y[tr].astype(str), return_counts=True)
        base_pred = np.full(len(test), vals[counts.argmax()])
        base_err = 1.0 - accuracy_score(actual.astype(str), base_pred)
    else:
        actuals_match = bool(np.allclose(y[test], actual.astype(float), atol=tol))
        test_err = float(mean_absolute_error(actual, pred))
        base_pred = np.full(len(test), float(np.median(y[tr])))
        base_err = float(mean_absolute_error(actual, base_pred))

    app_test = res["metrics"]["test_err"]
    app_base = res["metrics"]["baseline_test_err"]
    return {
        "task": task, "target": target, "split_matches": split_matches,
        "actuals_match": actuals_match,
        "test_err_app": app_test, "test_err_indep": test_err,
        "test_err_match": abs(app_test - test_err) <= tol,
        "base_err_app": app_base, "base_err_indep": base_err,
        "base_err_match": abs(app_base - base_err) <= tol,
    }


def main() -> int:
    out = verify(sys.argv[1], sys.argv[2])
    for k, v in out.items():
        print(f"{k:18}: {v}")
    ok = out["split_matches"] and out["actuals_match"] and out["test_err_match"] and out["base_err_match"]
    print("VERIFY", "OK" if ok else "MISMATCH")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
