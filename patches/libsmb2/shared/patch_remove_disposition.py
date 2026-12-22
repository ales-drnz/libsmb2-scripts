# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Make rmdir and unlink fail on the wrong kind of object, and say why.

smb2_rmdir_async() and smb2_unlink_async() opened the path with
FILE_DELETE_ON_CLOSE and closed it. For a directory that still has
entries the server accepts both the create and the close and simply does
not delete it ([MS-FSA] 2.1.5.5), so rmdir() returned 0 while the
directory stayed; unlink() did the same on a directory, and deleted an
empty one. dart_smb2's deleteFile() is unlink(), deleteDirectory() rmdir().

Both now send CREATE (DELETE access, the reparse point itself) + SET_INFO
FileDispositionInformation(DeletePending = 1) + CLOSE in one compound,
the way Windows' RemoveDirectory and DeleteFile do. rmdir opens with
FILE_DIRECTORY_FILE, so a file fails with STATUS_NOT_A_DIRECTORY and a
directory with entries with STATUS_DIRECTORY_NOT_EMPTY from the SET_INFO.
unlink opens with FILE_NON_DIRECTORY_FILE, so a directory fails with
STATUS_FILE_IS_A_DIRECTORY (-EISDIR). Without FILE_DELETE_ON_CLOSE on the
open, that check is not skipped: ksmbd (up to Linux master of December 2026) leaves
it out when the open asks for delete on close, and deleted an empty
directory on unlink().

Links to directories:
  - Windows: the open carries FILE_OPEN_REPARSE_POINT, so it opens the
    link itself, and a directory junction or directory symlink is a
    directory object. unlink() of one fails with
    STATUS_FILE_IS_A_DIRECTORY; rmdir removes the link, not its target
    (as RemoveDirectory does on Windows). A symlink to a file is removed
    by unlink().
  - Samba follows symlinks on the server and does not hand SMB2 the link
    itself without the SMB3 POSIX extensions, which libsmb2 does not
    negotiate. A symlink to a directory fails unlink() with
    STATUS_FILE_IS_A_DIRECTORY and rmdir() with
    STATUS_DIRECTORY_NOT_EMPTY or STATUS_NOT_A_DIRECTORY; it cannot be
    removed over SMB2, and its target is never touched. A symlink to a
    file is removed by unlink() and its target kept; a dangling symlink
    fails with STATUS_OBJECT_NAME_NOT_FOUND.
  - ksmbd opens a symbolic link only for delete on close and refuses any
    other open of one with STATUS_ACCESS_DENIED, so an unlink() whose
    CREATE is refused that way is sent once more as the delete-on-close open of
    smb2_unlink_internal(), which removes the link.

The members of the compound may fire in any order (reply order, a
timeout, the end of the context): the last one completes the call.

The symlink cleanup, which removes a placeholder directory through
smb2_unlink_internal() with is_dir set, is left as it was.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", 'patch_remove_disposition.py'))

old = (
    "int\n"
    "smb2_rmdir_async(struct smb2_context *smb2, const char *path,\n"
    "                 smb2_command_cb cb, void *cb_data)\n"
    "{\n"
    "        return smb2_unlink_internal(smb2, path, 1, cb, cb_data);\n"
    "}\n"
)

