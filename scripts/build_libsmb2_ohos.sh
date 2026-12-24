#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# build_libsmb2_ohos.sh
#
# Cross-compiles libsmb2 for OpenHarmony and HarmonyOS (OHOS) with the clang
# of the public OpenHarmony native SDK, against its musl sysroot, with the
# pinned OpenSSL's libcrypto built for each ABI and linked in statically.
#
# Output (release_builds/):
#   libsmb2_ohos-arm64-v8a.so
#   libsmb2_ohos-x86_64.so
#
# Target: OpenHarmony and HarmonyOS from API 12 (HarmonyOS 5.0). The SDK is
# API 26 (OpenHarmony 7.0 Release); what the library imports from libc is
# checked against the API 12 libc by verify_binaries.sh. Its only NEEDED is
# libc.so. Linked with 16 KB segment alignment, as Android's 64-bit ABIs,
# for devices with 16 KB pages; plain RELA relocations, since musl's RELR is
# not promised by every OHOS loader.
#
# The SDK (about 1 GB streamed, 2.5 GB unpacked) comes from
# scripts/ohos/ohos_sdk.sh into sources/ohos-sdk, pinned by SHA-256, unless
# OHOS_SDK names an unpacked one (the directory holding native/).
#
# Usage (from the repo root): scripts/build_libsmb2_ohos.sh
#
# Options (environment variables):
#   OHOS_SDK=...      OpenHarmony SDK root holding native/ (default: fetched)
#   ABIS=...          Comma-separated ABI list (default: arm64-v8a,x86_64)
#   JOBS=N            Parallel compile jobs (default: all cores)
#   KEEP_BUILD=1      Do not delete the intermediate build directory
#   FORCE_DOWNLOAD=1  Redownload the libsmb2 and OpenSSL tarballs even if cached
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/shared/_helpers.sh"
source "$SCRIPT_DIR/shared/_versions.sh"

# ── The SDK ──────────────────────────────────────────────────────────────────

if [ -z "${OHOS_SDK:-}" ]; then
  OHOS_SDK="$LIBSMB2_SCRIPTS_ROOT/sources/ohos-sdk"
  bash "$SCRIPT_DIR/ohos/ohos_sdk.sh" "$OHOS_SDK" native
fi
LLVM="$OHOS_SDK/native/llvm/bin"
SYSROOT="$OHOS_SDK/native/sysroot"
[ -x "$LLVM/clang" ] && [ -d "$SYSROOT" ] || {
  echo "error: no OpenHarmony native SDK in $OHOS_SDK (native/llvm, native/sysroot)." >&2
  exit 1
}

need_tools "OpenSSL's Configure needs it" perl make
clear_toolchain_env

# ── Sources ──────────────────────────────────────────────────────────────────

begin_build ohos

echo "=== libsmb2: building for OHOS ==="
echo "    SDK:     $OHOS_SDK ($("$LLVM/clang" --version | head -1))"
echo "    Sources: ${#SOURCES[@]} files"

# The clang target of each ABI.
clang_target() {
  case "$1" in
    arm64-v8a) echo "aarch64-linux-ohos" ;;
    x86_64)    echo "x86_64-linux-ohos" ;;
    *)         echo "" ;;
  esac
}

# OpenSSL's Configure target for each ABI: the generic Linux ones, whose
# assembly needs nothing musl lacks (getauxval is in API 12's libc).
openssl_target() {
  case "$1" in
    arm64-v8a) echo "linux-aarch64" ;;
    x86_64)    echo "linux-x86_64" ;;
  esac
}

build_abi() {
  local abi="$1" target
  target="$(clang_target "$abi")"
  [ -n "$target" ] || { echo "error: unknown ABI: $abi" >&2; exit 1; }
  local cc=("$LLVM/clang" "--target=$target" "--sysroot=$SYSROOT")

  local build="$BUILD_DIR/$abi"
  # The target and sysroot go to Configure as options, which it adds to
  # every compile.
  CC="$LLVM/clang" AR="$LLVM/llvm-ar" RANLIB="$LLVM/llvm-ranlib" \
    build_libcrypto "$BUILD_DIR/openssl-$abi" "$(openssl_target "$abi")" \
    "--target=$target" "--sysroot=$SYSROOT"

  echo "  Compiling $abi ($target)..."
  compile_objects "$build" "${cc[@]}" -- "${OPENSSL_INCLUDES[@]}"

  echo "  Linking $abi..."
  # 16 KB pages, and plain RELA relocations. musl has pthreads in libc.so.
  link_elf "$build" "${cc[@]}" -- -fuse-ld=lld \
    -Wl,-z,max-page-size=16384 -Wl,--pack-dyn-relocs=none

  keep_library "$build/libsmb2.so" "libsmb2_ohos-${abi}.so"
}

build_each build_abi "${ABIS:-arm64-v8a,x86_64}"
end_build 'libsmb2_ohos-*.so'
