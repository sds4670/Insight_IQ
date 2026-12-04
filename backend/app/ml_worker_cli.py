"""P5a ML worker: a separate subprocess (run as `python -m app.ml_worker_cli`), like the
SQL worker. Reads a JSON job from stdin, trains/evaluates with app.ml_pipeline (pandas +
scikit-learn only -- it never imports the LLM or embeddings), writes result.json and
model.joblib into the experiment dir, and prints a one-line JSON status. The caller
enforces a wall-clock timeout; memory is bounded by the 2 GB container.
"""
import json
import sys
from pathlib import Path

import pandas as pd

from . import ml_pipeline

MAX_ROWS = 500_000
MAX_FEATURES = 200


def main() -> int:
    job = json.loads(sys.stdin.read())
    if job.get("kind") in ("forecast", "anomaly"):      # EXT-1: pure math on a prepared series
        try:
            from . import forecast as fc
            print(json.dumps({"ok": True, "result": fc.run_job(job)}))
            return 0
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}))
            return 1
    exp = Path(job["experiment_dir"])
    exp.mkdir(parents=True, exist_ok=True)
    try:
        df = pd.read_csv(job["csv_path"])
        if len(df) > MAX_ROWS or df.shape[1] > MAX_FEATURES:
            raise ValueError("dataset too large for a single run")
        result = ml_pipeline.run(
            df, job["task"], job["target"], job.get("features"),
            job.get("unit"), job.get("currency"),
            model_path=str(exp / "model.joblib"),
        )
        (exp / "result.json").write_text(json.dumps(result), encoding="utf-8")
        print(json.dumps({"ok": True, "verdict": result["verdict"]}))
        return 0
    except Exception as e:  # noqa: BLE001
        (exp / "error.txt").write_text(f"{type(e).__name__}: {e}", encoding="utf-8")
        print(json.dumps({"ok": False, "error": f"{type(e).__name__}: {e}"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
