#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# build_libsmb2_tizen.sh
#
# Compiles libsmb2 into one shared library per architecture for Tizen, with
# libcrypto linked in statically: armv7l for the TVs (2021 on, Tizen 6.0 and
# later, ARM EABI with softfp floats) and x86_64 for the TV emulator.
#
# Output (in release_builds/):
#   libsmb2_tizen-armv7l.so
#   libsmb2_tizen-x86_64.so
#
# Run in the tizen image (`tizen` stage of docker/Dockerfile): clang and lld
# 18 cross-compile against a sysroot of Tizen 6.0 packages, which
# scripts/tizen/tizen_sysroot.py fetches and checks by SHA-256 (glibc 2.30,
# GCC 9.2's start files and libgcc, the kernel headers). The library needs
# only libc, libpthread and the libgcc_s of every Tizen; no RELR, which
# glibc 2.30 cannot read.
#
# Usage (from the repo root): scripts/build_libsmb2_tizen.sh
#
# Options (environment variables):
#   ARCHS=...         Comma-separated arch list (default: armv7l,x86_64)
#   CLANG=clang       The clang to drive (lld and llvm-ar beside it on PATH)
#   JOBS=N            Parallel compile jobs (default: all cores)
#   KEEP_BUILD=1      Do not delete the intermediate build directory
#   FORCE_DOWNLOAD=1  Redownload the libsmb2 and OpenSSL tarballs even if cached
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/shared/_helpers.sh"
source "$SCRIPT_DIR/shared/_versions.sh"
CLANG="${CLANG:-clang}"

need_tools "run in the tizen image of docker/Dockerfile" \
  "$CLANG" ld.lld llvm-ar llvm-ranlib perl make python3
clear_toolchain_env

# ── Sources ──────────────────────────────────────────────────────────────────

begin_build tizen

echo "=== libsmb2: building for Tizen ==="
echo "    Compiler: $("$CLANG" --version | head -1)"
echo "    Sources:  ${#SOURCES[@]} files"

# clang's target of each arch (the vendor finds the sysroot's GCC 9.2
# directory) and the ABI of the TVs: ARMv7-A with NEON, softfp, Thumb-2.
clang_target() {
  case "$1" in
    armv7l) echo "armv7l-tizen-linux-gnueabi" ;;
    x86_64) echo "x86_64-tizen-linux-gnu" ;;
    *)      echo "" ;;
  esac
}
abi_flags() {
  case "$1" in
    armv7l) echo "-march=armv7-a -mfpu=neon -mfloat-abi=softfp -mthumb" ;;
  esac
}
openssl_target() {
  case "$1" in
    armv7l) echo "linux-armv4" ;;
    x86_64) echo "linux-x86_64" ;;
  esac
}

build_arch() {
  local arch="$1" target sysroot
  target="$(clang_target "$arch")"
  [ -n "$target" ] || { echo "error: unknown arch: $arch" >&2; exit 1; }
  local abi; read -ra abi <<< "$(abi_flags "$arch")"

  sysroot="$BUILD_DIR/sysroot-$arch"
  echo "  Sysroot $arch..."
  python3 -I -B "$SCRIPT_DIR/tizen/tizen_sysroot.py" "$arch" "$sysroot" >/dev/null
  local cc=("$CLANG" "--target=$target" "--sysroot=$sysroot" "${abi[@]}")
  # The TVs call with softfp. verify_binaries.sh cannot see it in the
  # library, whose .ARM.attributes lld takes from the sysroot's start
  # files, so the compiler proves it here.
  if [[ "$arch" == armv7l ]] && "${cc[@]}" -dM -E - </dev/null | grep -q __ARM_PCS_VFP; then
    echo "ERROR: $target compiles with the hard-float calling convention, not softfp" >&2
    exit 1
  fi

  local build="$BUILD_DIR/$arch"
  # The target, sysroot and ABI go to Configure as options, which it adds
  # to every compile.
  CC="$CLANG" AR=llvm-ar RANLIB=llvm-ranlib \
    build_libcrypto "$BUILD_DIR/openssl-$arch" "$(openssl_target "$arch")" \
    "--target=$target" "--sysroot=$sysroot" "${abi[@]}"

  echo "  Compiling $arch ($target)..."
  compile_objects "$build" "${cc[@]}" -- "${OPENSSL_INCLUDES[@]}"

  echo "  Linking $arch..."
  # RELR is off: lld would pack relative relocations for no glibc before
  # 2.36.
  link_elf "$build" "${cc[@]}" -- -fuse-ld=lld \
    -Wl,--hash-style=gnu -Wl,--pack-dyn-relocs=none -pthread

  keep_library "$build/libsmb2.so" "libsmb2_tizen-${arch}.so"
}

build_each build_arch "${ARCHS:-armv7l,x86_64}"
end_build 'libsmb2_tizen-*.so'
