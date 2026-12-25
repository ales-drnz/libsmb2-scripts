# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Add smb2_fh_identity — which file an open handle is on.

A client that loses its connection opens its file again by its path, and
has no way to tell that it is the same file: one put in its place meanwhile
opens just as well, and the rest of a read then comes from another file.
dart_smb2 compares the identity of the handle it lost with that of the new
one.

Every smb2_open() asks for the id the file has on the server's disk with a
QFid create context (SMB2_CREATE_QUERY_ON_DISK_ID, MS-SMB2 2.2.13.2.9), as
Windows does, so it comes in the reply to the CREATE and takes no request of
its own. A server that does not know the context ignores it, and the id is 0.
smb2_fh_identity() returns it with the times and the size of the same reply.

An open that asks for a lease has a context already and is left as it was:
its id is 0 too. smb2_open_read() and smb2_read_file()
(patch_file_compound.py) use the two functions this patch adds to libsmb2.c.

Touches:
  include/smb2/libsmb2.h  — struct smb2_file_identity, smb2_fh_identity()
  lib/libsmb2.c           — the context of an open, and what the reply says
  lib/libsmb2.syms        — export list entry

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("include/smb2/libsmb2.h", "struct smb2_file_identity {"))

# ── include/smb2/libsmb2.h — public declarations ─────────────────────────────
p.replace(
    "include/smb2/libsmb2.h",
    "struct smb2fh;\n",
    "struct smb2fh;\n"
    "\n"
    "/*\n"
    " * Which file a handle is on, as the reply to its open said.\n"
    " */\n"
    "struct smb2_file_identity {\n"
    "        /* The id of the file on the disk of the server and that of its\n"
    "         * volume; 0 when the server does not tell. */\n"
    "        uint64_t disk_id;\n"
    "        uint64_t volume_id;\n"
    "        /* As on the wire: units of 100 ns since 1601. */\n"
    "        uint64_t creation_time;\n"
    "        uint64_t last_write_time;\n"
    "        uint64_t change_time;\n"
    "        uint64_t end_of_file;\n"
    "};\n"
    "\n"
    "/*\n"
    " * Fills identity for a handle of smb2_open(), smb2_open2() or\n"
    " * smb2_open_read(). Sends nothing. All 0 for a handle made with\n"
    " * smb2_fh_from_file_id().\n"
    " */\n"
    "void smb2_fh_identity(const struct smb2fh *fh,\n"
    "                      struct smb2_file_identity *identity);\n"
    "\n",
)

