#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# build_libsmb2_ios.sh
#
# Compiles libsmb2 into a dynamic libsmb2.framework for iOS devices (arm64)
# and the simulator (arm64 + x86_64), wrapped in one xcframework, with the
# pinned OpenSSL's libcrypto built for each slice (ios64-xcrun,
# iossimulator-arm64-xcrun, iossimulator-x86_64-xcrun) and linked in
# statically. With APPLE_OS=tvos (build_libsmb2_tvos.sh) the same for tvOS:
# the Apple TV (arm64) and its simulator (arm64 + x86_64). OpenSSL has no
# tvOS target; its iOS ones add only -arch and the compiler, and the tvOS
# triple and SDK passed to Configure take the place of iOS's.
#
# Output: release_builds/libsmb2_<ios|tvos>.xcframework.zip, with
#         licenses/libsmb2/ and licenses/openssl/ beside the xcframework
#
# Target: iOS 13.0+ (Flutter's floor), tvOS 13.0+. Needs macOS with Xcode,
# and perl and make (both come with the command line tools) for OpenSSL's
# Configure.
#
# The dylibs link with -Wl,-x, which drops the local symbols as strip -x
# does (the exported API stays); the linker signs after it, so the
# ad-hoc signature of the arm64 slices stays valid.
#
# Usage (from the repo root): scripts/build_libsmb2_ios.sh
#
# Options (environment variables):
#   APPLE_OS=ios|tvos       Platform (default: ios)
#   DEPLOYMENT_TARGET=13.0  Minimum iOS or tvOS version
#   JOBS=N                  Parallel compile jobs (default: all cores)
#   KEEP_BUILD=1            Do not delete the intermediate build directory
#   FORCE_DOWNLOAD=1        Redownload the libsmb2 and OpenSSL tarballs even if cached
# =============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$SCRIPT_DIR/shared/_helpers.sh"
source "$SCRIPT_DIR/shared/_versions.sh"
OUTPUT_DIR="$LIBSMB2_SCRIPTS_ROOT/release_builds"
APPLE_OS="${APPLE_OS:-ios}"
# The SDKs, the OS of the target triple and the platform names of each slice.
case "$APPLE_OS" in
  ios)
    DEVICE_SDK=iphoneos; SIM_SDK=iphonesimulator; TRIPLE_OS=ios
    DEVICE_PLATFORM=iPhoneOS; SIM_PLATFORM=iPhoneSimulator; OS_LABEL=iOS ;;
  tvos)
    DEVICE_SDK=appletvos; SIM_SDK=appletvsimulator; TRIPLE_OS=tvos
    DEVICE_PLATFORM=AppleTVOS; SIM_PLATFORM=AppleTVSimulator; OS_LABEL=tvOS ;;
  *) echo "error: APPLE_OS is ios or tvos, not $APPLE_OS" >&2; exit 1 ;;
esac
BUILD_DIR="${BUILD_DIR:-$SCRIPT_DIR/build-$APPLE_OS}"
DEPLOYMENT_TARGET="${DEPLOYMENT_TARGET:-13.0}"

echo "=== libsmb2: preparing sources ==="
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR"
prepare_libsmb2_sources "$BUILD_DIR"
prepare_openssl_sources "$BUILD_DIR"
libsmb2_sources
write_export_lists "$BUILD_DIR"

echo "=== libsmb2: building libsmb2.xcframework for $OS_LABEL ==="
echo "    Sources: ${#SOURCES[@]} files"

# OpenSSL's Configure target for each slice; tvOS takes iOS's.
openssl_target() {
  case "$1:$2" in
    device:arm64)       echo "ios64-xcrun" ;;
    simulator:arm64)    echo "iossimulator-arm64-xcrun" ;;
    simulator:x86_64)   echo "iossimulator-x86_64-xcrun" ;;
  esac
}

