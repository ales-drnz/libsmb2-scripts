# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The link of the ELF libraries: Linux, Android, OHOS and Tizen. Sourced by
# _helpers.sh.

# link_elf <objects dir> <cc...> -- <flags...>
# Links <objects dir>/libsmb2.so from the objects there and LIBCRYPTO.
#
# No SONAME: Flutter and its forks bundle the file under the name the package
# gives it, and the loader then knows it by that name. -s drops the static
# symbol table; the exported API lives in .dynsym, which stays. libcrypto.a
# comes after the objects, so only what they use is linked, and the version
# script keeps its symbols out of .dynsym. The relocations are resolved at
# load time and the GOT made read-only after it (full RELRO), and a symbol
# that nothing linked defines stops the link instead of the first call.
link_elf() {
  local dir="$1"; shift
  local compiler=()
  while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do compiler+=("$1"); shift; done
  [ "$#" -gt 0 ] && shift
  "${compiler[@]}" -shared -s -o "$dir/libsmb2.so" "$dir"/*.o "$LIBCRYPTO" \
    -Wl,--version-script="$BUILD_DIR/exports.ver" \
    -Wl,--build-id=none \
    -Wl,--gc-sections \
    -Wl,-z,relro,-z,now \
    -Wl,--no-undefined \
    "$@"
}
