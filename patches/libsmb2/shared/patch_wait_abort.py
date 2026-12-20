# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Complete what is queued when the wait of a sync call fails.

A sync call that gave up waiting (smb2_service() failed on a reply it
could not parse, poll() failed, the connection never came) left its PDU
queued and returned. The PDU's callback still pointed at the file handle,
whose own callback and data the next call on that handle replaced; and a
PDU whose reply had started to arrive stayed in smb2->pdu, where nothing
completed it. smb2_destroy_context() then completed every PDU it found
with SMB2_STATUS_SHUTDOWN, and those callbacks read the data of calls
that had returned and freed it long before: a use after free on
smb2_destroy_context(), after a fsync, a stat or a close whose reply was
malformed and a later call on the same handle.

wait_for_reply() now completes every queued PDU with SMB2_STATUS_SHUTDOWN
before it reports the failure, while the data their callbacks reach is
that of the call that is failing. The error the caller reads stays the one
of the failure. A call whose callback has run this way frees its own data
in place of leaving it to a callback that will not come again, as
smb2_close() already did. stat, fstat and statvfs do the same upstream
since c94a9e1 and are left as they are.

A call on a context whose connection is gone (closed by a failure, or by
patch_reply_stall_timeout.py) waited for its whole timeout before it said
so. It now fails at once with "Not connected to a server"; a connect,
whose socket is not there yet, waits as before.

smb2_set_interrupt_fd() gives the context a descriptor the wait polls
beside the socket, and the token of the call in progress. The descriptor
brings tokens; once the call's own comes, the call returns -ECANCELED at
once (others, of calls already over, are dropped) and the connection
stays up: its PDUs become orphans,
as other clients keep a cancelled request (MS-SMB2 3.2.4.24: the server
answers every request, cancelled or not). Their callbacks run now with
SMB2_STATUS_SHUTDOWN and an orphan callback takes their place; the
buffers of the caller they reach (a READ's destination, a WRITE's data)
are copied into buffers of the PDU, also mid-reply or mid-send; each one
stays queued until its reply is read, so the stream keeps its framing and
the credits come back; a sent one gets a CANCEL; a handle the call opened
and would have closed (a CREATE with no CLOSE behind it, a listing cut
short) is closed when the reply comes. A connect is not interrupted.

The callbacks run as requests become orphans may queue more, which
become orphans in turn, round after round. A round makes orphans of all
its requests or of none: the copies and the state of each orphan are
allocated before any request changes, so memory that runs out in the
first round fails the call as a failed wait, with nothing changed. Once
there are orphans, the call can no longer fail that way: the failed
wait would free them, the PDU an open or an opendir still reads among
them. When memory runs out later, or the callbacks keep queuing for 16
rounds, the requests that are no orphans complete with
SMB2_STATUS_SHUTDOWN, the connection closes, since they may be half
written or sent already, the orphans stay queued until the context is
destroyed or the next call's wait fails, and the call still returns
-ECANCELED, its error saying why.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402


p = Patch(sys.argv[1], sentinel=("lib/sync.c", "sync_abort_pdus"))

