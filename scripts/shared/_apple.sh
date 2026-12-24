# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The frameworks of macOS, iOS and tvOS. Sourced by _helpers.sh.

# link_dylib <objects dir> <clang flags...>
# Links <objects dir>/libsmb2 from the objects there and LIBCRYPTO.
#
# libcrypto.a comes after the objects, so only what they use is linked; the
# exported symbols list keeps its symbols private. -x drops the local symbols
# as strip -x does; the linker signs after it, so the ad-hoc signature of the
# arm64 slices stays valid. Flutter writes the path of the library into its
# header: headerpad_max_install_names leaves room for any path.
link_dylib() {
  local dir="$1"; shift
  xcrun clang "$@" \
    -dynamiclib \
    -install_name "@rpath/libsmb2.framework/libsmb2" \
    -compatibility_version 1 -current_version 1 \
    -Wl,-exported_symbols_list,"$BUILD_DIR/exports.txt" \
    -Wl,-x \
    -Wl,-dead_strip \
    -Wl,-headerpad_max_install_names \
    -o "$dir/libsmb2" "$dir"/*.o "$LIBCRYPTO"
}

# framework_plist <file> <line...>: the Info.plist of a framework, with the
# lines that name its minimum OS and platform at the end.
framework_plist() {
  local file="$1"; shift
  {
    cat <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key><string>en</string>
  <key>CFBundleExecutable</key><string>libsmb2</string>
  <key>CFBundleIdentifier</key><string>com.ales-drnz.libsmb2</string>
  <key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
  <key>CFBundleName</key><string>libsmb2</string>
  <key>CFBundlePackageType</key><string>FMWK</string>
  <key>CFBundleShortVersionString</key><string>${LIBSMB2_BUNDLE_VERSION}</string>
  <key>CFBundleVersion</key><string>${LIBSMB2_BUNDLE_VERSION}</string>
PLIST
    printf '  %s\n' "$@"
    printf '</dict>\n</plist>\n'
  } > "$file"
}

# make_xcframework <zip name> <framework...>: the xcframework of those
# frameworks, zipped in OUTPUT_DIR.
make_xcframework() {
  local name="$1" fw bin args=(); shift
  for fw in "$@"; do args+=(-framework "$fw"); done
  echo ""
  echo "  Creating xcframework..."
  rm -rf "$OUTPUT_DIR/libsmb2.xcframework"
  xcodebuild -create-xcframework "${args[@]}" -output "$OUTPUT_DIR/libsmb2.xcframework"
  echo ""
  echo "Slices:"
  for bin in "$OUTPUT_DIR"/libsmb2.xcframework/*/libsmb2.framework/libsmb2; do
    echo "  $(xcrun lipo -info "$bin")"
  done
  echo ""
  echo "  Zipping xcframework..."
  zip_xcframework "$OUTPUT_DIR" "$name"
}

# zip_xcframework <output dir> <zip name>
# Zips <output dir>/libsmb2.xcframework with licenses/libsmb2/ (libsmb2's
# COPYING and the LGPL-2.1 text) and licenses/openssl/ (OpenSSL's
# Apache-2.0 LICENSE.txt) beside it, so the archive carries the licences of
# the code it holds, then removes the xcframework.
#
# The same files give the same zip: the slices in Info.plist sorted, entries in
# byte order, every time set to SOURCE_DATE_EPOCH in UTC, no extra attributes (-X), symlinks kept as
# links (-y). Without this the time of the build and of the checkout ends
# up in the archive and its SHA-256 changes on every run.
zip_xcframework() {
  local dir="$1" name="$2"
  local epoch="$SOURCE_DATE_EPOCH" stamp
  # BSD date reads an epoch with -r; GNU date with -d @.
  stamp="$(TZ=UTC date -r "$epoch" +%Y%m%d%H%M.%S 2>/dev/null \
    || TZ=UTC date -d "@$epoch" +%Y%m%d%H%M.%S)"
  # xcodebuild -create-xcframework lists the slices in Info.plist in no
  # fixed order; sort them by identifier.
  python3 - "$dir/libsmb2.xcframework/Info.plist" <<'PY'
import plistlib, sys
path = sys.argv[1]
with open(path, 'rb') as f:
    info = plistlib.load(f)
info['AvailableLibraries'].sort(key=lambda lib: lib['LibraryIdentifier'])
with open(path, 'wb') as f:
    plistlib.dump(info, f, sort_keys=True)
PY
  rm -rf "$dir/licenses" "${dir:?}/${name:?}"
  mkdir -p "$dir/licenses"
  cp -R "$LIBSMB2_SCRIPTS_ROOT/licenses/libsmb2" "$LIBSMB2_SCRIPTS_ROOT/licenses/openssl" "$dir/licenses/"
  (
    cd "$dir" || exit 1
    find libsmb2.xcframework licenses -exec env TZ=UTC touch -h -t "$stamp" {} +
    find libsmb2.xcframework licenses | LC_ALL=C sort \
      | TZ=UTC zip -X -y -q "$name" -@
  )
  rm -rf "$dir/libsmb2.xcframework" "$dir/licenses"
}
