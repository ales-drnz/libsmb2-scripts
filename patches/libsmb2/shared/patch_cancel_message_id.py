# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Give the CANCEL of an asynchronous request that request's MessageId.

smb2_cmd_cancel_async() sends the CANCEL of a request that went
asynchronous (an interim STATUS_PENDING reply gave it an AsyncId) with
MessageId 0xFFFFFFFFFFFFFFFF. MS-SMB2 3.2.4.24 says the MessageId SHOULD
be the one of the request being cancelled, async or not, which is what
Samba's client sends. With AES-GMAC signing (patch_signing_gmac.py) the
MessageId is the nonce of the signature, and Samba refuses to compute one
for 0xFFFFFFFFFFFFFFFF: a signed CANCEL of an async request was dropped,
and the request was not cancelled.

The CANCEL now takes the request's MessageId in both cases; the AsyncId
and SMB2_FLAGS_ASYNC_COMMAND still identify an async request.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-cmd-cancel.c", "patch_cancel_message_id.py"))

p.replace(
    "lib/smb2-cmd-cancel.c",
    "                pdu->header.message_id = 0xffffffffffffffffULL;\n",
    "                /* dart_smb2: the request's MessageId, MS-SMB2 3.2.4.24\n"
    "                 * (see patch_cancel_message_id.py). */\n"
    "                pdu->header.message_id = req_pdu->header.message_id;\n",
)

p.done("Patched lib/smb2-cmd-cancel.c: the CANCEL of an async request takes its MessageId")
