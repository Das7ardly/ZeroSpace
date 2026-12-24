#!/usr/bin/env bash
# Every check: unit tests, UI tests on fake data, pyflakes. Stops at the first failure.
# Run from the project root. Never touches real files, apps or the registry.
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
OUT="${1:-$(mktemp -d)}"
export QT_QPA_PLATFORM=offscreen PYTHONUTF8=1
"$PY" -m pyflakes main.py zerospace tests tools
for t in tests/test_*.py; do
  name="$(basename "$t" .py)"
  ZEROSPACE_DATA_DIR="$(mktemp -d)" "$PY" -m "tests.$name" > "$OUT/$name.log" 2>&1 \
    || { cat "$OUT/$name.log"; echo "FAILED: $name"; exit 1; }
  echo "ok  $name"
done
for name in ui_test_home ui_test_042 ui_test_046 ui_width_test; do
  ZEROSPACE_DEMO=1 ZEROSPACE_DATA_DIR="$(mktemp -d)" "$PY" "tools/$name.py" "$OUT/$name" > "$OUT/$name.log" 2>&1 \
    || { cat "$OUT/$name.log"; echo "FAILED: $name"; exit 1; }
  echo "ok  $name"
done
echo "all checks passed, screenshots in $OUT"
