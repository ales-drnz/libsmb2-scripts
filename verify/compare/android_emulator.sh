#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# android_emulator.sh <jobs dir>: compare_release.py run on the emulator adb
# sees, which reaches this machine as 10.0.2.2. The jobs directory has
# smb_compare, old.so, new.so and names; old.tsv and new.tsv go there. Samba is
# the one of start_samba.sh.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
at=/data/local/tmp/jobs
echo "Android $(adb shell getprop ro.build.version.release), $(adb shell getprop ro.product.cpu.abilist)"
adb push "$1" "$at" > /dev/null
adb shell chmod 755 "$at/smb_compare"
python3 "$ROOT/verify/compare/compare_release.py" run --client "adb shell $at/smb_compare" \
  --old "$at/old.so" --new "$at/new.so" --names "$at/names" --hostile-host 10.0.2.2 \
  --samba 10.0.2.2 public testuser testpass --out "$1" || { adb logcat -d | tail -40; exit 1; }
