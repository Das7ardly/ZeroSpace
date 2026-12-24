#!/usr/bin/env bash
# Every check: pyflakes, unit tests, UI tests on fake data. Runs all of them, then
# reports. Logs and screenshots go to the folder given as the first argument.
# Never touches real files, apps or the registry.
set -uo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
OUT="${1:-$(mktemp -d)}"
mkdir -p "$OUT"
export PYTHONUTF8=1 PYTHONUNBUFFERED=1
case "$(uname -s)" in
  MINGW*|MSYS*) export QT_QPA_PLATFORM=windows ;;      # the fonts and sizes people really see
  *) export QT_QPA_PLATFORM=offscreen ;;
esac
failed=()

run() {   # run <name> <python arguments...>
  local name="$1"; shift
  if ZEROSPACE_DATA_DIR="$(mktemp -d)" "$PY" "$@" > "$OUT/$name.log" 2>&1; then
    echo "ok      $name"
    grep -E "file table [0-9]|size on disk: |^skipped" "$OUT/$name.log" | sed "s/^/          /"
  else
    echo "FAILED  $name"; tail -40 "$OUT/$name.log"; failed+=("$name")
  fi
}

run pyflakes -m pyflakes main.py zerospace tests tools
for t in tests/test_*.py; do
  name="$(basename "$t" .py)"
  run "$name" -m "tests.$name"
done
for name in ui_test_110 ui_test_100 ui_test_home ui_test_042 ui_test_046 ui_width_test; do
  run "$name" "tools/$name.py" "$OUT/$name"
done
if [ ${#failed[@]} -gt 0 ]; then echo "failed: ${failed[*]}"; exit 1; fi
echo "all checks passed, screenshots in $OUT"
