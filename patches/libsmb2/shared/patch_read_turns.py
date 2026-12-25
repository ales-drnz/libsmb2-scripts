# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""smb2_service() returns while the replies keep coming.

smb2_read_from_socket() reads until the socket is empty. A server that fills
it as fast as it is read, with several large reads in flight, never lets it
become so: smb2_service() did not return before the last of them, and the
event loop around it saw neither its other descriptors nor its timers. It now
returns between two replies once it has read 1 MiB; what is left makes the
next poll() return at once.

Touches:
  lib/socket.c  — smb2_read_from_socket()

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
    "smb2_read_from_socket(struct smb2_context *smb2)\n"
    "{\n"
    "/* How much one call reads before it lets the event loop have its turn. */\n"
    "#define SMB2_READ_TURN (1024 * 1024)\n"
    "        size_t turn = 0;\n"
    "        int count;\n",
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
    "                        return 0;\n"
    "                }\n"
    "                if (count) {\n"
    "                        return count;\n"
    "                }\n"
    "                /* Between two PDUs: the rest is still in the socket. */\n"
    "                turn += smb2->spl;\n"
    "                if (turn >= SMB2_READ_TURN && smb2->in.num_done == 0 &&\n"
    "                    SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                        return 0;\n"
    "                }\n",
)

p.done("Patched socket.c: smb2_service() returns while the replies keep coming")
