#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# tizen.sh <arch> <out dir>: compare_release.py run on Tizen's own glibc 2.30,
# as verify/device/run_tizen.sh starts device_smoke there, on what fetch.sh put
# in <out dir>. Run in the tizen image, with qemu-arm on PATH for armv7l.
set -euo pipefail
arch="$1" out="$(cd "$2" && pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
case "$arch" in
  armv7l)
    target=armv7l-tizen-linux-gnueabi abi=(-march=armv7-a -mfpu=neon -mfloat-abi=softfp -mthumb)
    loader=lib/ld-linux.so.3 libdirs=(lib usr/lib) run='qemu-arm ' ;;
  x86_64)
    target=x86_64-tizen-linux-gnu abi=()
    loader=lib64/ld-linux-x86-64.so.2 libdirs=(lib64 usr/lib64) run='' ;;
  *) echo "tizen.sh: unknown arch $arch" >&2; exit 2 ;;
esac
sysroot="$(mktemp -d)/sysroot"
python3 -I -B "$ROOT/scripts/tizen/tizen_sysroot.py" "$arch" "$sysroot" >/dev/null
"${CLANG:-clang}" "--target=$target" "--sysroot=$sysroot" "${abi[@]}" -fuse-ld=lld \
  -O1 -Wall -Wextra -Werror "-I$ROOT/sources/libsmb2-src/include" \
  -o "$out/smb_compare" "$ROOT/verify/compare/smb_compare.c" -ldl
python3 -B "$ROOT/verify/compare/compare_release.py" run \
  --client "$run$sysroot/$loader --library-path $sysroot/${libdirs[0]}:$sysroot/${libdirs[1]} $out/smb_compare" \
  --old "$PWD/$(cat "$2/old/library")" --new "$PWD/$(cat "$2/new/library")" --names "$out/names" \
  --samba 127.0.0.1 public testuser testpass --out "$out"
