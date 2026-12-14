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

An ECHO needs no session ([MS-SMB2] 3.3.5.17 lets a server process one
without it): Samba's smb2cli_echo_send() and the Linux client's
SMB2_echo() send it with SessionId 0, unsigned and in the clear. libsmb2
now does the same, and accepts the reply to such an ECHO unsigned and in
the clear: with no session there is no Session.SigningRequired
([MS-SMB2] 3.2.5.1.3) or Session.EncryptData to apply to it, and an ECHO
reply carries no data. Only a reply that is not chained, to the ECHO the
client sent that way, is let through.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-cmd-echo.c", "outside the session"))

# The request: SessionId 0, never signed, never sealed.
p.replace(
    "lib/smb2-cmd-echo.c",
    "        pdu = smb2_allocate_pdu(smb2, SMB2_ECHO, cb, cb_data);\n"
    "        if (pdu == NULL) {\n"
    "                return NULL;\n"
    "        }\n"
    "\n"
    "        if (smb2_encode_echo_request(smb2, pdu)) {\n",
    "        pdu = smb2_allocate_pdu(smb2, SMB2_ECHO, cb, cb_data);\n"
    "        if (pdu == NULL) {\n"
    "                return NULL;\n"
    "        }\n"
    "        /* An ECHO outside the session: SessionId 0, unsigned and in the\n"
    "         * clear, as Samba and the Linux client send it. Servers that\n"
    "         * never attach a session to an ECHO (ksmbd before Linux 7.3)\n"
    "         * can neither sign nor seal the reply to one sent inside it. */\n"
    "        pdu->header.session_id = 0;\n"
    "        pdu->never_sign = 1;\n"
    "        pdu->seal = 0;\n"
    "\n"
    "        if (smb2_encode_echo_request(smb2, pdu)) {\n",
)

# The reply to it: no session, so neither signature nor sealing applies.
p.replace(
    "lib/socket.c",
    "static int smb2_read_data(struct smb2_context *smb2, read_func func,\n",
    "/* Whether the PDU just decoded is the reply to an ECHO the client sent\n"
    " * outside the session (see smb2_cmd_echo_async()): no session means no\n"
    " * Session.SigningRequired nor Session.EncryptData to apply to it\n"
    " * ([MS-SMB2] 3.2.5.1.3), and an ECHO reply carries no data. */\n"
    "static int\n"
    "smb2_is_sessionless_echo_reply(struct smb2_context *smb2,\n"
    "                               struct smb2_pdu *req)\n"
    "{\n"
    "        if (smb2_is_server(smb2) ||\n"
    "            smb2->hdr.command != SMB2_ECHO ||\n"
    "            smb2->hdr.next_command != 0 ||\n"
    "            (smb2->hdr.flags & SMB2_FLAGS_SERVER_TO_REDIR) == 0) {\n"
    "                return 0;\n"
    "        }\n"
    "        if (req == NULL) {\n"
    "                req = smb2_find_pdu(smb2, smb2->hdr.message_id);\n"
    "        }\n"
    "        return req != NULL && req->header.command == SMB2_ECHO &&\n"
    "                req->header.session_id == 0;\n"
    "}\n"
    "\n"
    "static int smb2_read_data(struct smb2_context *smb2, read_func func,\n",
)

# The unencrypted check needs the header: move it after the decode.
p.replace(
    "lib/socket.c",
    "                /* once sealing keys exist, refuse any PDU that did not arrive inside a transform */\n"
    "                if (!smb2_is_server(smb2) && smb2->seal &&\n"
    "                    smb2->enc_keys_ready && smb2->enc == NULL) {\n"
    "                        smb2_set_error(smb2, \"Unencrypted PDU received on an \"\n"
    "                                       \"encrypted session\");\n"
    "                        return -1;\n"
    "                }\n"
    "                /* a server encrypts its responses once the client encrypts */\n",
    "                /* a server encrypts its responses once the client encrypts */\n",
)
p.replace(
    "lib/socket.c",
    "                if (smb2_decode_header(smb2, &smb2->in.iov[smb2->in.niov - 1],\n"
    "                                       &smb2->hdr) != 0) {\n"
    "                        smb2_set_error(smb2, \"Failed to decode smb2 \"\n"
    "                                       \"header: %s\", smb2_get_error(smb2));\n"
    "                        return -1;\n"
    "                }\n"
    "                /* if serving, and this is an smb1 negotiate,",
    "                if (smb2_decode_header(smb2, &smb2->in.iov[smb2->in.niov - 1],\n"
    "                                       &smb2->hdr) != 0) {\n"
    "                        smb2_set_error(smb2, \"Failed to decode smb2 \"\n"
    "                                       \"header: %s\", smb2_get_error(smb2));\n"
    "                        return -1;\n"
    "                }\n"
    "                /* once sealing keys exist, refuse any PDU that did not\n"
    "                 * arrive inside a transform, but the reply to an ECHO\n"
    "                 * sent outside the session */\n"
    "                if (!smb2_is_server(smb2) && smb2->seal &&\n"
    "                    smb2->enc_keys_ready && smb2->enc == NULL &&\n"
    "                    !smb2_is_sessionless_echo_reply(smb2, NULL)) {\n"
    "                        smb2_set_error(smb2, \"Unencrypted PDU received on an \"\n"
    "                                       \"encrypted session\");\n"
    "                        return -1;\n"
    "                }\n"
    "                /* if serving, and this is an smb1 negotiate,",
)

p.replace(
    "lib/socket.c",
    "            (smb2->hdr.command != SMB2_SESSION_SETUP) &&\n"
    "            !(smb2_is_server(smb2) && smb2->hdr.session_id != smb2->session_id) &&\n",
    "            (smb2->hdr.command != SMB2_SESSION_SETUP) &&\n"
    "            !smb2_is_sessionless_echo_reply(smb2, pdu) &&\n"
    "            !(smb2_is_server(smb2) && smb2->hdr.session_id != smb2->session_id) &&\n",
)

p.done("Patched: ECHO goes outside the session, unsigned and in the clear (smb2-cmd-echo.c, socket.c)")