# ── wait_for_reply() becomes the wait and what follows a failed one ──────────
p.replace(
    "lib/sync.c",
    "static int wait_for_reply(struct smb2_context *smb2,\n"
    "                          struct sync_cb_data *cb_data)\n"
    "{\n"
    "        time_t t = time(NULL);\n",
    "/* dart_smb2: complete every queued PDU with SMB2_STATUS_SHUTDOWN, as\n"
    " * smb2_destroy_context() does, and keep the error of the failure that\n"
    " * led here (see patch_wait_abort.py). A PDU its caller frees is left to\n"
    " * it. */\n"
    "static void sync_abort_pdus(struct smb2_context *smb2)\n"
    "{\n"
    "        char *error = strdup(smb2_get_error(smb2));\n"
    "        int nterror = smb2->nterror;\n"
    "\n"
    "        while (smb2->outqueue || smb2->pdu || smb2->next_pdu ||\n"
    "               smb2->waitqueue) {\n"
    "                while (smb2->outqueue) {\n"
    "                        struct smb2_pdu *pdu = smb2->outqueue;\n"
    "                        struct smb2_pdu *p;\n"
    "\n"
    "                        smb2->outqueue = pdu->next;\n"
    "                        for (p = pdu; p; p = p->next_compound) {\n"
    "                                if (p->cb) {\n"
    "                                        p->cb(smb2, SMB2_STATUS_SHUTDOWN,\n"
    "                                              NULL, p->cb_data);\n"
    "                                }\n"
    "                        }\n"
    "                        if (!pdu->caller_frees_pdu) {\n"
    "                                smb2_free_pdu(smb2, pdu);\n"
    "                        }\n"
    "                }\n"
    "                if (smb2->pdu) {\n"
    "                        struct smb2_pdu *pdu = smb2->pdu;\n"
    "\n"
    "                        smb2->pdu = NULL;\n"
    "                        if (pdu_on_list(smb2->waitqueue, pdu)) {\n"
    "                                continue;\n"
    "                        }\n"
    "                        if (pdu->cb) {\n"
    "                                pdu->cb(smb2, SMB2_STATUS_SHUTDOWN, NULL,\n"
    "                                        pdu->cb_data);\n"
    "                        }\n"
    "                        if (!pdu->caller_frees_pdu) {\n"
    "                                smb2_free_pdu(smb2, pdu);\n"
    "                        }\n"
    "                }\n"
    "                if (smb2->next_pdu) {\n"
    "                        struct smb2_pdu *pdu = smb2->next_pdu;\n"
    "\n"
    "                        smb2->next_pdu = NULL;\n"
    "                        if (pdu_on_list(smb2->waitqueue, pdu)) {\n"
    "                                continue;\n"
    "                        }\n"
    "                        if (pdu->cb) {\n"
    "                                pdu->cb(smb2, SMB2_STATUS_SHUTDOWN, NULL,\n"
    "                                        pdu->cb_data);\n"
    "                        }\n"
    "                        if (!pdu->caller_frees_pdu) {\n"
    "                                smb2_free_pdu(smb2, pdu);\n"
    "                        }\n"
    "                }\n"
    "                while (smb2->waitqueue) {\n"
    "                        struct smb2_pdu *pdu = smb2->waitqueue;\n"
    "\n"
    "                        smb2->waitqueue = pdu->next;\n"
    "                        if (pdu->cb) {\n"
    "                                pdu->cb(smb2, SMB2_STATUS_SHUTDOWN, NULL,\n"
    "                                        pdu->cb_data);\n"
    "                        }\n"
    "                        if (!pdu->caller_frees_pdu) {\n"
    "                                smb2_free_pdu(smb2, pdu);\n"
    "                        }\n"
    "                }\n"
    "        }\n"
    "        smb2_free_iovector(smb2, &smb2->in);\n"
    "        smb2->in.num_done = 0;\n"
    "        if (error) {\n"
    "                smb2_set_error(smb2, \"%s\", error);\n"
    "                free(error);\n"
    "        }\n"
    "        smb2->nterror = nterror;\n"
    "}\n"
    "\n"
    "static int wait_for_reply_inner(struct smb2_context *smb2,\n"
    "                                struct sync_cb_data *cb_data);\n"
    "\n"
    "/* dart_smb2: the wait of a sync call. A call on a connection that is\n"
    " * gone fails at once, and a wait that fails completes what is queued\n"
    " * (see patch_wait_abort.py). */\n"
    "static int wait_for_reply(struct smb2_context *smb2,\n"
    "                          struct sync_cb_data *cb_data)\n"
    "{\n"
    "        int rc;\n"
    "\n"
    "        if (!SMB2_VALID_SOCKET(smb2->fd) &&\n"
    "            smb2->connecting_fds_count == 0 &&\n"
    "            cb_data != &smb2->connect_cb_data) {\n"
    "                smb2_set_error(smb2, \"Not connected to a server\");\n"
    "                sync_abort_pdus(smb2);\n"
    "                return -1;\n"
    "        }\n"
    "        rc = wait_for_reply_inner(smb2, cb_data);\n"
    "        if (rc < 0) {\n"
    "                sync_abort_pdus(smb2);\n"
    "        }\n"
    "        return rc;\n"
    "}\n"
    "\n"
    "static int wait_for_reply_inner(struct smb2_context *smb2,\n"
    "                                struct sync_cb_data *cb_data)\n"
    "{\n"
    "        time_t t = time(NULL);\n",
)

# ── the calls that left their data to the callback ───────────────────────────
# A call whose callback has run frees its data at `out`, as smb2_close().
p.replace(
    "lib/sync.c",
    "        if (rc < 0) {\n"
    "                cb_data->status = SMB2_STATUS_CANCELLED;\n"
    "                return rc;\n",
    "        if (rc < 0) {\n"
    "                if (cb_data->is_finished) {\n"
    "                        goto out;\n"
    "                }\n"
    "                cb_data->status = SMB2_STATUS_CANCELLED;\n"
    "                return rc;\n",
    count=17,
)
p.replace(
    "lib/sync.c",
    "                cb_data->status = SMB2_STATUS_CANCELLED;\n"
    "                return NULL;\n",
    "                if (cb_data->is_finished) {\n"
    "                        free(cb_data);\n"
    "                        return NULL;\n"
    "                }\n"
    "                cb_data->status = SMB2_STATUS_CANCELLED;\n"
    "                return NULL;\n",
    count=2,
)

