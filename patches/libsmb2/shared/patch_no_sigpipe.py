# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Do not raise SIGPIPE when the server has closed the connection.

writev() on such a connection raises SIGPIPE, which ends a process that
does not ignore it: any server can do that to an application by closing
while requests are being sent. The Dart VM ignores the signal, but an
application that embeds it may not.

Linux and Android send with MSG_NOSIGNAL, Apple's systems with
SO_NOSIGPIPE on the socket. The write still fails with EPIPE.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "smb2_socket_writev("))

p.replace(
    "lib/socket.c",
    "/* A QUIC socket reports the peer closing as ENOTCONN or EPIPE where TCP\n",
    "/* writev(), without the SIGPIPE when the server has closed the connection */\n"
    "static ssize_t\n"
    "smb2_socket_writev(t_socket fd, struct iovec *iov, int niov)\n"
    "{\n"
    "#if defined(__linux__) && defined(MSG_NOSIGNAL)\n"
    "        struct msghdr msg;\n"
    "\n"
    "        memset(&msg, 0, sizeof(msg));\n"
    "        msg.msg_iov = iov;\n"
    "        msg.msg_iovlen = niov;\n"
    "        return sendmsg(fd, &msg, MSG_NOSIGNAL);\n"
    "#else\n"
    "        return writev(fd, iov, niov);\n"
    "#endif\n"
    "}\n"
    "\n"
    "/* A QUIC socket reports the peer closing as ENOTCONN or EPIPE where TCP\n",
)
p.replace(
    "lib/socket.c",
    "                count = writev(smb2->fd, tmpiov, niov);\n",
    "                count = smb2_socket_writev(smb2->fd, tmpiov, niov);\n",
)
p.replace(
    "lib/socket.c",
    "static int\n"
    "set_tcp_sockopt(t_socket sockfd, int optname, int value)\n",
    "static void\n"
    "set_nosigpipe(t_socket fd _U_)\n"
    "{\n"
    "#ifdef SO_NOSIGPIPE\n"
    "        int const yes = 1;\n"
    "\n"
    "        setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, (const void*)&yes, sizeof yes);\n"
    "#endif\n"
    "}\n"
    "\n"
    "static int\n"
    "set_tcp_sockopt(t_socket sockfd, int optname, int value)\n",
)
p.replace(
    "lib/socket.c",
    "        set_nonblocking(fd);\n"
    "#ifdef HAVE_LIBQUIC\n",
    "        set_nosigpipe(fd);\n"
    "        set_nonblocking(fd);\n"
    "#ifdef HAVE_LIBQUIC\n",
)

p.done("Patched socket.c: a closed connection does not raise SIGPIPE")
