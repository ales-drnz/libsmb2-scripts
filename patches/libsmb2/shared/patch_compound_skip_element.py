# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Skip one element of a compound reply, not the rest of the chain.

smb2_read_data() skips a reply it has no pdu for (one whose request was
freed or timed out) and the interim STATUS_PENDING reply of an async
request. It measured what to skip as everything left in the packet,
`spl - num_done`, and then reset num_done without looking at NextCommand.
When such a reply was one element of a compound, the elements after it
were thrown away with it: their callbacks never ran, so their requests
timed out with STATUS_IO_TIMEOUT instead of their own status, or waited
forever on a context without a timeout. The interim reply of a member
that is not the last one of a compound is such an element.

Both now skip smb2_pdu_bytes_left(), which is the element when the chain
goes on and the rest of the pdu otherwise, and go on with the next header
of the chain when there is one, as a reply that was processed does. A
reply that is not part of a compound is skipped as before.

smb2_add_iovector() frees the buffer it could not add, and seven places
freed it a second time: the three that skip data, and the four that read
the fixed part, the variable part and their padding. A skipped element
adds two vectors and the chain now goes on, so a frame of 127 replies no
request waits for filled the 256 vectors and made the reply after them
free its buffer twice. None of them frees it again now.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "smb2_skip_to_next_element"))

# 1. A helper: go on with the next element of the chain, or finish it.
p.replace(
    "lib/socket.c",
    "/* SMB1 header, WordCount and ByteCount */\n",
    "/*\n"
    " * After a reply that was skipped rather than processed: read the next\n"
    " * header if the chain goes on and return 1, or finish the chain and\n"
    " * return 0. -1 on error.\n"
    " */\n"
    "static int\n"
    "smb2_skip_to_next_element(struct smb2_context *smb2)\n"
    "{\n"
    "        if (smb2->hdr.next_command == 0) {\n"
    "                smb2->in.num_done = 0;\n"
    "                return 0;\n"
    "        }\n"
    "        smb2->recv_state = SMB2_RECV_HEADER;\n"
    "        if (smb2_add_iovector(smb2, &smb2->in, &smb2->header[0],\n"
    "                              SMB2_HEADER_SIZE, NULL) == NULL) {\n"
    "                smb2_set_error(smb2, \"Too many I/O vectors when adding \"\n"
    "                               \"chained header\");\n"
    "                return -1;\n"
    "        }\n"
    "        return 1;\n"
    "}\n"
    "\n"
    "/* SMB1 header, WordCount and ByteCount */\n",
)

# 2. The interim PENDING reply: skip its element only.
p.replace(
    "lib/socket.c",
    "                        len = smb2->spl - smb2->in.num_done;\n"
    "                        /* If we don't have a transform header we are reading\n"
    "                         * straight from the socket, and not a buffer,\n"
    "                         * so we need to take the SPL size into account.\n"
    "                         */\n"
    "                        if (!has_xfrmhdr) {\n"
    "                                len += SMB2_SPL_SIZE;\n"
    "                        }\n",
    "                        /* The rest of this element only: a compound goes\n"
    "                         * on with the next one. */\n"
    "                        len = smb2_pdu_bytes_left(smb2);\n",
)
p.replace(
    "lib/socket.c",
    "                                                        pdu->cb_data);\n"
    "                                        }\n"
    "                                }\n"
    "                                smb2->in.num_done = 0;\n"
    "                                return 0;\n"
    "                        }\n"
    "                        /* Add padding before the next PDU */\n",
    "                                                        pdu->cb_data);\n"
    "                                        }\n"
    "                                }\n"
    "                                switch (smb2_skip_to_next_element(smb2)) {\n"
    "                                case 0: return 0;\n"
    "                                case 1: goto read_more_data;\n"
    "                                default: return -1;\n"
    "                                }\n"
    "                        }\n"
    "                        /* Add padding before the next PDU */\n",
)

