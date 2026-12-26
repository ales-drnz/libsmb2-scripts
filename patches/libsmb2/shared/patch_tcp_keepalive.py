# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Turn on TCP keepalive, with short times, on the client's socket.

A connection whose peer is gone without a FIN or a RST stays open on
the client: the server was switched off, the network changed under a
phone, or a NAT forgot the mapping. Nothing is sent while the
connection is idle, so nothing notices. The next call writes its
request into the dead connection and waits for its timeout, which is
the whole timeout when one is set.

The client's socket now has SO_KEEPALIVE, with the first probe after
60 seconds without traffic, then one every 10 seconds, and the
connection given up after 3 probes without an answer. A dead peer is
found about 90 seconds after the last traffic, and the next call fails
at once rather than at the end of its timeout. An idle connection that
is alive costs one empty segment a minute each way, which also keeps a
NAT mapping from expiring.

The times are set where the system has the option: TCP_KEEPIDLE (or
TCP_KEEPALIVE on Apple systems), TCP_KEEPINTVL and TCP_KEEPCNT. Where it
has none of them, SO_KEEPALIVE is on with the system's own times. The
QUIC socket is left alone, as for TCP_NODELAY.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "set_keepalive(t_socket fd)"))

p.replace(
    "lib/socket.c",
    "static int\n"
    "connect_async_ai(struct smb2_context *smb2, const struct addrinfo *ai,\n"
    "                 t_socket *fd_out)\n",
    "/*\n"
    " * TCP keepalive with short times: a peer gone without a FIN or a RST\n"
    " * is found about 90 seconds after the last traffic, and the next call\n"
    " * fails at once rather than at the end of its timeout. Where the\n"
    " * system cannot set the times, its own apply.\n"
    " */\n"
    "static void\n"
    "set_keepalive(t_socket fd)\n"
    "{\n"
    "#ifdef SO_KEEPALIVE\n"
    "        int const on = 1;\n"
    "\n"
    "        if (setsockopt(fd, SOL_SOCKET, SO_KEEPALIVE, (const void *)&on,\n"
    "                       sizeof(on)) != 0) {\n"
    "                return;\n"
    "        }\n"
    "#if defined(TCP_KEEPIDLE)\n"
    "        set_tcp_sockopt(fd, TCP_KEEPIDLE, 60);\n"
    "#elif defined(TCP_KEEPALIVE)\n"
    "        set_tcp_sockopt(fd, TCP_KEEPALIVE, 60);\n"
    "#endif\n"
    "#ifdef TCP_KEEPINTVL\n"
    "        set_tcp_sockopt(fd, TCP_KEEPINTVL, 10);\n"
    "#endif\n"
    "#ifdef TCP_KEEPCNT\n"
    "        set_tcp_sockopt(fd, TCP_KEEPCNT, 3);\n"
    "#endif\n"
    "#else\n"
    "        (void)fd;\n"
    "#endif\n"
    "}\n"
    "\n"
    "static int\n"
    "connect_async_ai(struct smb2_context *smb2, const struct addrinfo *ai,\n"
    "                 t_socket *fd_out)\n",
)

p.replace(
    "lib/socket.c",
    "        set_nonblocking(fd);\n"
    "        set_nosigpipe(fd);\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        if (!smb2->quic)\n"
    "#endif\n"
    "        set_tcp_sockopt(fd, TCP_NODELAY, 1);\n"
    "#if 0 == CONFIGURE_OPTION_TCP_LINGER\n"
    "        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, (const void*)&yes, sizeof yes);\n",
    "        set_nonblocking(fd);\n"
    "        set_nosigpipe(fd);\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        if (!smb2->quic)\n"
    "#endif\n"
    "        set_tcp_sockopt(fd, TCP_NODELAY, 1);\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        if (!smb2->quic)\n"
    "#endif\n"
    "        set_keepalive(fd);\n"
    "#if 0 == CONFIGURE_OPTION_TCP_LINGER\n"
    "        setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, (const void*)&yes, sizeof yes);\n",
)

p.done("Patched: TCP keepalive with short times on the client's socket (socket.c)")
