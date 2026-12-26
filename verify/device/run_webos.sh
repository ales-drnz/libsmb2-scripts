#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# run_webos.sh <webOS sysroot> <release dir>
#
# Runs device_smoke on the C library of LG's webOS TVs with
# libsmb2_tizen-armv7l.so from <release dir>, the library dart_smb2 puts in
# webOS apps: the TVs of both makers call with softfp on ARMv7, and webOS has
# the newer glibc. <webOS sysroot> is what webos_ndk_sysroot of
# scripts/webos/webos_ndk.sh unpacks. It talks to the Samba of
# start_samba.sh on this host.
#
# Run in the tizen image (clang 18) with qemu-arm on PATH.
#
# Environment:
#   CLANG     the clang to drive (default clang)
#   SMB_HOST  the server (default 127.0.0.1)
# =============================================================================

set -euo pipefail

SYSROOT="$(cd "${1:?usage: run_webos.sh <webOS sysroot> <release dir>}" && pwd)"
RELEASE="$(cd "${2:?usage: run_webos.sh <webOS sysroot> <release dir>}" && pwd)"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
source "$ROOT/scripts/shared/_versions.sh"
include="$ROOT/sources/libsmb2-src/include"
[ -f "$include/smb2/libsmb2.h" ] || bash "$ROOT/scripts/export_sources.sh" >/dev/null

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
# The NDK's GCC files (crtbegin, libgcc) are where Yocto puts them.
gcc="$(ls -d "$SYSROOT"/usr/lib/arm-webosmllib32-linux-gnueabi/*/ | head -1)"
"${CLANG:-clang}" --target=arm-linux-gnueabi "--sysroot=$SYSROOT" \
  -march=armv7-a -mfpu=neon -mfloat-abi=softfp -mthumb -fuse-ld=lld \
  "-B$gcc" "-L$gcc" -O2 -Wall -Wextra -Werror "-I$include" \
  -o "$work/device_smoke" "$HERE/device_smoke.c" -ldl
cp "$RELEASE/libsmb2_tizen-armv7l.so" "$work/libdart_smb2_webos.so"

# The sysroot's loader and libraries: the program and the library see
# webOS's glibc alone.
qemu-arm "$SYSROOT/lib/ld-linux.so.3" --library-path "$SYSROOT/usr/lib" \
  "$work/device_smoke" "$work/libdart_smb2_webos.so" "$LIBSMB2_RELEASE" \
  "${SMB_HOST:-127.0.0.1}" public | tee "$work/out.log"
grep -qx 'SMB2_DEVICE PASS' "$work/out.log"