# 3. A reply with no pdu: skip its element only.
p.replace(
    "lib/socket.c",
    "                                if (pdu == NULL) {\n"
    "                                        len = smb2->spl - smb2->in.num_done;\n"
    "                                        if (!has_xfrmhdr) {\n"
    "                                                len += SMB2_SPL_SIZE;\n"
    "                                        }\n",
    "                                if (pdu == NULL) {\n"
    "                                        len = smb2_pdu_bytes_left(smb2);\n",
)
p.replace(
    "lib/socket.c",
    "                                        if (len == 0) {\n"
    "                                                smb2->in.num_done = 0;\n"
    "                                                return 0;\n"
    "                                        }\n"
    "                                        smb2->recv_state = SMB2_RECV_UNKNOWN;\n",
    "                                        if (len == 0) {\n"
    "                                                switch (smb2_skip_to_next_element(smb2)) {\n"
    "                                                case 0: return 0;\n"
    "                                                case 1: goto read_more_data;\n"
    "                                                default: return -1;\n"
    "                                                }\n"
    "                                        }\n"
    "                                        smb2->recv_state = SMB2_RECV_UNKNOWN;\n",
)
p.replace(
    "lib/socket.c",
    "                 * to do.\n"
    "                 */\n"
    "                smb2->in.num_done = 0;\n"
    "                return 0;\n"
    "        }\n",
    "                 * to do.\n"
    "                 */\n"
    "                switch (smb2_skip_to_next_element(smb2)) {\n"
    "                case 0: return 0;\n"
    "                case 1: goto read_more_data;\n"
    "                default: return -1;\n"
    "                }\n"
    "        }\n",
)

# 4. After the padding of a PENDING reply.
p.replace(
    "lib/socket.c",
    "                                        pdu->cb(smb2, smb2->hdr.status, pdu->payload, pdu->cb_data);\n"
    "                                }\n"
    "                        }\n"
    "                }\n"
    "                smb2->in.num_done = 0;\n"
    "                return 0;\n"
    "        }\n",
    "                                        pdu->cb(smb2, smb2->hdr.status, pdu->payload, pdu->cb_data);\n"
    "                                }\n"
    "                        }\n"
    "                }\n"
    "                switch (smb2_skip_to_next_element(smb2)) {\n"
    "                case 0: return 0;\n"
    "                case 1: goto read_more_data;\n"
    "                default: return -1;\n"
    "                }\n"
    "        }\n",
)

# 5. smb2_add_iovector() frees the buffer it could not add.
p.replace(
    "lib/socket.c",
    "                                if (smb2_add_iovector(smb2, &smb2->in,tmp,len, free) == NULL) {\n"
    "                                        free(tmp);\n"
    "                                        smb2_set_error(smb2, \"Failed to add iovector for TRFM payload\");\n",
    "                                if (smb2_add_iovector(smb2, &smb2->in,tmp,len, free) == NULL) {\n"
    "                                        smb2_set_error(smb2, \"Failed to add iovector for TRFM payload\");\n",
)
p.replace(
    "lib/socket.c",
    "                                if (smb2_add_iovector(smb2, &smb2->in,tmp, len, free) == NULL) {\n"
    "                                        free(tmp);\n"
    "                                        return -1;\n",
    "                                if (smb2_add_iovector(smb2, &smb2->in,tmp, len, free) == NULL) {\n"
    "                                        return -1;\n",
)
p.replace(
    "lib/socket.c",
    "                                                if (smb2_add_iovector(smb2, &smb2->in, tmp, len, free) == NULL) {\n"
    "                                                        free(tmp);\n"
    "                                                        return -1;\n",
    "                                                if (smb2_add_iovector(smb2, &smb2->in, tmp, len, free) == NULL) {\n"
    "                                                        return -1;\n",
)

# The fixed and variable parts and their padding, which a chain of
# skipped elements can now push past the 256 vectors.
p.replace(
    "lib/socket.c",
    "                        if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                  tmp,\n"
    "                                  alen, free) == NULL) {\n"
    "                                free(tmp);\n"
    "                                return -1;\n",
    "                        if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                  tmp,\n"
    "                                  alen, free) == NULL) {\n"
    "                                return -1;\n",
)
p.replace(
    "lib/socket.c",
    "                                        if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                                  tmp,\n"
    "                                                  len, free) == NULL) {\n"
    "                                                free(tmp);\n"
    "                                                return -1;\n",
    "                                        if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                                  tmp,\n"
    "                                                  len, free) == NULL) {\n"
    "                                                return -1;\n",
)
p.replace(
    "lib/socket.c",
    "                                if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                          tmp,\n"
    "                                          len, free) == NULL) {\n"
    "                                        free(tmp);\n"
    "                                        return -1;\n",
    "                                if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                          tmp,\n"
    "                                          len, free) == NULL) {\n"
    "                                        return -1;\n",
)
p.replace(
    "lib/socket.c",
    "                        if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                              tmp,\n"
    "                                              len, free) == NULL) {\n"
    "                                free(tmp);\n"
    "                                smb2_set_error(smb2, \"Failed to add iovector for PAD\");\n",
    "                        if (smb2_add_iovector(smb2, &smb2->in,\n"
    "                                              tmp,\n"
    "                                              len, free) == NULL) {\n"
    "                                smb2_set_error(smb2, \"Failed to add iovector for PAD\");\n",
)

p.done("Patched: a skipped reply in a compound skips its element only (socket.c)")
