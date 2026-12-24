#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# fetch.sh <asset> <out dir> [<slice>]: release_builds/<asset> beside the one
# of the last published release before it, for compare_release.py.
#
#   <out>/<side>/<asset>   the two files, each the one of its manifest
#   <out>/<side>/library   the path of the library to load: the asset, or for
#                          an xcframework the one of <slice>, such as
#                          ios-arm64_x86_64-simulator
#   <out>/names            the functions either of them may export
#   <out>/previous         the release before, such as r24
#
# Needs gh, with GH_TOKEN or its login.
set -euo pipefail
asset="$1" out="$2" slice="${3:-}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT/scripts/shared/_versions.sh"
dart="${DART_REPO:-ales-drnz/dart_smb2}" scripts="${SCRIPTS_REPO:-ales-drnz/libsmb2-scripts}"
release="${LIBSMB2_RELEASE#r}"
previous="$(gh release list -R "$dart" --exclude-drafts --limit 200 --json tagName --jq '.[].tagName' |
  sed -n 's/^libsmb2-r\([0-9]*\)$/\1/p' | sort -n | awk -v n="$release" '$1 < n' | tail -n 1)"
[ -n "$previous" ] || { echo "error: no published release before r$release" >&2; exit 1; }

mkdir -p "$out/old" "$out/new"
cp "$ROOT/release_builds/$asset" "$out/new/"
# Without a manifest yet (./build manifest) there is nothing to check it with.
if [ -f "$ROOT/release_builds/SHA256SUMS" ]; then cp "$ROOT/release_builds/SHA256SUMS" "$out/new/"; fi
gh release download "libsmb2-r$previous" -R "$dart" -p "$asset" -p SHA256SUMS -D "$out/old" --clobber
gh api "repos/$scripts/contents/verify/exports.txt?ref=libsmb2-r$previous" \
  -H 'Accept: application/vnd.github.raw' > "$out/old/exports.txt"
cat "$out/old/exports.txt" "$ROOT/verify/exports.txt" | tr -d '\r' | sed '/^#/d;/^$/d' | sort -u > "$out/names"
echo "r$previous" > "$out/previous"

sha() { if command -v sha256sum >/dev/null; then sha256sum < "$1"; else shasum -a 256 < "$1"; fi | cut -d' ' -f1; }
for side in old new; do
  if [ -f "$out/$side/SHA256SUMS" ]; then
    grep -q "^$(sha "$out/$side/$asset") [ *]$asset" "$out/$side/SHA256SUMS" ||
      { echo "error: $side $asset is not the one of its SHA256SUMS" >&2; exit 1; }
  fi
  library="$out/$side/$asset"
  if [ -n "$slice" ]; then
    unzip -q -o "$library" -d "$out/$side"
    library="$out/$side/libsmb2.xcframework/$slice/libsmb2.framework/libsmb2"
  fi
  [ -f "$library" ] || { echo "error: no library in $side $asset" >&2; exit 1; }
  echo "$library" > "$out/$side/library"
done
echo "r$previous beside r$release: $asset"
