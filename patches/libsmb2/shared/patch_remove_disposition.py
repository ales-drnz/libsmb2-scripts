# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Make unlink fail on a directory with ksmbd too.

smb2_unlink_async() opens the path with FILE_NON_DIRECTORY_FILE and
FILE_DELETE_ON_CLOSE, so a directory fails with STATUS_FILE_IS_A_DIRECTORY.
ksmbd (up to Linux master of December 2026) leaves that check out when the
open asks for delete on close, and an unlink() of an empty directory
deleted it. dart_smb2's deleteFile() is unlink().

unlink now removes as upstream's rmdir does since cf7726f: CREATE, SET_INFO
FileDispositionInformation(DeletePending = 1) and CLOSE in one compound, as
Windows' DeleteFile does. Without delete on close in the open the check is
made.

ksmbd opens a symbolic link only for delete on close and refuses any other
open of one with STATUS_ACCESS_DENIED, so an unlink() whose CREATE is
refused that way is sent once more as upstream sends it, which removes the
link. Only the CREATE's own status tells: a SET_INFO or a CLOSE that is
denied is the answer to the unlink(), and a second one that the server
accepts without deleting would report a file as gone that is still there.

The context's nterror is set to the command's own status when the command
completes: the replies of a compound may come apart, with another request's
failure between them.

rmdir, and the removal of the placeholder of a symlink that could not be
made, stay upstream's.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "struct unlink_retry"))

