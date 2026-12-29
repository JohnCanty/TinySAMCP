#!/bin/bash
# Build a Debian package that installs TinySAMCP into /opt/tinysamcp.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${VERSION:-0.1.0}"
ARCH="${ARCH:-amd64}"
STAGE="$(mktemp -d)"
PKG="tinysamcp_${VERSION}_${ARCH}"
DEST="$STAGE/$PKG"

cleanup() { rm -rf "$STAGE"; }
trap cleanup EXIT

mkdir -p "$DEST/DEBIAN" "$DEST/opt/tinysamcp" "$DEST/usr/bin" \
  "$DEST/usr/share/applications" "$DEST/usr/share/doc/tinysamcp"

python3 -m venv "$DEST/opt/tinysamcp/venv"
"$DEST/opt/tinysamcp/venv/bin/pip" install --upgrade pip
"$DEST/opt/tinysamcp/venv/bin/pip" install "$ROOT"

cat > "$DEST/usr/bin/tinysamcp" <<'EOF'
#!/bin/sh
exec /opt/tinysamcp/venv/bin/tinysamcp "$@"
EOF
chmod 755 "$DEST/usr/bin/tinysamcp"

cp "$ROOT/packaging/tinysamcp.desktop" "$DEST/usr/share/applications/tinysamcp.desktop"
cp "$ROOT/README.md" "$DEST/usr/share/doc/tinysamcp/README.md"
cp "$ROOT/LICENSE" "$DEST/usr/share/doc/tinysamcp/copyright"

cat > "$DEST/DEBIAN/control" <<EOF
Package: tinysamcp
Version: $VERSION
Section: hamradio
Priority: optional
Architecture: $ARCH
Depends: python3 (>= 3.11)
Maintainer: TinySAMCP contributors
Description: USB MCP bridge for tinySA and tinySA Ultra
 Local service that connects a tinySA over USB serial, serves a status page,
 and exposes read-oriented MCP tools for an AI client.
EOF

mkdir -p "$ROOT/dist"
dpkg-deb --build "$DEST" "$ROOT/dist/${PKG}.deb"
echo "Wrote $ROOT/dist/${PKG}.deb"
