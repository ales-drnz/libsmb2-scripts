# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Align the memory smb2_alloc_init() and smb2_alloc_data() return as
malloc() does.

Both put a header of one pointer in front of the memory they return, so
on a 32-bit target the decoded replies, structures with uint64_t fields,
started 4 bytes past a malloc() boundary: aligned to 4 where the ARM
EABI wants 8 for a uint64_t. That is undefined behaviour, and an ARMv7
build whose compiler loads or stores such a field with an instruction
that requires 8 (a NEON vld1/vst1 with a :64 alignment hint) faults with
SIGBUS. It was reported on Aurora OS, built with its own toolchain; a
64-bit target has an 8-byte header and is not affected, which is why the
UBSan alignment checks on x86_64 never saw it.

The pointer of each header now shares a union with a long double, a
uint64_t and a pointer, so the header is as large and as aligned as the
most aligned of them, and the memory after it keeps the alignment that
calloc() gave.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/alloc.c", "patch_alloc_align.py"))

p.replace(
    "lib/alloc.c",
    "struct smb2_alloc_entry {\n"
    "        struct smb2_alloc_entry *next;\n",
    "/* dart_smb2: each header is padded to the most aligned of these types,\n"
    " * so the memory after it is aligned as calloc() gave it (see\n"
    " * patch_alloc_align.py). */\n"
    "struct smb2_alloc_entry {\n"
    "        union {\n"
    "                struct smb2_alloc_entry *next;\n"
    "                long double align_ld;\n"
    "                uint64_t align_u64;\n"
    "                void *align_ptr;\n"
    "        };\n",
)
p.replace(
    "lib/alloc.c",
    "struct smb2_alloc_header {\n"
    "        struct smb2_alloc_entry *mem;\n"
    "        char buf[0];\n"
    "};\n",
    "struct smb2_alloc_header {\n"
    "        union {\n"
    "                struct smb2_alloc_entry *mem;\n"
    "                long double align_ld;\n"
    "                uint64_t align_u64;\n"
    "                void *align_ptr;\n"
    "        };\n"
    "        char buf[0];\n"
    "};\n",
)

p.done("Patched lib/alloc.c: the memory smb2_alloc_init() and smb2_alloc_data() return is aligned as malloc()'s")