p.replace(
    "lib/libsmb2.c",
    "smb2_unlink_internal(struct smb2_context *smb2, const char *path,\n"
    "                     int is_dir,\n",
    "smb2_unlink_internal(struct smb2_context *smb2, const char *path,\n"
    "                     int is_dir, int set_disposition,\n"
    "                     uint32_t *create_status,\n",
)
p.replace(
    "lib/libsmb2.c",
    "                cr_req.create_options |= SMB2_FILE_NON_DIRECTORY_FILE |\n"
    "                        SMB2_FILE_DELETE_ON_CLOSE;\n",
    "                cr_req.create_options |= SMB2_FILE_NON_DIRECTORY_FILE;\n"
    "                if (!set_disposition) {\n"
    "                        cr_req.create_options |= SMB2_FILE_DELETE_ON_CLOSE;\n"
    "                }\n",
)
p.replace(
    "lib/libsmb2.c",
    "        create_data->pending = 1;\n"
    "\n"
    "        if (is_dir) {\n",
    "        create_data->pending = 1;\n"
    "\n"
    "        if (set_disposition) {\n",
)
p.replace(
    "lib/libsmb2.c",
    "        return smb2_unlink_internal(smb2, path, 1, cb, cb_data);\n",
    "        return smb2_unlink_internal(smb2, path, 1, 1, NULL, cb, cb_data);\n",
)
p.replace(
    "lib/libsmb2.c",
    "                                         cb_data->is_dir,\n"
    "                                         symlink_cleanup_cb, cb_data) == 0) {\n",
    "                                         cb_data->is_dir, cb_data->is_dir, NULL,\n"
    "                                         symlink_cleanup_cb, cb_data) == 0) {\n",
)
p.replace(
    "lib/libsmb2.c",
    "                status = -nterror_to_errno(create_data->status);\n"
    "        }\n"
    "\n"
    "        create_data->cb(smb2, status, NULL, create_data->cb_data);\n",
    "                status = -nterror_to_errno(create_data->status);\n"
    "                smb2->nterror = create_data->status;\n"
    "        }\n"
    "\n"
    "        create_data->cb(smb2, status, NULL, create_data->cb_data);\n",
)
p.replace(
    "lib/libsmb2.c",
    "        int pending;\n"
    "};\n"
    "\n"
    "static void\n"
    "create_complete(",
    "        int pending;\n"
    "        /* Where the status of the CREATE goes, NULL for nowhere. */\n"
    "        uint32_t *create_status;\n"
    "};\n"
    "\n"
    "static void\n"
    "create_complete(",
)
p.replace(
    "lib/libsmb2.c",
    "        struct create_cb_data *create_data = private_data;\n"
    "\n"
    "        if (status != SMB2_STATUS_SUCCESS) {\n"
    "                smb2_set_nterror(smb2, status, \"Create failed with status %s.\",\n",
    "        struct create_cb_data *create_data = private_data;\n"
    "\n"
    "        if (create_data->create_status != NULL) {\n"
    "                *create_data->create_status = status;\n"
    "        }\n"
    "        if (status != SMB2_STATUS_SUCCESS) {\n"
    "                smb2_set_nterror(smb2, status, \"Create failed with status %s.\",\n",
)
p.replace(
    "lib/libsmb2.c",
    "        create_data->cb = cb;\n"
    "        create_data->cb_data = cb_data;\n"
    "\n"
    "\n"
    "        memset(&cr_req, 0, sizeof(struct smb2_create_request));\n"
    "        cr_req.requested_oplock_level = SMB2_OPLOCK_LEVEL_NONE;\n"
    "        cr_req.impersonation_level = SMB2_IMPERSONATION_IMPERSONATION;\n"
    "        cr_req.desired_access = SMB2_DELETE;\n",
    "        create_data->cb = cb;\n"
    "        create_data->cb_data = cb_data;\n"
    "        create_data->create_status = create_status;\n"
    "\n"
    "        memset(&cr_req, 0, sizeof(struct smb2_create_request));\n"
    "        cr_req.requested_oplock_level = SMB2_OPLOCK_LEVEL_NONE;\n"
    "        cr_req.impersonation_level = SMB2_IMPERSONATION_IMPERSONATION;\n"
    "        cr_req.desired_access = SMB2_DELETE;\n",
)
p.replace(
    "lib/libsmb2.c",
    "int\n"
    "smb2_unlink_async(struct smb2_context *smb2, const char *path,\n"
    "                  smb2_command_cb cb, void *cb_data)\n"
    "{\n"
    "        return smb2_unlink_internal(smb2, path, 0, cb, cb_data);\n"
    "}\n",
    r'''/* dart_smb2: unlink through FileDispositionInformation, so that ksmbd
 * refuses a directory (see patch_remove_disposition.py). */
struct unlink_retry {
        smb2_command_cb cb;
        void *cb_data;
        uint32_t create_status;
        char path[];
};

static void
unlink_retry_cb(struct smb2_context *smb2, int status,
                void *command_data, void *private_data)
{
        struct unlink_retry *retry = private_data;

        /* ksmbd opens a symbolic link only for delete on close, and
         * refuses any other open of one with STATUS_ACCESS_DENIED. */
        if (status == 0 || retry->create_status != SMB2_STATUS_ACCESS_DENIED ||
            smb2_unlink_internal(smb2, retry->path, 0, 0, NULL,
                                 retry->cb, retry->cb_data) != 0) {
                retry->cb(smb2, status, command_data, retry->cb_data);
        }
        free(retry);
}

int
smb2_unlink_async(struct smb2_context *smb2, const char *path,
                  smb2_command_cb cb, void *cb_data)
{
        struct unlink_retry *retry;
        size_t len;
        int rc;

        if (smb2 == NULL) {
                return -EINVAL;
        }
        len = strlen(path) + 1;
        retry = malloc(sizeof(struct unlink_retry) + len);
        if (retry == NULL) {
                smb2_set_error(smb2, "Failed to allocate unlink_retry");
                return -ENOMEM;
        }
        retry->cb = cb;
        retry->cb_data = cb_data;
        retry->create_status = SMB2_STATUS_SUCCESS;
        memcpy(retry->path, path, len);

        rc = smb2_unlink_internal(smb2, path, 0, 1, &retry->create_status,
                                  unlink_retry_cb, retry);
        if (rc != 0) {
                free(retry);
        }
        return rc;
}
''',
)
p.done("Patched lib/libsmb2.c: unlink sets FileDispositionInformation, which ksmbd refuses for a directory")
