# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Send ECHO outside the session, as Samba and the Linux client do.

smb2_echo_async() sent ECHO with the session's SessionId, signed on a
signed session and sealed on a sealed one, and so required a signed or
sealed reply. ksmbd before Linux 7.3 (7.2.6 in 7.2.y, commit
a47634cd729b) never looks up the session of an ECHO: it answers in the
clear and unsigned, which libsmb2 refused as a wrong signature or an
unencrypted PDU, and the connection failed. That covers the 6.12 and
6.18 LTS kernels, on which Debian 13 and OpenWrt 25.12 run.

An ECHO needs no session: Samba's smb2cli_echo_send() and the Linux
client's SMB2_echo() send it with SessionId 0, unsigned and in the clear.
smb2_echo_async() now does the same, and the reply to such an ECHO is
taken unsigned and in the clear: it carries no data. A reply that comes
after its ECHO timed out matches no request and is skipped, as it is on a
session without encryption. An interim reply (STATUS_PENDING) is not let
through. smb2_cmd_echo_async() is left as it is: a compound is sealed as
its first PDU is, so an ECHO in the clear at the head of one would take
the rest of it along.

libsmb2's own server took an ECHO with SessionId 0 for a request on a
retired session and answered STATUS_USER_SESSION_DELETED. Once a session
is set up it now answers it, outside the session as well, and sealed only
if the request was.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "smb2_is_sessionless_echo_reply"))

# The request: SessionId 0, never signed, never sealed.
old = (
    "        pdu = smb2_cmd_echo_async(smb2, echo_cb, echo_data);\n"
    "        if (pdu == NULL) {\n"
    "                free(echo_data);\n"
    "                return -ENOMEM;\n"
    "        }\n"
)
p.replace("lib/libsmb2.c", old, old + (
    "        /*\n"
    "         * An ECHO needs no session. Send it outside of ours, as Samba and\n"
    "         * the Linux client do: older ksmbd does not look the session up and\n"
    "         * answers unsigned and in the clear.\n"
    "         */\n"
    "        pdu->header.session_id = 0;\n"
    "        pdu->never_sign = 1;\n"
    "        pdu->seal = 0;\n"
))

# The server: an ECHO outside the session gets its reply there.
p.replace(
    "lib/libsmb2.c",
    "            !(smb2->pdu->header.command == SMB2_SESSION_SETUP && smb2->hdr.session_id == 0)) {\n",
    "            !(smb2->pdu->header.command == SMB2_SESSION_SETUP && smb2->hdr.session_id == 0) &&\n"
    "            !(smb2->pdu->header.command == SMB2_ECHO && smb2->hdr.session_id == 0)) {\n",
)
old = (
    "                                &err, SMB2_ECHO, SMB2_STATUS_NOT_IMPLEMENTED, NULL, cb_data);\n"
    "        }\n"
    "        if (pdu != NULL) {\n"
)
p.replace("lib/libsmb2.c", old, old + (
    "                if (smb2->hdr.session_id == 0) {\n"
    "                        /* sent outside the session: so is the reply */\n"
    "                        pdu->header.session_id = 0;\n"
    "                        pdu->never_sign = 1;\n"
    "                        if (smb2->enc == NULL) {\n"
    "                                pdu->seal = 0;\n"
    "                        }\n"
    "                }\n"
))

# The reply: no session, so neither signature nor sealing applies.
old = "typedef ssize_t (*read_func)(struct smb2_context *smb2,\n"
p.replace("lib/socket.c", old, (
    "/*\n"
    " * The reply to an ECHO that smb2_echo_async() sent outside the session: there\n"
    " * is no key to sign or encrypt it with. pdu is the request, or NULL when it\n"
    " * has timed out and the reply is about to be skipped.\n"
    " */\n"
    "static int\n"
    "smb2_is_sessionless_echo_reply(struct smb2_context *smb2, struct smb2_pdu *pdu)\n"
    "{\n"
    "        return !smb2_is_server(smb2) &&\n"
    "                smb2->hdr.command == SMB2_ECHO &&\n"
    "                smb2->hdr.status != SMB2_STATUS_PENDING &&\n"
    "                (pdu == NULL || (pdu->header.command == SMB2_ECHO &&\n"
    "                                 pdu->header.session_id == 0));\n"
    "}\n"
    "\n"
) + old)

# Upstream lets a break notification through unencrypted: this reply too.
p.replace(
    "lib/socket.c",
    "                    smb2->enc_keys_ready && smb2->enc == NULL &&\n"
    "                    !smb2_is_break_notification(&smb2->hdr)) {\n",
    "                    smb2->enc_keys_ready && smb2->enc == NULL &&\n"
    "                    !smb2_is_sessionless_echo_reply(smb2,\n"
    "                                smb2_find_pdu(smb2, smb2->hdr.message_id)) &&\n"
    "                    !smb2_is_break_notification(&smb2->hdr)) {\n",
)

p.replace(
    "lib/socket.c",
    "            (smb2->hdr.command != SMB2_SESSION_SETUP) &&\n"
    "            !(smb2_is_server(smb2) && smb2->hdr.session_id != smb2->session_id) &&\n",
    "            (smb2->hdr.command != SMB2_SESSION_SETUP) &&\n"
    "            !smb2_is_sessionless_echo_reply(smb2, pdu) &&\n"
    "            !(smb2_is_server(smb2) && smb2->hdr.session_id != smb2->session_id) &&\n",
)

p.done("Patched: ECHO goes outside the session, unsigned and in the clear (libsmb2.c, socket.c)")
