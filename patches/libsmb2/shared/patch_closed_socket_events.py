# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Do not report the events of a socket that is closed.

A callback that queues a request as smb2_destroy_context() runs it, such
as one that closes a file when its read fails, had the change_events
callback called with a descriptor of -1.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "        if (!SMB2_VALID_SOCKET(fd)) {\n"
                                 "                return;\n"
                                 "        }\n"
                                 "        if (smb2->events == events) {\n"))

p.replace(
    "lib/socket.c",
    "        if (smb2->events == events) {\n",
    "        if (!SMB2_VALID_SOCKET(fd)) {\n"
    "                return;\n"
    "        }\n"
    "        if (smb2->events == events) {\n",
)

p.done("Patched socket.c: no events are reported for a closed socket")
