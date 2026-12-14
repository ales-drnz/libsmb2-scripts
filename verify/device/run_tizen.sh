#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# run_tizen.sh <arch> <release dir>
#
# Runs device_smoke on Tizen's own C library: unpacks the Tizen 6.0 sysroot
# of <arch> (armv7l or x86_64) with scripts/tizen/tizen_sysroot.py, compiles
# device_smoke for it with clang, and starts it through the sysroot's
# dynamic loader, so libsmb2_tizen-<arch>.so from <release dir> loads on
# glibc 2.30, the floor of the TVs: natively on an x86_64 host, under
# qemu-arm for armv7l. It talks to the Samba of start_samba.sh on this host.
#
# Run in the tizen image (clang 18) with qemu-arm on PATH for armv7l, or on
# any host that has them.
#
# Environment:
#   CLANG     the clang to drive (default clang)
#   SMB_HOST  the server (default 127.0.0.1)
# =============================================================================

set -euo pipefail

ARCH="${1:?usage: run_tizen.sh <arch> <release dir>}"
RELEASE="$(cd "${2:?usage: run_tizen.sh <arch> <release dir>}" && pwd)"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
source "$ROOT/scripts/shared/_versions.sh"
CLANG="${CLANG:-clang}"
SMB_HOST="${SMB_HOST:-127.0.0.1}"

case "$ARCH" in
  armv7l)
    target=armv7l-tizen-linux-gnueabi
    abi=(-march=armv7-a -mfpu=neon -mfloat-abi=softfp -mthumb)
    loader=lib/ld-linux.so.3; libdirs=lib:usr/lib; run=(qemu-arm) ;;
  x86_64)
    target=x86_64-tizen-linux-gnu; abi=()
    loader=lib64/ld-linux-x86-64.so.2; libdirs=lib64:usr/lib64; run=() ;;
  *) echo "run_tizen.sh: unknown arch $ARCH" >&2; exit 2 ;;
esac
include="$ROOT/sources/libsmb2-src/include"
[ -f "$include/smb2/libsmb2.h" ] || bash "$ROOT/scripts/export_sources.sh" >/dev/null

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
sysroot="$work/sysroot"
python3 -I -B "$ROOT/scripts/tizen/tizen_sysroot.py" "$ARCH" "$sysroot" >/dev/null
"$CLANG" "--target=$target" "--sysroot=$sysroot" "${abi[@]}" -fuse-ld=lld \
  -O2 -Wall -Wextra -Werror "-I$include" \
  -o "$work/device_smoke" "$HERE/device_smoke.c" -ldl
cp "$RELEASE/libsmb2_tizen-$ARCH.so" "$work/libdart_smb2.so"

# The sysroot's loader and libraries, not the host's: the program and the
# library see glibc 2.30 alone.
paths="$(sed "s#\([^:]*\)#$sysroot/\1#g" <<< "$libdirs")"
"${run[@]}" "$sysroot/$loader" --library-path "$paths" \
  "$work/device_smoke" "$work/libdart_smb2.so" "$LIBSMB2_RELEASE" "$SMB_HOST" public \
  | tee "$work/out.log"
grep -qx 'SMB2_DEVICE PASS' "$work/out.log"
