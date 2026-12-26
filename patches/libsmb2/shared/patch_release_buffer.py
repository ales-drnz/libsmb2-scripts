# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Add smb2_release_buffer(), which frees the memory behind a Dart list.

dart_smb2 gives its callers the bytes of a read in the native buffer they
arrived in. A NativeFinalizer frees such a buffer when the isolate that made
it ends, though Isolate.run may just have passed the list to another, which
then reads freed memory. A finalizable handle of the VM's own API belongs to
all the isolates of the program, so the buffer lives as long as the list
does, wherever it is. Its callback has two arguments and the buffer is the
second, so free() itself does not fit: this function does.

The peer is a struct smb2_release, itself from the same allocator, as
package:ffi's malloc is not free()'s on Windows.

Touches:
  include/smb2/libsmb2.h        — struct smb2_release, declaration
  lib/smb2-release-buffer.c     — new file, the definition
  lib/libsmb2.syms              — export list entry

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("include/smb2/libsmb2.h", "smb2_release_buffer"))

p.replace(
    "include/smb2/libsmb2.h",
    "/*\n"
    " * Destroy an smb2 context.\n",
    "/*\n"
    " * A buffer and the function that frees it, and this struct after it.\n"
    " */\n"
    "struct smb2_release {\n"
    "        void (*free)(void *);\n"
    "        void *buffer;\n"
    "};\n"
    "\n"
    "/*\n"
    " * Frees the buffer of release, a struct smb2_release, and then release.\n"
    " * unused is there for callbacks that pass their peer second, such as\n"
    " * Dart_HandleFinalizer. Any thread may call it.\n"
    " */\n"
    "void smb2_release_buffer(void *unused, void *release);\n"
    "\n"
    "/*\n"
    " * Destroy an smb2 context.\n",
)
p.replace(
    "lib/libsmb2.syms",
    "\nsmb2_rename\n",
    "\nsmb2_release_buffer\nsmb2_rename\n",
)
p.create(
    "lib/smb2-release-buffer.c",
    """/*
 * Added by libsmb2-scripts (patches/libsmb2/shared/patch_release_buffer.py).
 */
struct smb2_release {
        void (*free)(void *);
        void *buffer;
};

void smb2_release_buffer(void *unused, void *release);

void smb2_release_buffer(void *unused, void *release)
{
        struct smb2_release r = *(struct smb2_release *)release;

        (void)unused;
        r.free(r.buffer);
        r.free(release);
}
""",
)

p.done("Patched: smb2_release_buffer() (libsmb2.h, smb2-release-buffer.c, libsmb2.syms)")
