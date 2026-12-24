#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# run_local.sh <work dir>: the comparison of the Build for the library of this
# computer, from release_builds/, against a Samba container and the hostile
# server. The work dir is outside the repository. Needs Docker, a C compiler,
# Python 3 and gh.
set -euo pipefail
work="${1:?usage: run_local.sh <work dir>}"
cd "$(dirname "$0")/../.."
slice='' link=(-ldl)
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)          asset=libsmb2_linux-x86_64.so ;;
  Linux-aarch64)         asset=libsmb2_linux-aarch64.so ;;
  Darwin-*)              asset=libsmb2_macos.xcframework.zip slice=macos-arm64_x86_64 link=() ;;
  *) echo "error: no library for $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac
[ -f "release_builds/$asset" ] || { echo "error: release_builds has no $asset: build it first" >&2; exit 1; }
for tool in docker gh python3 cc; do
  command -v "$tool" >/dev/null || { echo "error: $tool is not installed" >&2; exit 1; }
done
gh auth status >/dev/null 2>&1 || { echo "error: gh is not signed in: gh auth login" >&2; exit 1; }
[ -f sources/libsmb2-src/include/smb2/libsmb2.h ] || bash scripts/export_sources.sh
mkdir -p "$work"
bash verify/compare/fetch.sh "$asset" "$work" "$slice"
cc -O1 -Isources/libsmb2-src/include verify/compare/smb_compare.c "${link[@]+"${link[@]}"}" -o "$work/smb_compare"

port="$(python3 -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
export NAME="libsmb2-compare-$port" PORT="$port"
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT
bash verify/device/start_samba.sh "$work/share"
python3 verify/compare/compare_release.py run --client "$work/smb_compare" \
  --old "$(cat "$work/old/library")" --new "$(cat "$work/new/library")" --names "$work/names" \
  --samba "127.0.0.1:$port" public testuser testpass --out "$work"
bash verify/compare/report.sh "$asset" "$work"