# build_framework <label> <sdk> <triple suffix> <arch...>
# Compiles and links one dylib per arch, lipos them, and wraps the result in
# a flat .framework bundle at $BUILD_DIR/<label>/libsmb2.framework.
build_framework() {
  local label="$1" sdk="$2" suffix="$3"
  shift 3
  local sdk_path build arch
  sdk_path="$(xcrun --sdk "$sdk" --show-sdk-path)"
  build="$BUILD_DIR/$label"
  local dylibs=()

  for arch in "$@"; do
    local dir="$build/$arch"
    local target="${arch}-apple-${TRIPLE_OS}${DEPLOYMENT_TARGET}${suffix}"
    rm -rf "$dir"
    # libcrypto with the same compiler, triple and SDK as libsmb2. The
    # triple goes in its --target= form: Configure would take a separate
    # word for its own target name.
    CC="xcrun clang" build_libcrypto "$BUILD_DIR/openssl-$label-$arch" \
      "$(openssl_target "$label" "$arch")" --target="$target" -isysroot "$sdk_path"

    echo "  Compiling $label/$arch ($target)..."
    compile_objects "$dir" xcrun clang -- -target "$target" -isysroot "$sdk_path" \
      "${OPENSSL_INCLUDES[@]}"

    echo "  Linking $label/$arch..."
    # libcrypto.a comes after the objects, so only what they use is linked;
    # the exported symbols list keeps its symbols private.
    # headerpad_max_install_names leaves room in the header for a longer
    # install name, which the app's build writes.
    xcrun clang -target "$target" -isysroot "$sdk_path" \
      -dynamiclib \
      -install_name "@rpath/libsmb2.framework/libsmb2" \
      -compatibility_version 1 -current_version 1 \
      -Wl,-exported_symbols_list,"$BUILD_DIR/exports.txt" \
      -Wl,-x \
      -Wl,-dead_strip \
      -Wl,-headerpad_max_install_names \
      -o "$dir/libsmb2" "$dir"/*.o "$LIBCRYPTO"
    dylibs+=("$dir/libsmb2")
  done

  local fw="$build/libsmb2.framework"
  rm -rf "$fw"
  mkdir -p "$fw"
  if [ "${#dylibs[@]}" -gt 1 ]; then
    xcrun lipo -create "${dylibs[@]}" -output "$fw/libsmb2"
  else
    cp "${dylibs[0]}" "$fw/libsmb2"
  fi

  local platform="$DEVICE_PLATFORM"
  [ "$label" = "simulator" ] && platform="$SIM_PLATFORM"
  cat > "$fw/Info.plist" <<PLIST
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
  <key>MinimumOSVersion</key><string>${DEPLOYMENT_TARGET}</string>
  <key>CFBundleSupportedPlatforms</key><array><string>${platform}</string></array>
</dict>
</plist>
PLIST
}

build_framework device    "$DEVICE_SDK" ""           arm64
build_framework simulator "$SIM_SDK"    "-simulator" arm64 x86_64

echo ""
echo "  Creating xcframework..."
mkdir -p "$OUTPUT_DIR"
rm -rf "$OUTPUT_DIR/libsmb2.xcframework"
xcodebuild -create-xcframework \
  -framework "$BUILD_DIR/device/libsmb2.framework" \
  -framework "$BUILD_DIR/simulator/libsmb2.framework" \
  -output "$OUTPUT_DIR/libsmb2.xcframework"

echo ""
echo "Slices:"
for bin in "$OUTPUT_DIR"/libsmb2.xcframework/*/libsmb2.framework/libsmb2; do
  echo "  $(xcrun lipo -info "$bin")"
done

echo ""
echo "  Zipping xcframework..."
zip_xcframework "$OUTPUT_DIR" "libsmb2_$APPLE_OS.xcframework.zip"

echo ""
echo "=== Done ==="
echo "Output: $OUTPUT_DIR/libsmb2_$APPLE_OS.xcframework.zip ($(du -h "$OUTPUT_DIR/libsmb2_$APPLE_OS.xcframework.zip" | cut -f1))"

if [ "${KEEP_BUILD:-0}" != "1" ]; then rm -rf "$BUILD_DIR"; fi
