# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The OHOS libraries. Sourced by verify_binaries.sh.

# Built with the API 26 SDK for devices from API 12 (HarmonyOS 5.0): every
# strong import from libc must be in that API's libc (scripts/ohos/
# libc_api12_<arch>.txt). Weak ones (the SDK crt's __at_fini and frame-info
# hooks) may be missing at load time. No loader here: the library is loaded
# on the OpenHarmony emulator instead (device-emulators.yml).
verify_ohos() {
  local f abi name machine libc_arch align a needed missing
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
    if readelf -dW "$f" | grep -Eq '\((ANDROID_)?RELR\)|^ *0x0*(24|6fffe000) '; then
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
}
