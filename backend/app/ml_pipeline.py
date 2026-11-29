"""P5a prediction pipeline: pure pandas + scikit-learn. Imports NO app.llm,
app.embeddings, torch or sentence-transformers (a test asserts this). Deterministic
60/20/20 split at seed 42; the held-out test set is scored exactly once. The selected
model is NOT refit on train+validation -- it is scored on test as trained.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (
    ExtraTreesClassifier, ExtraTreesRegressor, HistGradientBoostingClassifier,
    HistGradientBoostingRegressor, RandomForestClassifier, RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression, LogisticRegression, Ridge
from sklearn.metrics import accuracy_score, mean_absolute_error
from sklearn.model_selection import train_test_split
from sklearn.neighbors import KNeighborsClassifier, KNeighborsRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, PolynomialFeatures

SEED = 42
MAX_CATEGORIES = 30
LEAK_SCORE = 0.98

# Incremented each time the held-out TEST set is scored. Model selection uses only
# train/validation, so a full run increments this exactly once (a test asserts it).
TEST_EVALS = {"n": 0}


def _models(task: str) -> dict:
    if task == "regression":
        return {
            "Ridge": Ridge(),
            "RandomForest": RandomForestRegressor(n_estimators=200, random_state=SEED, n_jobs=1),
            "ExtraTrees": ExtraTreesRegressor(n_estimators=200, random_state=SEED, n_jobs=1),
            "HistGradientBoosting": HistGradientBoostingRegressor(random_state=SEED),
            "KNeighbors": KNeighborsRegressor(),
        }
    return {
        "LogisticRegression": LogisticRegression(max_iter=1000, random_state=SEED),
        "RandomForest": RandomForestClassifier(n_estimators=200, random_state=SEED, n_jobs=1),
        "ExtraTrees": ExtraTreesClassifier(n_estimators=200, random_state=SEED, n_jobs=1),
        "HistGradientBoosting": HistGradientBoostingClassifier(random_state=SEED),
        "KNeighbors": KNeighborsClassifier(),
    }


# ---------- feature selection ----------
def is_id_like(s: pd.Series, name: str) -> bool:
    low = name.lower()
    if low == "id" or low.endswith("_id") or low.endswith("id"):
        return True
    if pd.api.types.is_float_dtype(s):          # continuous float is never id-like
        return False
    n = len(s)
    return n > 0 and s.nunique(dropna=True) / n >= 0.95


def id_like_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df.columns if is_id_like(df[c], c)]


def choose_features(df: pd.DataFrame, target: str) -> list[str]:
    ids = set(id_like_columns(df))
    return [c for c in df.columns if c != target and c not in ids]


# ---------- split ----------
def split_indices(n: int, y: np.ndarray | None, task: str):
    """60/20/20 at seed 42; stratified for classification when every class has >= 2."""
    idx = np.arange(n)
    strat = y if task == "classification" else None

    def _ok(labels):
        if labels is None:
            return None
        _, counts = np.unique(labels, return_counts=True)
        return labels if counts.min() >= 2 else None

    tr, rest = train_test_split(idx, test_size=0.4, random_state=SEED, stratify=_ok(strat))
    rest_y = y[rest] if strat is not None else None
    val, test = train_test_split(rest, test_size=0.5, random_state=SEED, stratify=_ok(rest_y))
    return np.sort(tr), np.sort(val), np.sort(test)


def _leak_score(X: pd.DataFrame, y: np.ndarray, tr, val, task: str, clf_val_acc: float) -> float:
    """How well a flexible model reconstructs the target from the features on held-out
    validation. Regression uses a degree-2 polynomial linear model, so a product of two
    features (e.g. orders * avg_basket = total_spend) is detected. Classification uses the
    best model's validation accuracy. A score >= 0.98 is treated as likely leakage."""
    if task == "classification":
        return float(clf_val_acc)
    num = X.select_dtypes(include="number").columns.tolist()
    if not num:
        return 0.0
    probe = Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("poly", PolynomialFeatures(degree=2, include_bias=False)),
        ("lr", LinearRegression()),
    ])
    try:
        probe.fit(X[num].iloc[tr], y[tr])
        return float(probe.score(X[num].iloc[val], y[val]))
    except Exception:
        return 0.0


