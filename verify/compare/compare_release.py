#!/usr/bin/env python3
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
"""What a library does, beside what the one of the release before does.

    compare_release.py run --client <command> --old <library> --new <library>
        --names <file> --samba <host[:port]> <share> <user> <password>
        [--server <command>] [--hostile-host 127.0.0.1] [--jobs 24]
        [--every 1] --out <dir>
    compare_release.py compare <old.tsv> <new.tsv> <expected_changes.txt>
        --release r25 --label <file name>
    compare_release.py serve

run loads both libraries with smb_compare.c on the machine they are for and
writes <dir>/old.tsv and <dir>/new.tsv, a line for each fact: the functions a
library exports, what each call gives on a real SMB server for each dialect
and protection, and how it takes each case of the hostile server
(verify/hostile). <command> is what runs smb_compare there, such as "adb
shell /data/local/tmp/smb_compare".

compare prints a line for each check, "OK   <label>: ..." or "FAIL <label>:
...", and exits 1 on a FAIL: something gone or different that
expected_changes.txt does not name for that release, or a library that does
not do its work whatever the old one did. A thing that is only new is no
failure.

serve gives each case of the hostile server a port of its own on 127.0.0.1.
It prints them as one line of JSON, then "HIT <case>" when a client got the
malformed reply. run starts it, through --server when it has to run elsewhere.
"""
import argparse
import concurrent.futures
import fnmatch
import json
import os
import re
import shlex
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
HOSTILE = os.path.join(HERE, '..', 'hostile')
# The calls of harness.c that smb_compare.c has (l does nothing in both). The others interrupt a call
# or make an allocation fail inside the library: run_sweep.sh runs them.
CALLS = set('dsorwftycklvemniuUERLWHPB')
TIMEOUT = 2
START = 180
ERRORS = {'timeout', 'clean error'}
BAD = {'crash', 'overrun', 'no return'}
# dart_smb2 connects with one of these, whatever the server.
NEEDED = ('SMB 3.1.1, signed', 'SMB 3.1.1, sealed')


# ── the hostile server ───────────────────────────────────────────────────────

def serve():
    sys.path.insert(0, HOSTILE)
    import hostile_server
    from hostile_cases import CASES
    lock = threading.Lock()

    def say(line):
        with lock:
            print(line, flush=True)
    hostile_server.print = lambda *a, **k: None

    class Conn(hostile_server.Conn):
        """Tells when its case fired."""
        case_name = None

        @property
        def fired(self):
            return self.__dict__.get('fired', False)

        @fired.setter
        def fired(self, value):
            self.__dict__['fired'] = value
            if value:
                say('HIT ' + self.case_name)

    def accept(listener, name):
        conn = type('Conn', (Conn,), {'case_name': name})

        def one(c):
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            try:
                conn(c, CASES[name], lambda *a, **k: None).serve()
            except Exception:  # a client that hung up
                pass
            finally:
                c.close()
        while True:
            c, _ = listener.accept()
            threading.Thread(target=one, args=(c,), daemon=True).start()

    cases = []
    for name, c in CASES.items():
        ops = c.get('ops', 'e')
        if not set(ops) <= CALLS:
            continue
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0))
        listener.listen(8)
        threading.Thread(target=accept, args=(listener, name), daemon=True).start()
        ver = c.get('ver', 0)
        cases.append(dict(name=name, port=listener.getsockname()[1], ops=ops, ver=ver,
                          anon=c.get('anon', ver == 0x0311), wall=c.get('wall', 0)))
    say(json.dumps(cases))
    sys.stdin.read()  # until who started it goes


