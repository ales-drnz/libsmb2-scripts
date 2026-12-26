# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Keep the times of files whole where time_t has 32 bits.

struct smb2_timeval, through which every time of a file goes both ways, held
the seconds in a time_t. On Android and Tizen for 32-bit ARM that ends on 19
January 2038: a later time was sent, and read back, as one before 1970. It
now holds them in 64 bits on every platform, as it did on the 64-bit ones.

Touches:
  include/smb2/smb2.h  — struct smb2_timeval
  lib/timestamps.c     — smb2_win_to_timeval(), times before 1970

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("include/smb2/smb2.h", "int64_t tv_sec;"))

p.replace(
    "include/smb2/smb2.h",
    "        time_t tv_sec;\n",
    "        int64_t tv_sec;\n",
)
p.replace(
    "lib/timestamps.c",
    "                tv->tv_sec = -(time_t)((epoch",
    "                tv->tv_sec = -(int64_t)((epoch",
)

# Every build checks it, those for 32 bits too.
p.replace(
    "lib/timestamps.c",
    "#include \"libsmb2-private.h\"\n",
    "#include \"libsmb2-private.h\"\n"
    "\n"
    "typedef char smb2_seconds_have_64_bits[\n"
    "        sizeof(((struct smb2_timeval *)0)->tv_sec) == 8 ? 1 : -1];\n",
)

p.done("Patched struct smb2_timeval: 64 bits of seconds (smb2.h, timestamps.c)")