# ── interruptible sync calls: the API ────────────────────────────────────────
p.replace(
    "include/smb2/libsmb2.h",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds);\n",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds);\n"
    "\n"
    "/*\n"
    " * dart_smb2: a non-blocking descriptor the wait of a sync call polls\n"
    " * beside the socket, which brings 8-byte tokens in host byte order (a\n"
    " * pipe, or datagrams on Windows). Once the token given comes, the call\n"
    " * returns -ECANCELED and the connection stays up: the call's requests\n"
    " * are left to complete without it. Other tokens are read and dropped.\n"
    " * The descriptor stays the caller's, to close. A token of 0, or\n"
    " * SMB2_INVALID_SOCKET, removes it. A connect is not interrupted.\n"
    " * Every request queued when the token comes is taken as the call's:\n"
    " * keep no async request of your own (a notify, a pipelined read) in\n"
    " * flight on a context you interrupt. Should memory run out as the\n"
    " * call is interrupted, it fails as a wait that failed; should it run\n"
    " * out once some requests are left to complete, or should their\n"
    " * callbacks keep queuing requests, the connection is closed and the\n"
    " * call still returns -ECANCELED, smb2_get_error() saying why.\n"
    " */\n"
    "int smb2_set_interrupt_fd(struct smb2_context *smb2, t_socket fd,\n"
    "                          uint64_t token);\n",
)
p.replace(
    "lib/libsmb2.syms",
    "smb2_set_timeout\n",
    "smb2_set_timeout\n"
    "smb2_set_interrupt_fd\n",
)

# ── the state ────────────────────────────────────────────────────────────────
p.replace(
    "include/libsmb2-private.h",
    "        struct sync_cb_data connect_cb_data;\n",
    "        struct sync_cb_data connect_cb_data;\n"
    "\n"
    "        /* dart_smb2: what interrupts a sync call (see\n"
    "         * patch_wait_abort.py) */\n"
    "        t_socket interrupt_fd;\n"
    "        int has_interrupt_fd;\n"
    "        uint64_t interrupt_token;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        unsigned char *crypt;\n"
    "        time_t timeout;\n"
    "};\n",
    "        unsigned char *crypt;\n"
    "        time_t timeout;\n"
    "\n"
    "        /* dart_smb2: the request of an interrupted sync call, left to\n"
    "         * complete on its own (see patch_wait_abort.py) */\n"
    "        int orphaned;\n"
    "};\n",
)

