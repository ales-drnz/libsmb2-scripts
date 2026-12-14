# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Require a signed final SESSION_SETUP reply on SMB 3.1.1, and compare
signatures in constant time.

On SMB 3.1.1 the server signs the last reply of session setup of every
session that is neither guest nor null, and that signature is what
authenticates the preauth integrity hash, so the NEGOTIATE and the
SESSION_SETUP exchange (MS-SMB2 3.2.5.3.1, 3.3.5.5.3). session_setup_cb()
only required it when signing was in effect: without signing asked for,
one on the path could clear SMB2_FLAGS_SIGNED and the hash went unchecked.
A tampered exchange then failed later, at the first signed request, or
never if nothing else was signed.

The reply is now required to be signed on 3.1.1 when the session has a
key and the server did not say it is guest or null. The two places that
check a signature compare it with smb2_signature_differs(), which takes
the same time wherever the bytes differ, instead of memcmp(). Whether
the session is guest or null comes from patch_guest_tree_connect.py,
which refuses that answer to a logon with a password: a guest or null
session here is an anonymous one.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-signing.c", "smb2_signature_differs"))

p.replace(
    "include/libsmb2-private.h",
    "int smb2_calc_signature(struct smb2_context *smb2, uint8_t *signature,\n"
    "                        struct smb2_iovec *iov, size_t niov);\n",
    "int smb2_calc_signature(struct smb2_context *smb2, uint8_t *signature,\n"
    "                        struct smb2_iovec *iov, size_t niov);\n"
    "int smb2_signature_differs(const uint8_t *a, const uint8_t *b);\n",
)

p.replace(
    "lib/smb2-signing.c",
    "int\n"
    "smb2_pdu_add_signature(struct smb2_context *smb2,\n",
    "/* Compares two 16-byte signatures in a time that does not depend on\n"
    " * where they differ. */\n"
    "int\n"
    "smb2_signature_differs(const uint8_t *a, const uint8_t *b)\n"
    "{\n"
    "        uint8_t diff = 0;\n"
    "        int i;\n"
    "\n"
    "        for (i = 0; i < 16; i++) {\n"
    "                diff |= a[i] ^ b[i];\n"
    "        }\n"
    "        return diff != 0;\n"
    "}\n"
    "\n"
    "int\n"
    "smb2_pdu_add_signature(struct smb2_context *smb2,\n",
)

p.replace(
    "lib/socket.c",
    "                if (memcmp(&signature[0], header->buf + 48, 16)) {\n",
    "                if (smb2_signature_differs(&signature[0], header->buf + 48)) {\n",
)

p.replace(
    "lib/libsmb2.c",
    "                if (smb2->sign && !(smb2->hdr.flags & SMB2_FLAGS_SIGNED)) {\n"
    "                        smb2_close_context(smb2);\n"
    "                        smb2_set_error(smb2, \"Session setup reply is not \"\n"
    "                                       \"signed but signing is required\");\n",
    "                /* On 3.1.1 the signature also authenticates the preauth\n"
    "                 * hash: required unless the session is guest or null. */\n"
    "                if ((smb2->sign ||\n"
    "                     (smb2->dialect == SMB2_VERSION_0311 &&\n"
    "                      have_valid_session_key && !smb2->session_is_guest)) &&\n"
    "                    !(smb2->hdr.flags & SMB2_FLAGS_SIGNED)) {\n"
    "                        smb2_close_context(smb2);\n"
    "                        smb2_set_error(smb2, \"Session setup reply is not \"\n"
    "                                       \"signed but signing is required\");\n",
)
p.replace(
    "lib/libsmb2.c",
    "                        if (memcmp(&signature[0], &smb2->in.iov[1].buf[48], 16)) {\n",
    "                        if (smb2_signature_differs(&signature[0],\n"
    "                                                   &smb2->in.iov[1].buf[48])) {\n",
)

p.done("Patched: the final SESSION_SETUP reply is signed on 3.1.1, signatures compared in constant time (libsmb2-private.h, smb2-signing.c, socket.c, libsmb2.c)")
