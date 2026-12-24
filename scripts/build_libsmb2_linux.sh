#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# build_libsmb2_linux.sh
#
# Fetches the pinned libsmb2 source, applies the patch set, builds the pinned
# OpenSSL's libcrypto for each architecture, and compiles libsmb2 into one
# shared library per architecture with libcrypto linked in statically.
#
# Output (release_builds/):
#   libsmb2_linux-x86_64.so
#   libsmb2_linux-aarch64.so
#
# Target: Linux with glibc 2.31 or newer (Ubuntu 20.04, Debian 11 and
# later). Build inside the `linux` stage of docker/Dockerfile (ubuntu:20.04),
# so no binary references a newer glibc symbol; `./build verify` checks it.
#
# Compilers: gcc (x86_64) and aarch64-linux-gnu-gcc (aarch64 cross); perl
# and make for OpenSSL's Configure.
#
# Usage (from the repo root): scripts/build_libsmb2_linux.sh
#
# Options (environment variables):
#   ARCHS=...         Comma-separated arch list (default: x86_64,aarch64)
#   JOBS=N            Parallel compile jobs (default: all cores)
#   KEEP_BUILD=1      Do not delete the intermediate build directory
#   FORCE_DOWNLOAD=1  Redownload the libsmb2 and OpenSSL tarballs even if cached
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/shared/_helpers.sh"
source "$SCRIPT_DIR/shared/_versions.sh"

begin_build linux

cc_for_arch() {
  case "$1" in
    x86_64)  echo "gcc" ;;
    aarch64) echo "aarch64-linux-gnu-gcc" ;;
    *)       echo "" ;;
  esac
}

# OpenSSL's Configure target and the binutils prefix for each arch.
openssl_target() {
  case "$1" in
    x86_64)  echo "linux-x86_64" ;;
    aarch64) echo "linux-aarch64" ;;
  esac
}
tool_prefix() {
  case "$1" in
    aarch64) echo "aarch64-linux-gnu-" ;;
    *)       echo "" ;;
  esac
}

build_arch() {
  local arch="$1" cc
  cc="$(cc_for_arch "$arch")"
  [ -n "$cc" ] || { echo "error: unknown arch: $arch" >&2; exit 1; }
  command -v "$cc" >/dev/null || {
    echo "error: $cc not found (build inside the docker/Dockerfile linux stage)." >&2
    exit 1
  }

  local build="$BUILD_DIR/$arch" prefix
  prefix="$(tool_prefix "$arch")"
  CC="$cc" AR="${prefix}ar" RANLIB="${prefix}ranlib" \
    build_libcrypto "$BUILD_DIR/openssl-$arch" "$(openssl_target "$arch")"

  echo "  Compiling $arch with $cc..."
  compile_objects "$build" "$cc" -- "${OPENSSL_INCLUDES[@]}"

  echo "  Linking $arch..."
  link_elf "$build" "$cc" -- -pthread

  keep_library "$build/libsmb2.so" "libsmb2_linux-${arch}.so"
}

echo "=== libsmb2: building for Linux ==="
echo "    Sources: ${#SOURCES[@]} files"

build_each build_arch "${ARCHS:-x86_64,aarch64}"
end_build 'libsmb2_linux-*.so'
