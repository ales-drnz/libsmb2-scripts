# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Keep the entries of a listing in blocks, not in two allocations each.

decode_dirents() allocated each entry and its name on their own, decoded
the entry into a structure it then copied, and went through the name twice
to convert it. A listing of 10,000 names made 20,000 allocations, and as
many frees.

The entries of a listing now lie one after the other, each with its name
behind it, in blocks of 32 KiB that live as long as the smb2dir. The fields
are read from the reply where they are, with the checks the decoder made,
and the name is converted in one pass, four ASCII characters at a time.
What smb2_readdir() returns is what it was.

An entry holds 64-bit fields, so its place is a multiple of 8 in the block
and the block's header is one too, also where a pointer has 4 bytes: a
32-bit ARM faults on some accesses that are not aligned.

Touches:
  include/libsmb2-private.h  — the blocks, smb2_utf16_to_utf8_buf()
  lib/libsmb2.c              — decode_dirents(), the release of the entries
  lib/unicode.c              — the conversion into a buffer of the caller's

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/libsmb2.c", "dirent_room(struct smb2dir *dir"))

# ── include/libsmb2-private.h ────────────────────────────────────────────────
p.replace(
    "include/libsmb2-private.h",
    "struct smb2dir {\n",
    r'''/* dart_smb2: a block of entries (see patch_dirent_blocks.py), which follow
 * the header: its size keeps their 64-bit fields aligned where a pointer has
 * 4 bytes. */
struct smb2_dirent_block {
        union {
                struct {
                        struct smb2_dirent_block *next;
                        size_t used, size;
                } at;
                uint64_t align[3];
        } h;
};

/* does not compile when an entry behind the header would not be aligned */
typedef char smb2_dirent_block_is_aligned[
        sizeof(struct smb2_dirent_block) % 8 == 0 &&
        sizeof(struct smb2_dirent_internal) % 8 == 0 ? 1 : -1];

struct smb2dir {
''',
)
p.replace(
    "include/libsmb2-private.h",
    "        struct smb2_dirent_internal *entries;\n",
    "        /* dart_smb2: what holds the entries and their names */\n"
    "        struct smb2_dirent_block *blocks;\n"
    "        struct smb2_dirent_internal *entries;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "int smb2_pad_to_64bit(struct smb2_context *smb2, struct smb2_io_vectors *v);\n",
    "size_t smb2_utf16_to_utf8_buf(const uint16_t *utf16, size_t utf16_len,\n"
    "                              char *to);\n"
    "int smb2_pad_to_64bit(struct smb2_context *smb2, struct smb2_io_vectors *v);\n",
)

# ── lib/libsmb2.c — the release of the entries ───────────────────────────────
# patch_opendir_compound.py releases them too: it calls free_dirents() when
# this patch ran before it, and its loop is replaced here when it ran after.
RELEASE = (
    "        while (dir->entries) {\n"
    "                struct smb2_dirent_internal *e = dir->entries->next;\n"
    "\n"
    "                free(discard_const(dir->entries->dirent.name));\n"
    "                free(dir->entries);\n"
    "                dir->entries = e;\n"
    "        }\n"
)
compound = "opendir_compound_again(" in p.text("lib/libsmb2.c")
p.replace("lib/libsmb2.c", RELEASE, "        free_dirents(dir);\n", count=2 if compound else 1)
p.replace(
    "lib/libsmb2.c",
    "void\n"
    "free_smb2dir(struct smb2_context *smb2, struct smb2dir *dir)\n"
    "{\n",
    r'''/* dart_smb2: the entries of a listing in blocks (see
 * patch_dirent_blocks.py). */
static void
free_dirents(struct smb2dir *dir)
{
        while (dir->blocks) {
                struct smb2_dirent_block *next = dir->blocks->h.at.next;

                free(dir->blocks);
                dir->blocks = next;
        }
        dir->entries = NULL;
}

/* Room for size bytes, aligned for an entry, that lives as long as the
 * listing. The caller adds what it used of it to the block. */
static void *
dirent_room(struct smb2dir *dir, size_t size)
{
        struct smb2_dirent_block *b = dir->blocks;

        if (b == NULL || b->h.at.size - b->h.at.used < size) {
                size_t n = size > 32 * 1024 ? size : 32 * 1024;

                b = malloc(sizeof(*b) + n);
                if (b == NULL) {
                        return NULL;
                }
                b->h.at.next = dir->blocks;
                b->h.at.used = 0;
                b->h.at.size = n;
                dir->blocks = b;
        }
        return (uint8_t *)(b + 1) + b->h.at.used;
}

void
free_smb2dir(struct smb2_context *smb2, struct smb2dir *dir)
{
''',
)

# ── lib/libsmb2.c — decode_dirents() ─────────────────────────────────────────
p.replace(
    "lib/libsmb2.c",
    r'''        struct smb2_dirent_internal *ent;
        struct smb2_fileidfulldirectoryinformation fs;
        uint32_t offset = 0;

        do {
                struct smb2_iovec tmp_vec _U_;

                /* Make sure we do not go beyond end of vector */
                if (offset >= vec->len) {
                        smb2_set_error(smb2, "Malformed query reply.");
                        return -EIO;
                }

                ent = calloc(1, sizeof(struct smb2_dirent_internal));
                if (ent == NULL) {
                        smb2_set_error(smb2, "Failed to allocate "
                                       "dirent_internal");
                        return -ENOMEM;
                }
                SMB2_LIST_ADD(&dir->entries, ent);


                tmp_vec.buf = &vec->buf[offset];
                tmp_vec.len = vec->len - offset;

                memset(&fs, 0, sizeof(fs));
                if (smb2_decode_fileidfulldirectoryinformation(smb2, &fs,
                                                               &tmp_vec)) {
                        /* fs holds nothing from this entry (or stale data
                         * from the previous one): do not let two entries
                         * own the same name, and stop the walk here. */
                        return -EIO;
                }
                /* steal the name */
                ent->dirent.name = fs.name;
''',
    r'''        uint32_t offset = 0;

        do {
                struct smb2_dirent_internal *ent;
                struct smb2_iovec v _U_;
                uint32_t next, attributes, tag, name_len;
                size_t len;
                char *name;

                /* Every field is in the 80 bytes before the name: they and
                 * the name must be inside the buffer. */
                if (offset >= vec->len || vec->len - offset < 80) {
                        smb2_set_error(smb2, "Malformed query reply.");
                        return -EIO;
                }
                v.buf = &vec->buf[offset];
                v.len = vec->len - offset;
                smb2_get_uint32(&v, 60, &name_len);
                if (name_len > v.len - 80) {
                        smb2_set_error(smb2, "Malformed name in query.");
                        return -EIO;
                }

                /* a UTF-16 unit makes 3 bytes of UTF-8 at most */
                ent = dirent_room(dir, sizeof(*ent) +
                                  (size_t)(name_len / 2) * 3 + 1);
                if (ent == NULL) {
                        smb2_set_error(smb2, "Failed to allocate "
                                       "dirent_internal");
                        return -ENOMEM;
                }
                memset(ent, 0, sizeof(*ent));
                name = (char *)(ent + 1);
                len = smb2_utf16_to_utf8_buf((uint16_t *)(void *)&v.buf[80],
                                             name_len / 2, name);
                name[len] = 0;
                ent->dirent.name = name;
                /* the next one at a multiple of 8, or in another block */
                dir->blocks->h.at.used +=
                        (sizeof(*ent) + len + 1 + 7) & ~(size_t)7;
                if (dir->blocks->h.at.used > dir->blocks->h.at.size) {
                        dir->blocks->h.at.used = dir->blocks->h.at.size;
                }
                SMB2_LIST_ADD(&dir->entries, ent);

                smb2_get_uint32(&v, 0, &next);
                smb2_get_uint32(&v, 56, &attributes);
                smb2_get_uint32(&v, 64, &tag);
''',
)
p.replace(
    "lib/libsmb2.c",
    r'''                smb2_set_stat_type(&ent->dirent.st, fs.file_attributes,
                                   (fs.file_attributes &
                                    SMB2_FILE_ATTRIBUTE_REPARSE_POINT) ?
                                   fs.ea_size : 0);
                ent->dirent.st.smb2_nlink = 0;
                ent->dirent.st.smb2_ino = fs.file_id;
                ent->dirent.st.smb2_size = fs.end_of_file;
                ent->dirent.st.smb2_atime = fs.last_access_time.tv_sec;
                ent->dirent.st.smb2_atime_nsec = fs.last_access_time.tv_usec * 1000;
                ent->dirent.st.smb2_mtime = fs.last_write_time.tv_sec;
                ent->dirent.st.smb2_mtime_nsec = fs.last_write_time.tv_usec * 1000;
                ent->dirent.st.smb2_ctime = fs.change_time.tv_sec;
                ent->dirent.st.smb2_ctime_nsec = fs.change_time.tv_usec * 1000;
                ent->dirent.st.smb2_btime = fs.creation_time.tv_sec;
                ent->dirent.st.smb2_btime_nsec = fs.creation_time.tv_usec * 1000;
''',
    r'''                smb2_set_stat_type(&ent->dirent.st, attributes,
                                   (attributes &
                                    SMB2_FILE_ATTRIBUTE_REPARSE_POINT) ?
                                   tag : 0);
                smb2_get_uint64(&v, 72, &ent->dirent.st.smb2_ino);
                smb2_get_uint64(&v, 40, &ent->dirent.st.smb2_size);
                dirent_time(&v, 8, &ent->dirent.st.smb2_btime,
                            &ent->dirent.st.smb2_btime_nsec);
                dirent_time(&v, 16, &ent->dirent.st.smb2_atime,
                            &ent->dirent.st.smb2_atime_nsec);
                dirent_time(&v, 24, &ent->dirent.st.smb2_mtime,
                            &ent->dirent.st.smb2_mtime_nsec);
                dirent_time(&v, 32, &ent->dirent.st.smb2_ctime,
                            &ent->dirent.st.smb2_ctime_nsec);
''',
)
p.replace(
    "lib/libsmb2.c",
    r'''                if ((fs.next_entry_offset != 0 && fs.next_entry_offset < 80)
                    || fs.next_entry_offset > vec->len - offset) {
''',
    r'''                if ((next != 0 && next < 80) || next > vec->len - offset) {
''',
)
p.replace(
    "lib/libsmb2.c",
    r'''                offset += fs.next_entry_offset;
        } while (fs.next_entry_offset);
''',
    r'''                offset += next;
                if (next == 0) {
                        break;
                }
        } while (1);
''',
)
p.replace(
    "lib/libsmb2.c",
    "static int\n"
    "decode_dirents(struct smb2_context *smb2, struct smb2dir *dir,\n",
    r'''/* The time at off of an entry, as the decoder of the reply reads it. */
static void
dirent_time(struct smb2_iovec *v, int off, uint64_t *sec, uint64_t *nsec)
{
        struct smb2_timeval tv;
        uint64_t t;

        smb2_get_uint64(v, off, &t);
        smb2_win_to_timeval(t, &tv);
        *sec = tv.tv_sec;
        *nsec = tv.tv_usec * 1000;
}

static int
decode_dirents(struct smb2_context *smb2, struct smb2dir *dir,
''',
)

# ── lib/unicode.c — the conversion into a buffer of the caller's ─────────────
p.replace(
    "lib/unicode.c",
    r'''/*
 * Convert a UTF-16LE string into UTF8
 */
const char *
smb2_utf16_to_utf8(const uint16_t *utf16, size_t utf16_len)
{
        int utf8_len = 1;
        char *str, *tmp;
        const uint16_t *utf16_end;
        
        /* How many bytes do we need for utf8 ? */
        utf8_len += utf16_size(utf16, utf16_len);
        str = tmp = (char*)malloc(utf8_len);
        if (str == NULL) {
                return NULL;
        }
        str[utf8_len - 1] = 0;

        utf16_end = utf16 + utf16_len;
        while (utf16 < utf16_end) {
                uint32_t code = utf16_unit(utf16++);
''',
    r'''/*
 * dart_smb2: the UTF-8 of a UTF-16LE string, written to to, which has room for
 * it: 3 bytes for each code unit are enough. Returns its length; no NUL is
 * written after it (see patch_dirent_blocks.py).
 */
size_t
smb2_utf16_to_utf8_buf(const uint16_t *utf16, size_t utf16_len, char *to)
{
        char *tmp = to;
        const uint16_t *utf16_end;

        utf16_end = utf16 + utf16_len;
        while (utf16 < utf16_end) {
                uint32_t code;

                /* four units at once while they are ASCII */
                while (utf16_end - utf16 >= 4) {
                        uint64_t w;

                        memcpy(&w, (const uint8_t *)(const void *)utf16, 8);
                        w = le64toh(w);
                        if (w & 0xff80ff80ff80ff80ULL) {
                                break;
                        }
                        tmp[0] = (char)w;
                        tmp[1] = (char)(w >> 16);
                        tmp[2] = (char)(w >> 32);
                        tmp[3] = (char)(w >> 48);
                        tmp += 4;
                        utf16 += 4;
                }
                if (utf16 == utf16_end) {
                        break;
                }
                code = utf16_unit(utf16++);
''',
)
p.replace(
    "lib/unicode.c",
    "/* Replacement char */\n"
    "                                return str;\n",
    "/* Replacement char */\n"
    "                                return (size_t)(tmp - to);\n",
)
p.replace(
    "lib/unicode.c",
    "                        *tmp++ = 0xef; *tmp++ = 0xbf; *tmp++ = 0xbd; /* Replacement char */\n"
    "                }\n"
    "        }\n"
    "\n"
    "        return str;\n"
    "}\n",
    r'''                        *tmp++ = 0xef; *tmp++ = 0xbf; *tmp++ = 0xbd; /* Replacement char */
                }
        }

        return (size_t)(tmp - to);
}

/*
 * Convert a UTF-16LE string into UTF8
 */
const char *
smb2_utf16_to_utf8(const uint16_t *utf16, size_t utf16_len)
{
        int utf8_len = 1;
        char *str;

        /* How many bytes do we need for utf8 ? */
        utf8_len += utf16_size(utf16, utf16_len);
        str = (char*)malloc(utf8_len);
        if (str == NULL) {
                return NULL;
        }
        str[utf8_len - 1] = 0;

        smb2_utf16_to_utf8_buf(utf16, utf16_len, str);
        return str;
}
''',
)

p.done("Patched libsmb2.c, unicode.c: the entries of a listing are kept in blocks")
