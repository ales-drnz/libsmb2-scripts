#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# clients.sh windows|android <out dir>: smb_compare.c for the machines that
# have no compiler of their own, from an x86_64 Linux host.
#
#   windows   smb_compare-windows-<arch>.exe, in the windows image
#   android   smb_compare-android-<abi>, with the NDK at $NDK_HOME
#
# Needs the patched headers: ./build sources.
set -euo pipefail
what="$1"
mkdir -p "$2"
out="$(cd "$2" && pwd)"
cd "$(dirname "$0")/../.."
flags=(-O1 -Wall -Wextra -Werror -Isources/libsmb2-src/include verify/compare/smb_compare.c)
case "$what" in
  windows)
    for arch in x86_64 aarch64; do
      "$arch-w64-mingw32-clang" "${flags[@]}" -static -lws2_32 -o "$out/smb_compare-windows-${arch/aarch64/arm64}.exe"
    done ;;
  android)
    bin="${NDK_HOME:?}/toolchains/llvm/prebuilt/linux-x86_64/bin"
    for abi in arm64-v8a:aarch64-linux-android24 armeabi-v7a:armv7a-linux-androideabi24 x86_64:x86_64-linux-android24; do
      "$bin/clang" "--target=${abi#*:}" "${flags[@]}" -ldl -o "$out/smb_compare-android-${abi%%:*}"
    done ;;
  *) echo "usage: clients.sh windows|android <out dir>" >&2; exit 2 ;;
esac
