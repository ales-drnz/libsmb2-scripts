#!/usr/bin/env python3
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
"""Checks what verify/compare/compare_release.py takes for a loss, and the
server it gives each case.

    python3 verify/tests/compare_test.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'verify', 'compare'))
sys.dont_write_bytecode = True
import compare_release as cr  # noqa: E402


# An SMB2 NEGOTIATE for 2.1: 64 bytes of header, 36 of body, the dialect.
NEGOTIATE = (bytes.fromhex('00000066') + b'\xfeSMB' + bytes([64, 0]) + bytes(58)
             + bytes([36, 0, 1, 0, 1, 0]) + bytes(30) + bytes.fromhex('1002'))


def facts(**changes):
    """What a library that works gives, as load() returns it."""
    session = {'connect': '0', 'pread total': '3145735, right', 'stat missing': 'error -2, status 0xc0000034',
               'disconnect': '0'}
    out = {'exports': {'smb2_open': 'there', 'smb2_batch': 'there'},
           'SMB 3.1.1, signed': dict(session), 'SMB 3.1.1, sealed': dict(session),
           'hostile': {'none': 'accepted', 'slow': 'timeout', 'endless': 'no return'}}
    for key, value in changes.items():
        group, name = {'signed': ('SMB 3.1.1, signed', None)}.get(key, (key, None))
        for name, v in value.items():
            if v is None:
                del out[group][name]
            else:
                out[group][name] = v
    return out


def results(old, new, expected=()):
    return [(r, t) for r, t in cr.compare(old, new, list(expected)) if r != 'OK']


class Compare(unittest.TestCase):
    def fails(self, new, part, old=None):
        got = results(old or facts(), new)
        self.assertTrue(any(r == 'FAIL' and part in t for r, t in got), got)

    def test_the_same(self):
        self.assertEqual(results(facts(), facts()), [('WARN', 'hostile: endless: no return, as before')])

    def test_a_function_is_gone(self):
        self.fails(facts(exports={'smb2_batch': None}), 'smb2_batch is gone')

    def test_a_new_function_is_no_loss(self):
        got = cr.compare(facts(), facts(exports={'smb2_new': 'there'}), [])
        self.assertIn(('OK', 'exports: 2 kept, 1 new: smb2_new'), got)
        self.assertFalse([t for r, t in got if r == 'FAIL'])

    def test_another_status(self):
        self.fails(facts(signed={'stat missing': 'error -5, status 0xc0000001'}),
                   'SMB 3.1.1, signed: stat missing: was error -2, status 0xc0000034, is error -5')

    def test_a_call_it_did_not_get_to(self):
        self.fails(facts(signed={'stat missing': None}), 'stat missing is gone')

    def test_hostile(self):
        self.fails(facts(hostile={'slow': 'accepted'}), 'slow: was timeout, is accepted')
        self.fails(facts(hostile={'slow': 'crash'}), 'slow: was timeout, is crash')
        # Which of the two depends on the machine.
        self.assertEqual(results(facts(), facts(hostile={'slow': 'clean error'})), results(facts(), facts()))

    def test_both_do_nothing(self):
        dead = facts(signed={'connect': 'error -111, status 0x00000000', 'disconnect': None, 'pread total': None})
        self.fails(dead, 'no whole session', old=dead)
        dead = facts(hostile={'none': 'clean error'})
        self.fails(dead, 'the well-behaved server', old=dead)
        self.fails(facts(exports={'smb2_open': None, 'smb2_batch': None}), 'exports: none found',
                   old=facts(exports={'smb2_open': None, 'smb2_batch': None}))

    def test_wrong_bytes_on_both(self):
        bad = facts(signed={'pread total': '3145735, WRONG'})
        self.fails(bad, 'WRONG', old=bad)

    def test_a_client_that_crashed_on_both(self):
        bad = facts()
        bad['samba'] = {'smb_compare': 'ended with exit code -11'}
        self.fails(bad, 'exit code -11', old=bad)

    def test_expected_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'expected.txt')
            with open(path, 'w', encoding='utf-8') as f:
                f.write('# r25 hostile/no  # a comment\nr25 hostile/sl*  # it waits\nr24 SMB 3.1.1, signed/*  # an old one\n')
            r25, r24 = cr.load_expected(path, 'r25'), cr.load_expected(path, 'r24')
        self.assertEqual(r25, [('hostile/sl*', 'it waits')])
        self.assertEqual(r24, [('SMB 3.1.1, signed/*', 'an old one')])
        new = facts(hostile={'slow': 'accepted'})
        self.assertIn(('WARN', 'hostile: slow: was timeout, is accepted (expected: it waits)'), results(facts(), new, r25))
        self.assertTrue(any(r == 'FAIL' for r, _ in results(facts(), new, r24)))

    def test_the_file_of_the_repository(self):
        with open(os.path.join(ROOT, 'verify', 'compare', 'expected_changes.txt'), encoding='utf-8') as f:
            self.assertTrue(f.read())
        cr.load_expected(os.path.join(ROOT, 'verify', 'compare', 'expected_changes.txt'), 'r1')


class RunCase(unittest.TestCase):
    CASE = dict(name='x', port=1, ops='e', ver=0, anon=False, wall=0)

    def outcome(self, code, hit=True):
        class Server:
            def hit_since(self, *_):
                return hit
        return cr.run_case([sys.executable, '-c', code], 'lib', '127.0.0.1', Server(), self.CASE, wait=0)

    def test_outcomes(self):
        # In one write, as a pipe may give them: the second line is not lost.
        self.assertEqual(self.outcome("print('ready\\nconnect: -5 no')"), 'clean error')
        self.assertEqual(self.outcome("print('ready\\n  2 shares')"), 'accepted')
        self.assertEqual(self.outcome("print('ready')", hit=False), 'not reached')
        self.assertEqual(self.outcome("print('ready\\npread: OVERRUN, 9 bytes for 1'); exit(3)"), 'overrun')
        self.assertEqual(self.outcome("import os; print('ready', flush=True); os.abort()"), 'crash')
        self.assertEqual(self.outcome("import time; print('ready', flush=True); time.sleep(2); print('echo: -5 no')"), 'timeout')

    def test_a_client_that_does_not_start(self):
        with self.assertRaisesRegex(cr.NotStarted, 'no such library'):
            self.outcome("import sys; sys.exit('no such library')")


class Serve(unittest.TestCase):
    def test_a_hit_names_its_case(self):
        import socket
        server = cr.Server([sys.executable, '-B', os.path.join(ROOT, 'verify', 'compare', 'compare_release.py')])
        try:
            self.assertEqual(server.cases[0]['name'], 'none')
            self.assertGreater(len(server.cases), 900)
            self.assertFalse(server.hit_since('none', 1))
            with socket.create_connection(('127.0.0.1', server.cases[0]['port'])) as s:
                s.sendall(NEGOTIATE)
                s.recv(1)
            self.assertTrue(server.hit_since('none', 1))
            self.assertFalse(server.hit_since(server.cases[1]['name'], 1))
        finally:
            server.stop()

    @unittest.skipUnless(shutil.which('cc') and os.path.exists(os.path.join(ROOT, 'sources/libsmb2-src/include')),
                         'needs a C compiler and ./build sources')
    def test_the_client_compiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-I' + os.path.join(ROOT, 'sources/libsmb2-src/include'),
                            os.path.join(ROOT, 'verify/compare/smb_compare.c'), '-o', tmp + '/c', '-ldl'], check=True)


if __name__ == '__main__':
    unittest.main()
