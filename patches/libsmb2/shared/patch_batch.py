# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Add smb2_batch(): many removals, new directories or server-side copies in
flight on one connection.

Removing a tree is one round trip for each entry, and copying one on the
server three to seven for each file (two opens, the resume key, the copy,
two closes, the rename), and the sync API makes them one at a time. On a link
with latency that is nearly all of the time a tree of small files takes.

smb2_batch() takes the paths of one kind of change and keeps up to `window`
of them in flight, fewer while the connection holds few credits. A copy
runs on the server: CREATE of the source with its resume key and CREATE of
a temporary file, FSCTL_SRV_COPYCHUNK_WRITE, then the rename of the temporary
file to its destination, through its handle and in the compound of its CLOSE.
Three round trips, and none between one file and the next. The rename is
only sent once the copy succeeded, and a copy that failed removes its
temporary file the same way. A file of more than 16 MiB is refused with
-E2BIG: it is not one request.

ksmbd (6.8 and 7.0) answers two of these requests wrongly: the resume key
asked for with the CREATE does not name the file, and the CLOSE after the
rename is refused. Both are sent again on their own there, a round trip each;
the other servers get the three above.

Each path has its own result, 0 or a -errno, and one that fails stops none
of the others (with SMB2_BATCH_COPIED a copy that went well has its bytes in
place of the 0: the source may have grown since the caller looked at it); only a connection that fails, a timeout or an interruption
does, and what was not started then is -ECANCELED. The caller does the
paths that failed again one by one, with the exact error of each.

The paths are done in any order, so those of one batch must not depend on
each other: a directory's entries in one batch, the directory in the next.

Touches:
  include/smb2/libsmb2.h  — SMB2_BATCH_*, struct smb2_batch_cb_data, declarations
  lib/smb2-batch.c        — new: the batches
  lib/sync.c              — the sync wrapper
  lib/libsmb2.syms        — export list entries

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("include/smb2/libsmb2.h", "smb2_batch_async("))

# ── include/smb2/libsmb2.h — public declarations, before smb2_rename() ───────
p.replace(
    "include/smb2/libsmb2.h",
    "/*\n"
    " * Async rename()\n"
    " *\n",
    "/*\n"
    " * BATCH: many small changes of one kind in flight on this connection, each\n"
    " * with its own result. Added by libsmb2-scripts.\n"
    " */\n"
    "/* Remove the files (paths), as smb2_unlink(). */\n"
    "#define SMB2_BATCH_UNLINK 1\n"
    "/* Remove the empty directories, as smb2_rmdir(). */\n"
    "#define SMB2_BATCH_RMDIR  2\n"
    "/* Create the directories, as smb2_mkdir(). */\n"
    "#define SMB2_BATCH_MKDIR  3\n"
    "/* Copy the files on the server: each path to the new file parts[i], which\n"
    " * is then renamed to dests[i], or removed when the copy failed. */\n"
    "#define SMB2_BATCH_COPY   4\n"
    "\n"
    "/* Flag for SMB2_BATCH_COPY: replace a file that is at dests[i]. Without\n"
    " * it that copy fails with -EEXIST. */\n"
    "#define SMB2_BATCH_REPLACE 0x00000001\n"
    "/* Flag for SMB2_BATCH_COPY: the status of a file that was copied is its\n"
    " * bytes, not 0, which its size of a moment before need not be. */\n"
    "#define SMB2_BATCH_COPIED  0x00000002\n"
    "\n"
    "struct smb2_batch_cb_data {\n"
    "        int n;\n"
    "        /* For each path 0 (with SMB2_BATCH_COPIED the bytes copied) or a\n"
    "         * -errno: -ECANCELED for one that was not\n"
    "         * started, as the connection failed, a request timed out or the\n"
    "         * call was interrupted; -E2BIG for a copy of more than 16 MiB. */\n"
    "        const int *status;\n"
    "};\n"
    "\n"
    "/*\n"
    " * Async batch(): the n changes op of paths, at most window in flight, fewer\n"
    " * while the connection holds few credits. They are done in any order, so\n"
    " * none may depend on another. parts and dests are for SMB2_BATCH_COPY, NULL\n"
    " * otherwise. The names are copied.\n"
    " *\n"
    " * Returns\n"
    " *  0     : The operation was initiated. Result of the operation will be\n"
    " *          reported through the callback function, which may run before\n"
    " *          this returns.\n"
    " * -errno : There was an error. The callback function will not be invoked.\n"
    " *\n"
    " * The callback is invoked once, when nothing is in flight any more, with\n"
    " * command_data struct smb2_batch_cb_data, which is automatically freed, and\n"
    " * status:\n"
    " *      0 : Every path was tried, and has its own result.\n"
    " * -errno : The connection failed, a request timed out or the call was\n"
    " *          interrupted: the paths have the results known by then.\n"
    " */\n"
    "int smb2_batch_async(struct smb2_context *smb2, int op, uint32_t flags,\n"
    "                     const char *const *paths, const char *const *parts,\n"
    "                     const char *const *dests, int n, int window,\n"
    "                     smb2_command_cb cb, void *cb_data);\n"
    "\n"
    "/*\n"
    " * Sync batch(). Returns 0 or -errno as the callback of smb2_batch_async(),\n"
    " * with the n results in status, or -errno when the batch could not start or\n"
    " * its wait failed: those that ended by then have theirs, the rest is\n"
    " * -ECANCELED.\n"
    " */\n"
    "int smb2_batch(struct smb2_context *smb2, int op, uint32_t flags,\n"
    "               const char *const *paths, const char *const *parts,\n"
    "               const char *const *dests, int n, int window, int *status);\n"
    "\n"
    "/*\n"
    " * Async rename()\n"
    " *\n",
)

