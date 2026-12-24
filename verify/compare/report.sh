#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# report.sh <asset> <out dir>: the verdict on what compare_release.py run
# wrote there, on the page of the workflow run too.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
source "$ROOT/scripts/shared/_versions.sh"
py=python3
command -v python3 >/dev/null || py=python
code=0
"$py" "$ROOT/verify/compare/compare_release.py" compare "$2/old.tsv" "$2/new.tsv" "$ROOT/verify/compare/expected_changes.txt" \
  --release "$LIBSMB2_RELEASE" --label "$1" > "$2/report.txt" || code=$?
cat "$2/report.txt"
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  { echo "$1 beside $(cat "$2/previous")"; echo '```'; cat "$2/report.txt"; echo '```'; } >> "$GITHUB_STEP_SUMMARY"
fi
exit "$code"
