#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
#
# Every case of hostile_cases.py against the patched tree built with ASan and
# UBSan, compared with expected.tsv (build_asan.sh, then check_sweep.py), and
# the replies of replies_test.c.
#
#   verify/hostile/run_sweep.sh <out_dir>      (outside the repository)
#
# JOBS is how many cases run at once (8): most of the time goes in waiting for
# the timeouts of the library.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:?usage: run_sweep.sh <out_dir>}"
"$HERE/build_asan.sh" "$OUT"
"$OUT/asan/replies_test"
python3 "$HERE/check_sweep.py" --strict --jobs "${JOBS:-8}" "$OUT/asan/harness" "$OUT/out"
