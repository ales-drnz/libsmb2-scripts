# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The Linux libraries. Sourced by verify_binaries.sh.

verify_linux() {
  local f arch name newest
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
}
