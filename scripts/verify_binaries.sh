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

failed=0
fail() { echo "FAIL $*"; failed=$((failed + 1)); }
ok() { echo "OK   $*"; }

required_symbols() { grep -v -e '^#' -e '^[[:space:]]*$' "$SYMBOLS"; }
allowed_exports() { grep -v -e '^#' -e '^[[:space:]]*$' "$EXPORTS"; }

# check_exports <label> <file with one exported name per line>
check_exports() {
  local label="$1" exported="$2" missing
  missing="$(required_symbols | sort | comm -23 - <(sort -u "$exported"))"
  if [ -n "$missing" ]; then
    fail "$label: missing exports: $(echo "$missing" | tr '\n' ' ')"
  else
    ok "$label: exports all $(required_symbols | wc -l) bound symbols"
  fi
  # Nothing beyond the public API: a symbol that is not in
  # verify/exports.txt was exported by accident.
  local stray
  stray="$(sort -u "$exported" | comm -23 - <(allowed_exports | sort -u))"
  if [ -n "$stray" ]; then
    fail "$label: exports outside verify/exports.txt: $(echo "$stray" | tr '\n' ' ')"
  else
    ok "$label: its $(sort -u "$exported" | wc -l) exports are all in verify/exports.txt"
  fi
  check_no_libcrypto_exports "$label" "$exported"
}

# check_no_libcrypto_exports <label> <file with one exported name per line>:
# the static libcrypto stays private — none of its symbols is exported, so
# it cannot clash with another OpenSSL loaded in the same process. The
# optional leading underscore covers Mach-O names.
LIBCRYPTO_EXPORT_RE='^_?(EVP_|OSSL_|ossl_|OPENSSL_|CRYPTO_|ERR_|BIO_|AES_|HMAC|CMAC)'
check_no_libcrypto_exports() {
  local label="$1" exported="$2" leaked
  leaked="$(grep -E "$LIBCRYPTO_EXPORT_RE" "$exported" | sort -u || true)"
  if [ -n "$leaked" ]; then
    fail "$label: exports $(echo "$leaked" | wc -l) libcrypto symbols: $(echo "$leaked" | head -5 | tr '\n' ' ')"
  else
    ok "$label: no libcrypto symbol exported"
  fi
}

elf_machine() { readelf -hW "$1" | sed -n 's/^ *Machine: *//p'; }

# check_stripped <name> <ELF file>: no static symbol table, only .dynsym.
check_stripped() {
  if readelf -SW "$2" | grep -q '\.symtab'; then
    fail "$1: not stripped (.symtab present)"
  else
    ok "$1: stripped"
  fi
}

# check_hardened <name> <ELF file>: what the build's hardening flags leave
# in the library. The stack protector imports __stack_chk_fail
# (-fstack-protector-strong); full RELRO is a GNU_RELRO segment with every
# relocation resolved at load time (-z relro -z now), so the GOT is
# read-only while the library runs.
check_hardened() {
  local name="$1" file="$2" missing="" dynamic segments dynsyms
  dynamic="$(readelf -dW "$file")"
  segments="$(readelf -lW "$file")"
  dynsyms="$(readelf --dyn-syms -W "$file")"
  grep -Eq ' UND __stack_chk_fail( |@|$)' <<< "$dynsyms" || missing="$missing no-stack-protector"
  grep -q 'GNU_RELRO' <<< "$segments" || missing="$missing no-GNU_RELRO"
  grep -Eq 'BIND_NOW|\(FLAGS_1\).*NOW' <<< "$dynamic" || missing="$missing no-BIND_NOW"
  if [ -n "$missing" ]; then
    fail "$name: not hardened:$missing"
  else
    ok "$name: stack protector, full RELRO (BIND_NOW)"
  fi
}

# check_stripped_pe <name> <PE file>: no DWARF sections and no COFF symbol
# table; the export table is separate and stays.
check_stripped_pe() {
  local debug syms
  debug="$(llvm-objdump -h "$2" | awk '$2 ~ /^\.debug_/ {print $2}' | tr '\n' ' ')"
  syms="$(llvm-objdump -t "$2" | grep -c '^\[' || true)"
  if [ -n "$debug" ]; then
    fail "$1: not stripped (sections $debug)"
  elif [ "$syms" -ne 0 ]; then
    fail "$1: not stripped ($syms COFF symbols)"
  else
    ok "$1: stripped"
  fi
}

