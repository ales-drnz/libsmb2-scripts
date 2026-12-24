# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Free the output of a reply that is an error to the call.

A QUERY_INFO or an IOCTL reply with a warning status or with
STATUS_MORE_PROCESSING_REQUIRED, or one that follows a CREATE that failed in
its compound, carries an output buffer, which
stat, fstat, statvfs and readlink did not free. The connection stays up,
so a server can make every such call leak. The status the caller gets does
not change.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "reply_has_output("))

p.replace(
    "lib/libsmb2.c",
    " * FILE_ALL_INFORMATION does not contain the reparse tag, so stat and\n",
    " * A reply with a warning status, or one that follows a failure in its\n"
    " * compound, is an error to us but still carries an output buffer to free. An\n"
    " * error reply does not: command_data is a struct smb2_error_reply then, see\n"
    " * smb2_is_error_response().\n"
    " */\n"
    "static int\n"
    "reply_has_output(uint32_t status, const void *command_data)\n"
    "{\n"
    "        if (command_data == NULL || status == SMB2_STATUS_STOPPED_ON_SYMLINK) {\n"
    "                return 0;\n"
    "        }\n"
    "        return status == SMB2_STATUS_MORE_PROCESSING_REQUIRED ||\n"
    "                (status & SMB2_STATUS_SEVERITY_MASK) !=\n"
    "                SMB2_STATUS_SEVERITY_ERROR;\n"
    "}\n"
    "\n"
    "/*\n"
    " * FILE_ALL_INFORMATION does not contain the reparse tag, so stat and\n",
)
p.replace(
    "lib/libsmb2.c",
    "                        smb2_free_data(smb2, tag);\n"
    "                }\n",
    "                        smb2_free_data(smb2, tag);\n"
    "                }\n"
    "        } else if (reply_has_output(status, rep)) {\n"
    "                smb2_free_data(smb2, rep->output_buffer);\n",
)
p.replace(
    "lib/libsmb2.c",
    "                                 nterror_to_str(stat_data->status));\n"
    "                stat_unref(smb2, stat_data);\n",
    "                                 nterror_to_str(stat_data->status));\n"
    "                if (reply_has_output(status, rep)) {\n"
    "                        smb2_free_data(smb2, rep->output_buffer);\n"
    "                }\n"
    "                stat_unref(smb2, stat_data);\n",
)
p.replace(
    "lib/libsmb2.c",
    "        if (stat_data->status != SMB2_STATUS_SUCCESS) {\n"
    "                stat_unref(smb2, stat_data);\n",
    "        if (stat_data->status != SMB2_STATUS_SUCCESS) {\n"
    "                if (reply_has_output(status, rep)) {\n"
    "                        smb2_free_data(smb2, rep->output_buffer);\n"
    "                }\n"
    "                stat_unref(smb2, stat_data);\n",
)
p.replace(
    "lib/libsmb2.c",
    "                cb_data->reparse = rep->output;\n",
    "                cb_data->reparse = rep->output;\n"
    "        } else if (reply_has_output(status, rep)) {\n"
    "                smb2_free_data(smb2, rep->output);\n",
)

p.done("Patched libsmb2.c: the output of a reply taken as an error is freed")