class Server:
    def __init__(self, command):
        self.p = subprocess.Popen(command + ['serve'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.cases = json.loads(self.p.stdout.readline())
        self.hits = {}
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        for line in self.p.stdout:
            self.hits[line.split()[1]] = time.monotonic()

    def hit_since(self, name, t0):
        """Its line may come a moment after the client is done."""
        for _ in range(6):
            if self.hits.get(name, 0) >= t0:
                return True
            time.sleep(0.05)
        return False

    def stop(self):
        self.p.stdin.close()
        self.p.wait(10)
        self.p.stdout.close()


class NotStarted(Exception):
    pass


def run_case(client, library, host, server, case, wait=3):
    """The outcome of a case. A client that did not start is asked again: the
    link to an emulator can drop for a moment."""
    for _ in range(4):
        try:
            return start_case(client, library, host, server, case)
        except NotStarted:
            time.sleep(wait)
    return start_case(client, library, host, server, case)


def start_case(client, library, host, server, case):
    command = client + [library, 'hostile', '%s:%d' % (host, case['port']), case['ops'],
                        str(TIMEOUT), '0x%04x' % case['ver'], '1' if case['anon'] else '0']
    asked = time.monotonic()
    # Unbuffered: communicate() does not give what readline() took ahead.
    p = subprocess.Popen(command, bufsize=0, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # A simulator that has just booted can take half a minute to start a
    # program: the clock runs from the line it prints once it has the library.
    late = threading.Timer(START, p.kill)
    late.start()
    first = p.stdout.readline()
    late.cancel()
    t0 = time.monotonic()
    try:
        out, err = p.communicate(timeout=(case['wall'] or 3 * TIMEOUT + 4) + 10)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return 'no return'
    took = time.monotonic() - t0
    out = out.decode('utf-8', 'replace')
    if 'OVERRUN' in out:
        return 'overrun'
    if first.strip() != b'ready':
        raise NotStarted('%s did not start: exit code %s\n%s%s' % (
            shlex.join(command), p.returncode, first.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')))
    if p.returncode != 0:
        return 'crash'
    if not server.hit_since(case['name'], asked):
        return 'not reached'
    if re.search(r'^[^ ].*: -\d+ ', out, re.M):
        return 'timeout' if took >= TIMEOUT - 0.05 else 'clean error'
    return 'accepted'


def same(a, b):
    """timeout and clean error count as one: which one a case gets can depend
    on how fast the machine is."""
    return a == b or (a in ERRORS and b in ERRORS)


def hostile(client, sides, host, command, jobs, every):
    """The outcome of each case, for each side: both at once, each with its own
    server, as most of the time goes in waiting. A case that differs runs again
    alone, both sides: on a busy machine a slow one can look like another."""
    servers = {side: Server(command) for side in sides}
    try:
        def one(side, i):
            server = servers[side]
            return run_case(client, sides[side], host, server, server.cases[i])
        # The well-behaved server, which every machine asks, is the first.
        cases = range(0, len(servers['new'].cases), every)
        with concurrent.futures.ThreadPoolExecutor(jobs) as pool:
            asked = {(side, i): pool.submit(one, side, i) for i in cases for side in sides}
            got = {key: f.result() for key, f in asked.items()}
        for i in cases:
            if not same(got['old', i], got['new', i]):
                for side in sides:
                    got[side, i] = one(side, i)
        return {side: [('hostile', servers[side].cases[i]['name'], got[side, i]) for i in cases] for side in sides}
    finally:
        for server in servers.values():
            server.stop()


# ── run ──────────────────────────────────────────────────────────────────────

def ask(client, library, *args):
    """The S lines of one start of smb_compare."""
    p = subprocess.run(client + [library, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    out = p.stdout.decode('utf-8', 'replace')
    facts = [tuple(line.rstrip('\r').split('\t')[1:4]) for line in out.split('\n') if line.startswith('S\t')]
    if p.returncode != 0:
        print(out[-2000:] + p.stderr.decode('utf-8', 'replace')[-2000:], file=sys.stderr)
        # What it did not get to is then missing from its side.
        facts.append((args[0], 'smb_compare', 'ended with exit code %d' % p.returncode))
    return [f if len(f) == 3 else (f[0], f[1], 'there') for f in facts]


def run(a):
    client = shlex.split(a.client)
    # Of this machine, or a path on the device: that one stays as it is.
    if len(client) == 1:
        client = [os.path.abspath(client[0])]
        a.old, a.new, a.names = map(os.path.abspath, (a.old, a.new, a.names))
    sides = {'old': a.old, 'new': a.new}
    os.makedirs(a.out, exist_ok=True)
    command = shlex.split(a.server) if a.server else [sys.executable, os.path.abspath(__file__)]
    facts = {}

    def real():
        """One side after the other: both use the same folder of the share."""
        t0 = time.monotonic()
        for side, library in sides.items():
            facts[side] = ask(client, library, 'exports', a.names) + ask(client, library, 'samba', *a.samba)
        print('exports and calls in %.0f s' % (time.monotonic() - t0), flush=True)

    with concurrent.futures.ThreadPoolExecutor(1) as pool:
        t0 = time.monotonic()
        first = pool.submit(real)
        cases = hostile(client, sides, a.hostile_host, command, a.jobs, a.every)
        print('hostile server in %.0f s' % (time.monotonic() - t0), flush=True)
        first.result()
    for side in sides:
        facts[side] += cases[side]
    for side in sides:
        with open(os.path.join(a.out, side + '.tsv'), 'w', encoding='utf-8', newline='\n') as f:
            f.writelines('\t'.join(fact) + '\n' for fact in facts[side])


# ── compare ──────────────────────────────────────────────────────────────────

def load(path):
    """{group: {name: value}}, in the order of the file."""
    groups = {}
    with open(path, encoding='utf-8') as f:
        for line in f:
            group, name, value = line.rstrip('\n').split('\t')
            groups.setdefault(group, {})[name] = value
    return groups


def load_expected(path, release):
    """The keys of this release: "<release> <group>/<name>  # why"."""
    keys = []
    with open(path, encoding='utf-8') as f:
        for n, line in enumerate(f, 1):
            if not line.strip() or line.startswith('#'):
                continue
            m = re.match(r'(r\d+) (.*?)\s+# *(\S.*)$', line)
            if not m:
                sys.exit('%s:%d: not "<release> <key>  # why"' % (path, n))
            if m.group(1) == release:
                keys.append((m.group(2), m.group(3)))
    return keys


def compare(old, new, expected):
    """The lines of the report: (OK, WARN or FAIL, text)."""
    lines = []

    def differs(key, text):
        for pattern, why in expected:
            if fnmatch.fnmatchcase(key, pattern):
                lines.append(('WARN', '%s (expected: %s)' % (text, why)))
                return
        lines.append(('FAIL', text))

    for group in dict.fromkeys([*old, *new]):
        was, now = old.get(group, {}), new.get(group, {})
        kept = 0
        for name, value in was.items():
            if name not in now:
                differs('%s/%s' % (group, name), '%s: %s is gone' % (group, name))
            elif now[name] == value or (group == 'hostile' and same(now[name], value)):
                kept += 1
            else:
                differs('%s/%s' % (group, name), '%s: %s: was %s, is %s' % (group, name, value, now[name]))
        added = [name for name in now if name not in was]
        text = '%s: %d %s' % (group, kept, 'kept' if group == 'exports' else 'the same')
        if added:
            text += ', %d new: %s' % (len(added), ', '.join(added[:6]) + (' and others' if len(added) > 6 else ''))
        lines.append(('OK' if kept else 'WARN', text))

    # The same as the old one is not enough where both do nothing.
    if not new.get('exports'):
        lines.append(('FAIL', 'exports: none found'))
    for mode in NEEDED:
        got = new.get(mode, {})
        if got.get('connect') != '0' or got.get('disconnect') != '0' or not got.get('pread total', '').endswith(', right'):
            lines.append(('FAIL', '%s: no whole session: connect %s, pread %s, disconnect %s' % (
                mode, got.get('connect'), got.get('pread total'), got.get('disconnect'))))
    for group, facts in new.items():
        for name, value in facts.items():
            if 'WRONG' in value:
                lines.append(('FAIL', '%s: %s: %s' % (group, name, value)))
            if 'ended with exit code' in value:
                lines.append(('FAIL', '%s: %s %s' % (group, name, value)))
    for name, value in new.get('hostile', {}).items():
        if value in BAD and old.get('hostile', {}).get(name) == value:
            lines.append(('WARN', 'hostile: %s: %s, as before' % (name, value)))
    if new.get('hostile', {}).get('none') != 'accepted':
        lines.append(('FAIL', 'hostile: the well-behaved server: %s' % new.get('hostile', {}).get('none')))
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='what', required=True)
    r = sub.add_parser('run')
    for name in ('client', 'old', 'new', 'names', 'out'):
        r.add_argument('--' + name, required=True)
    r.add_argument('--samba', nargs=4, required=True, metavar=('HOST', 'SHARE', 'USER', 'PASSWORD'))
    r.add_argument('--server')
    r.add_argument('--hostile-host', default='127.0.0.1')
    r.add_argument('--jobs', type=int, default=24)
    r.add_argument('--every', type=int, default=1, help='one case of the hostile server in so many, for an emulated CPU')
    c = sub.add_parser('compare')
    c.add_argument('old')
    c.add_argument('new')
    c.add_argument('expected')
    c.add_argument('--release', required=True)
    c.add_argument('--label', required=True)
    sub.add_parser('serve')
    a = ap.parse_args()
    if a.what == 'serve':
        serve()
    elif a.what == 'run':
        run(a)
    else:
        lines = compare(load(a.old), load(a.new), load_expected(a.expected, a.release))
        for result, text in lines:
            print('%-4s %s: %s' % (result, a.label, text))
        sys.exit(any(result == 'FAIL' for result, _ in lines))


if __name__ == '__main__':
    main()
