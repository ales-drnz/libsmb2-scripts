# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Ask QUERY_DIRECTORY for as much as one request may carry.

opendir() lists a directory with QUERY_DIRECTORY requests of
DEFAULT_OUTPUT_BUFFER_LENGTH, 64 KiB, whatever the server negotiated: a
listing of 10 000 entries took 25 round trips, where the server would
have answered in 4 with the MaxTransactSize it offers (8 MiB on Samba and
Windows). On a link with latency that is most of the time of a listing.

The output buffer length is now the negotiated MaxTransactSize when the
server takes multi-credit requests (LARGE_MTU), clamped to 8 MiB as the
read and write sizes are, and to the credits held when the request is
built: a request whose charge exceeds the credits waits in the outqueue
for them, and with nothing else in flight they never come. Without
multi-credit, and on the ESP32 and PS2 builds, it stays as it was. The
credit charge already follows the length (smb2-cmd-query-directory.c).

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "smb2_query_directory_length("))

# The length, right after the default it falls back to.
p.replace(
    "lib/libsmb2.c",
    "#define DEFAULT_OUTPUT_BUFFER_LENGTH 0xffff\n"
    "#endif\n",
    "#define DEFAULT_OUTPUT_BUFFER_LENGTH 0xffff\n"
    "#endif\n"
    "\n"
    "/* dart_smb2: the output buffer of a QUERY_DIRECTORY, as large as the\n"
    " * server takes in one multi-credit request and the credits held allow\n"
    " * (see patch_query_directory_length.py). */\n"
    "static uint32_t\n"
    "smb2_query_directory_length(struct smb2_context *smb2)\n"
    "{\n"
    "        uint32_t len = DEFAULT_OUTPUT_BUFFER_LENGTH;\n"
    "\n"
    "#if !defined(ESP_PLATFORM) && !defined(__PS2__)\n"
    "        if (smb2->supports_multi_credit && smb2->max_transact_size > len) {\n"
    "                len = smb2->max_transact_size;\n"
    "                if (len > 8 * 1024 * 1024) {\n"
    "                        len = 8 * 1024 * 1024;\n"
    "                }\n"
    "                if (smb2->credits > 0 &&\n"
    "                    len > (uint32_t)smb2->credits * 65536) {\n"
    "                        len = (uint32_t)smb2->credits * 65536;\n"
    "                }\n"
    "                if (len < DEFAULT_OUTPUT_BUFFER_LENGTH) {\n"
    "                        len = DEFAULT_OUTPUT_BUFFER_LENGTH;\n"
    "                }\n"
    "        }\n"
    "#endif\n"
    "        return len;\n"
    "}\n",
)

# query_cb() and opendir_cb().
p.replace(
    "lib/libsmb2.c",
    "        req.output_buffer_length = DEFAULT_OUTPUT_BUFFER_LENGTH;\n"
    "        req.name = \"*\";\n",
    "        req.output_buffer_length = smb2_query_directory_length(smb2);\n"
    "        req.name = \"*\";\n",
    count=1,
)
p.replace(
    "lib/libsmb2.c",
    "                req.output_buffer_length = DEFAULT_OUTPUT_BUFFER_LENGTH;\n"
    "                req.name = \"*\";\n",
    "                req.output_buffer_length = smb2_query_directory_length(smb2);\n"
    "                req.name = \"*\";\n",
    count=1,
)

p.done("Patched lib/libsmb2.c: QUERY_DIRECTORY asks for the negotiated MaxTransactSize")