new = r'''/* dart_smb2: rmdir and unlink through FileDispositionInformation, so a
 * directory that is not empty, or an object of the wrong kind, fails
 * instead of silently staying or going (see patch_remove_disposition.py). */
struct rmdir_cb_data {
        smb2_command_cb cb;
        void *cb_data;
        uint32_t status;
        uint32_t create_status;
        int is_dir;
        /* The members that still hold this structure: the last one to
         * fire completes, whatever order the library fires them in. */
        int pending;
        /* For unlink, the path to retry with delete on close. */
        char *path;
};

static void
rmdir_complete(struct smb2_context *smb2, struct rmdir_cb_data *rmdir_data)
{
        /* ksmbd opens a symbolic link only for delete on close, and
         * refuses any other open of one with STATUS_ACCESS_DENIED. */
        if (rmdir_data->path != NULL &&
            rmdir_data->create_status == SMB2_STATUS_ACCESS_DENIED &&
            smb2_unlink_internal(smb2, rmdir_data->path, 0,
                                 rmdir_data->cb, rmdir_data->cb_data) == 0) {
                free(rmdir_data->path);
                free(rmdir_data);
                return;
        }
        if (rmdir_data->status != SMB2_STATUS_SUCCESS) {
                smb2_set_nterror(smb2, rmdir_data->status,
                                 "%s failed with (0x%08x) %s.",
                                 rmdir_data->is_dir ? "Rmdir" : "Unlink",
                                 rmdir_data->status,
                                 nterror_to_str(rmdir_data->status));
        }
        rmdir_data->cb(smb2, -nterror_to_errno(rmdir_data->status),
                       NULL, rmdir_data->cb_data);
        free(rmdir_data->path);
        free(rmdir_data);
}

static void
rmdir_cb(struct smb2_context *smb2, int status,
         void *command_data _U_, void *private_data)
{
        struct rmdir_cb_data *rmdir_data = private_data;

        if (rmdir_data->status == SMB2_STATUS_SUCCESS) {
                rmdir_data->status = status;
        }
        if (--rmdir_data->pending == 0) {
                rmdir_complete(smb2, rmdir_data);
        }
}

static void
rmdir_cb_create(struct smb2_context *smb2, int status,
                void *command_data, void *private_data)
{
        struct rmdir_cb_data *rmdir_data = private_data;

        rmdir_data->create_status = status;
        rmdir_cb(smb2, status, command_data, private_data);
}

static int
smb2_remove_async(struct smb2_context *smb2, const char *path, int is_dir,
                  smb2_command_cb cb, void *cb_data)
{
        struct rmdir_cb_data *rmdir_data;
        struct smb2_create_request cr_req;
        struct smb2_set_info_request si_req;
        struct smb2_close_request cl_req;
        struct smb2_file_disposition_info fdi;
        struct smb2_pdu *pdu, *next_pdu;

        if (smb2 == NULL) {
                return -EINVAL;
        }

        rmdir_data = calloc(1, sizeof(struct rmdir_cb_data));
        if (rmdir_data == NULL) {
                smb2_set_error(smb2, "Failed to allocate rmdir_data");
                return -ENOMEM;
        }
        rmdir_data->cb = cb;
        rmdir_data->cb_data = cb_data;
        rmdir_data->is_dir = is_dir;
        if (!is_dir) {
                rmdir_data->path = strdup(path);
                if (rmdir_data->path == NULL) {
                        smb2_set_error(smb2, "Failed to allocate rmdir_data");
                        free(rmdir_data);
                        return -ENOMEM;
                }
        }

        memset(&cr_req, 0, sizeof(struct smb2_create_request));
        cr_req.requested_oplock_level = SMB2_OPLOCK_LEVEL_NONE;
        cr_req.impersonation_level = SMB2_IMPERSONATION_IMPERSONATION;
        cr_req.desired_access = SMB2_DELETE;
        cr_req.file_attributes = is_dir ? SMB2_FILE_ATTRIBUTE_DIRECTORY :
                SMB2_FILE_ATTRIBUTE_NORMAL;
        cr_req.share_access = SMB2_FILE_SHARE_READ | SMB2_FILE_SHARE_WRITE |
                SMB2_FILE_SHARE_DELETE;
        cr_req.create_disposition = SMB2_FILE_OPEN;
        cr_req.create_options = (is_dir ? SMB2_FILE_DIRECTORY_FILE :
                                  SMB2_FILE_NON_DIRECTORY_FILE) |
                SMB2_FILE_OPEN_REPARSE_POINT;
        cr_req.name = path;

        pdu = smb2_cmd_create_async(smb2, &cr_req, rmdir_cb_create,
                                    rmdir_data);
        if (pdu == NULL) {
                smb2_set_error(smb2, "Failed to create create command");
                free(rmdir_data->path);
                free(rmdir_data);
                return -ENOMEM;
        }

        fdi.delete_pending = 1;
        memset(&si_req, 0, sizeof(struct smb2_set_info_request));
        si_req.info_type = SMB2_0_INFO_FILE;
        si_req.file_info_class = SMB2_FILE_DISPOSITION_INFORMATION;
        memcpy(si_req.file_id, compound_file_id, SMB2_FD_SIZE);
        si_req.input_data = &fdi;
        /* read in passthrough mode only */
        si_req.buffer_length = sizeof(fdi);

        next_pdu = smb2_cmd_set_info_async(smb2, &si_req, rmdir_cb,
                                           rmdir_data);
        if (next_pdu == NULL) {
                smb2_set_error(smb2, "Failed to create set-info command");
                smb2_free_pdu(smb2, pdu);
                free(rmdir_data->path);
                free(rmdir_data);
                return -ENOMEM;
        }
        smb2_add_compound_pdu(smb2, pdu, next_pdu);

        memset(&cl_req, 0, sizeof(struct smb2_close_request));
        cl_req.flags = SMB2_CLOSE_FLAG_POSTQUERY_ATTRIB;
        memcpy(cl_req.file_id, compound_file_id, SMB2_FD_SIZE);

        next_pdu = smb2_cmd_close_async(smb2, &cl_req, rmdir_cb,
                                        rmdir_data);
        if (next_pdu == NULL) {
                smb2_set_error(smb2, "Failed to create close command");
                smb2_free_pdu(smb2, pdu);
                free(rmdir_data->path);
                free(rmdir_data);
                return -ENOMEM;
        }
        smb2_add_compound_pdu(smb2, pdu, next_pdu);

        rmdir_data->pending = 3;
        smb2_queue_pdu(smb2, pdu);
        if (smb2->queue_rejected) {
                free(rmdir_data->path);
                free(rmdir_data);
                return -EIO;
        }

        return 0;
}

int
smb2_rmdir_async(struct smb2_context *smb2, const char *path,
                 smb2_command_cb cb, void *cb_data)
{
        return smb2_remove_async(smb2, path, 1, cb, cb_data);
}
'''
p.replace("lib/libsmb2.c", old, new)

# unlink comes before rmdir in libsmb2.c: declare what it now calls.
p.replace(
    "lib/libsmb2.c",
    "int\n"
    "smb2_unlink_async(struct smb2_context *smb2, const char *path,\n"
    "                  smb2_command_cb cb, void *cb_data)\n"
    "{\n"
    "        return smb2_unlink_internal(smb2, path, 0, cb, cb_data);\n"
    "}\n",
    "static int\n"
    "smb2_remove_async(struct smb2_context *smb2, const char *path, int is_dir,\n"
    "                  smb2_command_cb cb, void *cb_data);\n"
    "\n"
    "int\n"
    "smb2_unlink_async(struct smb2_context *smb2, const char *path,\n"
    "                  smb2_command_cb cb, void *cb_data)\n"
    "{\n"
    "        return smb2_remove_async(smb2, path, 0, cb, cb_data);\n"
    "}\n",
)
p.done("Patched lib/libsmb2.c: rmdir and unlink set FileDispositionInformation and report its status")