def _preprocessor(X: pd.DataFrame) -> ColumnTransformer:
    num = X.select_dtypes(include="number").columns.tolist()
    cat = [c for c in X.columns if c not in num]
    return ColumnTransformer([
        ("num", SimpleImputer(strategy="median"), num),
        ("cat", Pipeline([
            ("impute", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore", max_categories=MAX_CATEGORIES,
                                     sparse_output=False)),
        ]), cat),
    ])


# ---------- verdict ----------
def verdict_and_caps(task, baseline_err, test_err, val_err, test_acc, majority_acc,
                     mae, median_target):
    if baseline_err <= 0:
        improvement = 0.0
    else:
        improvement = (baseline_err - test_err) / baseline_err
    if improvement >= 0.30:
        verdict = "Yes"
    elif improvement >= 0.10:
        verdict = "Weakly"
    else:
        verdict = "No"

    reasons: list[str] = []
    if verdict == "Yes":                 # caps only ever downgrade Yes -> Weakly
        capped = False
        if val_err > 0 and test_err >= 1.25 * val_err:
            capped = True
            reasons.append("Test error is at least 25% worse than validation error, so the "
                           "result may not hold on new data.")
        if task == "classification" and test_acc is not None and test_acc <= majority_acc:
            capped = True
            reasons.append("Accuracy is no better than always guessing the most common class.")
        if task == "regression" and median_target not in (None, 0) and mae is not None \
                and mae >= 0.50 * abs(median_target):
            capped = True
            reasons.append("The typical miss is at least half of the median value, which is large.")
        if capped:
            verdict = "Weakly"
    return verdict, round(improvement, 6), reasons


# ---------- main ----------
def run(df: pd.DataFrame, task: str, target: str, features: list[str] | None = None,
        unit: str | None = None, currency: str | None = None,
        model_path: str | None = None) -> dict:
    if target not in df.columns:
        raise ValueError(f"target {target!r} is not a column")
    feats = list(features) if features else choose_features(df, target)
    if target in feats:
        raise ValueError("The target column cannot also be a feature.")
    if not feats:
        raise ValueError("No feature columns were selected.")

    data = df[[*feats, target]].copy()
    y_raw = data[target]
    if task == "classification":
        y = y_raw.astype(str).to_numpy()
    else:
        y = pd.to_numeric(y_raw, errors="coerce").to_numpy(dtype=float)
    X = data[feats]

    n = len(data)
    tr, val, test = split_indices(n, y if task == "classification" else None, task)
    Xtr, Xval, Xte = X.iloc[tr], X.iloc[val], X.iloc[test]
    ytr, yval, yte = y[tr], y[val], y[test]

    # Select on validation; never touch the test rows during selection.
    results = {}
    for name, model in _models(task).items():
        pipe = Pipeline([("pre", _preprocessor(X)), ("model", model)])
        pipe.fit(Xtr, ytr)
        pval = pipe.predict(Xval)
        err = (1.0 - accuracy_score(yval, pval)) if task == "classification" \
            else mean_absolute_error(yval, pval)
        results[name] = (pipe, err)
    selected = min(results, key=lambda k: results[k][1])
    pipe, val_err = results[selected]

    # Baseline (fit on train only).
    if task == "classification":
        base = DummyClassifier(strategy="most_frequent")
    else:
        base = DummyRegressor(strategy="median")
    base.fit(Xtr, ytr)

    # The test set is scored exactly once, here, for the selected model and baseline.
    TEST_EVALS["n"] += 1
    test_pred = pipe.predict(Xte)
    base_test_pred = base.predict(Xte)
    if task == "classification":
        test_err = 1.0 - accuracy_score(yte, test_pred)
        baseline_test_err = 1.0 - accuracy_score(yte, base_test_pred)
        test_acc = accuracy_score(yte, test_pred)
        vals, counts = np.unique(ytr, return_counts=True)
        majority_acc = accuracy_score(yte, np.full(len(yte), vals[counts.argmax()]))
        mae = None
        median_target = None
        val_score = accuracy_score(yval, pipe.predict(Xval))
    else:
        test_err = mean_absolute_error(yte, test_pred)
        baseline_test_err = mean_absolute_error(yte, base_test_pred)
        mae = float(test_err)
        median_target = float(np.nanmedian(y))
        test_acc = majority_acc = None
        val_score = float(pipe.score(Xval, yval))  # R^2 on validation

    verdict, improvement, reasons = verdict_and_caps(
        task, baseline_test_err, test_err, val_err, test_acc, majority_acc, mae, median_target)

    leak_score = _leak_score(X, y, tr, val, task, val_score if task == "classification" else 0.0)
    drivers = _drivers(pipe, Xval, yval, feats, task)
    cautions = _cautions(df, data, feats, target, task, leak_score, n)

    typical_miss = None
    if task == "regression":
        pct = (mae / abs(median_target) * 100.0) if median_target else None
        typical_miss = {"value": round(mae, 4), "unit": unit, "currency": currency,
                        "pct_of_median": (round(pct, 2) if pct is not None else None)}

    if model_path:
        import joblib
        joblib.dump(pipe, model_path)

    samples = []
    for i, ridx in enumerate(test[:5]):
        row = {c: _json_safe(X.iloc[ridx][c]) for c in feats}
        row["actual"] = _json_safe(yte[i])
        row["predicted"] = _json_safe(test_pred[i])
        samples.append(row)

    return {
        "task": task, "target": target, "features": feats,
        "id_like_excluded": [c for c in id_like_columns(df) if c != target],
        "n_rows": n, "split": {"train": len(tr), "val": len(val), "test": len(test)},
        "selected_model": selected, "baseline": base.__class__.__name__,
        "metrics": {
            "val_err": float(val_err), "test_err": float(test_err),
            "baseline_test_err": float(baseline_test_err), "val_score": float(val_score),
            "leak_score": float(leak_score),
            "test_accuracy": (float(test_acc) if test_acc is not None else None),
            "majority_accuracy": (float(majority_acc) if majority_acc is not None else None),
        },
        "improvement_pct": round(improvement * 100, 2),
        "verdict": verdict, "verdict_reasons": reasons,
        "typical_miss": typical_miss, "median_target": median_target,
        "drivers": drivers, "cautions": cautions, "samples": samples,
        "test_indices": [int(i) for i in test],
        "test_actual": [_json_safe(v) for v in yte],
        "test_pred": [_json_safe(v) for v in test_pred],
        "baseline_test_pred": [_json_safe(v) for v in base_test_pred],
    }


