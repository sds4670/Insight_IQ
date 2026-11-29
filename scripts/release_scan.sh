#!/usr/bin/env bash
# Fails (exit 1) if tracked source contains secrets, home paths, or personal emails.
# Assumes Git Bash (MINGW64) on Windows.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Files to scan: skip dependency/build/data dirs and the scanner scripts themselves.
mapfile -t FILES < <(find . \
  -type d \( -name node_modules -o -name '.venv*' -o -name data -o -name models \
    -o -name dist -o -name '.git' -o -name playwright-report -o -name test-results \
    -o -name .backups -o -name screenshots \) -prune -o \
  -type f ! -name 'release_scan.sh' ! -name 'check.sh' -print)

FAIL=0
scan() {  # label, regex
  local hits
  hits="$(grep -nEI "$2" "${FILES[@]}" 2>/dev/null || true)"
  if [ -n "$hits" ]; then
    echo "FAIL [$1]:"; echo "$hits"; FAIL=1
  fi
}

scan "secret"    '(sk-[A-Za-z0-9]{16,})|(AKIA[0-9A-Z]{16})|(BEGIN [A-Z ]*PRIVATE KEY)|((api[_-]?key|secret|password|token)[[:space:]]*[:=][[:space:]]*["'"'"'][^"'"'"']{8,})'
scan "home-path" '([A-Za-z]:\\Users\\)|(/c/Users/)|(/home/[a-z])|(/Users/[a-z])'
scan "email"     '[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'

if [ "$FAIL" -ne 0 ]; then
  echo "release_scan: FAILED"; exit 1
fi
echo "release_scan: OK (${#FILES[@]} files)"
