#!/usr/bin/env bash
# Build ZeroSpace.exe, the installer and the portable exe on Linux with Wine.
# Needs: wine64 nsis gcc-mingw-w64-x86-64 (apt). WORK holds the Windows Python
# (python/, from python-build-standalone 3.12 x86_64-pc-windows-msvc install_only),
# its prefix and stubs/icuuc.dll (Wine lacks Windows' icuuc.dll; build-time only, never shipped).
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
WORK="${WORK:-/home/claude/winbuild}"
VERSION=$(python3 -c "import re;print(re.search(r'VERSION = \"(.+?)\"', open('$SRC/zerospace/__init__.py').read()).group(1))")
export WINEPREFIX="$WORK/prefix" WINEDEBUG=-all
W=/usr/lib/wine/wine64
WSRC="Z:${SRC//\//\\}"; WW="Z:${WORK//\//\\}"
[ -f "$WINEPREFIX/drive_c/windows/system32/icuuc.dll" ] || cp "$WORK/stubs/icuuc.dll" "$WINEPREFIX/drive_c/windows/system32/"
sed -i -E "s/(filevers|prodvers)=\([0-9, ]+\)/\1=($(echo $VERSION | tr . ,), 0)/g; s/'(FileVersion|ProductVersion)', '[^']+'/'\1', '$VERSION'/g" "$SRC/packaging/version_info.txt"
rm -rf "$WORK/build" "$WORK/dist"
( cd "$SRC" && $W "$WORK/python/python.exe" -m PyInstaller --noconfirm --clean --workpath "$WW\\build" \
    --distpath "$WW\\dist" packaging/zerospace.spec 2>&1 | cat > "$WORK/pyi.log" )
D="$WORK/dist/ZeroSpace"
[ -f "$D/ZeroSpace.exe" ] || { tail -30 "$WORK/pyi.log"; exit 1; }
[ -f "$D/_internal/PySide6/plugins/platforms/qwindows.dll" ] || { echo "qwindows.dll missing"; exit 1; }
if find "$D" -iname "icu*.dll" | grep -q .; then echo "icu stub leaked into dist"; exit 1; fi
rm -rf "$WORK/smoke" && mkdir -p "$WORK/smoke"
ZEROSPACE_DEMO=1 QT_QPA_PLATFORM=offscreen ZEROSPACE_SMOKE="$WW\\smoke" timeout 300 $W "$D/ZeroSpace.exe" 2>&1 | cat || true
grep -q "pages ok: dash, home, space, find, apps, left, restore, hist" "$WORK/smoke/smoke.txt" || { echo "smoke test failed"; exit 1; }
[ "$(ls "$WORK/smoke"/*.png | wc -l)" -eq 8 ] || { echo "missing screenshots"; exit 1; }
mkdir -p "$WORK/release"
( cd "$SRC/packaging" && for f in installer portable; do makensis -V2 -DAMD64 -DVERSION="$VERSION" -DSRC="$D" $f.nsi; done \
  && mv -f ZeroSpace-*-"$VERSION".exe "$WORK/release/" )
ls -la "$WORK/release"/*"$VERSION".exe
