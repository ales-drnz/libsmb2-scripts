#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# release_gate.sh <Build run id>: whether the libraries of that Build may be
# published. They may when a push to a release/ branch started it, and in its
# last attempt:
#
#   - each of the fourteen libraries has the jobs that ran it beside the last
#     release, all green;
#   - so are the lint, the hostile server sweep, both Verify and the Tizen
#     TVs' library on webOS;
#   - no other job is red, cancelled, skipped or still running.
#
# A job is asked for by name: a platform that is gone from the workflow, or
# was skipped, is missing here and not just absent from a green page. There is
# no exception for a red whose cause is known: run the failed jobs again
# (gh run rerun <run> --failed).
#
# --this-run is for the last job of the Build itself: the jobs alone, without
# that one.
#
# Exit 0, or exit 1 and what is missing. It only reads. Needs gh, with
# GH_TOKEN or its login, and jq.
#
#   .github/ci/release_gate.sh 51626098849
set -euo pipefail

run="${1:-}" self="${2:-}"
[[ "$run" =~ ^[0-9]+$ && ( -z "$self" || "$self" == --this-run ) ]] ||
  { echo "usage: $0 <Build run id> [--this-run]" >&2; exit 2; }
repo="${GITHUB_REPOSITORY:-ales-drnz/libsmb2-scripts}"

# <library>|<a job that ran it beside the last release>
compared='android-arm64-v8a|Compare / Android 10 arm64-v8a
android-arm64-v8a|Compare / Android 13 arm64-v8a
android-arm64-v8a|Compare / Android 16 arm64-v8a
android-armeabi-v7a|Compare / Android 11 armeabi-v7a
android-x86_64|Compare / Android 11 x86_64
ios|Compare / iOS simulator
linux-aarch64|Compare / Linux aarch64
linux-x86_64|Compare / Linux x86_64
macos|Compare / macOS arm64
macos|Compare / macOS x86_64
ohos-arm64-v8a|OHOS emulator arm64-v8a (tcg)
ohos-x86_64|OHOS emulator x86_64 (kvm)
tizen-armv7l|Tizen armv7l (glibc 2.30)
tizen-x86_64|Tizen x86_64 (glibc 2.30)
tvos|Compare / tvOS simulator
windows-arm64|Compare / Windows arm64
windows-x86_64|Compare / Windows x86_64'
others='Lint
Hostile server sweep
Collect release
Verify (ubuntu-24.04)
Verify (ubuntu-24.04-arm)
webOS TV (glibc 2.39)'

missing=0
lacks() { echo "$*" >&2; missing=1; }

jobs="$(gh api --paginate "repos/$repo/actions/runs/$run/jobs?filter=latest&per_page=100" \
  --jq '.jobs[] | "\(.conclusion // .status)|\(.name)"')"
[ -n "$self" ] && jobs="$(grep -v '|Release gate$' <<<"$jobs" || true)"
state() { awk -F'|' -v name="$1" '$2 == name { print $1 }' <<<"$jobs"; }

green=0
while IFS='|' read -r library job; do
  got="$(state "$job")"
  if [ "$got" = success ]; then green=$((green + 1)); else lacks "$library: \"$job\" ${got:-is not in this run}"; fi
done <<<"$compared"
while read -r job; do
  got="$(state "$job")"
  [ "$got" = success ] || lacks "\"$job\" ${got:-is not in this run}"
done <<<"$others"
while IFS='|' read -r got job; do
  [ -z "$job" ] || [ "$got" = success ] || grep -qxF "$job" <<<"$(cut -d'|' -f2 <<<"$compared")"$'\n'"$others" ||
    lacks "\"$job\" $got"
done <<<"$jobs"

if [ -z "$self" ]; then
  read -r event branch conclusion < <(gh api "repos/$repo/actions/runs/$run" \
    --jq '"\(.event) \(.head_branch) \(.conclusion // .status)"')
  [[ "$event $branch" == "push release/"* ]] ||
    lacks "Build $run is not one that a push to a release/ branch started, but a $event on $branch"
  [ "$conclusion" = success ] || lacks "Build $run is $conclusion"
fi

if ((missing)); then
  echo "The libraries of Build $run must not be published." >&2
  exit 1
fi
echo "Build $run: $green comparisons and the other jobs are green, for all $(cut -d'|' -f1 <<<"$compared" | sort -u | wc -l | tr -d ' ') libraries."
