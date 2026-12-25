# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""On Windows, a write to a full socket waits instead of failing.

writev() is WSASend() there, which leaves errno alone: its error is that of
WSAGetLastError(), as smb2_read_data() knows. smb2_write_to_socket() looked
at errno, took the WSAEWOULDBLOCK of a socket whose buffer was full for a
failure ("Error when writing to socket :0") and gave the connection up. An
upload with several writes in flight met it on a server that was slow to
take them. The other systems keep errno.

Touches:
  lib/socket.c  — smb2_write_to_socket()

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "write_err == WSAEWOULDBLOCK"))

p.replace(
    "lib/socket.c",
    "                        if (errno == EAGAIN || errno == EWOULDBLOCK) {\n"
    "                                return 0;\n"
    "                        }\n"
    "                        if (smb2_peer_closed(errno)) {\n",
    "#if defined(_WIN32) || defined(_XBOX)\n"
    "                        int write_err = WSAGetLastError();\n"
    "                        if (write_err == WSAEINTR || write_err == WSAEWOULDBLOCK) {\n"
    "#else\n"
    "                        int write_err = errno;\n"
    "                        if (write_err == EAGAIN || write_err == EWOULDBLOCK) {\n"
    "#endif\n"
    "                                return 0;\n"
    "                        }\n"
    "                        if (smb2_peer_closed(write_err)) {\n",
)
p.replace(
    "lib/socket.c",
    "                        smb2_set_error(smb2, \"Error when writing to \"\n"
    "                                       \"socket :%d\", errno);\n",
    "                        smb2_set_error(smb2, \"Error when writing to \"\n"
    "                                       \"socket :%d\", write_err);\n",
)

p.done("Patched socket.c: a full socket on Windows is not a failed one")
