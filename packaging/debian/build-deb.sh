#!/bin/bash
# Build a Debian package that installs TinySAMCP into /opt/tinysamcp.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${VERSION:-$(python3 "$ROOT/scripts/bump_version.py" --print --root "$ROOT")}"
ARCH="${ARCH:-$(dpkg --print-architecture)}"
STAGE="$(mktemp -d)"
PKG="tinysamcp_${VERSION}_${ARCH}"
DEST="$STAGE/$PKG"
PREFIX="/opt/tinysamcp"

cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT

mkdir -p "$DEST/DEBIAN" "$DEST$PREFIX" "$DEST/usr/bin" \
  "$DEST/usr/share/applications" "$DEST/usr/share/icons/hicolor/256x256/apps" \
  "$DEST/usr/share/doc/tinysamcp" "$DEST/lib/udev/rules.d"

python3 -m venv --copies "$DEST$PREFIX/venv"
"$DEST$PREFIX/venv/bin/pip" install --upgrade pip
"$DEST$PREFIX/venv/bin/pip" install "$ROOT"

# The venv was created in a temporary directory. Point launchers at the
# install location so the package still runs after it is unpacked.
python3 - "$DEST$PREFIX/venv" "$DEST$PREFIX/venv" "$PREFIX/venv" <<'PY'
import sys
from pathlib import Path

venv = Path(sys.argv[1])
old = sys.argv[2]
new = sys.argv[3]
for path in (venv / "bin").iterdir():
    if not path.is_file():
        continue
    data = path.read_bytes()
    if data.startswith(b"#!") and old.encode() in data:
        path.write_bytes(data.replace(old.encode(), new.encode()))
cfg = venv / "pyvenv.cfg"
text = cfg.read_text()
cfg.write_text(text.replace(old, new))
PY

cat > "$DEST/usr/bin/tinysamcp" <<EOF
#!/bin/sh
exec $PREFIX/venv/bin/tinysamcp "\$@"
EOF
chmod 755 "$DEST/usr/bin/tinysamcp"

python3 "$ROOT/packaging/make-icon.py" "$DEST/usr/share/icons/hicolor/256x256/apps/tinysamcp.png"
cp "$ROOT/packaging/tinysamcp.desktop" "$DEST/usr/share/applications/tinysamcp.desktop"
cp "$ROOT/packaging/udev/99-tinysamcp.rules" "$DEST/lib/udev/rules.d/99-tinysamcp.rules"
cp "$ROOT/README.md" "$DEST/usr/share/doc/tinysamcp/README.md"
cp "$ROOT/LICENSE" "$DEST/usr/share/doc/tinysamcp/copyright"

cat > "$DEST/DEBIAN/control" <<EOF
Package: tinysamcp
Version: $VERSION
Section: hamradio
Priority: optional
Architecture: $ARCH
Depends: python3 (>= 3.11), python3-venv
Maintainer: TinySAMCP contributors
Description: USB MCP bridge for tinySA and tinySA Ultra
 Local service that connects a tinySA over USB serial, serves a status page,
 and exposes read-oriented MCP tools for an AI client.
EOF

mkdir -p "$ROOT/dist"
dpkg-deb --root-owner-group --build "$DEST" "$ROOT/dist/${PKG}.deb"
echo "Wrote $ROOT/dist/${PKG}.deb"
