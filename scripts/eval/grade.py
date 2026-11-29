#!/usr/bin/env python
"""P8-lite grading. Reads eval/results/<dataset>.jsonl + eval/expected.json and assigns a
status to each cell, graded from the EXECUTED RESULT (first row/cell; a top-1 label is the
first non-numeric column), never from the answer sentence. Statuses: pass, fail,
clarification, ambiguous, blocked_by_guard, empty_null, provider_error. The avg-salary
trap passes on a clarification or a pay_basis-scoped SQL, fails on a plain AVG(base_salary).
Prints per dataset x mode tallies and a table of fails with their SQL.
"""
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "eval" / "results"
EXP = json.loads((ROOT / "eval" / "expected.json").read_text())

PROVIDER_MSGS = {
    "AI provider not configured",
    "AI provider limit reached. Saved answers still work. Try again later.",
    "The AI provider could not be reached or returned an unexpected response.",
    "The AI provider returned an unexpected response.",
}


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def first_num(row):
    for v in row:
        if is_num(v):
            return v
    return None


def label_of(row):
    for v in row:
        if not is_num(v) and v is not None:
            return str(v).strip()
    return str(row[0]).strip() if row else ""


def rel_close(a, b, tol=1e-6):
    try:
        return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))
    except Exception:
        return False


def status(cell, exp):
    grade = exp["grade"]
    sent, clar, sql, res = cell.get("sentence"), cell.get("clarification"), cell.get("sql"), cell.get("result")
    if sent in PROVIDER_MSGS:
        return "provider_error"
    if grade == "trap":
        if clar:
            return "pass"
        if sql and "pay_basis" in sql.lower():
            return "pass"
        if sql:
            return "fail"
        return "blocked_by_guard"
    if clar:
        return "clarification"
    if not sql or res is None:
        return "blocked_by_guard"
    rows = res.get("rows") or []
    if not rows or all(all(v is None for v in r) for r in rows):
        return "empty_null"
    if grade == "count":
        v = first_num(rows[0])
        return "pass" if v is not None and int(round(v)) == int(exp["expected"]) else "fail"
    if grade in ("numeric", "numeric_ambiguous"):
        v = first_num(rows[0])
        if rel_close(v, exp["expected"]):
            return "pass"
        if "alt" in exp and rel_close(v, exp["alt"]):
            return "ambiguous_pass"          # an a-priori accepted alternative
        return "fail"
    if grade == "top1":
        actual, want = label_of(rows[0]), str(exp["expected"]).strip()
        if re.fullmatch(r"\d{4}-\d{2}(-\d{2})?", want):   # date granularity
            return "pass" if actual.startswith(want) else "fail"
        return "pass" if actual == want else "fail"
    if grade == "topN":
        got = [label_of(r) for r in rows[:len(exp["expected"])]]
        return "pass" if got == [str(x).strip() for x in exp["expected"]] else "fail"
    return "fail"


def main() -> int:
    tally = defaultdict(lambda: defaultdict(int))     # (ds,mode) -> status -> n
    per_cell = defaultdict(list)                        # (ds,mode,qid) -> [status per run]
    fails = []
    graded = []
    for ds in ("retail", "taxi", "payroll"):
        p = RES / f"{ds}.jsonl"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            cell = json.loads(line)
            exp = EXP[ds][cell["qid"]]
            st = status(cell, exp)
            tally[(ds, cell["mode"])][st] += 1
            per_cell[(ds, cell["mode"], cell["qid"])].append(st)
            graded.append({**{k: cell[k] for k in ("dataset", "qid", "mode", "run")}, "status": st})
            if st in ("fail",):
                fails.append((ds, cell["qid"], cell["mode"], cell["run"], cell.get("sql"), cell.get("sentence")))

    (RES / "graded.json").write_text(json.dumps(graded, indent=2), encoding="utf-8")
    print("=== status tallies per dataset x mode ===")
    order = ["pass", "ambiguous_pass", "clarification", "fail", "blocked_by_guard", "empty_null", "provider_error"]
    print(f"{'dataset/mode':18} " + " ".join(f"{s[:5]:>6}" for s in order))
    for (ds, mode), st in sorted(tally.items()):
        print(f"{ds+'/'+mode:18} " + " ".join(f"{st.get(s, 0):>6}" for s in order))

    print("\n=== FAILS (with SQL) ===")
    for ds, qid, mode, run, sql, sent in fails:
        print(f"[{ds}/{qid}/{mode}/r{run}] {sql if sql else '(no sql) '+str(sent)[:60]}")
    if not fails:
        print("(none)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
