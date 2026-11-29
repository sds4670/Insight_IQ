#!/usr/bin/env bash
# Reports files added / changed / removed since the baseline hash manifest.
#   check.sh --init   write docs/baseline/baseline.json from the current tree
#   check.sh          compare the current tree against baseline.json
# Assumes Git Bash (MINGW64) on Windows.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BASELINE="$ROOT/docs/baseline/baseline.json"

python - "$ROOT" "$BASELINE" "${1:-check}" <<'PY'
import hashlib, json, os, sys

root, baseline, mode = sys.argv[1], sys.argv[2], sys.argv[3]
SKIP = {"node_modules", ".venv", ".git", "data", "models", "dist",
        "playwright-report", "test-results", ".backups", "screenshots",
        "__pycache__"}

def hashes():
    out = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP and not d.startswith(".venv")]
        for fn in fns:
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            if rel == "docs/baseline/baseline.json":
                continue
            with open(p, "rb") as f:
                out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out

cur = hashes()
if mode == "--init":
    with open(baseline, "w") as f:
        json.dump(cur, f, indent=2, sort_keys=True)
    print(f"baseline written: {len(cur)} files")
    sys.exit(0)

if not os.path.exists(baseline):
    print("check.sh: no baseline.json (run --init first)"); sys.exit(1)
old = json.load(open(baseline))
added   = sorted(set(cur) - set(old))
removed = sorted(set(old) - set(cur))
changed = sorted(k for k in cur.keys() & old.keys() if cur[k] != old[k])
for k in added:   print("ADDED  ", k)
for k in removed: print("REMOVED", k)
for k in changed: print("CHANGED", k)
print(f"check.sh: OK ({len(cur)} files, {len(added)} added, "
      f"{len(removed)} removed, {len(changed)} changed)")
PY
