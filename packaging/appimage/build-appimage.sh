#!/bin/bash
# Build an AppImage that bundles a portable CPython and TinySAMCP.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
APPDIR="$ROOT/packaging/appimage/AppDir"
VERSION="${VERSION:-$(python3 "$ROOT/scripts/bump_version.py" --print --root "$ROOT")}"
ARCH="${ARCH:-x86_64}"
PY_TAG="${PY_TAG:-20261215}"
PY_VER="${PY_VER:-3.12.16}"
CACHE="${CACHE:-$ROOT/packaging/appimage/.cache}"
TARBALL="cpython-${PY_VER}+${PY_TAG}-${ARCH}-unknown-linux-gnu-install_only.tar.gz"
URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PY_TAG}/${TARBALL}"

rm -rf "$APPDIR"
mkdir -p "$APPDIR" "$CACHE"

if [ ! -f "$CACHE/$TARBALL" ]; then
  curl -fL -o "$CACHE/$TARBALL" "$URL"
fi
tar -xzf "$CACHE/$TARBALL" -C "$APPDIR"
# The install_only archive extracts a top-level python/ directory.
if [ -d "$APPDIR/python" ]; then
  mv "$APPDIR/python" "$APPDIR/usr"
fi
mkdir -p "$APPDIR/usr/share/applications"

"$APPDIR/usr/bin/python3" -m pip install --upgrade pip
"$APPDIR/usr/bin/python3" -m pip install "$ROOT"

cp "$ROOT/packaging/appimage/AppRun" "$APPDIR/AppRun"
chmod 755 "$APPDIR/AppRun"
cp "$ROOT/packaging/tinysamcp.desktop" "$APPDIR/tinysamcp.desktop"
cp "$ROOT/packaging/tinysamcp.desktop" "$APPDIR/usr/share/applications/tinysamcp.desktop"
python3 "$ROOT/packaging/make-icon.py" "$APPDIR/tinysamcp.png"
cp "$APPDIR/tinysamcp.png" "$APPDIR/.DirIcon"

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/TinySAMCP-${VERSION}-${ARCH}.AppImage"

APPIMAGETOOL="${APPIMAGETOOL:-}"
if [ -z "$APPIMAGETOOL" ]; then
  if command -v appimagetool >/dev/null 2>&1; then
    APPIMAGETOOL="$(command -v appimagetool)"
  else
    APPIMAGETOOL="$CACHE/appimagetool-${ARCH}.AppImage"
    if [ ! -x "$APPIMAGETOOL" ]; then
      curl -fL -o "$APPIMAGETOOL" \
        "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage"
      chmod +x "$APPIMAGETOOL"
    fi
  fi
fi

if [ -x "$APPIMAGETOOL" ] || command -v "$APPIMAGETOOL" >/dev/null 2>&1; then
  ARCH="$ARCH" "$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUT" \
    || ARCH="$ARCH" "$APPIMAGETOOL" "$APPDIR" "$OUT"
else
  echo "appimagetool is required to write $OUT" >&2
  exit 1
fi

chmod +x "$OUT"
echo "Wrote $OUT"