# ── lib/smb2-batch.c ─────────────────────────────────────────────────────────
p.create(
    "lib/smb2-batch.c",
    r'''/* -*-  mode:c; tab-width:8; c-basic-offset:8; indent-tabs-mode:nil;  -*- */
/*
 * dart_smb2: many small changes of a tree in flight on one connection (see
 * patch_batch.py).
 *
 * This library is free software; you can redistribute it and/or modify it
 * under the terms of the GNU Lesser General Public License as published by
 * the Free Software Foundation; either version 2.1 of the License, or (at
 * your option) any later version.
 */
#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#ifdef HAVE_STDINT_H
#include <stdint.h>
#endif

#ifdef HAVE_STDLIB_H
#include <stdlib.h>
#endif

#ifdef HAVE_STRING_H
#include <string.h>
#endif

#ifdef HAVE_TIME_H
#include <time.h>
#endif

#ifdef HAVE_SYS_TIME_H
#include <sys/time.h>
#endif

#include <errno.h>

#include "compat.h"

#include "portable-endian.h"
#include "slist.h"
#include "smb2.h"
#include "libsmb2.h"
#include "libsmb2-raw.h"
#include "libsmb2-private.h"

/* What one FSCTL_SRV_COPYCHUNK_WRITE carries on every server. */
#define BATCH_CHUNKS 16
#define BATCH_CHUNK_SIZE (1024 * 1024)

struct batch {
        int op;
        uint32_t flags;
        int n, window;
        /* the batch's own: the caller's may go once the call returns */
        char **paths, **parts, **dests;
        int *status;
        int next, in_flight;
        int starting;
        /* the NT status of what ended the connection or the call, or 0 */
        uint32_t stopped;
        smb2_command_cb cb;
        void *cb_data;
};

/* A copy, a step at a time. */
enum batch_step {
        BATCH_OPEN,
        BATCH_KEY,
        BATCH_COPY,
        BATCH_END,
        BATCH_REMOVE,
        BATCH_DONE
};

struct batch_item {
        struct batch *b;
        int i;
        enum batch_step step;
        /* the requests of the step whose callback has not run */
        int pending;
        /* the first failure: an NT status, or else a -errno of ours */
        uint32_t status;
        int err;
        int has_src, has_dst;
        /* the rename was sent, so its failure leaves the temporary file */
        int renamed;
        smb2_file_id src, dst;
        uint64_t size;
        struct smb2_pdu *ioctl;
        /* SRV_COPYCHUNK_COPY: the resume key, the count, the chunks */
        uint8_t copy[32 + 24 * BATCH_CHUNKS];
};

static void batch_start(struct smb2_context *smb2, struct batch *b);

static void
batch_free_names(char **names, int n)
{
        int i;

        if (names == NULL) {
                return;
        }
        for (i = 0; i < n; i++) {
                free(names[i]);
        }
        free(names);
}

static void
batch_free(struct batch *b)
{
        batch_free_names(b->paths, b->n);
        batch_free_names(b->parts, b->n);
        batch_free_names(b->dests, b->n);
        free(b->status);
        free(b);
}

static char **
batch_names(const char *const *names, int n)
{
        char **copy = calloc((size_t)n, sizeof(char *));
        int i;

        if (copy == NULL) {
                return NULL;
        }
        for (i = 0; i < n; i++) {
                copy[i] = names[i] != NULL ? strdup(names[i]) : NULL;
                if (copy[i] == NULL) {
                        batch_free_names(copy, n);
                        return NULL;
                }
        }
        return copy;
}

/* The entry of an item is done, with 0 or a -errno. */
static void
batch_ended(struct smb2_context *smb2, struct batch *b, int i, int rc)
{
        b->status[i] = rc;
        b->in_flight--;
        batch_start(smb2, b);
}

/* Whether status is of a connection or a call that has ended, and not of a
 * file: nothing more is started. */
static int
batch_ends(struct batch *b, uint32_t status)
{
        if (status != SMB2_STATUS_SHUTDOWN &&
            status != SMB2_STATUS_CANCELLED &&
            status != SMB2_STATUS_IO_TIMEOUT) {
                return 0;
        }
        if (b->stopped == 0) {
                b->stopped = status;
        }
        return 1;
}

/* smb2_unlink_async() and the like: a status that is a -errno. */
static void
batch_path_cb(struct smb2_context *smb2, int status,
              void *command_data, void *private_data)
{
        struct batch_item *it = private_data;
        struct batch *b = it->b;
        int i = it->i;

        (void)command_data;
        free(it);
        /* the errno alone does not tell: several statuses map to each */
        if (status < 0 &&
            status == -nterror_to_errno(smb2_get_nterror(smb2))) {
                batch_ends(b, (uint32_t)smb2_get_nterror(smb2));
        }
        batch_ended(smb2, b, i, status < 0 ? status : 0);
}

static void batch_copy_step(struct smb2_context *smb2, struct batch_item *it);

static int
batch_copy_failed(struct batch_item *it)
{
        return it->status != SMB2_STATUS_SUCCESS || it->err != 0;
}

/* A reply of the copy's step; the last one goes on. */
static void
batch_copy_cb(struct smb2_context *smb2, int status,
              void *command_data, void *private_data)
{
        struct batch_item *it = private_data;

        (void)command_data;
        if (status != SMB2_STATUS_SUCCESS && !batch_copy_failed(it)) {
                it->status = (uint32_t)status;
        }
        batch_ends(it->b, (uint32_t)status);
        if (--it->pending == 0) {
                batch_copy_step(smb2, it);
        }
}

static void
batch_src_cb(struct smb2_context *smb2, int status,
             void *command_data, void *private_data)
{
        struct batch_item *it = private_data;
        struct smb2_create_reply *rep = command_data;

        if (status == SMB2_STATUS_SUCCESS && rep != NULL) {
                memcpy(it->src, rep->file_id, SMB2_FD_SIZE);
                it->size = rep->end_of_file;
                it->has_src = 1;
        }
        batch_copy_cb(smb2, status, command_data, private_data);
}

static void
batch_dst_cb(struct smb2_context *smb2, int status,
             void *command_data, void *private_data)
{
        struct batch_item *it = private_data;
        struct smb2_create_reply *rep = command_data;

        if (status == SMB2_STATUS_SUCCESS && rep != NULL) {
                memcpy(it->dst, rep->file_id, SMB2_FD_SIZE);
                it->has_dst = 1;
        }
        batch_copy_cb(smb2, status, command_data, private_data);
}

static void
batch_key_cb(struct smb2_context *smb2, int status,
             void *command_data, void *private_data)
{
        struct batch_item *it = private_data;
        struct smb2_ioctl_reply *rep = command_data;

        /* on failure command_data is an error reply */
        if (status == SMB2_STATUS_SUCCESS) {
                if (rep != NULL && rep->output != NULL) {
                        memcpy(it->copy, rep->output,
                               SMB2_SRV_COPYCHUNK_RESUME_KEY_SIZE);
                        smb2_free_data(smb2, rep->output);
                } else if (!batch_copy_failed(it)) {
                        it->err = -EIO;
                }
        }
        batch_copy_cb(smb2, status, command_data, private_data);
}

static void
batch_chunks_cb(struct smb2_context *smb2, int status,
                void *command_data, void *private_data)
{
        struct batch_item *it = private_data;
        struct smb2_ioctl_reply *rep = command_data;
        struct smb2_srv_copychunk_reply *done = NULL;

        /* an error may come as an IOCTL reply too, with an output to free,
         * or as an error reply */
        if (rep != NULL && (status == SMB2_STATUS_SUCCESS ||
                            it->ioctl->ioctl_reply_format)) {
                done = rep->output;
        }
        if (status == SMB2_STATUS_SUCCESS && !batch_copy_failed(it) &&
            (done == NULL || done->total_bytes_written != it->size)) {
                /* less than all of it is for the caller to look at */
                it->err = -EIO;
        }
        if (done != NULL) {
                smb2_free_data(smb2, done);
        }
        batch_copy_cb(smb2, status, command_data, private_data);
}

static struct smb2_pdu *
batch_close_pdu(struct smb2_context *smb2, const uint8_t *id,
                struct batch_item *it)
{
        struct smb2_close_request req;

        memset(&req, 0, sizeof(req));
        memcpy(req.file_id, id, SMB2_FD_SIZE);
        return smb2_cmd_close_async(smb2, &req, batch_copy_cb, it);
}

static struct smb2_pdu *
batch_ioctl_pdu(struct smb2_context *smb2, uint32_t code, const uint8_t *id,
                void *input, uint32_t count, smb2_command_cb cb,
                struct batch_item *it)
{
        struct smb2_ioctl_request req;

        memset(&req, 0, sizeof(req));
        req.ctl_code = code;
        memcpy(req.file_id, id, SMB2_FD_SIZE);
        req.input = input;
        req.input_count = count;
        req.flags = SMB2_0_IOCTL_IS_FSCTL;
        return smb2_cmd_ioctl_async(smb2, &req, cb, it);
}

/* Queues pdu, with next after it in one compound for a pair.
 * Returns 0 when it did not: nothing was queued. */
static int
batch_queue(struct smb2_context *smb2, struct batch_item *it,
            struct smb2_pdu *pdu, struct smb2_pdu *next, int pair)
{
        if (pdu == NULL || (pair && next == NULL)) {
                if (pdu != NULL) {
                        smb2_free_pdu(smb2, pdu);
                }
                if (next != NULL) {
                        smb2_free_pdu(smb2, next);
                }
                if (!batch_copy_failed(it)) {
                        it->err = -ENOMEM;
                }
                return 0;
        }
        if (pair) {
                smb2_add_compound_pdu(smb2, pdu, next);
        }
        it->pending += pair ? 2 : 1;
        smb2_queue_pdu(smb2, pdu);
        return 1;
}

/* CREATE and the resume key of the source, and CREATE of the new file. */
static void
batch_copy_open(struct smb2_context *smb2, struct batch_item *it)
{
        struct smb2_create_request req;
        struct smb2_pdu *pdu, *next = NULL;

        memset(&req, 0, sizeof(req));
        req.requested_oplock_level = SMB2_OPLOCK_LEVEL_NONE;
        req.impersonation_level = SMB2_IMPERSONATION_IMPERSONATION;
        req.desired_access = SMB2_FILE_READ_DATA | SMB2_FILE_READ_EA |
                SMB2_FILE_READ_ATTRIBUTES;
        req.share_access = SMB2_FILE_SHARE_READ | SMB2_FILE_SHARE_WRITE;
        req.create_disposition = SMB2_FILE_OPEN;
        req.create_options = SMB2_FILE_NON_DIRECTORY_FILE;
        req.name = it->b->paths[it->i];
        pdu = smb2_cmd_create_async(smb2, &req, batch_src_cb, it);
        if (pdu != NULL) {
                next = batch_ioctl_pdu(smb2, SMB2_FSCTL_SRV_REQUEST_RESUME_KEY,
                                       compound_file_id, NULL, 0,
                                       batch_key_cb, it);
        }
        if (!batch_queue(smb2, it, pdu, next, 1)) {
                return;
        }
        /* DELETE, for the rename and the removal through this handle. */
        req.desired_access = SMB2_FILE_WRITE_DATA | SMB2_FILE_WRITE_EA |
                SMB2_FILE_WRITE_ATTRIBUTES | SMB2_FILE_READ_ATTRIBUTES |
                SMB2_DELETE;
        req.share_access |= SMB2_FILE_SHARE_DELETE;
        req.create_disposition = SMB2_FILE_CREATE;
        req.name = it->b->parts[it->i];
        pdu = smb2_cmd_create_async(smb2, &req, batch_dst_cb, it);
        batch_queue(smb2, it, pdu, NULL, 0);
}

static void
batch_copy_chunks(struct smb2_context *smb2, struct batch_item *it)
{
        uint64_t at = 0;
        uint32_t n = 0, le32;
        struct smb2_pdu *pdu;

        while (at < it->size) {
                uint32_t len = it->size - at > BATCH_CHUNK_SIZE ?
                        BATCH_CHUNK_SIZE : (uint32_t)(it->size - at);
                uint64_t le64 = htole64(at);
                uint8_t *chunk = it->copy + 32 + 24 * n;

                memcpy(chunk, &le64, 8);
                memcpy(chunk + 8, &le64, 8);
                le32 = htole32(len);
                memcpy(chunk + 16, &le32, 4);
                at += len;
                n++;
        }
        le32 = htole32(n);
        memcpy(it->copy + SMB2_SRV_COPYCHUNK_RESUME_KEY_SIZE, &le32, 4);
        pdu = batch_ioctl_pdu(smb2, SMB2_FSCTL_SRV_COPYCHUNK_WRITE, it->dst,
                              it->copy, 32 + 24 * n, batch_chunks_cb, it);
        it->ioctl = pdu;
        batch_queue(smb2, it, pdu, NULL, 0);
}

/* The CLOSE after the rename or the removal. ksmbd takes the session of a
 * related CLOSE from a CREATE only, and refuses this one: the file is closed
 * on its own then. */
static void
batch_dst_closed_cb(struct smb2_context *smb2, int status,
                    void *command_data, void *private_data)
{
        struct batch_item *it = private_data;

        if ((uint32_t)status == SMB2_STATUS_INVALID_PARAMETER) {
                batch_queue(smb2, it, batch_close_pdu(smb2, it->dst, it),
                            NULL, 0);
                status = SMB2_STATUS_SUCCESS;
        }
        batch_copy_cb(smb2, status, command_data, private_data);
}

/* The new file takes its place, or goes when the copy failed, through its
 * handle and with its CLOSE; and the CLOSE of the source. */
static void
batch_copy_end(struct smb2_context *smb2, struct batch_item *it)
{
        struct smb2_set_info_request req;
        struct smb2_file_rename_info rename;
        struct smb2_file_disposition_info gone;
        struct smb2_pdu *pdu, *next = NULL;
        char *name = NULL, *c;

        if (it->has_dst) {
                memset(&req, 0, sizeof(req));
                req.info_type = SMB2_0_INFO_FILE;
                memcpy(req.file_id, it->dst, SMB2_FD_SIZE);
                if (batch_copy_failed(it)) {
                        memset(&gone, 0, sizeof(gone));
                        gone.delete_pending = 1;
                        req.file_info_class = SMB2_FILE_DISPOSITION_INFORMATION;
                        req.input_data = &gone;
                } else {
                        name = strdup(it->b->dests[it->i]);
                        for (c = name; c != NULL && *c; c++) {
                                if (*c == '/') {
                                        *c = '\\';
                                }
                        }
                        memset(&rename, 0, sizeof(rename));
                        rename.replace_if_exist =
                                (it->b->flags & SMB2_BATCH_REPLACE) != 0;
                        rename.file_name = (const uint8_t *)name;
                        req.file_info_class = SMB2_FILE_RENAME_INFORMATION;
                        req.input_data = &rename;
                }
                pdu = NULL;
                if (batch_copy_failed(it) || name != NULL) {
                        pdu = smb2_cmd_set_info_async(smb2, &req,
                                                      batch_copy_cb, it);
                }
                free(name);
                it->renamed = !batch_copy_failed(it) && pdu != NULL;
                if (pdu != NULL) {
                        struct smb2_close_request creq;

                        memset(&creq, 0, sizeof(creq));
                        memcpy(creq.file_id, compound_file_id, SMB2_FD_SIZE);
                        next = smb2_cmd_close_async(smb2, &creq,
                                                    batch_dst_closed_cb, it);
                }
                batch_queue(smb2, it, pdu, next, 1);
        }
        if (it->has_src) {
                batch_queue(smb2, it, batch_close_pdu(smb2, it->src, it),
                            NULL, 0);
        }
}

/* The answer to the removal changes nothing: the rename's failure is the
 * copy's. */
static void
batch_removed_cb(struct smb2_context *smb2, int status,
                 void *command_data, void *private_data)
{
        struct batch_item *it = private_data;

        (void)status;
        (void)command_data;
        if (--it->pending == 0) {
                batch_copy_step(smb2, it);
        }
}

static void
batch_copy_step(struct smb2_context *smb2, struct batch_item *it)
{
        struct batch *b = it->b;
        int i = it->i, rc;

        while (it->pending == 0 && it->step != BATCH_DONE) {
                /* Held, so that a request that completes as it is queued
                 * does not run the next step inside this one. */
                it->pending = 1;
                switch (it->step) {
                case BATCH_OPEN:
                        it->step = BATCH_KEY;
                        batch_copy_open(smb2, it);
                        break;
                case BATCH_KEY:
                        it->step = BATCH_COPY;
                        /* ksmbd makes the key from the file id of the
                         * request, which in the compound is all ones: ask
                         * again with the one the CREATE returned. */
                        if (it->size > 0 && !batch_copy_failed(it) &&
                            !memcmp(it->copy, compound_file_id,
                                    SMB2_FD_SIZE)) {
                                batch_queue(smb2, it, batch_ioctl_pdu(smb2,
                                        SMB2_FSCTL_SRV_REQUEST_RESUME_KEY,
                                        it->src, NULL, 0, batch_key_cb, it),
                                            NULL, 0);
                        }
                        break;
                case BATCH_COPY:
                        it->step = BATCH_END;
                        if (it->size > (uint64_t)BATCH_CHUNKS *
                            BATCH_CHUNK_SIZE && !batch_copy_failed(it)) {
                                it->err = -E2BIG;
                        }
                        if (it->size > 0 && !batch_copy_failed(it)) {
                                batch_copy_chunks(smb2, it);
                        }
                        break;
                case BATCH_END:
                        it->step = BATCH_REMOVE;
                        /* On a closed connection the server closes them; on
                         * one that does not answer this would only wait for
                         * its timeout once more. */
                        if (it->status == SMB2_STATUS_IO_TIMEOUT) {
                                break;
                        }
                        if (SMB2_VALID_SOCKET(smb2->fd)) {
                                batch_copy_end(smb2, it);
                        } else if (!batch_copy_failed(it)) {
                                it->status = SMB2_STATUS_SHUTDOWN;
                        }
                        break;
                case BATCH_REMOVE:
                        it->step = BATCH_DONE;
                        if (!it->renamed || !batch_copy_failed(it) ||
                            it->status == SMB2_STATUS_IO_TIMEOUT ||
                            !SMB2_VALID_SOCKET(smb2->fd)) {
                                break;
                        }
                        it->pending++;
                        if (smb2_unlink_async(smb2, b->parts[i],
                                              batch_removed_cb, it) < 0) {
                                it->pending--;
                        }
                        break;
                case BATCH_DONE:
                        break;
                }
                it->pending--;
        }
        if (it->pending > 0) {
                return;
        }
        rc = it->status != SMB2_STATUS_SUCCESS ?
                -nterror_to_errno(it->status) : it->err;
        if (rc == 0 && batch_copy_failed(it)) {
                /* END_OF_FILE has no errno: the source shrank */
                rc = -EIO;
        } else if (rc == 0 && (b->flags & SMB2_BATCH_COPIED)) {
                /* 16 MiB at most */
                rc = (int)it->size;
        }
        free(it);
        batch_ended(smb2, b, i, rc);
}

/* How many may be in flight now. A copy charges three credits at once, the
 * rest two or three; a quarter of what is held leaves some for the other
 * requests of the connection. */
static int
batch_room(struct smb2_context *smb2, struct batch *b)
{
        int by_credits = smb2->credits / 4;

        if (by_credits < 1) {
                by_credits = 1;
        }
        return b->window < by_credits ? b->window : by_credits;
}

/* Starts what the window has room for; reports once all is done. */
static void
batch_start(struct smb2_context *smb2, struct batch *b)
{
        struct smb2_batch_cb_data data;

        if (b->starting) {
                return;
        }
        b->starting = 1;
        while (b->stopped == 0 && b->next < b->n &&
               b->in_flight < batch_room(smb2, b)) {
                struct batch_item *it;
                const char *path = b->paths[b->next];
                int rc = 0;

                if (!SMB2_VALID_SOCKET(smb2->fd)) {
                        batch_ends(b, SMB2_STATUS_SHUTDOWN);
                        break;
                }
                it = calloc(1, sizeof(*it));
                if (it == NULL) {
                        b->status[b->next++] = -ENOMEM;
                        continue;
                }
                it->b = b;
                it->i = b->next++;
                b->in_flight++;
                switch (b->op) {
                case SMB2_BATCH_UNLINK:
                        rc = smb2_unlink_async(smb2, path, batch_path_cb, it);
                        break;
                case SMB2_BATCH_RMDIR:
                        rc = smb2_rmdir_async(smb2, path, batch_path_cb, it);
                        break;
                case SMB2_BATCH_MKDIR:
                        rc = smb2_mkdir_async(smb2, path, batch_path_cb, it);
                        break;
                default:
                        batch_copy_step(smb2, it);
                        break;
                }
                if (rc < 0) {
                        /* not queued: no callback */
                        batch_path_cb(smb2, rc, NULL, it);
                }
        }
        b->starting = 0;
        if (b->in_flight > 0 || (b->stopped == 0 && b->next < b->n)) {
                return;
        }
        data.n = b->n;
        data.status = b->status;
        if (b->stopped != 0) {
                /* a copy's own callbacks do not record it */
                smb2_set_nterror(smb2, b->stopped, "Batch failed with (0x%08x) %s",
                                 b->stopped, nterror_to_str(b->stopped));
        }
        b->cb(smb2, -nterror_to_errno(b->stopped), &data, b->cb_data);
        batch_free(b);
}

int
smb2_batch_async(struct smb2_context *smb2, int op, uint32_t flags,
                 const char *const *paths, const char *const *parts,
                 const char *const *dests, int n, int window,
                 smb2_command_cb cb, void *cb_data)
{
        struct batch *b;
        int i;

        if (smb2 == NULL) {
                return -EINVAL;
        }
        if (paths == NULL || n < 1 || window < 1 || cb == NULL ||
            op < SMB2_BATCH_UNLINK || op > SMB2_BATCH_COPY ||
            (flags & ~(SMB2_BATCH_REPLACE | SMB2_BATCH_COPIED)) ||
            (op == SMB2_BATCH_COPY && (parts == NULL || dests == NULL))) {
                smb2_set_error(smb2, "Invalid argument");
                return -EINVAL;
        }
        if (!SMB2_VALID_SOCKET(smb2->fd)) {
                smb2_set_error(smb2, "Not connected to a server");
                return -ENOTCONN;
        }
        b = calloc(1, sizeof(*b));
        if (b == NULL) {
                smb2_set_error(smb2, "Failed to allocate a batch");
                return -ENOMEM;
        }
        b->op = op;
        b->flags = flags;
        b->n = n;
        b->window = window;
        b->cb = cb;
        b->cb_data = cb_data;
        b->status = calloc((size_t)n, sizeof(int));
        b->paths = batch_names(paths, n);
        if (op == SMB2_BATCH_COPY) {
                b->parts = batch_names(parts, n);
                b->dests = batch_names(dests, n);
        }
        if (b->status == NULL || b->paths == NULL ||
            (op == SMB2_BATCH_COPY && (b->parts == NULL || b->dests == NULL))) {
                batch_free(b);
                smb2_set_error(smb2, "Failed to allocate a batch");
                return -ENOMEM;
        }
        /* what is never started */
        for (i = 0; i < n; i++) {
                b->status[i] = -ECANCELED;
        }
        batch_start(smb2, b);
        return 0;
}
''',
)

