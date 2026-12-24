#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# Checks .github/ci/release_gate.sh against a made-up GitHub, and that the
# jobs it asks for are those of the workflows, for every library of a release.
#
# Usage: bash verify/tests/release_gate_test.sh
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export FAKE="$TMP"
GATE="$ROOT/.github/ci/release_gate.sh"
mkdir "$TMP/bin"
cat > "$TMP/bin/gh" <<'GH'
#!/usr/bin/env bash
set -euo pipefail
[ "$1" = api ] || exit 99
case "$*" in
  *"/actions/runs/77/jobs?filter=latest"*) jq -r "${!#}" "$FAKE/jobs.json" ;;
  *"/actions/runs/77 "*) jq -r "${!#}" "$FAKE/run.json" ;;
  *) echo "fake gh: $*" >&2; exit 99 ;;
esac
GH
chmod +x "$TMP/bin/gh"
export PATH="$TMP/bin:$PATH"

failures=0
# The names of the jobs the gate asks for, from the gate itself.
wanted() { sed -n "/^compared='/,/'\$/p; /^others='/,/'\$/p" "$GATE" | sed "s/^compared='//; s/^others='//; s/'\$//; s/^[^|]*|//"; }
# good: a release Build with everything green. set_job then changes one job,
# to nothing for a job that is not there.
good() {
  { wanted; echo Linux; echo 'Release gate'; } | jq -R '{name: ., status: "completed", conclusion: "success"}' | jq -s '{jobs: .}' > "$TMP/jobs.json"
  build push release/1.2.3 success
}
build() { jq -n --arg e "$1" --arg b "$2" --arg c "$3" '{event: $e, head_branch: $b, conclusion: $c, status: "completed"}' > "$TMP/run.json"; }
set_job() {
  jq --arg n "$1" --arg c "$2" 'if $c == "" then .jobs |= map(select(.name != $n))
    elif $c == "in_progress" then (.jobs[] | select(.name == $n)) |= (.status = $c | .conclusion = null)
    else (.jobs[] | select(.name == $n)).conclusion = $c end' "$TMP/jobs.json" > "$TMP/x" && mv "$TMP/x" "$TMP/jobs.json"
}
gate() { # <what> <exit code> <a line it prints> [--this-run]
  local got=0
  bash "$GATE" 77 "${@:4}" > "$TMP/out" 2>&1 || got=$?
  if [ "$got" != "$2" ] || ! grep -qF -- "$3" "$TMP/out"; then
    echo "FAIL: $1: want exit $2 and \"$3\", got exit $got:"; cat "$TMP/out"
    failures=$((failures + 1))
  fi
}

good; gate "everything green" 0 "for all 14 libraries"
while read -r job; do
  good; set_job "$job" ''; gate "$job is not there" 1 "\"$job\" is not in this run"
done < <(wanted)
good; set_job 'Compare / Windows arm64' failure; gate "a red comparison" 1 'windows-arm64: "Compare / Windows arm64" failure'
good; set_job 'Compare / iOS simulator' skipped; gate "a skipped one" 1 'ios: "Compare / iOS simulator" skipped'
good; set_job 'OHOS emulator arm64-v8a (tcg)' in_progress; gate "one still running" 1 'in_progress'
good; set_job Linux cancelled; gate "a job it does not name" 1 '"Linux" cancelled'
good; build workflow_dispatch wip/x success; gate "a Build started by hand" 1 "but a workflow_dispatch on wip/x"
good; build push wip/release/1.2.3 success; gate "a push to another branch" 1 "but a push on wip/release/1.2.3"
good; build push release/1.2.3 failure; gate "a red Build" 1 "Build 77 is failure"
good; build workflow_dispatch wip/x ''; set_job 'Release gate' in_progress; gate "from inside the Build" 0 "for all 14 libraries" --this-run
good; set_job 'Compare / tvOS simulator' ''; gate "from inside, one missing" 1 "tvos: " --this-run
got=0; bash "$GATE" > /dev/null 2>&1 || got=$?
[ "$got" = 2 ] || { echo "FAIL: without a run: want exit 2, got $got"; failures=$((failures + 1)); }

# The names, in the workflows, and the libraries, in the TUI's targets.
python3 - "$ROOT" <(sed -n "/^compared='/,/'\$/p" "$GATE" | tr -d "'" | sed 's/^compared=//') <<'PY' || failures=$((failures + 1))
import re, sys
root = sys.argv[1]
gate = [l.rstrip('\n').split('|') for l in open(sys.argv[2]) if '|' in l]
def text(name):
    return open('%s/.github/workflows/%s.yml' % (root, name), encoding='utf-8').read()
compare, build = text('compare'), text('build')
names = set()
for prefix, block in re.findall(r'\n    name: ([^\n$]*)\$\{\{ matrix\.name \}\}\n(.*?)(?=\n  [a-z]+:\n|\Z)', compare, re.S):
    names |= {'Compare / ' + prefix + n for n in re.findall(r'\{name: ([^,}]+)', block)}
for abi, accel in re.findall(r'- abi: (\S+)\n\s+accel: (\S+)', build):
    names.add('OHOS emulator %s (%s)' % (abi, accel))
for arch in re.search(r'arch: \[(.*?)\]', build).group(1).split(', '):
    names.add('Tizen %s (glibc 2.30)' % arch)
asked = {job for _, job in gate}
if names != asked:
    sys.exit('FAIL: the workflows compare %s, the gate asks for %s' % (sorted(names - asked), sorted(asked - names)))
targets = open(root + '/tui/targets.go', encoding='utf-8').read()
keys = set(re.findall(r'Key: "((?:android|linux|windows|ohos|tizen)-[^"]+|macos|ios|tvos)"', targets))
keys -= {k for k in keys if k.endswith('-all')}
if keys != {lib for lib, _ in gate}:
    sys.exit('FAIL: libraries without a job, or the reverse: %s' % sorted(keys ^ {lib for lib, _ in gate}))
PY

[ "$failures" = 0 ] && echo "release_gate_test: ok"
exit $((failures > 0))