# ── lib/libsmb2.c — kept with the handle ─────────────────────────────────────
p.replace(
    "lib/libsmb2.c",
    "        smb2_file_id file_id;\n"
    "        int64_t offset;\n"
    "        int64_t end_of_file;\n",
    "        smb2_file_id file_id;\n"
    "        struct smb2_file_identity identity;\n"
    "        int64_t offset;\n"
    "        int64_t end_of_file;\n",
)
p.replace(
    "lib/libsmb2.c",
    "/* A raw FileId may have been wrapped before a tree was connected. */\n",
    "void\n"
    "smb2_fh_identity(const struct smb2fh *fh, struct smb2_file_identity *identity)\n"
    "{\n"
    "        *identity = fh->identity;\n"
    "}\n"
    "\n"
    "/*\n"
    " * smb2_cmd_create_async() for a request without create contexts, with one\n"
    " * that asks for the id of the file on the disk.\n"
    " */\n"
    "static struct smb2_pdu *\n"
    "create_with_identity_async(struct smb2_context *smb2,\n"
    "                           const struct smb2_create_request *req,\n"
    "                           smb2_command_cb cb, void *cb_data)\n"
    "{\n"
    "        /* Next 0, the name of 4 bytes at 16, no data */\n"
    "        static const uint8_t qfid[24] = {\n"
    "                0, 0, 0, 0, 16, 0, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0,\n"
    "                'Q', 'F', 'i', 'd', 0, 0, 0, 0\n"
    "        };\n"
    "        struct smb2_create_request with = *req;\n"
    "\n"
    "        if (with.create_context_length == 0) {\n"
    "                with.create_context = discard_const(qfid);\n"
    "                with.create_context_length = sizeof(qfid);\n"
    "        }\n"
    "        return smb2_cmd_create_async(smb2, &with, cb, cb_data);\n"
    "}\n"
    "\n"
    "/* What a CREATE reply says of the file it opened. */\n"
    "static void\n"
    "identity_from_create_reply(struct smb2_file_identity *identity,\n"
    "                           const struct smb2_create_reply *rep)\n"
    "{\n"
    "        struct smb2_iovec iov;\n"
    "        uint32_t next, data_length;\n"
    "        uint16_t name_offset, name_length, data_offset;\n"
    "\n"
    "        memset(identity, 0, sizeof(*identity));\n"
    "        identity->creation_time = rep->creation_time;\n"
    "        identity->last_write_time = rep->last_write_time;\n"
    "        identity->change_time = rep->change_time;\n"
    "        identity->end_of_file = rep->end_of_file;\n"
    "\n"
    "        iov.buf = rep->create_context;\n"
    "        iov.len = rep->create_context ? rep->create_context_length : 0;\n"
    "        /* Every offset is the server's: checked before it is used. */\n"
    "        while (iov.len >= 16) {\n"
    "                smb2_get_uint32(&iov, 0, &next);\n"
    "                smb2_get_uint16(&iov, 4, &name_offset);\n"
    "                smb2_get_uint16(&iov, 6, &name_length);\n"
    "                smb2_get_uint16(&iov, 10, &data_offset);\n"
    "                smb2_get_uint32(&iov, 12, &data_length);\n"
    "                if (name_length == 4 &&\n"
    "                    (size_t)name_offset + 4 <= iov.len &&\n"
    "                    memcmp(iov.buf + name_offset, \"QFid\", 4) == 0) {\n"
    "                        if (data_length >= 16 &&\n"
    "                            (size_t)data_offset + 16 <= iov.len) {\n"
    "                                smb2_get_uint64(&iov, data_offset,\n"
    "                                                &identity->disk_id);\n"
    "                                smb2_get_uint64(&iov, data_offset + 8,\n"
    "                                                &identity->volume_id);\n"
    "                        }\n"
    "                        return;\n"
    "                }\n"
    "                /* Never back, nor to the same one again */\n"
    "                if (next < 16 || next > iov.len) {\n"
    "                        return;\n"
    "                }\n"
    "                iov.buf += next;\n"
    "                iov.len -= next;\n"
    "        }\n"
    "}\n"
    "\n"
    "/* A raw FileId may have been wrapped before a tree was connected. */\n",
)
# The open, and its retry on the target of a symlink.
p.replace(
    "lib/libsmb2.c",
    "pdu = smb2_cmd_create_async(smb2, &req, open_cb, fh);\n",
    "pdu = create_with_identity_async(smb2, &req, open_cb, fh);\n",
    count=2,
)
p.replace(
    "lib/libsmb2.c",
    "        memcpy(fh->file_id, rep->file_id, SMB2_FD_SIZE);\n"
    "        fh->end_of_file = rep->end_of_file;\n",
    "        memcpy(fh->file_id, rep->file_id, SMB2_FD_SIZE);\n"
    "        identity_from_create_reply(&fh->identity, rep);\n"
    "        fh->end_of_file = rep->end_of_file;\n",
)

# ── lib/libsmb2.syms — export list, kept in byte order ───────────────────────
p.replace(
    "lib/libsmb2.syms",
    "\nsmb2_fh_from_file_id\n",
    "\nsmb2_fh_from_file_id\nsmb2_fh_identity\n",
)

p.done("Patched: smb2_fh_identity added (libsmb2.h, libsmb2.c, libsmb2.syms)")