def _drivers(pipe, Xval, yval, feats, task):
    try:
        scoring = "accuracy" if task == "classification" else "neg_mean_absolute_error"
        r = permutation_importance(pipe, Xval, yval, n_repeats=5, random_state=SEED, scoring=scoring)
        order = np.argsort(r.importances_mean)[::-1]
        out = []
        for i in order[:5]:
            if r.importances_mean[i] <= 0 and len(out) >= 3:
                break
            out.append({"feature": feats[i], "label": _humanize(feats[i]),
                        "importance": round(float(r.importances_mean[i]), 6)})
        return out
    except Exception:
        return []


def _cautions(df, data, feats, target, task, leak_score, n):
    out = []
    if n < 200:
        out.append(f"Only {n} rows: results are unreliable below ~200 rows.")
    if leak_score is not None and leak_score >= LEAK_SCORE:
        out.append("A feature (or a combination of features) can reproduce the target on "
                   "held-out validation: check for leakage. Association, not cause.")
    tgt = data[target]
    for c in feats:
        if df[c].astype(str).equals(df[target].astype(str)):
            out.append(f"Column '{c}' duplicates the target: that is leakage, remove it.")
    ids_in = [c for c in feats if is_id_like(df[c], c)]
    if ids_in:
        out.append(f"ID-like column(s) in the features ({', '.join(ids_in)}): likely leakage.")
    empty = [c for c in feats if df[c].astype(str).str.strip().eq("").all()]
    if empty:
        out.append(f"Empty column(s): {', '.join(empty)}.")
    if task == "regression":
        num = pd.to_numeric(tgt, errors="coerce").dropna()
        if len(num) > 0 and abs(num.skew()) >= 2:
            out.append("The target is very skewed, so a single typical miss can be misleading.")
    return out


def _humanize(name: str) -> str:
    t = name.replace("_", " ").strip()
    return t[:1].upper() + t[1:] if t else name


def _json_safe(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v)
    if isinstance(v, (np.bool_,)):
        return bool(v)
    return v
