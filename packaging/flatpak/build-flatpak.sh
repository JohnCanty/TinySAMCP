#!/bin/bash
# Build a Flatpak bundle for TinySAMCP.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
VERSION="${VERSION:-$(python3 "$ROOT/scripts/bump_version.py" --print --root "$ROOT")}"
MANIFEST="$ROOT/packaging/flatpak/org.tinysamcp.TinySAMCP.yml"
WHEELS="$ROOT/packaging/flatpak/python-packages"
BUILDDIR="$ROOT/packaging/flatpak/build-dir"
REPO="$ROOT/packaging/flatpak/repo"
RUNTIME_VERSION="25.08"
SDK="org.freedesktop.Sdk//${RUNTIME_VERSION}"

if ! command -v flatpak >/dev/null 2>&1 || ! command -v flatpak-builder >/dev/null 2>&1; then
  echo "flatpak and flatpak-builder are required" >&2
  exit 1
fi

if ! flatpak remote-list --system | grep -q '^flathub'; then
  sudo flatpak remote-add --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo
fi

sudo flatpak install -y --noninteractive --system flathub \
  "org.freedesktop.Platform//${RUNTIME_VERSION}" \
  "$SDK"

rm -rf "$WHEELS"
mkdir -p "$WHEELS"
# Download wheels with the SDK interpreter so they match the Flatpak Python.
# The SDK sandbox cannot see the checkout unless the path is shared.
flatpak run --system --share=network --filesystem="$ROOT" --command=pip3 "$SDK" \
  download --dest "$WHEELS" "$ROOT" pip setuptools wheel

rm -rf "$BUILDDIR" "$REPO"
flatpak-builder --user --force-clean --disable-rofiles-fuse --repo="$REPO" "$BUILDDIR" "$MANIFEST"

mkdir -p "$ROOT/dist"
OUT="$ROOT/dist/TinySAMCP-${VERSION}-x86_64.flatpak"
flatpak build-bundle "$REPO" "$OUT" org.tinysamcp.TinySAMCP
echo "Wrote $OUT"
