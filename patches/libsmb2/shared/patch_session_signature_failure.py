# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Close the connection when the signature of the session cannot be computed.

When smb2_calc_signature() fails on the last session setup reply, the
connect fails but the connection stayed open, on a session that was never
verified. Every other failure there closes it.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "                                                smb2->in.niov - 1) < 0) {\n"
                                 "                                smb2_close_context(smb2);\n"))

p.replace(
    "lib/libsmb2.c",
    "                                                smb2->in.niov - 1) < 0) {\n",
    "                                                smb2->in.niov - 1) < 0) {\n"
    "                                smb2_close_context(smb2);\n",
)

p.done("Patched libsmb2.c: a session whose signature cannot be computed closes the connection")
