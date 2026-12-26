#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
#
# The compounds of the patched libsmb2 against a real Samba, on SMB 2.1,
# 3.0.2 and 3.1.1, plain, signed and sealed (2.1 has no sealing):
# compound_test.c and batch_test.c built with ASan and UBSan against the pinned, patched tree
# (as build_asan.sh does) and the system libcrypto, a Samba container
# (ghcr.io/servercontainers/samba, already pulled) serving a directory of
# <out_dir>, and every listing compared with that directory on the host.
# Then smb2_set_interrupt_fd() on the same matrix: interrupt_test.c through
# slow_proxy.py, and smbstatus in the container to check that the calls it
# interrupted left no handle open.
# Last, read_test.c: large reads, in the clear and sealed, on a slow link,
# with a reply changed on its way, and interrupted at any moment.
#
#   verify/samba/run_samba.sh <out_dir>      (outside the repository)
#
# PORT (3445), NAME (libsmb2-verify-samba), IMAGE, CC (clang); KEEP=1
# leaves the container running.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
OUT="${1:?usage: run_samba.sh <out_dir>}"
mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
source "$ROOT/scripts/shared/_helpers.sh"
source "$ROOT/scripts/shared/_versions.sh"
CC="${CC:-clang}"
PORT="${PORT:-3445}"
NAME="${NAME:-libsmb2-verify-samba}"
# The image of dart_smb2's integration suites, at the same digest.
IMAGE="${IMAGE:-ghcr.io/servercontainers/samba@sha256:f4b569b4557c46b06bc05a0602e8d72173b973143b292ae785d60612111176e4}"
unset LD_PRELOAD

# ── the library and the test, with sanitizers ───────────────────────────────
rm -rf "$OUT/tree"
prepare_libsmb2_sources "$OUT/tree" >/dev/null
SRC="$OUT/tree/libsmb2-src"
FLAGS=(-DHAVE_CONFIG_H=1 -fPIC -w "-I$SRC/include" "-I$SRC/include/smb2" "-I$SRC/lib"
       -fsanitize=address,undefined -fno-sanitize-recover=undefined -g -O1)
