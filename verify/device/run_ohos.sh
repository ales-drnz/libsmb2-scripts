#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# run_ohos.sh <abi> <release dir>
#
# Runs device_smoke on a booted OpenHarmony emulator or device: compiles it
# with the SDK's clang for <abi> (arm64-v8a or x86_64) against the patched
# headers (./build sources), sends it and libsmb2_ohos-<abi>.so from
# <release dir> with hdc, and runs it against the Samba of start_samba.sh,
# which the emulator's user-mode network reaches as 10.0.2.2.
#
# Environment:
#   OHOS_SDK    SDK root holding native/ and toolchains/ (hdc)
#   HDC_TARGET  hdc connect key (default 127.0.0.1:55555)
#   SMB_HOST    the server as the device sees it (default 10.0.2.2)
# =============================================================================

set -euo pipefail

ABI="${1:?usage: run_ohos.sh <abi> <release dir>}"
RELEASE="${2:?usage: run_ohos.sh <abi> <release dir>}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
source "$ROOT/scripts/shared/_versions.sh"
: "${OHOS_SDK:?set OHOS_SDK to the SDK root}"
HDC_TARGET="${HDC_TARGET:-127.0.0.1:55555}"
SMB_HOST="${SMB_HOST:-10.0.2.2}"

case "$ABI" in
  arm64-v8a) target=aarch64-linux-ohos ;;
  x86_64)    target=x86_64-linux-ohos ;;
  *) echo "run_ohos.sh: unknown ABI $ABI" >&2; exit 2 ;;
esac
include="$ROOT/sources/libsmb2-src/include"
[ -f "$include/smb2/libsmb2.h" ] || bash "$ROOT/scripts/export_sources.sh" >/dev/null

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
"$OHOS_SDK/native/llvm/bin/clang" "--target=$target" "--sysroot=$OHOS_SDK/native/sysroot" \
  -fuse-ld=lld -O2 -Wall -Wextra -Werror "-I$include" \
  -o "$work/device_smoke" "$HERE/device_smoke.c"

hdc() { LD_LIBRARY_PATH="$OHOS_SDK/toolchains" "$OHOS_SDK/toolchains/hdc" -t "$HDC_TARGET" "$@"; }
dir=/data/local/tmp/libsmb2
hdc shell "rm -rf $dir; mkdir -p $dir"
hdc file send "$RELEASE/libsmb2_ohos-$ABI.so" "$dir/libdart_smb2.so"
hdc file send "$work/device_smoke" "$dir/device_smoke"
hdc shell "chmod 755 $dir/device_smoke"
hdc shell "$dir/device_smoke $dir/libdart_smb2.so $LIBSMB2_RELEASE $SMB_HOST public; echo rc=\$?" \
  | tr -d '\r' | tee "$work/out.log"
grep -qx 'SMB2_DEVICE PASS' "$work/out.log"