# ── lib/sync.c — the sync wrapper, before smb2_mkdir() ───────────────────────
p.require("lib/sync.c", "static int wait_for_reply(")
p.replace(
    "lib/sync.c",
    "int smb2_mkdir(struct smb2_context *smb2, const char *path)\n"
    "{\n",
    "/* dart_smb2: smb2_batch() (see patch_batch.py). */\n"
    "struct sync_batch_cb_data {\n"
    "        struct sync_cb_data cb;\n"
    "        int *status;\n"
    "};\n"
    "\n"
    "static void sync_batch_cb(struct smb2_context *smb2, int status,\n"
    "                          void *command_data, void *private_data)\n"
    "{\n"
    "        struct sync_batch_cb_data *cb_data = private_data;\n"
    "        struct smb2_batch_cb_data *done = command_data;\n"
    "\n"
    "        (void)smb2;\n"
    "        if ((uint32_t)cb_data->cb.status == SMB2_STATUS_CANCELLED) {\n"
    "                free(cb_data);\n"
    "                return;\n"
    "        }\n"
    "        cb_data->cb.is_finished = 1;\n"
    "        cb_data->cb.status = status;\n"
    "        memcpy(cb_data->status, done->status, (size_t)done->n * sizeof(int));\n"
    "}\n"
    "\n"
    "int smb2_batch(struct smb2_context *smb2, int op, uint32_t flags,\n"
    "               const char *const *paths, const char *const *parts,\n"
    "               const char *const *dests, int n, int window, int *status)\n"
    "{\n"
    "        struct sync_batch_cb_data *cb_data;\n"
    "        int i, rc;\n"
    "\n"
    "        if (status == NULL) {\n"
    "                smb2_set_error(smb2, \"Invalid argument\");\n"
    "                return -EINVAL;\n"
    "        }\n"
    "        for (i = 0; i < n; i++) {\n"
    "                status[i] = -ECANCELED;\n"
    "        }\n"
    "        cb_data = calloc(1, sizeof(struct sync_batch_cb_data));\n"
    "        if (cb_data == NULL) {\n"
    "                smb2_set_error(smb2, \"Failed to allocate sync_cb_data\");\n"
    "                return -ENOMEM;\n"
    "        }\n"
    "        cb_data->status = status;\n"
    "        rc = smb2_batch_async(smb2, op, flags, paths, parts, dests, n, window,\n"
    "                              sync_batch_cb, cb_data);\n"
    "        if (rc < 0) {\n"
    "                goto out;\n"
    "        }\n"
    "        rc = wait_for_reply(smb2, &cb_data->cb);\n"
    "        if (rc < 0) {\n"
    "                if (cb_data->cb.is_finished) {\n"
    "                        goto out;\n"
    "                }\n"
    "                cb_data->cb.status = SMB2_STATUS_CANCELLED;\n"
    "                return rc;\n"
    "        }\n"
    "        rc = cb_data->cb.status;\n"
    " out:\n"
    "        free(cb_data);\n"
    "        return rc;\n"
    "}\n"
    "\n"
    "int smb2_mkdir(struct smb2_context *smb2, const char *path)\n"
    "{\n",
)

# ── lib/libsmb2.syms — export list, kept in byte order ───────────────────────
p.replace(
    "lib/libsmb2.syms",
    "\nsmb2_alloc_init\n",
    "\nsmb2_alloc_init\n"
    "smb2_batch\n"
    "smb2_batch_async\n",
)

p.done("Patched: smb2_batch added (libsmb2.h, smb2-batch.c, sync.c, libsmb2.syms)")
