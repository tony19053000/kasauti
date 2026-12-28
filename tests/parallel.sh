#!/usr/bin/env bash
# Runs all tests, four groups at a time, the longest first. Then the browser tests, which start their own four windows.
# Do not run anything heavy beside it: the browser tests wait at most ten seconds for an answer.
#   tests/parallel.sh                 everything
#   tests/parallel.sh --no-browser    without the browser tests
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
folder=$(mktemp -d)
echo tests/test_evaluation_audit.py > "$folder/a_audit"
# One file in several groups. The tests of the others share slow preparations, so they stay together.
split_up() { .venv/bin/python -m pytest --collect-only -q "tests/$1.py" | grep '::' | split -n "r/$2" - "$folder/b_$1_"; }
split_up test_evaluation 4
split_up test_harmless_lines 3
for file in tests/test_*.py; do
  name=$(basename "$file" .py)
  case $name in test_evaluation | test_evaluation_audit | test_harmless_lines) ;; *) echo "$file" > "$folder/c_$name" ;; esac
done
one() { OMP_NUM_THREADS=1 .venv/bin/python -m pytest -q -p no:cacheprovider "@$1" > "$1.txt" 2>&1; code=$?; echo "$(basename "$1"): $(tail -1 "$1.txt")"; [ $code = 0 ] || { grep -E '^(FAILED|ERROR)' "$1.txt"; exit 1; }; }
export -f one
printf '%s\n' "$folder"/* | xargs -P4 -I{} bash -c 'one "$1"' _ {}
failed=$?
if [ "${1:-}" != --no-browser ]; then .venv/bin/python -m pytest -q -p no:cacheprovider tests/browser || failed=1; fi
echo "Details: $folder"
[ $failed = 0 ] && echo "ALL PASSED" || { echo "SOMETHING FAILED"; exit 1; }
