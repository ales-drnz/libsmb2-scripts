# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The Android libraries. Sourced by verify_binaries.sh.

verify_android() {
  local f abi name machine align a needed lib relocs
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
    # Packed for API 23 and later, and nothing that needs more: RELR, the
    # other packed form, is read since API 28 only, below which the library
    # would load with its pointers wrong.
    relocs="$(readelf -dW "$f" 2>/dev/null)"
    if ! grep -Eq 'ANDROID_RELA?\)|6000000f|60000011' <<< "$relocs"; then
      fail "$name: its relocations are not packed"
    elif grep -Eq 'RELR|6fffe000' <<< "$relocs"; then
      fail "$name: RELR relocations, which API 24 does not read"
    else
      ok "$name: relocations packed for API 23 and later"
    fi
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
}
