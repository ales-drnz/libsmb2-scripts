# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Close the connection when a request times out half written.

smb2_timeout_pdus() takes a timed-out request out of the outqueue and
completes it with SMB2_STATUS_IO_TIMEOUT. The request at the head of the
outqueue may have been written in part already (out.num_done), when the
socket stopped taking bytes, as it does with a server that stopped
reading: the next request then went out starting in the middle of that
one, and the server read garbage as the rest of it.

A timed-out request written in part now closes the connection before its
callbacks run, as patch_reply_stall_timeout.py does for a reply that
stops arriving: the stream cannot go on from the middle of a request.
The other requests still queued end with their own timeouts, as after
any closed connection.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/pdu.c", "patch_timeout_partial_write.py"))

# smb2_timeout_pdus(), the outqueue branch.
p.replace(
    "lib/pdu.c",
    "                        struct smb2_pdu *p;\n"
    "\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
    "                        struct smb2_pdu *p;\n"
    "\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n"
    "                        /* dart_smb2: written in part, the stream cannot\n"
    "                         * resume: close it (see\n"
    "                         * patch_timeout_partial_write.py). */\n"
    "                        if (pdu->out.num_done) {\n"
    "                                smb2_close_context(smb2);\n"
    "                        }\n",
)

p.done("Patched lib/pdu.c: a request that times out half written closes the connection")
