#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# verify_binaries.sh
#
# Checks every binary in release_builds/ before it is published. Runs in the
# `verify` stage of docker/Dockerfile (ubuntu:20.04 with binutils and LLVM),
# locally through `./build verify` and in CI.
#
#   all       the fourteen release assets are present, and each exports every
#             symbol in verify/symbols.txt, nothing outside
#             verify/exports.txt (libsmb2's public API with the functions
#             the patches add) and none of libcrypto's
#             (EVP_, OSSL_, OPENSSL_, CRYPTO_, ERR_, BIO_, ...);
#             libsmb2's licence texts (COPYING, LICENCE-LGPL-2.1.txt) and
#             OpenSSL's (LICENSE-OpenSSL.txt) are present and match
#             licenses/;
#             SHA256SUMS, when written, matches the files
#   Linux     ELF machine per arch; stripped (no .symtab); hardened (stack
#             protector, full RELRO); no glibc symbol
#             newer than 2.31; the host-arch library is dlopened on this
#             glibc 2.31 system, its symbols resolved, smb2_scripts_release()
#             checked to return LIBSMB2_RELEASE, and a context created and
#             destroyed
#   Android   ELF machine per ABI; stripped; hardened; 16 KB segment alignment on the
#             64-bit ABIs; depends on nothing but libc / libdl / libm
#   Tizen     ELF machine; stripped; hardened; glibc 2.30 floor; no RELR;
#             libc, libpthread, libgcc_s and the loader only; softfp ARMv7
#   OHOS      ELF machine per ABI; stripped; hardened; 16 KB segment
#             alignment; depends on libc.so only; no RELR, no glibc symbol
#             version; every strong import in the API 12 libc
#             (scripts/ohos/libc_api12_<arch>.txt)
#   Windows   PE machine per arch; stripped (no .debug_* section, no COFF
#             symbol table); imports only system DLLs (kernel32, ws2_32,
#             bcrypt, user32, advapi32, the UCRT api sets)
#   Apple     slices per xcframework; LC_BUILD_VERSION minimum OS within the
#             floor (iOS 13.0, macOS 10.15; arm64-only slices are raised to
#             what that arch requires: simulator 14.0, macOS 11.0); no
#             local symbols left in any slice (strip -x); room in the
#             header for a longer install name; the macOS
#             framework keeps its Versions/Current symlinks; each zip holds
#             licenses/libsmb2/ and licenses/openssl/
#
# The checks are in scripts/verify/: common.sh, and one file for each
# platform.
#
# Usage (from the repo root): scripts/verify_binaries.sh
# RELEASE_DIR overrides the directory it reads.
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
source "$SCRIPT_DIR/shared/_versions.sh"
RELEASE_DIR="${RELEASE_DIR:-$ROOT/release_builds}"
SYMBOLS="$ROOT/verify/symbols.txt"
EXPORTS="$ROOT/verify/exports.txt"

for tool in readelf objdump llvm-objdump llvm-nm llvm-lipo unzip cc cmp sha256sum; do
  command -v "$tool" >/dev/null || {
    echo "verify: $tool not found — run inside the docker/Dockerfile verify stage (./build verify)." >&2
    exit 1
  }
done

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cc -O0 "$ROOT/verify/dlopen_test.c" -o "$WORK/dlopen_test" -ldl

# shellcheck source=scripts/verify/common.sh
source "$SCRIPT_DIR/verify/common.sh"
# shellcheck source=scripts/verify/linux.sh
source "$SCRIPT_DIR/verify/linux.sh"
# shellcheck source=scripts/verify/android.sh
source "$SCRIPT_DIR/verify/android.sh"
# shellcheck source=scripts/verify/tizen.sh
source "$SCRIPT_DIR/verify/tizen.sh"
# shellcheck source=scripts/verify/ohos.sh
source "$SCRIPT_DIR/verify/ohos.sh"
# shellcheck source=scripts/verify/windows.sh
source "$SCRIPT_DIR/verify/windows.sh"
# shellcheck source=scripts/verify/apple.sh
source "$SCRIPT_DIR/verify/apple.sh"

verify_release_files
verify_linux
verify_android
verify_tizen
verify_ohos
verify_windows
verify_apple

echo ""
if [ "$failed" -eq 0 ]; then
  echo "verify: all checks passed"
else
  echo "verify: $failed check(s) failed"
  exit 1
fi
