# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The Windows libraries. Sourced by verify_binaries.sh.

verify_windows() {
  local f arch name format imports dll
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
}
