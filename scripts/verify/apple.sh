# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The Apple libraries. Sourced by verify_binaries.sh.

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

verify_apple() {
  local f xc slice platform fw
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
}
