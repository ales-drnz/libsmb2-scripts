# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Offer AES-128-GCM ahead of AES-256-GCM on SMB 3.1.1.

The client listed AES-256-GCM first in its encryption capabilities. A
server that takes the client's first supported cipher, as ksmbd and Windows
Server 2022 and 2025 do,
then sealed every pdu with AES-256-GCM, which costs more CPU than
AES-128-GCM, above all without AES instructions. With NTLMSSP it buys no
strength: the session key the keys come from has 128 bits. Samba picks by
its own order, so nothing changes with it. When
libsmb2 is the server it takes its client's order, so there the cipher
can change too.

AES-128-GCM now comes first; AES-256-GCM is still offered, for a server
that requires it.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-cmd-negotiate.c", "AES-128-GCM first"))

p.replace(
    "lib/smb2-cmd-negotiate.c",
    "#ifdef HAVE_OPENSSL\n"
    "                ciphers[n++] = SMB2_ENCRYPTION_AES_256_GCM;\n"
    "                ciphers[n++] = SMB2_ENCRYPTION_AES_128_GCM;\n"
    "#endif\n",
    "#ifdef HAVE_OPENSSL\n"
    "                /* AES-128-GCM first: the session key has 128 bits\n"
    "                 * either way, and it is the cheaper cipher. */\n"
    "                ciphers[n++] = SMB2_ENCRYPTION_AES_128_GCM;\n"
    "                ciphers[n++] = SMB2_ENCRYPTION_AES_256_GCM;\n"
    "#endif\n",
)

p.done("Patched: AES-128-GCM is offered first (smb2-cmd-negotiate.c)")
