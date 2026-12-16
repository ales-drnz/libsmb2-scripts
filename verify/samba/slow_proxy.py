#!/usr/bin/env python3
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.
"""A TCP proxy that slows every reply of an SMB2 server down, for
interrupt_test.c: each server frame goes out in two halves, --half-ms
apart, so a call interrupted halfway through its wait has read half of
its reply. Requests go through at once; with --log, one line per request
("C>S <command> mid=<message id> frame=<n>", the requests of one compound
under one n), flushed as it passes.

    slow_proxy.py --listen 3446 --upstream 127.0.0.1:3445 --half-ms 300 \
        [--log requests.txt]

Prints "listening on 127.0.0.1:<port>" once it accepts.
"""
import argparse
import socket
import struct
import threading
import time

CMD = ['NEGOTIATE', 'SESSION_SETUP', 'LOGOFF', 'TREE_CONNECT', 'TREE_DISCONNECT',
       'CREATE', 'CLOSE', 'FLUSH', 'READ', 'WRITE', 'LOCK', 'IOCTL', 'CANCEL',
       'ECHO', 'QUERY_DIRECTORY', 'CHANGE_NOTIFY', 'QUERY_INFO', 'SET_INFO',
       'OPLOCK_BREAK']


def frames(sock):
    """The NetBIOS frames of sock, whole, until it closes."""
    buf = b''
    while True:
        d = sock.recv(1 << 20)
        if not d:
            return
        buf += d
        while len(buf) >= 4:
            ln = struct.unpack('>I', buf[:4])[0] & 0xffffff
            if len(buf) < 4 + ln:
                break
            yield buf[:4 + ln]
            buf = buf[4 + ln:]


def commands(frame):
    """(command, message id) of each request of a plain frame: none for a
    sealed one, whose headers are encrypted."""
    out = []
    off = 4
    while off + 64 <= len(frame) and frame[off:off + 4] == b'\xfeSMB':
        cmd, = struct.unpack_from('<H', frame, off + 12)
        nxt, mid = struct.unpack_from('<IQ', frame, off + 20)
        out.append((CMD[cmd] if cmd < len(CMD) else str(cmd), mid))
        if nxt == 0:
            break
        off += nxt
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--listen', type=int, default=0)
    ap.add_argument('--upstream', required=True)
    ap.add_argument('--half-ms', type=int, default=300)
    ap.add_argument('--log')
    a = ap.parse_args()
    host, port = a.upstream.rsplit(':', 1)
    upstream = (host, int(port))
    log = open(a.log, 'a', buffering=1) if a.log else None
    lock = threading.Lock()
    nframe = [0]

    def to_server(c, s):
        try:
            for f in frames(c):
                s.sendall(f)
                if log:
                    with lock:
                        nframe[0] += 1
                        for cmd, mid in commands(f):
                            log.write('C>S %s mid=%d frame=%d\n' % (cmd, mid, nframe[0]))
        except OSError:
            pass
        finally:
            for x in (c, s):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def to_client(c, s):
        try:
            for f in frames(s):
                half = len(f) // 2
                c.sendall(f[:half])
                time.sleep(a.half_ms / 1000)
                c.sendall(f[half:])
        except OSError:
            pass
        finally:
            for x in (c, s):
                try:
                    x.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    lsock = socket.socket()
    lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    lsock.bind(('127.0.0.1', a.listen))
    lsock.listen(8)
    print('listening on 127.0.0.1:%d' % lsock.getsockname()[1], flush=True)
    while True:
        c, _ = lsock.accept()
        s = socket.create_connection(upstream)
        for x in (c, s):
            x.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        threading.Thread(target=to_server, args=(c, s), daemon=True).start()
        threading.Thread(target=to_client, args=(c, s), daemon=True).start()


if __name__ == '__main__':
    main()