# check_stripped_macho <label> <Mach-O file> <arch>: no local symbols (what
# strip -x removes); the exported and undefined ones stay.
check_stripped_macho() {
  local n
  n="$(llvm-nm --arch="$3" "$2" | awk 'NF >= 2 && $(NF-1) ~ /^[a-z]$/' | wc -l)"
  if [ "$n" -ne 0 ]; then
    fail "$1: not stripped ($n local symbols)"
  else
    ok "$1: stripped"
  fi
}

# check_headerpad <label> <Mach-O file> <arch>: the load commands can grow by
# 1024 bytes, the longest path on macOS, before the first section. Without
# that room install_name_tool cannot write a long install name.
check_headerpad() {
  local pad
  pad="$(llvm-objdump --macho --private-headers --arch="$3" "$2" | awk '
    want {size = $7; want = 0}
    $NF == "flags" && $(NF - 1) == "sizeofcmds" {want = 1}
    $1 == "offset" && $2 > 0 && (first == "" || $2 + 0 < first) {first = $2 + 0}
    END {if (size != "" && first != "") print first - 32 - size}')"
  if [ -z "$pad" ]; then
    fail "$1: cannot read the room in its header"
  elif [ "$pad" -lt 1024 ]; then
    fail "$1: $pad bytes free in the header, too few for a long install name"
  else
    ok "$1: $pad bytes free in the header"
  fi
}

# version_le A B — A <= B for dotted versions
version_le() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -1)" = "$1" ]; }

# asset <name>: sets f to the asset's path, or counts the failure and
# returns 1 when it is missing. Not called in $(...), so the count stays in
# this shell.
asset() {
  f="$RELEASE_DIR/$1"
  [ -f "$f" ] && return 0
  fail "$1: not found in $RELEASE_DIR"
  return 1
}

# check_licenses <label> <dir holding COPYING and LICENCE-LGPL-2.1.txt>
check_licenses() {
  local label="$1" dir="$2" f bad=0
  for f in COPYING LICENCE-LGPL-2.1.txt; do
    if [ ! -f "$dir/$f" ]; then
      fail "$label: $f not found"; bad=1
    elif ! cmp -s "$dir/$f" "$ROOT/licenses/libsmb2/$f"; then
      fail "$label: $f differs from licenses/libsmb2/$f"; bad=1
    fi
  done
  [ "$bad" -eq 1 ] || ok "$label: COPYING and LICENCE-LGPL-2.1.txt"
}

# check_openssl_license <label> <file>: OpenSSL's Apache-2.0 text, for the
# libcrypto linked into every binary.
check_openssl_license() {
  if [ ! -f "$2" ]; then
    fail "$1: OpenSSL licence $(basename "$2") not found"
  elif ! cmp -s "$2" "$ROOT/licenses/openssl/LICENSE.txt"; then
    fail "$1: $(basename "$2") differs from licenses/openssl/LICENSE.txt"
  else
    ok "$1: OpenSSL licence"
  fi
}

# ── Licences and checksums ───────────────────────────────────────────────────
check_licenses "release" "$RELEASE_DIR"
check_openssl_license "release" "$RELEASE_DIR/LICENSE-OpenSSL.txt"
if [ -f "$RELEASE_DIR/SHA256SUMS" ]; then
  if (cd "$RELEASE_DIR" && sha256sum --quiet -c SHA256SUMS); then
    ok "SHA256SUMS: $(wc -l < "$RELEASE_DIR/SHA256SUMS") files match"
  else
    fail "SHA256SUMS does not match the files (rerun ./build manifest)"
  fi
else
  echo "SKIP SHA256SUMS: not written yet (./build manifest)"
fi

# ── Linux ────────────────────────────────────────────────────────────────────
for arch in x86_64 aarch64; do
  name="libsmb2_linux-$arch.so"
  asset "$name" || continue
  case "$arch:$(elf_machine "$f")" in
    x86_64:*X86-64*|aarch64:*AArch64*) ;;
    *) fail "$name: wrong ELF machine ($(elf_machine "$f"))" ;;
  esac
  check_stripped "$name" "$f"
  check_hardened "$name" "$f"
  newest="$(objdump -T "$f" | grep -o 'GLIBC_[0-9.]*' | sed 's/GLIBC_//' | sort -uV | tail -1)"
  if version_le "${newest:-0}" 2.31; then
    ok "$name: newest glibc symbol ${newest:-none} (floor 2.31)"
  else
    fail "$name: needs glibc $newest, above the 2.31 floor"
  fi
  nm -D --defined-only "$f" | awk '{print $NF}' > "$WORK/exports"
  check_exports "$name" "$WORK/exports"
  if [ "$(uname -m)" = "$arch" ]; then
    "$WORK/dlopen_test" "$f" "$SYMBOLS" "$LIBSMB2_RELEASE" || failed=$((failed + 1))
  else
    echo "SKIP $name: dlopen needs an $arch host"
  fi
