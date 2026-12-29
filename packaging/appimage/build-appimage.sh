#!/bin/bash
# Build an AppImage that bundles a Python venv with TinySAMCP.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APPDIR="$ROOT/packaging/appimage/AppDir"
VERSION="${VERSION:-0.1.0}"

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" "$APPDIR/opt"

python3 -m venv "$APPDIR/opt/venv"
"$APPDIR/opt/venv/bin/pip" install --upgrade pip
"$APPDIR/opt/venv/bin/pip" install "$ROOT"

cat > "$APPDIR/usr/bin/tinysamcp" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/../../opt/venv/bin/tinysamcp" "$@"
EOF
chmod 755 "$APPDIR/usr/bin/tinysamcp"

cp "$ROOT/packaging/appimage/AppRun" "$APPDIR/AppRun"
chmod 755 "$APPDIR/AppRun"
cp "$ROOT/packaging/tinysamcp.desktop" "$APPDIR/tinysamcp.desktop"
cp "$ROOT/packaging/tinysamcp.desktop" "$APPDIR/usr/share/applications/tinysamcp.desktop"

# Minimal icon so appimagetool has the desktop icon name.
python3 - <<'PY' > "$APPDIR/tinysamcp.svg"
print('''<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256">
<rect width="256" height="256" rx="36" fill="#10140f"/>
<text x="128" y="148" text-anchor="middle" font-size="64" fill="#d6ff4b" font-family="sans-serif">SA</text>
</svg>''')
PY
cp "$APPDIR/tinysamcp.svg" "$APPDIR/.DirIcon" 2>/dev/null || true

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/TinySAMCP-${VERSION}-x86_64.AppImage"

if command -v appimagetool >/dev/null 2>&1; then
  ARCH=x86_64 appimagetool "$APPDIR" "$OUT"
  echo "Wrote $OUT"
else
  echo "AppDir is ready at $APPDIR"
  echo "Install appimagetool, then run: ARCH=x86_64 appimagetool $APPDIR $OUT"
fi
