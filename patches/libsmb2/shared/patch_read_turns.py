# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""When smb2_service() reads from the socket, and for how long.

It returns while the replies keep coming.

smb2_read_from_socket() reads until the socket is empty. A server that fills
it as fast as it is read, with several large reads in flight, never lets it
become so: smb2_service() did not return before the last of them, and the
event loop around it saw neither its other descriptors nor its timers. It now
returns between two replies once it has read 1 MiB; what is left makes the
next poll() return at once. Not when the connection has ended, closed or
reset: what it left is read to the end.

It wakes less often. A large reply comes in packets of 1448 bytes, and each of
them woke the event loop: some 700 times for a MiB on Wi-Fi, most of what a
read cost in CPU. While a large reply is on its way SO_RCVLOWAT now asks for
what it still misses, 64 KiB at most. A wait for more than one byte must not
hide a slow link: once a second the bytes that wait are counted. More than
before are a sign of life for the timeouts, and as many as before put the wait
back to one byte; smb2_timeout_pdus() does it, before it looks at the deadlines
(patch_timeout_progress.py). Windows has no SO_RCVLOWAT, and a system that refuses it goes
on as before.

It asks the system less often. A short reply took a read for each of its parts,
and one more to find the socket empty. Each read now takes up to 4 KiB past what
it was asked for, which serve the next ones, and a read that did not fill its
buffers is known to have left the socket empty.

Touches:
  include/libsmb2-private.h  — the bytes read ahead, the threshold
  lib/socket.c               — smb2_readv_from_socket(), smb2_read_from_socket(),
                               smb2_service_fd()

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "SMB2_READ_TURN"))

p.replace(
    "lib/socket.c",
    "smb2_read_from_socket(struct smb2_context *smb2)\n"
    "{\n"
    "        int count;\n",
    "smb2_read_from_socket(struct smb2_context *smb2, size_t most)\n"
    "{\n"
    "        size_t turn = 0;\n"
    "        int count;\n"
    "\n"
    "        smb2->rbuf_dry = smb2->rbuf_off = 0;\n",
)
p.replace(
    "lib/socket.c",
    "                count = smb2_read_data(smb2, smb2_readv_from_socket);\n"
    "                if (count == -EAGAIN) {\n"
    "                        return 0;\n"
    "                }\n"
    "                if (count) {\n"
    "                        return count;\n"
    "                }\n",
    "                count = smb2_read_data(smb2, smb2_readv_from_socket);\n"
    "                if (count == -EAGAIN) {\n"
    "                        smb2_set_rcvlowat(smb2);\n"
    "                        return 0;\n"
    "                }\n"
    "                if (count) {\n"
    "                        return count;\n"
    "                }\n"
    "                /* Between two PDUs: the rest is still in the socket. */\n"
    "                turn += smb2->spl;\n"
    "                if (most > 0 && turn >= most && smb2->in.num_done == 0 &&\n"
    "                    SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        if (smb2->rbuf_pos == smb2->rbuf_len) {\n"
    "                                smb2_set_rcvlowat(smb2);\n"
    "                                return 0;\n"
    "                        }\n"
    "                        /* No poll() tells of what is in rbuf: go on to\n"
    "                         * the end of it, taking no more */\n"
    "                        smb2->rbuf_off = 1;\n"
    "                }\n",
)
# RDMA: no poll() tells of what is left there.
p.replace(
    "lib/socket.c",
    "                        goto out;\n"
    "                }\n"
    "                if (smb2_read_from_socket(smb2) != 0) {\n",
    "                        goto out;\n"
    "                }\n"
    "                if (smb2_read_from_socket(smb2, 0) != 0) {\n",
)
# The server has closed or reset: all that is left is read now, or lost. A
# callback may close the connection, and connect again: the error is not that
# of the new one.
p.replace(
    "lib/socket.c",
    "                /* Replies that arrived before the error, as for POLLHUP */\n"
    "                if (revents & POLLIN && SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        if (smb2_read_from_socket(smb2) != 0) {\n",
    "                /* Replies that arrived before the error, as for POLLHUP */\n"
    "                if (revents & POLLIN && SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        if (smb2_read_from_socket(smb2, 0) != 0 ||\n"
    "                            !SMB2_VALID_SOCKET(smb2->fd)) {\n",
)
p.replace(
    "lib/socket.c",
    "                if (revents & POLLIN && SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        if (smb2_read_from_socket(smb2) != 0) {\n",
    "                if (revents & POLLIN && SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        if (smb2_read_from_socket(smb2, 0) != 0) {\n",
)
p.replace(
    "lib/socket.c",
    "        if (revents & POLLIN) {\n"
    "                if (smb2_read_from_socket(smb2) != 0) {\n",
    "        if (revents & POLLIN) {\n"
    "/* How much one call reads before it lets the event loop have its turn. */\n"
    "#define SMB2_READ_TURN (1024 * 1024)\n"
    "                if (smb2_read_from_socket(smb2, SMB2_READ_TURN) != 0) {\n",
)

