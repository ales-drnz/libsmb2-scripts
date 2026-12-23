# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Refuse a logon with a password that the server makes guest or null.

A server can answer the final SESSION_SETUP with the guest or null flag,
and that reply need not be signed: such a session has no key (MS-SMB2
3.2.5.3.1). Upstream then turns signing off and goes on, unless signing was
asked for. After a logon with a password the flag cannot be trusted: one on
the path could set it, clear the signature of the reply and the server's
SIGNING_REQUIRED, and the whole session went unsigned and unencrypted with
no check failing.

A logon with a password, or with Kerberos (whose key is real without one),
that comes back guest or null now fails with -EACCES. So does Windows
("insecure guest logons", off by default in Windows 10 Enterprise,
Education and Pro for Workstations since 1709, Windows Server 2019 and
Windows 11 Pro since build 25267), and Samba's client when it requires
signing. An anonymous logon still reaches a share that allows guests; it
has nothing to authenticate.

The unsigned TREE_CONNECT of such a session on SMB 3.1.1, which this patch
used to bring too, is upstream's since 3ac94fa.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "The server logged on as guest"))
p.replace(
    "lib/libsmb2.c",
    "        guest_or_anon = smb2->is_guest || smb2->is_anonymous;\n",
    "        guest_or_anon = smb2->is_guest || smb2->is_anonymous;\n"
    "        /* An unsigned guest flag after a logon with a key (a password,\n"
    "         * or Kerberos): a fallback, or a forgery that would turn\n"
    "         * signing off. */\n"
    "        if ((rep->session_flags & (SMB2_SESSION_FLAG_IS_GUEST |\n"
    "                                   SMB2_SESSION_FLAG_IS_NULL)) &&\n"
    "            (smb2->password != NULL || smb2->sec == SMB2_SEC_KRB5 ||\n"
    "             smb2->sec == SMB2_SEC_IAKERB)) {\n"
    "                smb2_close_context(smb2);\n"
    "                smb2_set_error(smb2, \"The server logged on as guest, \"\n"
    "                               \"not as the user: connect without a \"\n"
    "                               \"user for guest access\");\n"
    "                c_data->cb(smb2, -EACCES, NULL, c_data->cb_data);\n"
    "                free_c_data(smb2, c_data);\n"
    "                return;\n"
    "        }\n",
)
p.done("Patched: a logon with a password that comes back guest is refused (libsmb2.c)")
