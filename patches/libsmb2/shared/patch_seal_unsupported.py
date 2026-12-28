# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Say so when encryption is asked for and the server offers none.

With SMB2_SEAL_MUST a connect to a server on SMB 3 with its encryption off
went on until the first sealed request, on which the server closes the
connection: the caller saw a lost connection, worth another try, instead of a
server that cannot do what was asked.

The reply to the negotiation tells. On 3.1.1 it names a cipher, and none when
the server has encryption off or no cipher in common; on 3.0 and 3.0.2 it has
SMB2_GLOBAL_CAP_ENCRYPTION. The bit alone is not to be trusted, as upstream
notes: servers leave it out on 3.1.1. Without either the two sides have no
key to seal with. Samba 4.23, ksmbd (Linux 7.0) and Windows Server 2022 and
2025, with encryption off, on, required and with other ciphers, take a
sealed session exactly when one of the two is there.

The contexts of a reply with no security buffer are not parsed, so there no
cipher is seen even when the server chose one: such a server is let through.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "\"offers no encryption on dialect 0x%04x\""))

p.replace(
    "lib/libsmb2.c",
    "        if (smb2->sign &&\n"
    "            !(rep->security_mode & SMB2_NEGOTIATE_SIGNING_ENABLED)) {\n"
    "                smb2_set_error(smb2, \"Signing requested but server \"\n",
    "        /* dart_smb2: no cipher (3.1.1) and no capability (3.0, 3.0.2)\n"
    "         * leave nothing to seal with (see patch_seal_unsupported.py). */\n"
    "        if (smb2->seal_requested == SMB2_SEAL_MUST &&\n"
    "            rep->cypher == 0 &&\n"
    "            !(rep->capabilities & SMB2_GLOBAL_CAP_ENCRYPTION) &&\n"
    "            (rep->dialect_revision < SMB2_VERSION_0311 ||\n"
    "             rep->negotiate_context_count == 0 ||\n"
    "             rep->security_buffer_length > 0)) {\n"
    "                smb2_set_error(smb2, \"Encryption required but the server \"\n"
    "                               \"offers no encryption on dialect 0x%04x\",\n"
    "                               smb2->dialect);\n"
    "                smb2_close_context(smb2);\n"
    "                c_data->cb(smb2, -EACCES, NULL, c_data->cb_data);\n"
    "                free_c_data(smb2, c_data);\n"
    "                return;\n"
    "        }\n"
    "\n"
    "        if (smb2->sign &&\n"
    "            !(rep->security_mode & SMB2_NEGOTIATE_SIGNING_ENABLED)) {\n"
    "                smb2_set_error(smb2, \"Signing requested but server \"\n",
)

p.done("Patched libsmb2.c: a server without encryption is refused when it is required")
