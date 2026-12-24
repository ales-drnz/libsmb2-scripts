#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# simulator.sh ios|tvos <out dir>: compare_release.py run in a simulator, for
# an Apple silicon runner, on what fetch.sh put in <out dir>. The simulator has
# the network of the Mac, and its Samba is the one of samba_macos.sh, whose
# address and account SMB_SERVER holds. One case of the hostile server in four:
# a simulator takes seconds to start a program, and macOS runs them all.
set -euo pipefail
os="$1" out="$(cd "$2" && pwd)"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
case "$os" in
  ios)  sdk=iphonesimulator target=arm64-apple-ios14.0-simulator platform=iOS
        device=com.apple.CoreSimulator.SimDeviceType.iPhone-17 ;;
  tvos) sdk=appletvsimulator target=arm64-apple-tvos13.0-simulator platform=tvOS
        device=com.apple.CoreSimulator.SimDeviceType.Apple-TV-4K-3rd-generation-4K ;;
  *) echo "usage: simulator.sh ios|tvos <out dir>" >&2; exit 2 ;;
esac
xcrun -sdk "$sdk" clang -target "$target" "-I$ROOT/sources/libsmb2-src/include" -O1 -Wall -Wextra -Werror \
  "$ROOT/verify/compare/smb_compare.c" -o "$out/smb_compare"
runtime="$(xcrun simctl list runtimes -j | python3 -I -c '
import json, sys
r = [x for x in json.load(sys.stdin)["runtimes"] if x["platform"] == sys.argv[1] and x["isAvailable"]]
print(r[-1]["identifier"] if r else "")' "$platform")"
[ -n "$runtime" ] || { echo "::error::no $platform simulator runtime on this image"; exit 1; }
udid="$(xcrun simctl create smb2-compare "$device" "$runtime")"
xcrun simctl boot "$udid"
# boot can return while the device is still booting.
xcrun simctl bootstatus "$udid" -b
read -ra server <<< "${SMB_SERVER:?}"
python3 "$ROOT/verify/compare/compare_release.py" run --client "xcrun simctl spawn $udid $out/smb_compare" \
  --old "$PWD/$(cat "$2/old/library")" --new "$PWD/$(cat "$2/new/library")" --names "$out/names" \
  --samba "${server[@]}" --jobs 8 --every 4 --out "$out"
xcrun simctl delete "$udid" || true
