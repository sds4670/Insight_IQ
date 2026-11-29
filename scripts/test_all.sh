#!/usr/bin/env bash
# Runs backend pytest, frontend Vitest, and Playwright. Exits non-zero on any failure.
# Assumes Git Bash (MINGW64) on Windows.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "== backend pytest =="
cd "$ROOT/backend"
source .venv/Scripts/activate
python -m pytest -q

echo "== frontend vitest =="
cd "$ROOT/frontend"
npm run test

echo "== frontend playwright =="
npx playwright test

echo "ALL TESTS PASSED"
