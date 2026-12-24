#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# ohos.sh <abi> <out dir> [<one case in so many>]: compare_release.py run on
# the booted OpenHarmony emulator of verify/device/run_ohos.sh, with the same
# environment, on what fetch.sh put in <out dir>.
set -euo pipefail
abi="$1" out="$(cd "$2" && pwd)" every="${3:-1}"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
: "${OHOS_SDK:?set OHOS_SDK to the SDK root}"
export HDC_TARGET="${HDC_TARGET:-127.0.0.1:55555}"
"$OHOS_SDK/native/llvm/bin/clang" "--target=${abi/arm64-v8a/aarch64}-linux-ohos" "--sysroot=$OHOS_SDK/native/sysroot" \
  -fuse-ld=lld -O1 -Wall -Wextra -Werror "-I$ROOT/sources/libsmb2-src/include" \
  -o "$out/smb_compare" "$ROOT/verify/compare/smb_compare.c"
hdc() { LD_LIBRARY_PATH="$OHOS_SDK/toolchains" "$OHOS_SDK/toolchains/hdc" -t "$HDC_TARGET" "$@"; }
at=/data/local/tmp/compare
hdc shell "rm -rf $at; mkdir -p $at"
hdc file send "$out/smb_compare" "$at/smb_compare"
hdc file send "$(cat "$out/old/library")" "$at/old.so"
hdc file send "$(cat "$out/new/library")" "$at/new.so"
hdc file send "$out/names" "$at/names"
hdc shell "chmod 755 $at/smb_compare"
# hdc shell always ends with 0: the exit code comes back as a line.
cat > "$out/client.sh" <<'SH'
#!/usr/bin/env bash
code=9
while IFS= read -r line; do
  case "$line" in rc=*) code="${line#rc=}" ;; *) printf '%s\n' "$line" ;; esac
done < <(LD_LIBRARY_PATH="$OHOS_SDK/toolchains" "$OHOS_SDK/toolchains/hdc" -t "$HDC_TARGET" \
  shell "/data/local/tmp/compare/smb_compare $*; c=\$?; echo; echo rc=\$c" | sed -u 's/\r//g')
# 9 is hdc without the device: the next start finds it connected.
[ "$code" != 9 ] || LD_LIBRARY_PATH="$OHOS_SDK/toolchains" "$OHOS_SDK/toolchains/hdc" tconn "$HDC_TARGET" >&2 || true
exit "$code"
SH
chmod +x "$out/client.sh"
python3 "$ROOT/verify/compare/compare_release.py" run --client "bash $out/client.sh" \
  --old "$at/old.so" --new "$at/new.so" --names "$at/names" --hostile-host 10.0.2.2 \
  --samba 10.0.2.2 public testuser testpass --jobs 6 --every "$every" --out "$out"
