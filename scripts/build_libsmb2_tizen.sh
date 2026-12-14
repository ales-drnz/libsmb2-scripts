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
OUTPUT_DIR="$LIBSMB2_SCRIPTS_ROOT/release_builds"
BUILD_DIR="${BUILD_DIR:-$SCRIPT_DIR/build-tizen}"
CLANG="${CLANG:-clang}"

for tool in "$CLANG" ld.lld llvm-ar llvm-ranlib perl make python3; do
  command -v "$tool" >/dev/null || {
    echo "error: $tool not found (run in the tizen image of docker/Dockerfile)." >&2
    exit 1
  }
done

# Configure reads the compiler, tools and flags from the environment: drop
# any the caller exported, so libcrypto is built with the flags below alone.
unset CC CXX CPP AS LD AR RANLIB CROSS_COMPILE \
  CFLAGS CXXFLAGS CPPFLAGS ASFLAGS LDFLAGS LDLIBS ARFLAGS

# ── Sources ──────────────────────────────────────────────────────────────────

echo "=== libsmb2: preparing sources ==="
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"
prepare_libsmb2_sources "$BUILD_DIR"
prepare_openssl_sources "$BUILD_DIR"
libsmb2_sources
write_export_lists "$BUILD_DIR"

echo "=== libsmb2: building for Tizen ==="
echo "    Compiler: $("$CLANG" --version | head -1)"
echo "    Sources:  ${#SOURCES[@]} files"
mkdir -p "$OUTPUT_DIR"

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
  echo ""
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
  rm -rf "$build"
  # The target, sysroot and ABI go to Configure as options, which it adds
  # to every compile.
  CC="$CLANG" AR=llvm-ar RANLIB=llvm-ranlib \
    build_libcrypto "$BUILD_DIR/openssl-$arch" "$(openssl_target "$arch")" \
    "--target=$target" "--sysroot=$sysroot" "${abi[@]}"

  echo "  Compiling $arch ($target)..."
  compile_objects "$build" "${cc[@]}" -- "${OPENSSL_INCLUDES[@]}"

  echo "  Linking $arch..."
  # As on Linux: no SONAME, -s, libcrypto.a after the objects, the version
  # script keeping its symbols out of .dynsym. RELR is off: lld would pack
  # relative relocations for no glibc before 2.36.
  "${cc[@]}" -fuse-ld=lld -shared -s -o "$build/libsmb2.so" "$build"/*.o "$LIBCRYPTO" \
    -Wl,--version-script="$BUILD_DIR/exports.ver" \
    -Wl,--build-id=none \
    -Wl,--gc-sections \
    -Wl,--hash-style=gnu \
    -Wl,--pack-dyn-relocs=none \
    "${LIBSMB2_ELF_LDFLAGS[@]}" \
    -pthread

  local output="$OUTPUT_DIR/libsmb2_tizen-${arch}.so"
  cp "$build/libsmb2.so" "$output"
  echo "  Output: $output ($(du -h "$output" | cut -f1))"
}

IFS=',' read -ra ARCH_LIST <<< "${ARCHS:-armv7l,x86_64}"
for arch in "${ARCH_LIST[@]}"; do
  build_arch "$arch"
done

echo ""
echo "=== Done ==="
echo "Output: $OUTPUT_DIR/libsmb2_tizen-*.so"

if [ "${KEEP_BUILD:-0}" != "1" ]; then rm -rf "$BUILD_DIR"; fi
