# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Read the UTF-16 code units of a reply one byte at a time.

smb2_utf16_to_utf8() and utf16_size() read each code unit as
le16toh(*utf16), a 16-bit load through a uint16_t pointer. Their callers
pass pointers into a received buffer at offsets the server chooses: the
target name of an NTLMSSP challenge (ntlmssp.c, at the offset its header
gives), a file name in a directory listing, a share name. An odd offset
makes the load unaligned. That is undefined behaviour, which UBSan reports
for an NTLMSSP challenge from the hostile server, and on 32-bit ARM a
fault where the kernel does not fix the access up: the class of crash the
unaligned dcerpc reads caused.

Each code unit is now read as its two bytes, little-endian, through a
byte pointer; the compiler makes a plain load of it where that is allowed.
A memcpy() from the uint16_t pointer would not do: the compiler may assume
the pointer aligned for its type, and UBSan still reports the load. The
bytes read and the result are unchanged.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/unicode.c", "utf16_unit("))

p.replace(
    "lib/unicode.c",
    "static int\n"
    "utf16_size(const uint16_t *utf16, size_t utf16_len)\n",
    "/*\n"
    " * dart_smb2: one little-endian code unit at utf16, which may be unaligned\n"
    " * (see patch_unicode_unaligned.py).\n"
    " */\n"
    "static uint32_t\n"
    "utf16_unit(const uint16_t *utf16)\n"
    "{\n"
    "        const uint8_t *b = (const uint8_t *)(const void *)utf16;\n"
    "\n"
    "        return (uint32_t)b[0] | ((uint32_t)b[1] << 8);\n"
    "}\n"
    "\n"
    "static int\n"
    "utf16_size(const uint16_t *utf16, size_t utf16_len)\n",
)
p.replace(
    "lib/unicode.c",
    "                uint32_t code = le16toh(*utf16++);\n",
    "                uint32_t code = utf16_unit(utf16++);\n",
    count=2,
)
p.replace(
    "lib/unicode.c",
    "                        trail = le16toh(*utf16);\n",
    "                        trail = utf16_unit(utf16);\n",
    count=2,
)

p.done("Patched lib/unicode.c: UTF-16 code units are read without an unaligned load")
