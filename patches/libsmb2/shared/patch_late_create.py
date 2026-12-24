# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Close the handle of a CREATE that is answered after it has timed out.

A server that is slow to answer an open still opens the file. The reply
came to nobody and was skipped, so the handle stayed open until the
connection closed: another client then gets STATUS_SHARING_VIOLATION, and
a directory cannot be removed.

A CREATE with no CLOSE behind it in its compound stays queued once its
callback has had SMB2_STATUS_IO_TIMEOUT, and a handle that comes is closed
on the tree it was opened on. smb2_queue_pdu() tells which ones those are,
so this covers every open there is, those of patch_opendir_compound.py,
patch_file_compound.py and patch_batch.py too. Nothing more is sent unless
the late reply comes. Such a CREATE is an orphan as those of
patch_wait_abort.py: a later call does not wait for it or cancel it, and
it does not outlive its connection. A sync open that owns it hands it
over when it frees it, and so does whoever frees the pdu of an open that
was sent and not answered.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/pdu.c", "smb2_wait_late_create("))

p.replace(
    "include/libsmb2-private.h",
    "        int caller_frees_pdu;\n",
    "        int caller_frees_pdu;\n"
    "        /* A CREATE with no CLOSE behind it in its compound: a reply that\n"
    "         * comes after it has timed out leaves a handle to close. late is\n"
    "         * set while it waits for that reply. */\n"
    "        int leaves_open;\n"
    "        int late;\n",
)
p.replace(
    "lib/pdu.c",
    "#include \"libsmb2-private.h\"\n",
    "#include \"libsmb2-raw.h\"\n"
    "#include \"libsmb2-private.h\"\n",
)
p.replace(
    "lib/pdu.c",
    "void\n"
    "smb2_free_pdu(struct smb2_context *smb2, struct smb2_pdu *pdu)\n",
    "static void\n"
    "late_close_cb(struct smb2_context *smb2 _U_, int status _U_,\n"
    "              void *command_data _U_, void *private_data _U_)\n"
    "{\n"
    "}\n"
    "\n"
    "/* The reply to a CREATE that has timed out: close the handle it opened, on\n"
    " * the tree it was sent to. */\n"
    "static void\n"
    "late_create_cb(struct smb2_context *smb2, int status,\n"
    "               void *command_data, void *private_data)\n"
    "{\n"
    "        struct smb2_create_reply *rep = command_data;\n"
    "        struct smb2_close_request req;\n"
    "        struct smb2_pdu *pdu;\n"
    "\n"
    "        if (status != SMB2_STATUS_SUCCESS || rep == NULL) {\n"
    "                return;\n"
    "        }\n"
    "        memset(&req, 0, sizeof(req));\n"
    "        memcpy(req.file_id, rep->file_id, SMB2_FD_SIZE);\n"
    "        pdu = smb2_cmd_close_async(smb2, &req, late_close_cb, NULL);\n"
    "        if (pdu) {\n"
    "                pdu->orphaned = 1;\n"
    "                smb2_set_tree_id_for_pdu(smb2, pdu,\n"
    "                                         (uint32_t)(uintptr_t)private_data);\n"
    "                smb2_queue_pdu(smb2, pdu);\n"
    "        }\n"
    "}\n"
    "\n"
    "/*\n"
    " * A CREATE has timed out and its callback has run, but the server may still\n"
    " * answer it with an open handle, which nobody would close. Keep it for that\n"
    " * reply, as an orphan: it goes with its connection (see\n"
    " * patch_wait_abort.py). Returns 0 when there is nothing to wait for.\n"
    " */\n"
    "static int\n"
    "smb2_wait_late_create(struct smb2_context *smb2, struct smb2_pdu *pdu)\n"
    "{\n"
    "        uint32_t tree_id = 0;\n"
    "\n"
    "        if (!pdu->leaves_open || smb2_is_server(smb2) ||\n"
    "            !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return 0;\n"
    "        }\n"
    "        if (pdu->free_cb != NULL) {\n"
    "                pdu->free_cb(pdu->cb_data);\n"
    "                pdu->free_cb = NULL;\n"
    "        }\n"
    "        /* The tree id as sent: an interim reply puts its AsyncId in the\n"
    "         * header we keep. */\n"
    "        smb2_get_uint32(&pdu->out.iov[0], 36, &tree_id);\n"
    "        pdu->cb = late_create_cb;\n"
    "        pdu->cb_data = (void *)(uintptr_t)tree_id;\n"
    "        pdu->timeout = 0;\n"
    "        pdu->late = 1;\n"
    "        pdu->orphaned = 1;\n"
    "        SMB2_LIST_ADD_END(&smb2->waitqueue, pdu);\n"
    "        return 1;\n"
    "}\n"
    "\n"
    "void\n"
    "smb2_free_pdu(struct smb2_context *smb2, struct smb2_pdu *pdu)\n",
)
p.replace(
    "lib/pdu.c",
    "{\n"
    "        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
    "{\n"
    "        /* The sync call that owns it is done with it, not we */\n"
    "        if (pdu->late && pdu->caller_frees_pdu &&\n"
    "            smb2_find_pdu(smb2, pdu->header.message_id) == pdu) {\n"
    "                pdu->caller_frees_pdu = 0;\n"
    "                return;\n"
    "        }\n"
    "        /* The caller gives up on an open that was sent: as above */\n"
    "        if (pdu->leaves_open && !pdu->late && pdu->caller_frees_pdu &&\n"
    "            smb2_find_pdu(smb2, pdu->header.message_id) == pdu) {\n"
    "                SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n"
    "                if (smb2_wait_late_create(smb2, pdu)) {\n"
    "                        pdu->caller_frees_pdu = 0;\n"
    "                        return;\n"
    "                }\n"
    "        }\n"
    "        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
)
p.replace(
    "lib/pdu.c",
    "        uint64_t prev_compound_mid = 0;\n",
    "        uint64_t prev_compound_mid = 0;\n"
    "        struct smb2_pdu *create = NULL;\n",
)
p.replace(
    "lib/pdu.c",
    "                        /* TODO - care about check reply failures? */\n",
    "                        /* TODO - care about check reply failures? */\n"
    "                }\n"
    "                if (p->header.command == SMB2_CREATE) {\n"
    "                        create = p;\n"
    "                        create->leaves_open = 1;\n"
    "                } else if (p->header.command == SMB2_CLOSE && create) {\n"
    "                        create->leaves_open = 0;\n",
)
p.replace(
    "lib/pdu.c",
    "                                        pdu->cb_data);\n"
    "                        }\n",
    "                                        pdu->cb_data);\n"
    "                        }\n"
    "                        if (smb2_wait_late_create(smb2, pdu)) {\n"
    "                                pdu = next;\n"
    "                                continue;\n"
    "                        }\n",
)

p.done("Patched pdu.c: a CREATE answered after its timeout has its handle closed")