# ── fewer wakeups, and fewer reads ──────────────────────────────────────────
p.replace(
    "include/libsmb2-private.h",
    "struct smb2_context {\n"
    "\n"
    "        t_socket fd;\n",
    "/* What one read takes past the bytes asked for: see smb2_readv_from_socket() */\n"
    "#define SMB2_RBUF_SIZE 4096\n"
    "\n"
    "struct smb2_context {\n"
    "\n"
    "        t_socket fd;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        uint8_t header[SMB2_HEADER_SIZE];\n"
    "        struct smb2_header hdr;\n",
    "        uint8_t header[SMB2_HEADER_SIZE];\n"
    "        struct smb2_header hdr;\n"
    "        /* Bytes read from the socket past the vectors asked for, which are\n"
    "         * the start of the next frame; rbuf_dry: the last read found less\n"
    "         * than it had room for, so the socket is empty */\n"
    "        size_t rbuf_pos, rbuf_len;\n"
    "        int rbuf_dry;\n"
    "        int rcvlowat;           /* SO_RCVLOWAT set on the socket, 0 unset */\n"
    "        int no_rcvlowat;        /* the system refused it */\n"
    "        int rbuf_off;           /* take nothing past the vectors */\n"
    "        time_t lowat_tick;      /* when smb2_rcvlowat_tick() last looked */\n"
    "        int lowat_seen;         /* the bytes it found waiting */\n"
    "        uint8_t rbuf[SMB2_RBUF_SIZE];\n",
)
p.replace(
    "lib/socket.c",
    "static ssize_t smb2_readv_from_socket(struct smb2_context *smb2,\n"
    "                                      const struct iovec *iov, int iovcnt)\n"
    "{\n"
    "        ssize_t rc;\n"
    "\n"
    "#ifdef HAVE_LIBRDMACM\n"
    "        if (smb2->rdma) {\n"
    "                return smb2_rdma_readv(smb2, iov, iovcnt);\n"
    "        }\n"
    "#endif\n"
    "        rc = readv(smb2->fd, (struct iovec*) iov, iovcnt);\n"
    "        return rc;\n"
    "}\n"
    "\n",
    "static ssize_t smb2_readv_from_socket(struct smb2_context *smb2,\n"
    "                                      const struct iovec *iov, int iovcnt)\n"
    "{\n"
    "        struct iovec v[SMB2_MAX_VECTORS + 1];\n"
    "        size_t want = 0;\n"
    "        ssize_t rc;\n"
    "        int i;\n"
    "\n"
    "#ifdef HAVE_LIBRDMACM\n"
    "        if (smb2->rdma) {\n"
    "                return smb2_rdma_readv(smb2, iov, iovcnt);\n"
    "        }\n"
    "#endif\n"
    "        if (smb2->rbuf_pos < smb2->rbuf_len) {\n"
    "                size_t got = 0;\n"
    "\n"
    "                for (i = 0; i < iovcnt && smb2->rbuf_pos < smb2->rbuf_len; i++) {\n"
    "                        size_t n = smb2->rbuf_len - smb2->rbuf_pos;\n"
    "\n"
    "                        if (n > (size_t)iov[i].iov_len) {\n"
    "                                n = iov[i].iov_len;\n"
    "                        }\n"
    "                        memcpy(iov[i].iov_base, smb2->rbuf + smb2->rbuf_pos, n);\n"
    "                        smb2->rbuf_pos += n;\n"
    "                        got += n;\n"
    "                }\n"
    "                return got;\n"
    "        }\n"
    "        if (smb2->rbuf_dry) {\n"
    "                /* What came meanwhile is told by the next poll() */\n"
    "                smb2->rbuf_dry = 0;\n"
    "#if defined(_WIN32) || defined(_XBOX)\n"
    "                WSASetLastError(WSAEWOULDBLOCK);\n"
    "#else\n"
    "                errno = EAGAIN;\n"
    "#endif\n"
    "                return -1;\n"
    "        }\n"
    "        for (i = 0; i < iovcnt; i++) {\n"
    "                v[i] = iov[i];\n"
    "                want += iov[i].iov_len;\n"
    "        }\n"
    "        v[i].iov_base = (void *)smb2->rbuf;\n"
    "        v[i].iov_len = sizeof(smb2->rbuf);\n"
    "        rc = readv(smb2->fd, v, iovcnt + !smb2->rbuf_off);\n"
    "        if (rc <= 0) {\n"
    "                return rc;\n"
    "        }\n"
    "        smb2->rbuf_dry = (size_t)rc < want +\n"
    "                (smb2->rbuf_off ? 0 : sizeof(smb2->rbuf));\n"
    "        if ((size_t)rc > want) {\n"
    "                smb2->rbuf_pos = 0;\n"
    "                smb2->rbuf_len = rc - want;\n"
    "                rc = want;\n"
    "        }\n"
    "        return rc;\n"
    "}\n"
    "\n"
    "/* The most to wait for before a wakeup, in the middle of a large reply */\n"
    "#define SMB2_RCVLOWAT 65536\n"
    "\n"
    "/*\n"
    " * Before a wait: do not wake for each packet of a large reply, but for what\n"
    " * it still misses, up to SMB2_RCVLOWAT. Never for more than it misses, so its\n"
    " * last byte always wakes, nor for more than a quarter of the receive buffer,\n"
    " * which holds less data than its size. The peer closing always wakes.\n"
    " */\n"
    "static void\n"
    "smb2_set_rcvlowat(struct smb2_context *smb2)\n"
    "{\n"
    "#if defined(SO_RCVLOWAT) && !defined(_WIN32) && !defined(_XBOX)\n"
    "        size_t left = smb2->in.num_done ?\n"
    "                smb2->in.total_size - smb2->in.num_done : 0;\n"
    "        int low = 1, buf = 0;\n"
    "        socklen_t len = sizeof(buf);\n"
    "\n"
    "        if (smb2->no_rcvlowat || !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return;\n"
    "        }\n"
    "        if (left >= 8192) {\n"
    "                low = left > SMB2_RCVLOWAT ? SMB2_RCVLOWAT : (int)left;\n"
    "                if (low != smb2->rcvlowat &&\n"
    "                    getsockopt(smb2->fd, SOL_SOCKET, SO_RCVBUF, &buf, &len) == 0 &&\n"
    "                    low > buf / 4) {\n"
    "                        low = buf / 4;\n"
    "                }\n"
    "        }\n"
    "        if (low == (smb2->rcvlowat ? smb2->rcvlowat : 1)) {\n"
    "                return;\n"
    "        }\n"
    "        if (setsockopt(smb2->fd, SOL_SOCKET, SO_RCVLOWAT, &low, sizeof(low)) != 0) {\n"
    "                smb2->no_rcvlowat = 1;\n"
    "                return;\n"
    "        }\n"
    "        smb2->rcvlowat = low;\n"
    "#endif\n"
    "}\n"
    "\n"
    "/*\n"
    " * Once a second at most, while a wait is for more than one byte: what has\n"
    " * come since and woke nobody is a sign of life for the timeouts, as each\n"
    " * packet was. When bytes wait and no more came in that second, the wait goes\n"
    " * back to one byte: a receive buffer full below the threshold (a small MSS\n"
    " * on Linux before 5.7) would otherwise never wake.\n"
    " */\n"
    "void\n"
    "smb2_rcvlowat_tick(struct smb2_context *smb2, time_t t)\n"
    "{\n"
    "#if defined(SO_RCVLOWAT) && !defined(_WIN32) && !defined(_XBOX)\n"
    "        int n = 0, one = 1;\n"
    "\n"
    "        if (smb2->rcvlowat <= 1 || smb2->lowat_tick == t ||\n"
    "            !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return;\n"
    "        }\n"
    "        smb2->lowat_tick = t;\n"
    "        if (ioctl(smb2->fd, FIONREAD, &n) != 0) {\n"
    "                return;\n"
    "        }\n"
    "        if (n > 0 && n == smb2->lowat_seen) {\n"
    "                if (setsockopt(smb2->fd, SOL_SOCKET, SO_RCVLOWAT, &one,\n"
    "                               sizeof(one)) == 0) {\n"
    "                        smb2->rcvlowat = 1;\n"
    "                }\n"
    "        } else if (n > 0) {\n"
    "                smb2->last_io = t;\n"
    "        }\n"
    "        smb2->lowat_seen = n;\n"
    "#endif\n"
    "}\n"
    "\n",
)
p.replace(
    "lib/socket.c",
    "        if (smb2->timeout) {\n"
    "                smb2_timeout_pdus(smb2);\n"
    "        }\n"
    "        return ret;\n",
    "        if (smb2->timeout) {\n"
    "                smb2_timeout_pdus(smb2);\n"
    "        } else {\n"
    "                smb2_rcvlowat_tick(smb2, time(NULL));\n"
    "        }\n"
    "        return ret;\n",
)
# A new connection: nothing of the one before is left. Set ahead of its fd, as
# patch_timeout_progress.py edits the lines after that.
p.replace(
    "lib/socket.c",
    "        if (!SMB2_VALID_SOCKET(smb2->fd) && revents & POLLOUT) {\n"
    "                int err = 0;\n"
    "                socklen_t err_size = sizeof(err);\n",
    "        if (!SMB2_VALID_SOCKET(smb2->fd) && revents & POLLOUT) {\n"
    "                int err = 0;\n"
    "                socklen_t err_size = sizeof(err);\n"
    "\n"
    "                smb2->rbuf_pos = smb2->rbuf_len = 0;\n"
    "                smb2->rbuf_dry = smb2->rcvlowat = 0;\n"
    "                smb2->lowat_tick = 0;\n"
    "                smb2->lowat_seen = 0;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "int smb2_read_from_buf(struct smb2_context *smb2);\n",
    "void smb2_rcvlowat_tick(struct smb2_context *smb2, time_t t);\n"
    "int smb2_read_from_buf(struct smb2_context *smb2);\n",
)

p.done("Patched socket.c: smb2_service() returns while the replies keep coming, "
       "and wakes less often for a large one")