mkdir -p "$OUT/obj"
for f in "$SRC"/lib/*.c; do
  b="$(basename "${f%.c}")"; [ "$b" = krb5-wrapper ] && continue
  "$CC" -c "$f" "${FLAGS[@]}" -o "$OUT/obj/$b.o" &
done
wait
rm -f "$OUT/libsmb2.a"; ar rcs "$OUT/libsmb2.a" "$OUT"/obj/*.o
"$CC" "${FLAGS[@]}" "$HERE/compound_test.c" "$OUT/libsmb2.a" -lcrypto -o "$OUT/compound_test"
"$CC" "${FLAGS[@]}" "$HERE/interrupt_test.c" "$OUT/libsmb2.a" -lcrypto -lpthread \
  -o "$OUT/interrupt_test"
"$CC" "${FLAGS[@]}" "$HERE/read_test.c" "$OUT/libsmb2.a" -lcrypto -lpthread -o "$OUT/read_test"
"$CC" "${FLAGS[@]}" "$HERE/batch_test.c" "$OUT/libsmb2.a" -lcrypto -o "$OUT/batch_test"

# ── the share: listings of 0, 2, 5000 and 50000 entries, files to read ──────
SHARE="$OUT/share"
rm -rf "$SHARE"; mkdir -p "$SHARE"
python3 - "$SHARE" <<'EOF'
import os, sys
root = sys.argv[1]
for n in (0, 2, 5000, 50000):
    d = os.path.join(root, 'ls%d' % n)
    os.mkdir(d)
    for i in range(n):
        # names of 1 to 60 characters, some of them not ASCII
        name = ('e%d-' % i) + 'x' * (i % 53) + ('é' if i % 7 == 0 else '')
        with open(os.path.join(d, name), 'wb') as f:
            f.write(b'z' * (i % 3))
    if n == 5000:
        os.mkdir(os.path.join(d, 'sub'))
rf = os.path.join(root, 'rf')
os.mkdir(rf)
for k, size in enumerate((0, 1, 4095, 4096, 65535, 65536, 65537, 1048576, 3000000)):
    with open(os.path.join(rf, 's%d' % k), 'wb') as f:
        f.write(bytes(((i * 31 + k) >> 2) & 0xff for i in range(size)))
os.symlink('s1', os.path.join(rf, 'lnk'))
os.mkdir(os.path.join(root, 'wf'))
EOF

# ── Samba ───────────────────────────────────────────────────────────────────
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --pull never --name "$NAME" -p "127.0.0.1:$PORT:445" \
  -v "$SHARE:/shares/public" \
  -e ACCOUNT_testuser=testpass -e "UID_testuser=$(id -u)" -e GROUPS_testuser=users \
  -e "SAMBA_VOLUME_CONFIG_public=[public]
    path = /shares/public
    valid users = testuser
    writable = yes
    read only = no
    force user = testuser
    vfs objects =" \
  "$IMAGE" >/dev/null
[ "${KEEP:-0}" = 1 ] || trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT
T="$OUT/compound_test"
for i in $(seq 60); do
  "$T" "127.0.0.1:$PORT" public 0 0 0 list ls2 "$OUT/probe.tsv" >/dev/null 2>&1 && break
  sleep 1
done

# ── the matrix ──────────────────────────────────────────────────────────────
fail=0
for ver in 0x0210 0x0302 0x0311; do
  for mode in plain signed sealed; do
    sign=0; seal=0
    [ "$mode" = signed ] && sign=1
    [ "$mode" = sealed ] && seal=1
    [ "$ver" = 0x0210 ] && [ "$mode" = sealed ] && continue
    run=(env ASAN_OPTIONS=detect_leaks=1 "$T" "127.0.0.1:$PORT" public "$ver" "$sign" "$seal")
    tag="$ver $mode"
    before="$fail"; fail=0
    for n in 0 2 5000 50000; do
      "${run[@]}" list "ls$n" "$OUT/got.tsv" >/dev/null || { echo "FAIL $tag list ls$n"; fail=1; }
      python3 - "$SHARE/ls$n" "$OUT/got.tsv" <<'EOF' || { echo "FAIL $tag ls$n differs"; fail=1; }
import os, sys
want = sorted('%s\t%d' % (e.name, 0 if e.is_dir() else e.stat().st_size)
              for e in os.scandir(sys.argv[1]))
got = sorted(open(sys.argv[2], encoding='utf-8').read().splitlines())
sys.exit(0 if want == got else 1)
EOF
    done
    for c in "rf rf" "wf wf" "err rf" "id wf"; do
      # shellcheck disable=SC2086
      "${run[@]}" $c > "$OUT/out.txt" 2>&1 || { echo "FAIL $tag $c"; cat "$OUT/out.txt"; fail=1; }
    done
    # batches, whole writes and the session a new connection closes
    env ASAN_OPTIONS=detect_leaks=1 "$OUT/batch_test" "127.0.0.1:$PORT" public \
      "$ver" "$sign" "$seal" batch > "$OUT/out.txt" 2>&1 \
      || { echo "FAIL $tag batch"; cat "$OUT/out.txt"; rm -rf "$SHARE/batch"; fail=1; }
    [ "$fail" = 0 ] && echo "ok   $tag"
    [ "$before" = 0 ] || fail=1
  done
done
[ "$fail" = 0 ] && echo "OK: the compounds match the handle API and the share on every dialect"

# ── interrupted calls ───────────────────────────────────────────────────────
HALF_MS="${HALF_MS:-300}"
python3 "$HERE/slow_proxy.py" --upstream "127.0.0.1:$PORT" --half-ms "$HALF_MS" \
  --log "$OUT/requests.txt" > "$OUT/proxy.txt" &
proxy=$!
trap 'kill "$proxy" 2>/dev/null || true; [ "${KEEP:-0}" = 1 ] || docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT
for i in $(seq 50); do grep -q '^listening' "$OUT/proxy.txt" && break; sleep 0.1; done
PPORT="$(sed -n 's/^listening on 127.0.0.1:\([0-9]*\)$/\1/p' "$OUT/proxy.txt")"
ifail=0
# Round trips: a listing that fits in two replies is one compound of four
# requests, and open_read one of two, its close another.
frames_of() {  # <command...>: the requests it sent, "|" between compounds
  local n0; n0="$(wc -l < "$OUT/requests.txt")"
  "$@" >/dev/null || return 1
  tail -n +"$((n0 + 1))" "$OUT/requests.txt" | python3 -c '
import sys
out, last = [], None
for l in sys.stdin:
    _, cmd, _, fr = l.split()
    if cmd in ("NEGOTIATE", "SESSION_SETUP", "TREE_CONNECT", "TREE_DISCONNECT", "LOGOFF"):
        continue
    if last is not None and fr != last:
        out.append("|")
    out.append(cmd); last = fr
print(" ".join(out))'
}
PRUN=("$T" "127.0.0.1:$PPORT" public 0x0311 0 0)
got="$(frames_of "${PRUN[@]}" list ls2 "$OUT/got.tsv")"
want="CREATE QUERY_DIRECTORY QUERY_DIRECTORY CLOSE"
[ "$got" = "$want" ] || { echo "FAIL listing ls2 sent: $got (want $want)"; ifail=1; }
got="$(frames_of "${PRUN[@]}" or rf/s8)"
want="CREATE READ | CLOSE"
[ "$got" = "$want" ] || { echo "FAIL open_read sent: $got (want $want)"; ifail=1; }
[ "$ifail" = 0 ] && echo "ok   round trips of a listing and of open_read"
for ver in 0x0210 0x0302 0x0311; do
  for mode in plain signed sealed; do
    sign=0; seal=0
    [ "$mode" = signed ] && sign=1
    [ "$mode" = sealed ] && seal=1
    [ "$ver" = 0x0210 ] && [ "$mode" = sealed ] && continue
    tag="$ver $mode"
    # The test holds its connection until a line comes, so smbstatus sees
    # what it left open.
    rm -f "$OUT/hold"; mkfifo "$OUT/hold"
    HOLD=1 ASAN_OPTIONS=detect_leaks=1 "$OUT/interrupt_test" "127.0.0.1:$PPORT" public \
      "$ver" "$sign" "$seal" "$HALF_MS" < "$OUT/hold" > "$OUT/intr.txt" 2>&1 &
    it=$!
    exec 9>"$OUT/hold"
    for i in $(seq 1200); do
      grep -q '^HOLDING' "$OUT/intr.txt" && break
      kill -0 "$it" 2>/dev/null || break
      sleep 0.1
    done
    docker exec "$NAME" smbstatus -L > "$OUT/open.txt" 2>&1 || true
    echo >&9; exec 9>&-
    ok=1
    wait "$it" || ok=0
    grep -q '^HOLDING' "$OUT/intr.txt" || ok=0
    if grep -Eq 'rf/s8|ls50000|wf/intr' "$OUT/open.txt"; then
      echo "FAIL $tag interrupted calls left handles open:"; cat "$OUT/open.txt"; ok=0
    fi
    if [ "$ok" = 1 ]; then
      echo "ok   $tag interrupted"
    else
      echo "FAIL $tag interrupted"; cat "$OUT/intr.txt"; ifail=1
    fi
  done
done
grep -q '^C>S CANCEL' "$OUT/requests.txt" || { echo "FAIL no CANCEL was sent"; ifail=1; }
[ "$ifail" = 0 ] && echo "OK: every call interrupted on every dialect, no handle left open"
[ "$ifail" = 0 ] || fail=1

# ── large reads ─────────────────────────────────────────────────────────────
rfail=0
reads() {  # <label> <host:port> <test...>
  local label="$1" at="$2" seal; shift 2
  for seal in 0 1; do
    [ "$label" = "changed on its way" ] && [ "$seal" = 0 ] && continue
    if ASAN_OPTIONS=detect_leaks=1 "$OUT/read_test" "$at" public 0x0311 "$seal" "$@" \
        > "$OUT/read.txt" 2>&1; then
      echo "ok   read, $label, $([ "$seal" = 1 ] && echo sealed || echo plain):$(tail -1 "$OUT/read.txt")"
    else
      echo "FAIL read, $label, $([ "$seal" = 1 ] && echo sealed || echo plain)"
      cat "$OUT/read.txt"; rfail=1
    fi
  done
}
through() {  # <proxy options...> -- <arguments of reads(), %P for the proxy>
  local opts=() log="$OUT/proxy2.txt" pid at
  while [ "$1" != -- ]; do opts+=("$1"); shift; done; shift
  python3 "$HERE/slow_proxy.py" --upstream "127.0.0.1:$PORT" "${opts[@]}" > "$log" & pid=$!
  for _ in $(seq 50); do grep -q '^listening' "$log" && break; sleep 0.1; done
  at="$(sed -n 's/^listening on //p' "$log")"
  reads "$1" "$at" "${@:2}"
  kill "$pid" 2>/dev/null || true
}
# 32 KiB at 4 KiB/s, longer than the timeout of 5 s; then a MiB in packets of
# 1448 bytes, some 700 of them, for at most 150 wakeups.
through --rate 4096 -- "slower than the timeout" slow 32768
through --rate 4000000 --piece 1448 -- "1 MiB in 1448 byte packets" wakeups 1000000 150
through --half-ms 0 --flip -- "changed on its way" tag
reads "a full socket" "127.0.0.1:$PORT" turn
# A MB takes 50 ms, and the interrupt comes within 60.
through --rate 20000000 --piece 16384 -- "interrupted" cancel 60
[ "$rfail" = 0 ] && echo "OK: large reads hold"
[ "$rfail" = 0 ] || fail=1
exit "$fail"
