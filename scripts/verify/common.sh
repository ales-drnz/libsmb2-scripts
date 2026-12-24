# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# What the checks of every platform share. Sourced by verify_binaries.sh.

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

# verify_release_files: the licence texts, and SHA256SUMS when it is there.
verify_release_files() {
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
}