done

# ── Android ──────────────────────────────────────────────────────────────────
for abi in arm64-v8a armeabi-v7a x86_64; do
  name="libsmb2_android-$abi.so"
  asset "$name" || continue
  machine="$(elf_machine "$f")"
  case "$abi:$machine" in
    arm64-v8a:*AArch64*|armeabi-v7a:ARM|x86_64:*X86-64*) ;;
    *) fail "$name: wrong ELF machine ($machine)" ;;
  esac
  check_stripped "$name" "$f"
  check_hardened "$name" "$f"
  if [ "$abi" != "armeabi-v7a" ]; then
    align="$(readelf -lW "$f" | awk '/LOAD/ {print $NF}' | sort -u)"
    for a in $align; do
      if [ $((a)) -lt 16384 ]; then fail "$name: LOAD alignment $a below 16 KB"; fi
    done
    ok "$name: LOAD alignment $(echo "$align" | tr '\n' ' ')"
  fi
  needed="$(readelf -dW "$f" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort -u | tr '\n' ' ')"
  for lib in $needed; do
    case "$lib" in
      libc.so|libdl.so|libm.so) ;;
      *) fail "$name: unexpected dependency $lib" ;;
    esac
  done
  ok "$name: depends on $needed"
  llvm-nm -D --defined-only "$f" | awk '{print $NF}' > "$WORK/exports"
  check_exports "$name" "$WORK/exports"
done

# ── Tizen ────────────────────────────────────────────────────────────────────
# Tizen 6.0 (TVs from 2021) has glibc 2.30, whose loader reads no RELR. The
# armv7l library is the TVs' soft-float EABI (no Tag_ABI_VFP_args: VFP
# argument passing would be hard-float) with NEON. The loader here cannot
# load either: verify/device/run_tizen.sh runs them on Tizen's glibc.
for arch in armv7l x86_64; do
  name="libsmb2_tizen-$arch.so"
  asset "$name" || continue
  machine="$(elf_machine "$f")"
  case "$arch:$machine" in
    armv7l:ARM|x86_64:*X86-64*) ;;
    *) fail "$name: wrong ELF machine ($machine)"; continue ;;
  esac
  check_stripped "$name" "$f"
  check_hardened "$name" "$f"
  newest="$(objdump -T "$f" | grep -o 'GLIBC_[0-9.]*' | sed 's/GLIBC_//' | sort -uV | tail -1)"
  if version_le "${newest:-0}" 2.30; then
    ok "$name: newest glibc symbol ${newest:-none} (floor 2.30)"
  else
    fail "$name: needs glibc $newest, above Tizen 6.0's 2.30"
  fi
  if readelf -dW "$f" | grep -Eq '\((RELR|ANDROID_RELR)\)'; then
    fail "$name: RELR relocations, which glibc 2.30 cannot read"
  fi
  needed="$(readelf -dW "$f" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort -u | tr '\n' ' ')"
  for lib in $needed; do
    case "$lib" in
      libc.so.6|libpthread.so.0|libgcc_s.so.1|ld-linux.so.3) ;;
      *) fail "$name: unexpected dependency $lib" ;;
    esac
  done
  ok "$name: depends on $needed"
  if [ "$arch" = armv7l ]; then
    attrs="$(readelf -AW "$f")"
    if grep -q 'Tag_ABI_VFP_args' <<< "$attrs"; then
      fail "$name: hard-float calling convention, not the TVs' softfp"
    elif ! grep -Eq 'Tag_CPU_arch: v7' <<< "$attrs"; then
      fail "$name: not built for ARMv7"
    else
      ok "$name: ARMv7, softfp calling convention"
    fi
  fi
  nm -D --defined-only "$f" | awk '{print $NF}' > "$WORK/exports"
  check_exports "$name" "$WORK/exports"
done

