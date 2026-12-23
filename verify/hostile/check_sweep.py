#!/usr/bin/env python3
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
"""Runs every case of hostile_cases.py against a harness and compares each
outcome with the one expected.tsv records for it.

    check_sweep.py <harness> <out_dir> [--jobs 4] [--timeout 2] [--strict] [--update]
    check_sweep.py --results <out_dir> [--strict] [--update]

The second form reads the results.tsv of an earlier run_cases.py run
instead of running the cases. Build the harness with build_asan.sh;
<out_dir> is outside the repository.

expected.tsv has one line per case: the case, its outcome, and for a case
that ends badly (MEMORY, CRASH, unbounded, leak) the reason it is known
to. It fails when:
  - a case that ended well (accepted, clean-error, timeout, not-reached)
    now ends badly, or a known-bad case ends badly in another way;
  - a case not in expected.tsv ends badly;
  - a known-bad case has no reason;
  - a case of expected.tsv was not run.
Every other change is reported, with the line expected.tsv would get, and
fails only with --strict: a known-bad case that now ends well, a case
accepted that is now refused or the reverse, a case that is now reached
or no longer, a case added.

timeout and clean-error count as one outcome (an error returned): which
of the two a case gets depends on whether the error came before the
library's timeout, and a few cases (a reply cut short, a server that
closes late) land either side of it from one run to the next or under
--jobs. Their flips are counted, not reported one by one, and never fail.

--update rewrites expected.tsv with the outcomes of this run, keeping the
reasons of the cases that are still known-bad; a new bad case gets an
empty reason to fill in by hand.
"""
import argparse
import csv
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXPECTED = os.path.join(HERE, 'expected.tsv')
BAD = {'MEMORY', 'CRASH', 'unbounded', 'leak'}
ERROR = {'timeout', 'clean-error'}
HEADER = '''\
# The outcome of every case of hostile_cases.py against the ASan + UBSan
# harness of build_asan.sh, checked by check_sweep.py (regenerate with
# --update). A case that ends badly has the reason it is known to.
# case\toutcome\treason
'''


def load_expected(path):
    exp = {}
    for line in open(path, encoding='utf-8'):
        if not line.strip() or line.startswith('#'):
            continue
        f = line.rstrip('\n').split('\t')
        exp[f[0]] = (f[1], f[2] if len(f) > 2 else '')
    return exp


def same(a, b):
    return a == b or (a in ERROR and b in ERROR)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('harness', nargs='?')
    ap.add_argument('out', nargs='?')
    ap.add_argument('--results', help='the out_dir of an earlier run_cases.py run')
    ap.add_argument('--jobs', type=int, default=4)
    ap.add_argument('--timeout', type=int, default=2)
    ap.add_argument('--expected', default=EXPECTED)
    ap.add_argument('--strict', action='store_true')
    ap.add_argument('--update', action='store_true')
    a = ap.parse_args()
    if a.results:
        out = a.results
    elif a.harness and a.out:
        out = a.out
        subprocess.run([sys.executable, os.path.join(HERE, 'run_cases.py'), a.harness, out,
                        '--jobs', str(a.jobs), '--timeout', str(a.timeout)],
                       stdout=subprocess.DEVNULL, check=True)
    else:
        ap.error('give <harness> <out_dir>, or --results <out_dir>')
    got = {}
    order = []
    for r in csv.reader(open(os.path.join(out, 'results.tsv'), encoding='utf-8'),
                        delimiter='\t', quoting=csv.QUOTE_NONE):
        if len(r) > 2:
            got[r[0]] = r[2]
            order.append(r[0])
    exp = load_expected(a.expected) if os.path.exists(a.expected) else {}

    if a.update:
        with open(a.expected, 'w', encoding='utf-8') as f:
            f.write(HEADER)
            for c in order:
                reason = exp.get(c, ('', ''))[1] if got[c] in BAD else ''
                f.write('\t'.join([c, got[c]] + ([reason] if got[c] in BAD else [])) + '\n')
        print('wrote %s: %d cases' % (a.expected, len(order)))
        return

    failed, changed, flips = [], [], 0
    for c, (outcome, reason) in exp.items():
        if outcome in BAD and not reason:
            failed.append('%s: known %s with no reason in expected.tsv' % (c, outcome))
    for c in order:
        now = got[c]
        if c not in exp:
            (failed if now in BAD else changed).append('%s: new case, %s' % (c, now))
            continue
        was = exp[c][0]
        if now == was:
            continue
        if same(now, was):
            flips += 1
            continue
        line = '%s: %s -> %s' % (c, was, now)
        if now in BAD:
            failed.append(line + (' (known: %s)' % exp[c][1] if was in BAD else ''))
        else:
            changed.append(line + (' (was known: %s)' % exp[c][1] if was in BAD else ''))
    for c in exp:
        if c not in got:
            failed.append('%s: not run (gone from hostile_cases.py?)' % c)

    tally = {}
    for c in order:
        tally[got[c]] = tally.get(got[c], 0) + 1
    known = sum(1 for c in order if got[c] in BAD and c in exp and exp[c][0] == got[c])
    print('TOTAL %d: %s' % (len(order), ', '.join('%s %d' % kv for kv in sorted(tally.items()))))
    print('%d known-bad as expected, %d timeout/clean-error flips tolerated' % (known, flips))
    for line in failed:
        print('FAIL    ' + line)
    for line in changed:
        print('CHANGED ' + line)
    if changed:
        print('expected.tsv lines for the changed cases (or run with --update):')
        for line in changed:
            c = line.split(':')[0]
            if c in got:
                print('    %s\t%s' % (c, got[c]))
    if failed or (a.strict and changed):
        sys.exit(1)


if __name__ == '__main__':
    main()
