#!/bin/sh
# Prepare the glyph folder the web image is built with (Zetrach-Solution/power-grid-dt-history#1649). Run once, on a host with network, outside any build:
#   sh conf/gateway/prepare_glyphs.sh <folder>
# It runs web/scripts/fetch-glyphs.mjs in the official node image (the same pinned digest the web image builds with) against a scratch copy of web/scripts,
# so the repository's working tree is not touched. The script downloads the 256 Noto Sans JP files (SIL OFL 1.1) from GSI's optimal_bvmap at the one
# pinned commit and checks every file against the git blob hash in web/scripts/glyphs.manifest.json; a mismatch fails. The folder it leaves holds the
# files themselves, ready for `docker build --build-context glyphs=<folder>` (see Dockerfile.web). List its files in the bundle's MANIFEST.sha256.
set -eu
out="${1:?usage: prepare_glyphs.sh <folder to fill>}"
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
image="$(sed -n 's/^ARG NODE_IMAGE=\([^ ]*\).*/\1/p' "$here/Dockerfile.web")"
[ -n "$image" ] || { echo "no NODE_IMAGE in Dockerfile.web" >&2; exit 1; }
mkdir -p "$out"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/web"
cp -R "$repo/web/scripts" "$work/web/scripts"
# Docker needs the host's own form of the path (on Windows with Git Bash, pwd -W): a path of this shell's own is not one it can mount.
mount="$(cd "$work/web" && { pwd -W 2>/dev/null || pwd; })"
MSYS_NO_PATHCONV=1 docker run --rm -v "$mount:/w" -w /w \
  -e VITE_PLACE_NAMES_URL=https://cyberjapandata.gsi.go.jp/xyz/optimal_bvmap-v1/optimal_bvmap-v1.pmtiles \
  "$image" node scripts/fetch-glyphs.mjs
font="$(ls "$work/web/public/glyphs")"
cp "$work/web/public/glyphs/$font"/* "$out"/
echo "glyph folder ready: $(ls "$out" | wc -l) files in $out"
