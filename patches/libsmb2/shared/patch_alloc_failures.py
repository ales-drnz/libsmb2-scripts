# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Handle an allocation that fails, and free a reply that does not parse.

An open with a lease and the NTLMSSP authenticate message wrote to NULL
when memory ran out. The lease context and the NTLMSSP state leaked.

A QUERY_INFO or a reparse point reply that cannot be decoded leaked its
output buffer. That needs no lack of memory: a server can send one for
every stat.

An unused variable of ntlmssp.c goes too, as check_patches.sh compiles the
files a patch touches with that warning as an error.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-cmd-query-info.c", " failed:\n"))

p.replace(
    "lib/libsmb2.c",
    "                iov.buf = req.create_context;\n",
    "                if (req.create_context == NULL) {\n"
    "                        smb2_set_error(smb2, \"Failed to allocate lease context\");\n"
    "                        free_smb2fh(smb2, fh);\n"
    "                        return NULL;\n"
    "                }\n"
    "                iov.buf = req.create_context;\n",
)
p.replace(
    "lib/libsmb2.c",
    "        if (pdu == NULL) {\n"
    "                smb2_set_error(smb2, \"Failed to create create command\");\n"
    "                free_smb2fh(smb2, fh);\n",
    "        if (req.create_context && req.create_context_length) {\n"
    "                free(req.create_context);\n"
    "        }\n"
    "        if (pdu == NULL) {\n"
    "                smb2_set_error(smb2, \"Failed to create create command\");\n"
    "                free_smb2fh(smb2, fh);\n",
)
p.replace(
    "lib/libsmb2.c",
    "        }\n"
    "        if (req.create_context && req.create_context_length) {\n"
    "                free(req.create_context);\n",
    "",
)
p.replace(
    "lib/ntlmssp.c",
    "        free(auth_data->client_challenge);\n"
    "        return NULL;\n",
    "        free(auth_data->client_challenge);\n"
    "        free(auth_data);\n"
    "        return NULL;\n",
)
p.replace(
    "lib/ntlmssp.c",
    "        unsigned char lm_buf[16] _U_;\n",
    "",
)
p.replace(
    "lib/ntlmssp.c",
    "         */\n"
    "        encoder(\"NTLMSSP\", 8, auth_data);\n",
    "         */\n"
    "        if (encoder(\"NTLMSSP\", 8, auth_data) < 0) {\n"
    "                goto finished;\n"
    "        }\n",
)
p.replace(
    "lib/ntlmssp.c",
    "                if (utf16_domain) {\n"
    "                        encoder(utf16_domain->val, utf16_domain->len * 2,\n"
    "                                auth_data);\n"
    "                }\n",
    "                if (utf16_domain &&\n"
    "                    encoder(utf16_domain->val, utf16_domain->len * 2,\n"
    "                            auth_data) < 0) {\n"
    "                        goto finished;\n"
    "                }\n",
)
p.replace(
    "lib/ntlmssp.c",
    "                encoder(utf16_user->val, utf16_user->len * 2, auth_data);\n",
    "                if (encoder(utf16_user->val, utf16_user->len * 2,\n"
    "                            auth_data) < 0) {\n"
    "                        goto finished;\n"
    "                }\n",
)
p.replace(
    "lib/ntlmssp.c",
    "                if (utf16_workstation) {\n"
    "                        encoder(utf16_workstation->val,\n"
    "                                utf16_workstation->len * 2, auth_data);\n"
    "                }\n",
    "                if (utf16_workstation &&\n"
    "                    encoder(utf16_workstation->val,\n"
    "                            utf16_workstation->len * 2, auth_data) < 0) {\n"
    "                        goto finished;\n"
    "                }\n",
)
p.replace(
    "lib/ntlmssp.c",
    "                encoder(NTChallengeResponse_buf, NTChallengeResponse_len,\n"
    "                        auth_data);\n",
    "                if (encoder(NTChallengeResponse_buf, NTChallengeResponse_len,\n"
    "                            auth_data) < 0) {\n"
    "                        goto finished;\n"
    "                }\n",
)
p.replace(
    "lib/ntlmssp.c",
    "                encode_ntlm_negotiate_message(smb2, auth_data);\n",
    "                if (encode_ntlm_negotiate_message(smb2, auth_data) < 0) {\n"
    "                        smb2_set_error(smb2, \"Failed to encode the ntlmssp \"\n"
    "                                       \"negotiate message\");\n"
    "                        return -1;\n"
    "                }\n",
)
p.replace(
    "lib/smb2-cmd-ioctl.c",
    "                                       smb2_get_error(smb2));\n",
    "                                       smb2_get_error(smb2));\n"
    "                        smb2_free_data(smb2, ptr);\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "#include \"libsmb2-private.h\"\n",
    "#include \"libsmb2-raw.h\"\n"
    "#include \"libsmb2-private.h\"\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"all info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"all info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"attribute tag info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"attribute tag info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"basic info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"basic info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"network open info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"network open info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"normalized name info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"normalized name info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"positiion info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"positiion info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"standard info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"standard info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"stream info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"stream info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs attribute info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs attribute info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs control info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs control info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs device info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs device info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs full size info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs full size info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"object id info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"object id info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs sector size info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs sector size info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs size info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs size info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                               \"fs volume info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                return -1;\n",
    "                                               \"fs volume info. %s\",\n"
    "                                               smb2_get_error(smb2));\n"
    "                                goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "                                       smb2_get_error(smb2));\n"
    "                        return -1;\n",
    "                                       smb2_get_error(smb2));\n"
    "                        goto failed;\n",
)
p.replace(
    "lib/smb2-cmd-query-info.c",
    "        rep->output_buffer = ptr;\n"
    "        return 0;\n",
    "        rep->output_buffer = ptr;\n"
    "        return 0;\n"
    "\n"
    " failed:\n"
    "        smb2_free_data(smb2, ptr);\n"
    "        return -1;\n",
)

p.done("Patched libsmb2.c, ntlmssp.c, ioctl, query-info: allocation and decoding failures")