# ── the orphans and the interruptible wait ───────────────────────────────────
p.replace(
    "lib/sync.c",
    "#include \"compat.h\"\n",
    "#include \"compat.h\"\n"
    "\n"
    "#ifndef _WIN32\n"
    "#include <unistd.h>\n"
    "#endif\n"
    "#include \"slist.h\"\n",
)
p.replace(
    "lib/sync.c",
    "static int wait_for_reply_inner(struct smb2_context *smb2,\n"
    "                                struct sync_cb_data *cb_data);\n",
    "static int wait_for_reply_inner(struct smb2_context *smb2,\n"
    "                                struct sync_cb_data *cb_data);\n"
    "\n"
    "/* dart_smb2: interruptible sync calls (see patch_wait_abort.py). */\n"
    "int smb2_set_interrupt_fd(struct smb2_context *smb2, t_socket fd,\n"
    "                          uint64_t token)\n"
    "{\n"
    "        smb2->interrupt_fd = fd;\n"
    "        smb2->has_interrupt_fd = token != 0 && SMB2_VALID_SOCKET(fd);\n"
    "        smb2->interrupt_token = token;\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "/* Reads every token waiting on the interrupt descriptor: 1 when the\n"
    " * call's own is among them. */\n"
    "static int sync_interrupted(struct smb2_context *smb2)\n"
    "{\n"
    "        uint64_t tokens[8];\n"
    "        int hit = 0, i, n;\n"
    "\n"
    "        for (;;) {\n"
    "#ifdef _WIN32\n"
    "                n = recv(smb2->interrupt_fd, (char *)tokens,\n"
    "                         sizeof(tokens), 0);\n"
    "#else\n"
    "                n = (int)read(smb2->interrupt_fd, tokens, sizeof(tokens));\n"
    "#endif\n"
    "                if (n <= 0) {\n"
    "                        return hit;\n"
    "                }\n"
    "                for (i = 0; i < n / (int)sizeof(tokens[0]); i++) {\n"
    "                        if (tokens[i] == smb2->interrupt_token) {\n"
    "                                hit = 1;\n"
    "                        }\n"
    "                }\n"
    "        }\n"
    "}\n"
    "\n"
    "/* What the reply of an orphan still has to do: free what libsmb2\n"
    " * allocated for it (the data of a QUERY_INFO or an IOCTL, which the\n"
    " * callback of the call would have freed), close the handle it opens (a\n"
    " * CREATE that nothing of its call closes), or the one of a listing (a\n"
    " * QUERY_DIRECTORY on a handle of its own). */\n"
    "struct sync_orphan {\n"
    "        uint16_t command;\n"
    "        int close_created;\n"
    "        int close_listed;\n"
    "        smb2_file_id file_id;\n"
    "};\n"
    "\n"
    "static void sync_orphan_cb(struct smb2_context *smb2, int status,\n"
    "                           void *command_data, void *private_data);\n"
    "\n"
    "static void sync_orphan_close(struct smb2_context *smb2,\n"
    "                              const uint8_t *file_id)\n"
    "{\n"
    "        struct smb2_close_request req;\n"
    "        struct smb2_pdu *pdu;\n"
    "\n"
    "        memset(&req, 0, sizeof(req));\n"
    "        memcpy(req.file_id, file_id, SMB2_FD_SIZE);\n"
    "        pdu = smb2_cmd_close_async(smb2, &req, sync_orphan_cb, NULL);\n"
    "        if (pdu != NULL) {\n"
    "                pdu->orphaned = 1;\n"
    "                smb2_queue_pdu(smb2, pdu);\n"
    "        }\n"
    "}\n"
    "\n"
    "/* The callback of an orphan: the reply has nobody to go to. */\n"
    "static void sync_orphan_cb(struct smb2_context *smb2, int status,\n"
    "                           void *command_data, void *private_data)\n"
    "{\n"
    "        struct sync_orphan *o = private_data;\n"
    "\n"
    "        if (o == NULL) {\n"
    "                return;\n"
    "        }\n"
    "        if (status == SMB2_STATUS_SUCCESS && command_data != NULL) {\n"
    "                if (o->command == SMB2_QUERY_INFO) {\n"
    "                        struct smb2_query_info_reply *rep = command_data;\n"
    "\n"
    "                        smb2_free_data(smb2, rep->output_buffer);\n"
    "                } else if (o->command == SMB2_IOCTL) {\n"
    "                        struct smb2_ioctl_reply *rep = command_data;\n"
    "\n"
    "                        smb2_free_data(smb2, rep->output);\n"
    "                }\n"
    "        }\n"
    "        if (status == SMB2_STATUS_SHUTDOWN) {\n"
    "                return;\n"
    "        }\n"
    "        if (o->close_created && status == SMB2_STATUS_SUCCESS &&\n"
    "            command_data != NULL) {\n"
    "                struct smb2_create_reply *rep = command_data;\n"
    "\n"
    "                sync_orphan_close(smb2, rep->file_id);\n"
    "        }\n"
    "        if (o->close_listed) {\n"
    "                sync_orphan_close(smb2, o->file_id);\n"
    "        }\n"
    "}\n"
    "\n"
    "/* Copies every vector of v that the PDU does not own (free == NULL, and\n"
    " * not inside the PDU itself, as its header is) into a buffer it owns,\n"
    " * and points the vectors of smb2->in that reached into the old one at\n"
    " * the copy: the bytes are the same, so a reply half read, or a request\n"
    " * half written, goes on as it was. */\n"
    "static int sync_evacuate(struct smb2_context *smb2, struct smb2_pdu *pdu,\n"
    "                         struct smb2_io_vectors *v)\n"
    "{\n"
    "        int i, j;\n"
    "\n"
    "        for (i = 0; i < v->niov; i++) {\n"
    "                struct smb2_iovec *iov = &v->iov[i];\n"
    "                uint8_t *copy;\n"
    "\n"
    "                if (iov->free != NULL || iov->len == 0 ||\n"
    "                    iov->buf == NULL ||\n"
    "                    (iov->buf >= (uint8_t *)pdu &&\n"
    "                     iov->buf < (uint8_t *)(pdu + 1))) {\n"
    "                        continue;\n"
    "                }\n"
    "                copy = malloc(iov->len);\n"
    "                if (copy == NULL) {\n"
    "                        return -1;\n"
    "                }\n"
    "                memcpy(copy, iov->buf, iov->len);\n"
    "                for (j = 0; j < smb2->in.niov; j++) {\n"
    "                        struct smb2_iovec *in = &smb2->in.iov[j];\n"
    "\n"
    "                        if (in->free == NULL && in->buf >= iov->buf &&\n"
    "                            in->buf < iov->buf + iov->len) {\n"
    "                                in->buf = copy + (in->buf - iov->buf);\n"
    "                        }\n"
    "                }\n"
    "                iov->buf = copy;\n"
    "                iov->free = free;\n"
    "        }\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "static int sync_has_pdu(struct smb2_pdu **pdus, int n,\n"
    "                        struct smb2_pdu *pdu)\n"
    "{\n"
    "        int i;\n"
    "\n"
    "        for (i = 0; i < n; i++) {\n"
    "                if (pdus[i] == pdu) {\n"
    "                        return 1;\n"
    "                }\n"
    "        }\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "static int sync_add_pdu(struct smb2_pdu ***pdus, int *n, int *cap,\n"
    "                        struct smb2_pdu *pdu)\n"
    "{\n"
    "        if (pdu == NULL || pdu->orphaned || sync_has_pdu(*pdus, *n, pdu)) {\n"
    "                return 0;\n"
    "        }\n"
    "        if (*n == *cap) {\n"
    "                struct smb2_pdu **more;\n"
    "\n"
    "                *cap = *cap ? *cap * 2 : 16;\n"
    "                more = realloc(*pdus, *cap * sizeof(**pdus));\n"
    "                if (more == NULL) {\n"
    "                        return -1;\n"
    "                }\n"
    "                *pdus = more;\n"
    "        }\n"
    "        (*pdus)[(*n)++] = pdu;\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "/* The queued PDUs that are no orphans yet: the requests of the sync call\n"
    " * being interrupted, since a context runs one sync call at a time. */\n"
    "static int sync_gather_pdus(struct smb2_context *smb2,\n"
    "                            struct smb2_pdu ***pdus, int *n, int *cap)\n"
    "{\n"
    "        struct smb2_pdu *pdu, *p;\n"
    "\n"
    "        *n = 0;\n"
    "        for (pdu = smb2->outqueue; pdu; pdu = pdu->next) {\n"
    "                for (p = pdu; p; p = p->next_compound) {\n"
    "                        if (sync_add_pdu(pdus, n, cap, p) < 0) {\n"
    "                                return -1;\n"
    "                        }\n"
    "                }\n"
    "        }\n"
    "        if (sync_add_pdu(pdus, n, cap, smb2->pdu) < 0 ||\n"
    "            sync_add_pdu(pdus, n, cap, smb2->next_pdu) < 0) {\n"
    "                return -1;\n"
    "        }\n"
    "        for (pdu = smb2->waitqueue; pdu; pdu = pdu->next) {\n"
    "                if (sync_add_pdu(pdus, n, cap, pdu) < 0) {\n"
    "                        return -1;\n"
    "                }\n"
    "        }\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "/* Makes orphans of one round of the requests of the sync call being\n"
    " * interrupted, all of them or none: everything that can fail, the copy\n"
    " * of the caller's buffers and the state of each orphan, is done before\n"
    " * any request is changed. has_close stays set for the later rounds. */\n"
    "static int sync_orphan_round(struct smb2_context *smb2,\n"
    "                             struct smb2_pdu **pdus, int n,\n"
    "                             int *has_close)\n"
    "{\n"
    "        struct sync_orphan **os;\n"
    "        struct smb2_pdu *pdu, *p;\n"
    "        struct smb2_iovec *body;\n"
    "        int i;\n"
    "\n"
    "        os = calloc(n, sizeof(*os));\n"
    "        if (os == NULL) {\n"
    "                return -1;\n"
    "        }\n"
    "        /* Nothing of the caller's is reached once this returns. The\n"
    "         * copies are the PDU's own, so a failure leaves them harmless. */\n"
    "        for (i = 0; i < n; i++) {\n"
    "                if (sync_evacuate(smb2, pdus[i], &pdus[i]->in) < 0 ||\n"
    "                    sync_evacuate(smb2, pdus[i], &pdus[i]->out) < 0) {\n"
    "                        goto failed;\n"
    "                }\n"
    "                /* A CLOSE of the call's own compound, on the file its\n"
    "                 * CREATE opens; a CLOSE an earlier call left in flight\n"
    "                 * closes something else. */\n"
    "                body = pdus[i]->out.niov > 1 ? &pdus[i]->out.iov[1] : NULL;\n"
    "                if (pdus[i]->header.command == SMB2_CLOSE &&\n"
    "                    body != NULL &&\n"
    "                    body->len >= 8 + SMB2_FD_SIZE &&\n"
    "                    memcmp(body->buf + 8, compound_file_id,\n"
    "                           SMB2_FD_SIZE) == 0) {\n"
    "                        *has_close = 1;\n"
    "                }\n"
    "        }\n"
    "        for (i = 0; i < n; i++) {\n"
    "                pdu = pdus[i];\n"
    "                os[i] = calloc(1, sizeof(**os));\n"
    "                if (os[i] == NULL) {\n"
    "                        goto failed;\n"
    "                }\n"
    "                os[i]->command = pdu->header.command;\n"
    "                os[i]->close_created = pdu->header.command == SMB2_CREATE &&\n"
    "                        !*has_close;\n"
    "                body = pdu->out.niov > 1 ? &pdu->out.iov[1] : NULL;\n"
    "                if (pdu->header.command == SMB2_QUERY_DIRECTORY &&\n"
    "                    !*has_close && body != NULL &&\n"
    "                    body->len >= 8 + SMB2_FD_SIZE &&\n"
    "                    memcmp(body->buf + 8, compound_file_id,\n"
    "                           SMB2_FD_SIZE) != 0) {\n"
    "                        os[i]->close_listed = 1;\n"
    "                        memcpy(os[i]->file_id, body->buf + 8, SMB2_FD_SIZE);\n"
    "                }\n"
    "        }\n"
    "        /* Nothing fails from here on. */\n"
    "        for (i = 0; i < n; i++) {\n"
    "                pdu = pdus[i];\n"
    "                /* The call's own callbacks end here, as when a wait\n"
    "                 * fails, while what they reach is still there. */\n"
    "                pdu->orphaned = 1;\n"
    "                /* The library frees it with its reply, and the sync\n"
    "                 * call that would have leaves it. */\n"
    "                pdu->caller_frees_pdu = 0;\n"
    "                if (pdu->cb) {\n"
    "                        pdu->cb(smb2, SMB2_STATUS_SHUTDOWN, NULL,\n"
    "                                pdu->cb_data);\n"
    "                }\n"
    "                if (pdu->free_cb != NULL) {\n"
    "                        pdu->free_cb(pdu->cb_data);\n"
    "                }\n"
    "                pdu->cb = sync_orphan_cb;\n"
    "                pdu->cb_data = os[i];\n"
    "                pdu->free_cb = free;\n"
    "        }\n"
    "        free(os);\n"
    "        /* One CANCEL for each request sent and not being answered. */\n"
    "        for (i = 0; i < n; i++) {\n"
    "                pdu = pdus[i];\n"
    "                if (pdu == smb2->pdu ||\n"
    "                    pdu->header.command == SMB2_CANCEL ||\n"
    "                    smb2_find_pdu(smb2, pdu->header.message_id) != pdu) {\n"
    "                        continue;\n"
    "                }\n"
    "                p = smb2_cmd_cancel_async(smb2, pdu->header.message_id,\n"
    "                                          sync_orphan_cb, NULL);\n"
    "                if (p != NULL) {\n"
    "                        p->orphaned = 1;\n"
    "                        smb2_queue_pdu(smb2, p);\n"
    "                }\n"
    "        }\n"
    "        return 0;\n"
    "\n"
    " failed:\n"
    "        for (i = 0; i < n; i++) {\n"
    "                free(os[i]);\n"
    "        }\n"
    "        free(os);\n"
    "        return -1;\n"
    "}\n"
    "\n"
    "/* Unlinks the first queued PDU, or unsent compound, that is no orphan. */\n"
    "static struct smb2_pdu *sync_take_pdu(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_pdu *pdu;\n"
    "\n"
    "        /* A round makes orphans of all the members of a compound or of\n"
    "         * none, so its first member tells. */\n"
    "        for (pdu = smb2->outqueue; pdu; pdu = pdu->next) {\n"
    "                if (!pdu->orphaned) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n"
    "                        return pdu;\n"
    "                }\n"
    "        }\n"
    "        if (smb2->pdu && !smb2->pdu->orphaned) {\n"
    "                pdu = smb2->pdu;\n"
    "                smb2->pdu = NULL;\n"
    "                if (!pdu_on_list(smb2->waitqueue, pdu)) {\n"
    "                        return pdu;\n"
    "                }\n"
    "        }\n"
    "        if (smb2->next_pdu && !smb2->next_pdu->orphaned) {\n"
    "                pdu = smb2->next_pdu;\n"
    "                smb2->next_pdu = NULL;\n"
    "                if (!pdu_on_list(smb2->waitqueue, pdu)) {\n"
    "                        return pdu;\n"
    "                }\n"
    "        }\n"
    "        for (pdu = smb2->waitqueue; pdu; pdu = pdu->next) {\n"
    "                if (!pdu->orphaned) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n"
    "                        return pdu;\n"
    "                }\n"
    "        }\n"
    "        return NULL;\n"
    "}\n"
    "\n"
    "/* The interrupt failed after a round had made orphans: the call can no\n"
    " * longer fail as a failed wait, since that would free the orphans, its\n"
    " * own PDU among them, which the call still reads. What its callbacks\n"
    " * queued since and is no orphan may be half written or sent already, so\n"
    " * the connection closes, and those requests complete now with\n"
    " * SMB2_STATUS_SHUTDOWN, as for a failed wait, while what they reach is\n"
    " * still there. A callback that queues for ever is cut short: past a\n"
    " * bound, they are freed without their callback. The orphans stay\n"
    " * queued, untouched, until smb2_destroy_context() or the failed wait of\n"
    " * the next call frees them. */\n"
    "static void sync_drop_pdus(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_pdu *pdu, *p;\n"
    "        int i;\n"
    "\n"
    "        smb2_close_context(smb2);\n"
    "        /* A reply half read belonged to the stream that is gone. */\n"
    "        smb2_free_iovector(smb2, &smb2->in);\n"
    "        smb2->in.num_done = 0;\n"
    "        for (i = 0; (pdu = sync_take_pdu(smb2)) != NULL; i++) {\n"
    "                for (p = pdu; p && i < 1024; p = p->next_compound) {\n"
    "                        if (p->cb) {\n"
    "                                p->cb(smb2, SMB2_STATUS_SHUTDOWN, NULL,\n"
    "                                      p->cb_data);\n"
    "                        }\n"
    "                }\n"
    "                if (!pdu->caller_frees_pdu) {\n"
    "                        smb2_free_pdu(smb2, pdu);\n"
    "                }\n"
    "        }\n"
    "}\n"
    "\n"
    "/* Makes orphans of the requests of the sync call being interrupted.\n"
    " * Their callbacks may queue more requests of the call, which become\n"
    " * orphans in turn, round after round. Returns -1, with nothing changed,\n"
    " * when memory runs out in the first round: the call then fails as a\n"
    " * wait that failed. A later failure, memory again or a callback that\n"
    " * queues for ever, closes the connection (see sync_drop_pdus()) and\n"
    " * returns 1, with *why set: the call is still interrupted. */\n"
    "static int sync_orphan_pdus(struct smb2_context *smb2, const char **why)\n"
    "{\n"
    "        struct smb2_pdu **pdus = NULL;\n"
    "        int n, cap = 0, round, has_close = 0;\n"
    "\n"
    "        *why = NULL;\n"
    "        for (round = 0; ; round++) {\n"
    "                if (sync_gather_pdus(smb2, &pdus, &n, &cap) < 0) {\n"
    "                        *why = \"out of memory\";\n"
    "                        break;\n"
    "                }\n"
    "                if (n == 0) {\n"
    "                        break;\n"
    "                }\n"
    "                if (round == 16) {\n"
    "                        *why = \"the call's callbacks kept queuing requests\";\n"
    "                        break;\n"
    "                }\n"
    "                if (sync_orphan_round(smb2, pdus, n, &has_close) < 0) {\n"
    "                        *why = \"out of memory\";\n"
    "                        break;\n"
    "                }\n"
    "        }\n"
    "        free(pdus);\n"
    "        if (*why == NULL) {\n"
    "                return 0;\n"
    "        }\n"
    "        if (round == 0) {\n"
    "                return -1;\n"
    "        }\n"
    "        sync_drop_pdus(smb2);\n"
    "        return 1;\n"
    "}\n",
)

# A sync call that owns its PDU (an open, an opendir) leaves it once it is
# an orphan: the library frees it with its reply.
p.replace(
    "lib/sync.c",
    "static void sync_free_pending_pdu(struct smb2_context *smb2,\n"
    "                                  struct smb2_pdu *pdu)\n"
    "{\n"
    "        int pending = 0;\n"
    "\n",
    "static void sync_free_pending_pdu(struct smb2_context *smb2,\n"
    "                                  struct smb2_pdu *pdu)\n"
    "{\n"
    "        int pending = 0;\n"
    "\n"
    "        if (pdu->orphaned) {\n"
    "                return;\n"
    "        }\n",
)

# stat, fstat and statvfs return what their callback got when the wait
# failed after it ran: an interrupt, which runs it, is still -ECANCELED.
p.replace(
    "lib/sync.c",
    "        if (rc < 0 && !cb_data->cb.is_finished) {\n"
    "                cb_data->cb.status = SMB2_STATUS_CANCELLED;\n"
    "                return rc;\n"
    "\t}\n",
    "        if (rc < 0 && !cb_data->cb.is_finished) {\n"
    "                cb_data->cb.status = SMB2_STATUS_CANCELLED;\n"
    "                return rc;\n"
    "\t}\n"
    "        if (rc == -ECANCELED) {\n"
    "                goto out;\n"
    "        }\n",
    count=3,
)

# A wait that was interrupted leaves the orphans queued.
p.replace(
    "lib/sync.c",
    "        rc = wait_for_reply_inner(smb2, cb_data);\n"
    "        if (rc < 0) {\n"
    "                sync_abort_pdus(smb2);\n"
    "        }\n"
    "        return rc;\n",
    "        rc = wait_for_reply_inner(smb2, cb_data);\n"
    "        if (rc < 0 && rc != -ECANCELED) {\n"
    "                sync_abort_pdus(smb2);\n"
    "        }\n"
    "        return rc;\n",
)

# The wait polls the interrupt beside the socket.
p.replace(
    "lib/sync.c",
    "        while (!cb_data->is_finished) {\n"
    "\t\tstruct pollfd pfd;\n"
    "\t\tmemset(&pfd, 0, sizeof(struct pollfd));\n"
    "\t\tpfd.fd = smb2_get_fd(smb2);\n"
    "\t\tpfd.events = smb2_which_events(smb2);\n"
    "\n"
    "\t\tif (poll(&pfd, 1, 1000) < 0) {\n",
    "        while (!cb_data->is_finished) {\n"
    "\t\tstruct pollfd pfd;\n"
    "\t\tstruct pollfd pfds[2];\n"
    "\t\tint interruptible = smb2->has_interrupt_fd &&\n"
    "\t\t\tcb_data != &smb2->connect_cb_data;\n"
    "\n"
    "\t\tmemset(&pfd, 0, sizeof(struct pollfd));\n"
    "\t\tpfd.fd = smb2_get_fd(smb2);\n"
    "\t\tpfd.events = smb2_which_events(smb2);\n"
    "\t\tif (interruptible) {\n"
    "\t\t\tpfds[0] = pfd;\n"
    "\t\t\tmemset(&pfds[1], 0, sizeof(struct pollfd));\n"
    "\t\t\tpfds[1].fd = smb2->interrupt_fd;\n"
    "\t\t\tpfds[1].events = POLLIN;\n"
    "\t\t\tif (poll(pfds, 2, 1000) >= 0) {\n"
    "\t\t\t\tif ((pfds[1].revents & POLLIN) &&\n"
    "\t\t\t\t    sync_interrupted(smb2)) {\n"
    "\t\t\t\t\tconst char *why;\n"
    "\n"
    "\t\t\t\t\tif (sync_orphan_pdus(smb2, &why) < 0) {\n"
    "\t\t\t\t\t\tsmb2_set_error(smb2, \"Out of memory \"\n"
    "\t\t\t\t\t\t\t       \"interrupting a call\");\n"
    "\t\t\t\t\t\treturn -1;\n"
    "\t\t\t\t\t}\n"
    "\t\t\t\t\tif (why != NULL) {\n"
    "\t\t\t\t\t\tsmb2_set_nterror(smb2,\n"
    "\t\t\t\t\t\t\tSMB2_STATUS_CANCELLED,\n"
    "\t\t\t\t\t\t\t\"Interrupted, and the \"\n"
    "\t\t\t\t\t\t\t\"connection closed: \"\n"
    "\t\t\t\t\t\t\t\"%s\", why);\n"
    "\t\t\t\t\t} else {\n"
    "\t\t\t\t\t\tsmb2_set_nterror(smb2,\n"
    "\t\t\t\t\t\t\tSMB2_STATUS_CANCELLED,\n"
    "\t\t\t\t\t\t\t\"Interrupted\");\n"
    "\t\t\t\t\t}\n"
    "\t\t\t\t\treturn -ECANCELED;\n"
    "\t\t\t\t}\n"
    "\t\t\t\tif (pfds[1].revents & (POLLERR | POLLHUP | POLLNVAL)) {\n"
    "\t\t\t\t\t/* A descriptor gone: nothing interrupts\n"
    "\t\t\t\t\t * any more. */\n"
    "\t\t\t\t\tsmb2->has_interrupt_fd = 0;\n"
    "\t\t\t\t}\n"
    "\t\t\t\tpfd.revents = pfds[0].revents;\n"
    "\t\t\t\tgoto polled;\n"
    "\t\t\t}\n"
    "\t\t} else if (poll(&pfd, 1, 1000) >= 0) {\n"
    "\t\t\tgoto polled;\n"
    "\t\t}\n"
    "\t\t{\n",
)
p.replace(
    "lib/sync.c",
    "\t\t\t/* Interrupted by a signal: carry on, the\n"
    "\t\t\t * timeouts are still checked below. */\n"
    "\t\t\tpfd.revents = 0;\n"
    "\t\t}\n",
    "\t\t\t/* Interrupted by a signal: carry on, the\n"
    "\t\t\t * timeouts are still checked below. */\n"
    "\t\t\tpfd.revents = 0;\n"
    "\t\t}\n"
    "\t\tpolled:\n",
)

p.done("Patched: a failed wait completes what is queued (sync.c)")