# ── OHOS (OpenHarmony and HarmonyOS) ─────────────────────────────────────────
# Built with the API 26 SDK for devices from API 12 (HarmonyOS 5.0): every
# strong import from libc must be in that API's libc (scripts/ohos/
# libc_api12_<arch>.txt). Weak ones (the SDK crt's __at_fini and frame-info
# hooks) may be missing at load time. No loader here: the library is loaded
# on the OpenHarmony emulator instead (device-emulators.yml).
for abi in arm64-v8a x86_64; do
  name="libsmb2_ohos-$abi.so"
  asset "$name" || continue
  machine="$(elf_machine "$f")"
  case "$abi:$machine" in
    arm64-v8a:*AArch64*) libc_arch=aarch64 ;;
    x86_64:*X86-64*) libc_arch=x86_64 ;;
    *) fail "$name: wrong ELF machine ($machine)"; continue ;;
  esac
  check_stripped "$name" "$f"
  check_hardened "$name" "$f"
  align="$(readelf -lW "$f" | awk '/LOAD/ {print $NF}' | sort -u)"
  for a in $align; do
    if [ $((a)) -lt 16384 ]; then fail "$name: LOAD alignment $a below 16 KB"; fi
  done
  ok "$name: LOAD alignment $(echo "$align" | tr '\n' ' ')"
  needed="$(readelf -dW "$f" | sed -n 's/.*(NEEDED).*\[\(.*\)\]/\1/p' | sort -u | tr '\n' ' ')"
  if [ "$needed" = "libc.so " ]; then
    ok "$name: depends on libc.so only"
  else
    fail "$name: depends on $needed, expected libc.so only"
  fi
  if readelf -dW "$f" | grep -Eq '\((RELR|ANDROID_RELR)\)'; then
    fail "$name: RELR relocations, which not every OHOS loader reads"
  fi
  if readelf -VW "$f" | grep -q 'GLIBC_'; then
    fail "$name: glibc symbol versions (not a musl build)"
  fi
  llvm-nm -D --undefined-only "$f" | awk '$1 == "U" {print $2}' | sort -u > "$WORK/imports"
  missing="$(grep -v '^#' "$ROOT/scripts/ohos/libc_api12_$libc_arch.txt" | sort -u | comm -23 "$WORK/imports" -)"
  if [ -n "$missing" ]; then
    fail "$name: imports missing from the API 12 libc: $(echo "$missing" | tr '\n' ' ')"
  else
    ok "$name: its $(wc -l < "$WORK/imports") strong imports are all in the API 12 libc"
  fi
  llvm-nm -D --defined-only "$f" | awk '{print $NF}' > "$WORK/exports"
  check_exports "$name" "$WORK/exports"
done

# ── Windows ──────────────────────────────────────────────────────────────────
for arch in x86_64 arm64; do
  name="libsmb2_windows-$arch.dll"
  asset "$name" || continue
  format="$(llvm-objdump -f "$f" | sed -n 's/.*file format //p' | tr '[:upper:]' '[:lower:]')"
  case "$arch:$format" in
    x86_64:coff-x86-64|arm64:coff-arm64) ;;
    *) fail "$name: wrong PE machine ($format)" ;;
  esac
  check_stripped_pe "$name" "$f"
  imports="$(llvm-objdump -p "$f" | sed -n 's/.*DLL Name: //p' | sort -u)"
  for dll in $imports; do
    case "$(echo "$dll" | tr '[:upper:]' '[:lower:]')" in
      kernel32.dll|ws2_32.dll|bcrypt.dll|user32.dll|advapi32.dll|api-ms-win-crt-*.dll) ;;
      *) fail "$name: unexpected import $dll" ;;
    esac
  done
  ok "$name: imports $(echo "$imports" | grep -vc api-ms-win-crt) system DLLs + the UCRT api sets"
  llvm-objdump -p "$f" | awk '/Export Table:/ {on = 1; next} on && /^ *[0-9]+ +0x/ {print $NF}' > "$WORK/exports"
  check_exports "$name" "$WORK/exports"
done

