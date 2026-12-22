# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Take no pointer into a share enumeration's buffer before it has one.

share_enum_got_data() walks the fragments received so far from
se->rbuf + off, computed before it checks that a header is there. After an
empty first reply rbuf is still NULL, and NULL + 0 is undefined behaviour
in C11: UBSan of clang 18 reports it (the hostile case
shareenum_empty_output).

The pointer is now taken once a whole header is there.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-share-enum.c", 'patch_share_enum_empty.py'))

old = (
    "                const uint8_t *frag = se->rbuf + off;\n"
    "                uint16_t frag_len;\n"
    "                int be;\n"
    "\n"
    "                if (se->rlen - off < DCE_HDR_LEN) {\n"
    "                        break;\n"
    "                }\n"
)
new = (
    "                const uint8_t *frag;\n"
    "                uint16_t frag_len;\n"
    "                int be;\n"
    "\n"
    "                if (se->rlen - off < DCE_HDR_LEN) {\n"
    "                        break;\n"
    "                }\n"
    "                /* dart_smb2: rbuf is NULL after an empty first reply\n"
    "                 * (see patch_share_enum_empty.py). */\n"
    "                frag = se->rbuf + off;\n"
)
p.replace("lib/smb2-share-enum.c", old, new)
p.done("Patched lib/smb2-share-enum.c: no pointer into an empty share enumeration")
