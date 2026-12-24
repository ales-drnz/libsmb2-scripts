# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""smb2_set_strict_timeout(): a deadline that bytes on the move do not extend.

With patch_timeout_progress.py a request waits past its timeout while bytes
arrive. One that nobody waits for (the close after a cancelled read, the
echo that checks a line) must not hold up the calls queued behind it for as
long as the rest of an abandoned reply takes: its caller wants an answer
within so many seconds, or to do without.

The requests made while it is on expire at their timeout, as all did before.

Touches:
  include/libsmb2-private.h  — the setting, and the bit of a PDU
  include/smb2/libsmb2.h     — smb2_set_strict_timeout()
  lib/init.c                 — the setter
  lib/pdu.c                  — a PDU takes the setting, and its deadline
  lib/libsmb2.syms           — the export

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/pdu.c", "pdu->strict_timeout"))

p.replace(
    "include/libsmb2-private.h",
    "        int timeout;\n",
    "        int timeout;\n"
    "        /* dart_smb2: see patch_timeout_strict.py */\n"
    "        int strict_timeout;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        time_t created;\n",
    "        uint8_t strict_timeout:1;\n"
    "        time_t created;\n",
)
p.replace(
    "include/smb2/libsmb2.h",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds);\n",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds);\n"
    "\n"
    "/*\n"
    " * dart_smb2: with strict != 0 the commands made from now on are aborted at\n"
    " * their timeout even while bytes arrive. For a command that holds up others\n"
    " * and can do without its reply.\n"
    " *\n"
    " * Default is 0.\n"
    " */\n"
    "void smb2_set_strict_timeout(struct smb2_context *smb2, int strict);\n",
)
p.replace(
    "lib/pdu.c",
    "        pdu->created = time(NULL);\n",
    "        pdu->created = time(NULL);\n"
    "        pdu->strict_timeout = smb2->strict_timeout != 0;\n",
)
p.replace(
    "lib/pdu.c",
    "        if (smb2_is_server(smb2) || !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu &&",
    "        if (smb2_is_server(smb2) || !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu && pdu->strict_timeout) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu &&",
)
p.replace(
    "lib/init.c",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds)\n"
    "{\n"
    "        smb2->timeout = seconds;\n"
    "}\n",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds)\n"
    "{\n"
    "        smb2->timeout = seconds;\n"
    "}\n"
    "\n"
    "void smb2_set_strict_timeout(struct smb2_context *smb2, int strict)\n"
    "{\n"
    "        smb2->strict_timeout = strict;\n"
    "}\n",
)
p.replace(
    "lib/libsmb2.syms",
    "smb2_set_sign\n",
    "smb2_set_sign\n"
    "smb2_set_strict_timeout\n",
)
p.done("Patched: smb2_set_strict_timeout added (libsmb2.h, libsmb2-private.h, init.c, pdu.c, libsmb2.syms)")