# ── Apple ────────────────────────────────────────────────────────────────────
# check_slice <label> <binary> <expected archs> <floor> <arm64 floor>
check_slice() {
  local label="$1" bin="$2" want="$3" floor="$4" arm_floor="$5" archs a minos
  archs="$(llvm-lipo -archs "$bin" | tr ' ' '\n' | sed '/^$/d' | sort | tr '\n' ' ')"
  if [ "$archs" != "$want" ]; then
    fail "$label: archs '$archs', expected '$want'"
  fi
  for a in $archs; do
    minos="$(llvm-objdump -macho -private-headers -arch="$a" "$bin" | awk '/LC_BUILD_VERSION/ {on = 1} on && /minos/ {print $2; exit}')"
    local limit="$floor"
    [ "$a" = "arm64" ] && limit="$arm_floor"
    if [ -z "$minos" ] || ! version_le "$minos" "$limit"; then
      fail "$label/$a: minimum OS ${minos:-unknown}, above $limit"
    fi
    llvm-nm -extern-only -defined-only -arch="$a" "$bin" | awk '{print $NF}' | sed 's/^_//' > "$WORK/exports"
    check_exports "$label/$a (minos $minos)" "$WORK/exports"
    check_stripped_macho "$label/$a" "$bin" "$a"
    check_headerpad "$label/$a" "$bin" "$a"
  done
}

if asset libsmb2_ios.xcframework.zip; then
  rm -rf "$WORK/ios" && unzip -q "$f" -d "$WORK/ios"
  check_licenses "libsmb2_ios.xcframework.zip" "$WORK/ios/licenses/libsmb2"
  check_openssl_license "libsmb2_ios.xcframework.zip" "$WORK/ios/licenses/openssl/LICENSE.txt"
  xc="$WORK/ios/libsmb2.xcframework"
  check_slice "ios-arm64" "$xc/ios-arm64/libsmb2.framework/libsmb2" "arm64 " 13.0 13.0
  check_slice "ios-simulator" "$xc/ios-arm64_x86_64-simulator/libsmb2.framework/libsmb2" "arm64 x86_64 " 13.0 14.0
fi

# tvOS: the same slices as iOS; the arm64 simulator, like iOS's, starts at
# 14.0, the first release with arm64 simulators.
if asset libsmb2_tvos.xcframework.zip; then
  rm -rf "$WORK/tvos" && unzip -q "$f" -d "$WORK/tvos"
  check_licenses "libsmb2_tvos.xcframework.zip" "$WORK/tvos/licenses/libsmb2"
  check_openssl_license "libsmb2_tvos.xcframework.zip" "$WORK/tvos/licenses/openssl/LICENSE.txt"
  xc="$WORK/tvos/libsmb2.xcframework"
  check_slice "tvos-arm64" "$xc/tvos-arm64/libsmb2.framework/libsmb2" "arm64 " 13.0 13.0
  check_slice "tvos-simulator" "$xc/tvos-arm64_x86_64-simulator/libsmb2.framework/libsmb2" "arm64 x86_64 " 13.0 14.0
  for slice in tvos-arm64 tvos-arm64_x86_64-simulator; do
    # llvm-objdump names the platform in upper case on macOS and in lower
    # case on Linux, or gives its number.
    platform="$(llvm-objdump -macho -private-headers -arch=arm64 "$xc/$slice/libsmb2.framework/libsmb2" | awk '/LC_BUILD_VERSION/ {on = 1} on && /platform/ {print tolower($2); exit}')"
    case "$slice:$platform" in
      tvos-arm64:tvos|tvos-arm64:3|tvos-arm64_x86_64-simulator:tvossimulator|tvos-arm64_x86_64-simulator:8) ok "$slice: platform $platform" ;;
      *) fail "$slice: platform ${platform:-unknown}, not tvOS" ;;
    esac
  done
fi

if asset libsmb2_macos.xcframework.zip; then
  rm -rf "$WORK/macos" && unzip -q "$f" -d "$WORK/macos"
  check_licenses "libsmb2_macos.xcframework.zip" "$WORK/macos/licenses/libsmb2"
  check_openssl_license "libsmb2_macos.xcframework.zip" "$WORK/macos/licenses/openssl/LICENSE.txt"
  fw="$WORK/macos/libsmb2.xcframework/macos-arm64_x86_64/libsmb2.framework"
  if [ -L "$fw/Versions/Current" ] && [ -L "$fw/libsmb2" ]; then
    ok "macos: framework symlinks preserved"
  else
    fail "macos: Versions/Current or the top-level libsmb2 symlink is missing"
  fi
  check_slice "macos" "$fw/Versions/A/libsmb2" "arm64 x86_64 " 10.15 11.0
fi

echo ""
if [ "$failed" -eq 0 ]; then
  echo "verify: all checks passed"
else
  echo "verify: $failed check(s) failed"
  exit 1
fi
