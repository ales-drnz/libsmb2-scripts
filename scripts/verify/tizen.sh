# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The Tizen libraries. Sourced by verify_binaries.sh.

# Tizen 6.0 (TVs from 2021) has glibc 2.30, whose loader reads no RELR. The
# armv7l library is the TVs' soft-float EABI (no Tag_ABI_VFP_args: VFP
# argument passing would be hard-float) with NEON. The loader here cannot
# load either: verify/device/run_tizen.sh runs them on Tizen's glibc.
verify_tizen() {
  local f arch name machine newest needed lib attrs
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
    if readelf -dW "$f" | grep -Eq '\((ANDROID_)?RELR\)|^ *0x0*(24|6fffe000) '; then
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
}
