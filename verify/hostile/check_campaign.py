#!/usr/bin/env python3
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
"""Fails when a fuzz_campaign.py run found something not already known.

    check_campaign.py <out_dir of fuzz_campaign.py>

Known: a leak whose every block was allocated by one of the upstream
decoders of KNOWN_LEAKS, the ones expected.tsv gives as the reason of its
known-bad cases. Anything else (another leak, an ASan or UBSan report, a
crash, a client still running at the wall clock) fails, with the
iteration to replay it.
"""
import json
import os
import re
import sys

KNOWN_LEAKS = {'smb2_process_query_info_variable', 'smb2_process_ioctl_variable'}


def known(out, f):
    if f['outcome'] != 'MEMORY' or 'LeakSanitizer' not in f['summary']:
        return False
    log = open(os.path.join(out, 'findings', '%05d-%s.log' % (f['iter'], f['outcome'])),
               encoding='utf-8', errors='replace').read()
    if re.search(r'AddressSanitizer: (?!\d+ byte)|runtime error:', log):
        return False
    leaks = re.findall(r'leak of \d+ byte\(s\) in \d+ object\(s\) allocated from:\n'
                       r'((?:\s+#\d+ [^\n]*\n)+)', log)
    for stack in leaks:
        frames = re.findall(r'#\d+ 0x[0-9a-f]+ in (\w+)', stack)
        if not KNOWN_LEAKS & set(frames):
            return False
    return bool(leaks)


def main():
    out = sys.argv[1]
    c = json.load(open(os.path.join(out, 'campaign.json')))
    print('%d iterations from %d, seed %s: %s' % (c['iters'], c['start'], c['seed'], c['tally']))
    new = 0
    for f in c['findings']:
        k = known(out, f)
        new += not k
        print('%s iteration %d %s ops=%s ver=0x%04x: %s'
              % ('known' if k else 'NEW  ', f['iter'], f['outcome'], f['ops'], f['ver'],
                 f['summary']))
    sys.exit(1 if new else 0)


if __name__ == '__main__':
    main()
