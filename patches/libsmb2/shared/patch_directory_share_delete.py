# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Open directories sharing delete, as Windows does.

smb2_opendir_async() and smb2_open_async() with O_DIRECTORY opened the
directory sharing read and write but not delete. While a listing ran, or
a watch held its directory open (CHANGE_NOTIFY works on an open handle),
no one else could rename or delete that directory. ksmbd since Linux 7.2
goes further and refuses to rename any entry of a directory that is open
without FILE_SHARE_DELETE (ksmbd_vfs_check_rename_share() in current
kernels, STATUS_SHARING_VIOLATION), so a dart_smb2 watch on ksmbd broke
every rename inside the watched directory.

A directory is now opened with FILE_SHARE_DELETE too, as Windows'
FindFirstFile and Samba's and the Linux client's directory opens are.
Files keep their sharing.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "directory shares delete"))

p.replace(
    "lib/libsmb2.c",
    "        req.desired_access = SMB2_FILE_LIST_DIRECTORY | SMB2_FILE_READ_ATTRIBUTES;\n"
    "        req.file_attributes = SMB2_FILE_ATTRIBUTE_DIRECTORY;\n"
    "        req.share_access = SMB2_FILE_SHARE_READ | SMB2_FILE_SHARE_WRITE;\n",
    "        req.desired_access = SMB2_FILE_LIST_DIRECTORY | SMB2_FILE_READ_ATTRIBUTES;\n"
    "        req.file_attributes = SMB2_FILE_ATTRIBUTE_DIRECTORY;\n"
    "        /* a listed directory shares delete, as FindFirstFile's does:\n"
    "         * others may rename or delete it, and ksmbd its entries */\n"
    "        req.share_access = SMB2_FILE_SHARE_READ | SMB2_FILE_SHARE_WRITE |\n"
    "                SMB2_FILE_SHARE_DELETE;\n",
)

p.replace(
    "lib/libsmb2.c",
    "        req->share_access = SMB2_FILE_SHARE_READ | SMB2_FILE_SHARE_WRITE;\n"
    "        req->create_disposition = create_disposition;\n",
    "        req->share_access = SMB2_FILE_SHARE_READ | SMB2_FILE_SHARE_WRITE;\n"
    "        /* an open directory shares delete, as on Windows: a watch must\n"
    "         * not stop renames or deletes (ksmbd refuses them for every\n"
    "         * entry of a directory open without it) */\n"
    "        if (flags & SMB2_O_DIRECTORY) {\n"
    "                req->share_access |= SMB2_FILE_SHARE_DELETE;\n"
    "        }\n"
    "        req->create_disposition = create_disposition;\n",
)

p.done("Patched lib/libsmb2.c: an open directory shares delete")
