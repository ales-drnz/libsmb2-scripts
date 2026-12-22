# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Add smb2_set_previous_session_id(): a new connection that closes the
session it takes the place of.

A client whose connection dropped logs on again, and the server knows
nothing of it: the lost session, with every file it had open, stays until
the server's own TCP gives up on it, minutes or hours later when the line
went without a FIN. Until then a file the client was writing cannot be
renamed or removed (SHARING_VIOLATION), its directory cannot be removed
either, and a write the server still had from the old line may land after
those of the new one.

The PreviousSessionId of the SESSION_SETUP request is for this (MS-SMB2
2.2.5, 3.3.5.5.3): the server that finds that session, of the same user,
closes it and its opens before it grants the new one. It costs no round
trip. libsmb2 encodes the field and nothing sets it.

smb2_set_previous_session_id() sets it for the connects of the context that
follow, 0 for none, as it is. The id is what smb2_get_session_id() gave on
the connection that dropped. It must not be one of a connection in use,
which the server would close.

Touches:
  include/smb2/libsmb2.h         — the declaration
  include/libsmb2-private.h      — the field of the context
  lib/libsmb2.c                  — the field of the request
  lib/pdu.c                      — the setter, after smb2_get_session_id()
  lib/libsmb2.syms               — export list entry

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(
    sys.argv[1], sentinel=("include/smb2/libsmb2.h", "smb2_set_previous_session_id(")
)

p.replace(
    "include/smb2/libsmb2.h",
    "int smb2_get_session_id(struct smb2_context *smb2, uint64_t *session_id);\n",
    "int smb2_get_session_id(struct smb2_context *smb2, uint64_t *session_id);\n"
    "\n"
    "/*\n"
    " * The session the next connects of this context take the place of: the\n"
    " * server closes it, with the files it has open, when it is still there\n"
    " * and of the same user. 0, the default, for none. The id is what\n"
    " * smb2_get_session_id() gave on a connection that has dropped since,\n"
    " * never that of one in use. Added by libsmb2-scripts.\n"
    " */\n"
    "void smb2_set_previous_session_id(struct smb2_context *smb2,\n"
    "                                  uint64_t session_id);\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        uint64_t session_id;\n"
    "        uint64_t async_id;\n",
    "        uint64_t session_id;\n"
    "        /* dart_smb2: the PreviousSessionId of the next connects (see\n"
    "         * patch_previous_session.py) */\n"
    "        uint64_t previous_session_id;\n"
    "        uint64_t async_id;\n",
)
p.replace(
    "lib/libsmb2.c",
    "        memset(&req, 0, sizeof(struct smb2_session_setup_request));\n"
    "        req.security_mode = (uint8_t)smb2_request_security_mode(smb2);\n",
    "        memset(&req, 0, sizeof(struct smb2_session_setup_request));\n"
    "        req.security_mode = (uint8_t)smb2_request_security_mode(smb2);\n"
    "        req.previous_session_id = smb2->previous_session_id;\n",
)
p.replace(
    "lib/pdu.c",
    "int\nsmb2_connect_tree_id(struct smb2_context *smb2, uint32_t tree_id)\n{\n",
    "/* dart_smb2: see patch_previous_session.py. */\n"
    "void smb2_set_previous_session_id(struct smb2_context *smb2,\n"
    "                                  uint64_t session_id)\n"
    "{\n"
    "        smb2->previous_session_id = session_id;\n"
    "}\n"
    "\n"
    "int\nsmb2_connect_tree_id(struct smb2_context *smb2, uint32_t tree_id)\n{\n",
)
p.replace(
    "lib/libsmb2.syms",
    "\nsmb2_set_pdu_status\n",
    "\nsmb2_set_pdu_status\nsmb2_set_previous_session_id\n",
)

p.done("Patched: smb2_set_previous_session_id added (libsmb2.h, libsmb2-private.h, libsmb2.c, pdu.c, libsmb2.syms)")
