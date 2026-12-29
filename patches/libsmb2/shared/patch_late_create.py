# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Close the handle of any CREATE that is answered too late, not of an open or
an opendir alone.

A server that is slow to answer an open still opens the file. Since 037268e
upstream waits for that reply after the caller has given up, and closes the
handle. The pdus it does so for are marked one by one, in smb2_open() and
smb2_opendir(). smb2_queue_pdu() now marks every CREATE with no CLOSE behind
it in its compound, so those of patch_batch.py and patch_file_compound.py, the
second listing of patch_opendir_compound.py and the pipe of the share
enumeration are covered too, and one whose own compound closes it is not
closed twice.

What waits for the late reply, and the CLOSE it sends, are orphans as those
of patch_wait_abort.py: a later call that is interrupted does not cancel them.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/pdu.c", "create->close_if_late = 1;"))

p.replace(
    "lib/pdu.c",
    "        uint64_t prev_compound_mid = 0;\n",
    "        uint64_t prev_compound_mid = 0;\n"
    "        struct smb2_pdu *create = NULL;\n",
)
p.replace(
    "lib/pdu.c",
    "                        /* TODO - care about check reply failures? */\n",
    "                        /* TODO - care about check reply failures? */\n"
    "                } else if (p->header.command == SMB2_CREATE) {\n"
    "                        create = p;\n"
    "                        create->close_if_late = 1;\n"
    "                } else if (p->header.command == SMB2_CLOSE && create) {\n"
    "                        create->close_if_late = 0;\n",
)
p.replace(
    "lib/pdu.c",
    "        late->cb = late_create_cb;\n",
    "        late->cb = late_create_cb;\n"
    "        late->orphaned = 1;\n",
)
p.replace(
    "lib/libsmb2.c",
    "        pdu = smb2_cmd_close_async(smb2, &req, close_file_id_cb, NULL);\n"
    "        if (pdu) {\n",
    "        pdu = smb2_cmd_close_async(smb2, &req, close_file_id_cb, NULL);\n"
    "        if (pdu) {\n"
    "                pdu->orphaned = 1;\n",
)

p.done("Patched pdu.c, libsmb2.c: any CREATE answered too late has its handle closed")
