# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Complete what is queued when the wait of a sync call fails.

A sync call that gave up waiting (smb2_service() failed on a reply it
could not parse, poll() failed, the connection never came) left its PDUs
queued and returned, their callbacks still pointing at the data of the
call. smb2_destroy_context() later completed every PDU it found with
SMB2_STATUS_SHUTDOWN, and some of those callbacks read data the call had
freed: smb2_request_resume_key(), smb2_copychunk() and
smb2_server_side_copy() free their sync_cb_data while their IOCTL is
still queued, and a QUERY_DIRECTORY that smb2_opendir() queued for more
entries calls back into the sync_cb_data the failed call freed. A PDU
whose reply had started to arrive stayed in smb2->pdu, completed by
smb2_destroy_context() but freed without its callback by the header of
the next reply. And the connection stayed open: after a reply it could
not parse, the next call read the rest of it as a new reply.

wait_for_reply() now closes the connection when the wait fails, then
completes every queued PDU with SMB2_STATUS_SHUTDOWN, the async requests
in flight on the context among them, while the data their callbacks
reach is that of the call that is failing. It closes it whatever is
queued: after a reply that could not be parsed nothing tells where the
next one starts, and the requests completed may still be answered. The
error the caller reads stays the one of the failure; callbacks that
queue for ever are cut short after 1024 of them. When smb2_service()
fails after the reply of the call was processed, the call returns its
result, but the stream is out of step: the connection closes and what
is queued completes then too, where it used to stay open for the next
call to read the rest as a reply of its own. A call whose
callback has run this way frees its own data in place of leaving it to
a callback that will not come again, as smb2_close() already did. stat,
fstat and statvfs do the same upstream since c94a9e1 and are left as
they are.

A call on a context whose connection is gone (closed by a failed wait,
or by patch_reply_stall_timeout.py) waited until the timeout check let
it fail, a second or two with no timeout set. It now fails at once with
"Not connected to a server"; a connect, whose socket is not there yet,
waits as before. A call whose requests completed before it waited, as
when smb2_queue_pdu() could not encrypt them, keeps its result and its
error.

smb2_connect_share() and smb2_disconnect_share() share one sync_cb_data,
which neither cleared: once a connect had completed, a disconnect
returned at once with its requests queued and the connection open, and
a connect on a context whose connection had gone returned before the
session was set up. Both now clear it first, so both wait.

smb2_set_interrupt_fd() gives the context a descriptor the wait polls
beside the socket, and the token of the call in progress. The descriptor
brings tokens (a pipe, or datagrams on Windows; not an eventfd, which
adds them up); once the call's own comes, the call returns -ECANCELED
at once (others, of calls already over, are dropped) and the connection
stays up. An end of file, an error or a hangup on the descriptor
removes it. -ECANCELED does not say the operation did not happen: a
request may still be carried out, a read buffer may hold part of the
data, the file offset is not advanced, and the handle of an interrupted
smb2_close() is gone. The call's PDUs become orphans, as other clients
keep a cancelled request (MS-SMB2 3.2.4.24: the server answers every
request, cancelled or not). Their callbacks run now with
SMB2_STATUS_SHUTDOWN and an orphan callback takes their place; the
buffers of the caller they reach are replaced with buffers of the PDU:
a READ's destination, into which only what a reply half read has
filled so far is copied, and what is still to be written of a request,
copied whole (one sent already is left alone, as its buffers may be
gone); each one stays queued until its reply is read, so the stream
keeps its framing and the credits come back, or, with smb2_set_timeout(),
until its deadline, when it times out and is freed as any request (a
CREATE answered later leaves its handle open); each request of the call
sent whole gets a CANCEL, unless its reply has started to come, and one
written only in part gets none; the PDU an open or an opendir holds stays
the call's until it returns, then goes with its reply as the others
do, or at once with the connection gone; a handle the call opened and
would have closed (a CREATE with no CLOSE behind it, a listing cut
short, the directory of a change notify) is closed when the reply
comes, on the tree it was opened on, read from the header as sent (an
interim reply puts its AsyncId where the PDU kept the tree id); the
data libsmb2 allocates for a QUERY_INFO or an IOCTL reply is freed
whenever it parsed one, warnings and IOCTL errors in the IOCTL reply
format included; an interim reply, which passthrough mode passes to the
callback, is left alone, so a listing is not closed twice. Oplock
and lease break notifications are no requests of the call and keep
their own callback, which acknowledges them. A token that comes while
the call has nothing queued interrupts nothing: the call waits on. A
connect is not interrupted. SMB2_STATUS_SHUTDOWN no longer means the
connection is gone: smb2_share_enum_async() and a change notify on a
path now skip their CLOSE only when there is no socket, so an
interrupted share enumeration or notify still closes its pipe or
directory, the CLOSE becoming an orphan; and smb2_queue_pdu() closes
the connection before it completes a chain it could not encrypt, as
smb2_destroy_context() does.

The callbacks run as requests become orphans may queue more, which
become orphans in turn, round after round, with no CANCEL (one queued
on an empty outqueue is sent at once, so only the first round is
cancelled by design, not by smb2_find_pdu()). A round
makes orphans of all its requests or of none: the copies and the state
of each orphan are allocated before any request changes, so memory that
runs out in the first round fails the call as a failed wait, with no
orphan made. When memory runs out later, or the callbacks keep queuing
for 16 rounds, the requests that are no orphans may be half written or
sent already, so the connection closes and everything queued completes
with SMB2_STATUS_SHUTDOWN as for a failed wait: an orphan's callback
does nothing then, and the orphans are freed, but for the PDU the call
still holds, which it frees as it returns; the call still returns
-ECANCELED, its error saying why.

No orphan outlives its connection: those a connection gone in other
ways leaves (smb2_disconnect_share(), patch_reply_stall_timeout.py) are
freed by the next smb2_connect_async(), with a reply half read on that
connection, so a new connection neither sends them nor matches its
replies to them, as it could once its message ids start at 0 again (a
PDU a sync call still holds is only taken off the queues, for the call
to free); a failed wait, the next sync call on a context with no
connection and smb2_destroy_context() free them too.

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
    " * it. The connection is closed first, whatever is queued: after a reply\n"
    " * that could not be parsed nothing tells where the next one starts, and\n"
    " * the requests completed here may still be answered. A callback that\n"
    " * queues for ever is cut short: past SYNC_ABORT_CALLBACKS callbacks, what\n"
    " * is left is freed without them. */\n"
    "#define SYNC_ABORT_CALLBACKS 1024\n"
    "\n"
    "static void sync_abort_pdus(struct smb2_context *smb2)\n"
    "{\n"
    "        char *error = strdup(smb2_get_error(smb2));\n"
    "        int nterror = smb2->nterror;\n"
    "        int calls = 0;\n"
    "\n"
    "        if (SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                smb2_close_context(smb2);\n"
    "        }\n"
    "        while (smb2->outqueue || smb2->pdu || smb2->next_pdu ||\n"
    "               smb2->waitqueue) {\n"
    "                while (smb2->outqueue) {\n"
    "                        struct smb2_pdu *pdu = smb2->outqueue;\n"
    "                        struct smb2_pdu *p;\n"
    "\n"
    "                        smb2->outqueue = pdu->next;\n"
    "                        for (p = pdu; p; p = p->next_compound) {\n"
    "                                if (p->cb &&\n"
    "                                    calls++ < SYNC_ABORT_CALLBACKS) {\n"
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
    "                        if (pdu->cb &&\n"
    "                            calls++ < SYNC_ABORT_CALLBACKS) {\n"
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
    "                        if (pdu->cb &&\n"
    "                            calls++ < SYNC_ABORT_CALLBACKS) {\n"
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
    "                        if (pdu->cb &&\n"
    "                            calls++ < SYNC_ABORT_CALLBACKS) {\n"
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
    " * gone fails at once, and a wait that fails completes what is queued, as\n"
    " * does one whose connection fails after the reply of the call came: the\n"
    " * call returns its result (see patch_wait_abort.py). */\n"
    "static int wait_for_reply(struct smb2_context *smb2,\n"
    "                          struct sync_cb_data *cb_data)\n"
    "{\n"
    "        int rc;\n"
    "\n"
    "        if (!SMB2_VALID_SOCKET(smb2->fd) &&\n"
    "            smb2->connecting_fds_count == 0 &&\n"
    "            cb_data != &smb2->connect_cb_data) {\n"
    "                /* A call whose requests already completed, as when\n"
    "                 * smb2_queue_pdu() could not encrypt them, keeps its\n"
    "                 * result and its error. */\n"
    "                if (!cb_data->is_finished) {\n"
    "                        smb2_set_error(smb2, \"Not connected to a server\");\n"
    "                }\n"
    "                sync_abort_pdus(smb2);\n"
    "                return cb_data->is_finished ? 0 : -1;\n"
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
    " * dart_smb2: make the sync calls on this context interruptible.\n"
    " *\n"
    " * fd is a non-blocking descriptor that the wait of a sync call polls for\n"
    " * POLLIN beside the socket. It must deliver 8-byte tokens, in host byte\n"
    " * order, each one whole: a pipe with each token written in one write(),\n"
    " * or, on Windows, where only sockets can be polled, a datagram socket\n"
    " * with one token per datagram. Not an eventfd, which adds up what is\n"
    " * written to it.\n"
    " *\n"
    " * token names the sync call about to be made. When the wait of a sync\n"
    " * call reads this token, the call returns -ECANCELED (NULL for the calls\n"
    " * that return a pointer), smb2_get_nterror() returns\n"
    " * SMB2_STATUS_CANCELLED, and the connection stays up. Every token the\n"
    " * wait finds is read; the others, such as those meant for calls already\n"
    " * over, are dropped. A token written while no sync call waits is read by\n"
    " * the next one, so use a new token for each call.\n"
    " *\n"
    " * -ECANCELED does not mean the operation did not happen: a request, sent\n"
    " * or not yet, may still be carried out by the server, and the buffer of\n"
    " * a read may hold part of the data. The file offset of smb2_read() and\n"
    " * smb2_write() is not advanced. The handle of an interrupted smb2_close()\n"
    " * is gone, as when it fails.\n"
    " *\n"
    " * The requests of an interrupted call are left to complete without it,\n"
    " * as the server answers every request, cancelled or not (MS-SMB2\n"
    " * 3.2.4.24): one sent whole gets a CANCEL, unless its reply has started\n"
    " * to come, and one written only in part gets none. Each one stays\n"
    " * queued until its reply is read or, with smb2_set_timeout(), until its\n"
    " * deadline passes, when it times out as any request does and is freed:\n"
    " * a CREATE answered after that leaves its handle open. None is carried\n"
    " * over to a new connection, and a handle the call opened, and would\n"
    " * have closed or returned, is closed when the reply comes. Nothing of\n"
    " * the caller is used once the call has returned: a read goes on into a\n"
    " * buffer of its own, and what is still to be written of a request, the\n"
    " * data of a write among it, is copied first. Every request queued when\n"
    " * the token comes is taken as the call's, so keep no async request of\n"
    " * your own (a notify, a pipelined read) in flight on a context whose\n"
    " * calls you interrupt.\n"
    " *\n"
    " * Should memory run out as the call is interrupted, it fails as a wait\n"
    " * that failed: its requests complete and the connection is closed.\n"
    " * Should it run out once some of the requests are left to complete, or\n"
    " * should their callbacks keep queuing requests, the connection is\n"
    " * closed too, and the call still returns -ECANCELED, smb2_get_error()\n"
    " * saying why.\n"
    " *\n"
    " * smb2_connect_share() and smb2_disconnect_share() are not interrupted.\n"
    " * The async API is not affected, but for smb2_connect_async() on a context\n"
    " * whose connection is gone: it frees the requests an interrupted call left\n"
    " * on that connection, and a reply that was half read on it.\n"
    " *\n"
    " * Like the rest of the context, this must be called from the thread that\n"
    " * makes the sync calls, and not while one is in progress. The token may\n"
    " * be written from any thread: that is what interrupts the call.\n"
    " *\n"
    " * A token of 0, or an invalid descriptor (-1, or INVALID_SOCKET on\n"
    " * Windows), removes it; so does an end of file, an error or a hangup on\n"
    " * it seen during a wait. The descriptor stays the caller's: remove it\n"
    " * before closing it.\n"
    " *\n"
    " * Returns 0.\n"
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
    "         * complete on its own; the one the call would have freed\n"
    "         * (caller_frees_pdu) stays the call's until it returns (see\n"
    "         * patch_wait_abort.py) */\n"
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
    " * call's own is among them. An end of file, or an error other than\n"
    " * nothing left to read, removes the descriptor: where poll() is emulated\n"
    " * with select(), an end of file shows only as readable, and the wait\n"
    " * would spin on it. */\n"
    "static int sync_interrupted(struct smb2_context *smb2)\n"
    "{\n"
    "        uint64_t tokens[8];\n"
    "        int hit = 0, i, n;\n"
    "\n"
    "        for (;;) {\n"
    "#if defined(_WIN32) || defined(_XBOX)\n"
    "                n = recv(smb2->interrupt_fd, (char *)tokens,\n"
    "                         sizeof(tokens), 0);\n"
    "                if (n < 0 && (WSAGetLastError() == WSAEWOULDBLOCK ||\n"
    "                              WSAGetLastError() == WSAEINTR)) {\n"
    "                        return hit;\n"
    "                }\n"
    "#else\n"
    "                n = (int)read(smb2->interrupt_fd, tokens, sizeof(tokens));\n"
    "                if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK ||\n"
    "                              errno == EINTR)) {\n"
    "                        return hit;\n"
    "                }\n"
    "#endif\n"
    "                if (n <= 0) {\n"
    "                        smb2->has_interrupt_fd = 0;\n"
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
    " * QUERY_DIRECTORY on a handle of its own), on the tree it was sent to. */\n"
    "struct sync_orphan {\n"
    "        struct smb2_pdu *pdu;\n"
    "        uint16_t command;\n"
    "        int close_created;\n"
    "        int close_listed;\n"
    "        uint32_t tree_id;\n"
    "        smb2_file_id file_id;\n"
    "};\n"
    "\n"
    "static void sync_orphan_cb(struct smb2_context *smb2, int status,\n"
    "                           void *command_data, void *private_data);\n"
    "\n"
    "static void sync_orphan_close(struct smb2_context *smb2,\n"
    "                              const uint8_t *file_id, uint32_t tree_id)\n"
    "{\n"
    "        struct smb2_close_request req;\n"
    "        struct smb2_pdu *pdu;\n"
    "\n"
    "        memset(&req, 0, sizeof(req));\n"
    "        memcpy(req.file_id, file_id, SMB2_FD_SIZE);\n"
    "        pdu = smb2_cmd_close_async(smb2, &req, sync_orphan_cb, NULL);\n"
    "        if (pdu != NULL) {\n"
    "                pdu->orphaned = 1;\n"
    "                smb2_set_tree_id_for_pdu(smb2, pdu, tree_id);\n"
    "                smb2_queue_pdu(smb2, pdu);\n"
    "        }\n"
    "}\n"
    "\n"
    "/* Whether the library parsed the reply as one of its command, and so\n"
    " * allocated what that holds, as smb2_is_error_response() decides: any\n"
    " * status but an error, or STATUS_STOPPED_ON_SYMLINK, and an IOCTL error\n"
    " * sent in the IOCTL reply format. */\n"
    "static int sync_reply_parsed(struct sync_orphan *o, int status)\n"
    "{\n"
    "        uint32_t st = (uint32_t)status;\n"
    "\n"
    "        if (o->command == SMB2_IOCTL && o->pdu->ioctl_reply_format) {\n"
    "                return 1;\n"
    "        }\n"
    "        if ((st & SMB2_STATUS_SEVERITY_MASK) == SMB2_STATUS_SEVERITY_ERROR) {\n"
    "                return st == SMB2_STATUS_MORE_PROCESSING_REQUIRED;\n"
    "        }\n"
    "        return st != SMB2_STATUS_STOPPED_ON_SYMLINK;\n"
    "}\n"
    "\n"
    "/* The callback of an orphan: the reply has nobody to go to. */\n"
    "static void sync_orphan_cb(struct smb2_context *smb2, int status,\n"
    "                           void *command_data, void *private_data)\n"
    "{\n"
    "        struct sync_orphan *o = private_data;\n"
    "\n"
    "        /* An interim reply, passed on in passthrough mode: the final one\n"
    "         * is still to come. */\n"
    "        if (o == NULL || status == SMB2_STATUS_PENDING) {\n"
    "                return;\n"
    "        }\n"
    "        if (command_data != NULL && sync_reply_parsed(o, status)) {\n"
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
    "        if ((uint32_t)status == SMB2_STATUS_SHUTDOWN) {\n"
    "                return;\n"
    "        }\n"
    "        if (o->close_created && status == SMB2_STATUS_SUCCESS &&\n"
    "            command_data != NULL) {\n"
    "                struct smb2_create_reply *rep = command_data;\n"
    "\n"
    "                sync_orphan_close(smb2, rep->file_id, o->tree_id);\n"
    "        }\n"
    "        if (o->close_listed) {\n"
    "                sync_orphan_close(smb2, o->file_id, o->tree_id);\n"
    "        }\n"
    "}\n"
    "\n"
    "/* How much of the buffer iov a reply half read has filled: the vectors\n"
    " * of smb2->in that reach into it, as far as smb2->in.num_done, which\n"
    " * counts the bytes read into its vectors in order, goes. */\n"
    "static size_t sync_filled(struct smb2_context *smb2,\n"
    "                          const struct smb2_iovec *iov)\n"
    "{\n"
    "        size_t done = smb2->in.num_done, filled = 0;\n"
    "        int j;\n"
    "\n"
    "        for (j = 0; j < smb2->in.niov && done > 0; j++) {\n"
    "                const struct smb2_iovec *in = &smb2->in.iov[j];\n"
    "                size_t n = done < in->len ? done : in->len;\n"
    "\n"
    "                done -= n;\n"
    "                if (in->free == NULL && in->buf >= iov->buf &&\n"
    "                    in->buf < iov->buf + iov->len) {\n"
    "                        size_t end = (size_t)(in->buf - iov->buf) + n;\n"
    "\n"
    "                        if (end > iov->len) {\n"
    "                                end = iov->len;\n"
    "                        }\n"
    "                        if (end > filled) {\n"
    "                                filled = end;\n"
    "                        }\n"
    "                }\n"
    "        }\n"
    "        return filled;\n"
    "}\n"
    "\n"
    "/* Gives every vector of v that the PDU does not own (free == NULL, and\n"
    " * not inside the PDU itself, as its header is) a buffer it owns, and\n"
    " * points the vectors of smb2->in that reached into the old one at it.\n"
    " * Of a vector still to be written (out), all is copied; of one a reply\n"
    " * is read into (in), only what that reply has filled so far: the rest\n"
    " * is written before anything reads it. So a reply half read, or a\n"
    " * request half written, goes on as it was. */\n"
    "static int sync_evacuate(struct smb2_context *smb2, struct smb2_pdu *pdu,\n"
    "                         struct smb2_io_vectors *v, int out)\n"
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
    "                memcpy(copy, iov->buf,\n"
    "                       out ? iov->len : sync_filled(smb2, iov));\n"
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
    "/* Whether the PDU is still to be written, in whole or in part: the head,\n"
    " * or a member, of a compound on the outqueue. A PDU sent already does not\n"
    " * read its out vectors again, and those may reach data that is gone, as\n"
    " * the input of an IOCTL that its caller kept on the stack. */\n"
    "static int sync_pdu_unsent(struct smb2_context *smb2, struct smb2_pdu *pdu)\n"
    "{\n"
    "        struct smb2_pdu *head, *p;\n"
    "\n"
    "        for (head = smb2->outqueue; head; head = head->next) {\n"
    "                for (p = head; p; p = p->next_compound) {\n"
    "                        if (p == pdu) {\n"
    "                                return 1;\n"
    "                        }\n"
    "                }\n"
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
    "        /* An oplock or lease break notification is the library's own,\n"
    "         * and its callback acknowledges it. */\n"
    "        if (pdu == NULL || pdu->orphaned ||\n"
    "            pdu->header.command == SMB2_OPLOCK_BREAK ||\n"
    "            sync_has_pdu(*pdus, *n, pdu)) {\n"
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
    " * being interrupted, since a context runs one sync call at a time, less\n"
    " * the oplock and lease breaks. */\n"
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
    " * any request is changed. has_close stays set for the later rounds.\n"
    " * first is set for the first round, the requests that were in flight\n"
    " * when the call was interrupted; the later ones were queued by its\n"
    " * callbacks just now, the CLOSE of a handle among them, and get no\n"
    " * CANCEL, though one queued on an empty outqueue is sent at once and\n"
    " * waits for its reply as the others do. */\n"
    "static int sync_orphan_round(struct smb2_context *smb2,\n"
    "                             struct smb2_pdu **pdus, int n,\n"
    "                             int *has_close, int first)\n"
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
    "        /* Nothing of the caller's is reached once this returns: what a\n"
    "         * reply will be read into, and what is still to be written. The\n"
    "         * copies are the PDU's own, so a failure leaves them harmless. */\n"
    "        for (i = 0; i < n; i++) {\n"
    "                if (sync_evacuate(smb2, pdus[i], &pdus[i]->in, 0) < 0 ||\n"
    "                    (sync_pdu_unsent(smb2, pdus[i]) &&\n"
    "                     sync_evacuate(smb2, pdus[i], &pdus[i]->out, 1) < 0)) {\n"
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
    "                os[i]->pdu = pdu;\n"
    "                os[i]->command = pdu->header.command;\n"
    "                /* The tree id as sent: once an interim reply has come,\n"
    "                 * header.async.async_id holds its AsyncId in its place. */\n"
    "                smb2_get_uint32(&pdu->out.iov[0], 36, &os[i]->tree_id);\n"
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
    "                 * fails, while what they reach is still there. The\n"
    "                 * library frees the orphan with its reply; the PDU the\n"
    "                 * call still holds (caller_frees_pdu) stays the call's\n"
    "                 * until it returns (see sync_free_pending_pdu()). */\n"
    "                pdu->orphaned = 1;\n"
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
    "        /* One CANCEL for each request of the call sent and not being\n"
    "         * answered. */\n"
    "        for (i = 0; first && i < n; i++) {\n"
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
    "/* Whether the PDU is queued anywhere: on the outqueue (a compound by its\n"
    " * first member), being read or written, or waiting for its reply. */\n"
    "static int sync_pdu_queued(struct smb2_context *smb2, struct smb2_pdu *pdu)\n"
    "{\n"
    "        return smb2->pdu == pdu || smb2->next_pdu == pdu ||\n"
    "               pdu_on_list(smb2->outqueue, pdu) ||\n"
    "               pdu_on_list(smb2->waitqueue, pdu);\n"
    "}\n"
    "\n"
    "/* Takes a PDU off the queues. */\n"
    "static void sync_unlink_pdu(struct smb2_context *smb2, struct smb2_pdu *pdu)\n"
    "{\n"
    "        if (smb2->pdu == pdu) {\n"
    "                smb2->pdu = NULL;\n"
    "        }\n"
    "        if (smb2->next_pdu == pdu) {\n"
    "                smb2->next_pdu = NULL;\n"
    "        }\n"
    "        if (pdu_on_list(smb2->outqueue, pdu)) {\n"
    "                SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n"
    "        }\n"
    "        if (pdu_on_list(smb2->waitqueue, pdu)) {\n"
    "                SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n"
    "        }\n"
    "}\n"
    "\n"
    "/* Frees an orphan, wherever it is queued. Its callback has nothing to do\n"
    " * for a reply that will not come. */\n"
    "static void sync_free_orphan(struct smb2_context *smb2,\n"
    "                             struct smb2_pdu *pdu)\n"
    "{\n"
    "        sync_unlink_pdu(smb2, pdu);\n"
    "        smb2_free_pdu(smb2, pdu);\n"
    "}\n"
    "\n"
    "/* Frees the orphans left by a connection that is gone, as a new one\n"
    " * starts: smb2_connect_async(). A new connection, whose message ids start\n"
    " * at 0 again, must neither send them nor match its replies to them. One\n"
    " * a sync call still holds (caller_frees_pdu), should a callback connect\n"
    " * during that call, is only taken off the queues: the call frees it as\n"
    " * it returns (see sync_free_pending_pdu()). A reply half read went with\n"
    " * the stream. */\n"
    "void smb2_free_orphans(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_pdu *pdu, *next;\n"
    "\n"
    "        if (SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return;\n"
    "        }\n"
    "        smb2_free_iovector(smb2, &smb2->in);\n"
    "        smb2->in.num_done = 0;\n"
    "        /* A round makes orphans of all the members of a compound or of\n"
    "         * none, so its first member tells. */\n"
    "        for (pdu = smb2->outqueue; pdu; pdu = next) {\n"
    "                next = pdu->next;\n"
    "                if (pdu->orphaned) {\n"
    "                        sync_unlink_pdu(smb2, pdu);\n"
    "                        if (!pdu->caller_frees_pdu) {\n"
    "                                smb2_free_pdu(smb2, pdu);\n"
    "                        }\n"
    "                }\n"
    "        }\n"
    "        for (pdu = smb2->waitqueue; pdu; pdu = next) {\n"
    "                next = pdu->next;\n"
    "                if (pdu->orphaned) {\n"
    "                        sync_unlink_pdu(smb2, pdu);\n"
    "                        if (!pdu->caller_frees_pdu) {\n"
    "                                smb2_free_pdu(smb2, pdu);\n"
    "                        }\n"
    "                }\n"
    "        }\n"
    "        pdu = smb2->pdu;\n"
    "        if (pdu && pdu->orphaned) {\n"
    "                sync_unlink_pdu(smb2, pdu);\n"
    "                if (!pdu->caller_frees_pdu) {\n"
    "                        smb2_free_pdu(smb2, pdu);\n"
    "                }\n"
    "        }\n"
    "        pdu = smb2->next_pdu;\n"
    "        if (pdu && pdu->orphaned) {\n"
    "                sync_unlink_pdu(smb2, pdu);\n"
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
    " * queues for ever, returns 1, with *why set: the call is still\n"
    " * interrupted, but what its callbacks queued since and is no orphan may\n"
    " * be half written or sent already, so the connection closes and every\n"
    " * request completes with SMB2_STATUS_SHUTDOWN, as for a failed wait\n"
    " * (see sync_abort_pdus()), while what they reach is still there. The\n"
    " * orphans go with it, their callbacks doing nothing, but for the PDU the\n"
    " * call still holds, which it frees as it returns. Returns 2 when\n"
    " * the call has no request queued: there is nothing to interrupt. */\n"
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
    "                        if (round == 0) {\n"
    "                                free(pdus);\n"
    "                                return 2;\n"
    "                        }\n"
    "                        break;\n"
    "                }\n"
    "                if (round == 16) {\n"
    "                        *why = \"the call's callbacks kept queuing requests\";\n"
    "                        break;\n"
    "                }\n"
    "                if (sync_orphan_round(smb2, pdus, n, &has_close,\n"
    "                                      round == 0) < 0) {\n"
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
    "        sync_abort_pdus(smb2);\n"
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
    "static int sync_pdu_queued(struct smb2_context *smb2, struct smb2_pdu *pdu);\n"
    "static void sync_free_orphan(struct smb2_context *smb2,\n"
    "                             struct smb2_pdu *pdu);\n"
    "\n"
    "static void sync_free_pending_pdu(struct smb2_context *smb2,\n"
    "                                  struct smb2_pdu *pdu)\n"
    "{\n"
    "        int pending = 0;\n"
    "\n"
    "        /* dart_smb2: the PDU of an interrupted call stays the call's until\n"
    "         * it returns here: while its reply can come, the library frees it\n"
    "         * with that reply; with the connection gone, or the PDU off the\n"
    "         * queues, no reply will come (see patch_wait_abort.py). */\n"
    "        if (pdu->orphaned) {\n"
    "                if (SMB2_VALID_SOCKET(smb2->fd) &&\n"
    "                    sync_pdu_queued(smb2, pdu)) {\n"
    "                        pdu->caller_frees_pdu = 0;\n"
    "                } else {\n"
    "                        sync_free_orphan(smb2, pdu);\n"
    "                }\n"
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
    "        if (rc == 1) {\n"
    "                sync_abort_pdus(smb2);\n"
    "                return 0;\n"
    "        }\n"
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
    "\t\t\t\t\tswitch (sync_orphan_pdus(smb2, &why)) {\n"
    "\t\t\t\t\tcase -1:\n"
    "\t\t\t\t\t\tsmb2_set_error(smb2, \"Out of memory \"\n"
    "\t\t\t\t\t\t\t       \"interrupting a call\");\n"
    "\t\t\t\t\t\treturn -1;\n"
    "\t\t\t\t\tcase 0:\n"
    "\t\t\t\t\t\tsmb2_set_nterror(smb2,\n"
    "\t\t\t\t\t\t\tSMB2_STATUS_CANCELLED,\n"
    "\t\t\t\t\t\t\t\"Interrupted\");\n"
    "\t\t\t\t\t\treturn -ECANCELED;\n"
    "\t\t\t\t\tcase 1:\n"
    "\t\t\t\t\t\tsmb2_set_nterror(smb2,\n"
    "\t\t\t\t\t\t\tSMB2_STATUS_CANCELLED,\n"
    "\t\t\t\t\t\t\t\"Interrupted, and the \"\n"
    "\t\t\t\t\t\t\t\"connection closed: \"\n"
    "\t\t\t\t\t\t\t\"%s\", why);\n"
    "\t\t\t\t\t\treturn -ECANCELED;\n"
    "\t\t\t\t\tdefault:\n"
    "\t\t\t\t\t\t/* Nothing of the call is queued,\n"
    "\t\t\t\t\t\t * nothing to interrupt: wait on. */\n"
    "\t\t\t\t\t\tbreak;\n"
    "\t\t\t\t\t}\n"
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

# The orphans of a connection that is gone go before a new one starts: they
# would be sent on it, or take its replies.
p.replace(
    "include/libsmb2-private.h",
    "struct smb2_pdu *smb2_find_pdu(struct smb2_context *smb2, uint64_t message_id);\n",
    "struct smb2_pdu *smb2_find_pdu(struct smb2_context *smb2, uint64_t message_id);\n"
    "/* dart_smb2: see patch_wait_abort.py */\n"
    "void smb2_free_orphans(struct smb2_context *smb2);\n",
)
p.replace(
    "lib/socket.c",
    "                smb2_set_error(smb2, \"Trying to connect but already \"\n"
    "                               \"connected.\");\n"
    "                return -EINVAL;\n"
    "        }\n",
    "                smb2_set_error(smb2, \"Trying to connect but already \"\n"
    "                               \"connected.\");\n"
    "                return -EINVAL;\n"
    "        }\n"
    "        /* dart_smb2: the requests of an interrupted sync call left on\n"
    "         * the connection that is gone (see patch_wait_abort.py). */\n"
    "        smb2_free_orphans(smb2);\n",
)

# The connection fails after the reply of the call was processed: the call
# returns its result, and wait_for_reply() closes the connection, as the
# stream is out of step.
p.replace(
    "lib/sync.c",
    "\t\tif (smb2_service(smb2, pfd.revents) < 0) {\n"
    "                        /*\n"
    "                         * Our reply was processed before the error: the\n"
    "                         * call completed, so return its result. The\n"
    "                         * connection error shows up on the next call.\n"
    "                         */\n"
    "                        if (cb_data->is_finished) {\n"
    "                                break;\n"
    "                        }\n"
    "\t\t\tsmb2_set_error(smb2, \"smb2_service failed with : \"\n"
    "                                        \"%s\\n\", smb2_get_error(smb2));\n"
    "                        return -1;\n"
    "\t\t}\n",
    "\t\tif (smb2_service(smb2, pfd.revents) < 0) {\n"
    "                        /*\n"
    "                         * Our reply was processed before the error: the\n"
    "                         * call completed, so it returns its result, but\n"
    "                         * the stream is out of step all the same.\n"
    "                         * dart_smb2: wait_for_reply() closes the\n"
    "                         * connection (see patch_wait_abort.py). The\n"
    "                         * error stays the call's own: a connect that was\n"
    "                         * refused ends here too.\n"
    "                         */\n"
    "                        if (cb_data->is_finished) {\n"
    "                                return 1;\n"
    "                        }\n"
    "\t\t\tsmb2_set_error(smb2, \"smb2_service failed with : \"\n"
    "                                        \"%s\\n\", smb2_get_error(smb2));\n"
    "                        return -1;\n"
    "\t\t}\n",
)

# SMB2_STATUS_SHUTDOWN no longer means the connection is gone: a change
# notify started on a path still closes its directory, as the share
# enumeration below its pipe, and a chain that cannot be encrypted closes
# the connection before its callbacks run, so they see it gone.
p.replace(
    "lib/libsmb2.c",
    "        finish_notify(smb2, watch, (uint32_t)status == SMB2_STATUS_SHUTDOWN);\n",
    "        /* dart_smb2: the CLOSE is skipped only when the connection is\n"
    "         * gone: a request completed with SMB2_STATUS_SHUTDOWN on a\n"
    "         * connection that stays up, as when a sync call is interrupted,\n"
    "         * still closes the directory (see patch_wait_abort.py). */\n"
    "        finish_notify(smb2, watch, (uint32_t)status == SMB2_STATUS_SHUTDOWN &&\n"
    "                      !SMB2_VALID_SOCKET(smb2->fd));\n",
)
p.replace(
    "lib/pdu.c",
    "                smb2->in_queue_abort = 1;\n"
    "                for (p = pdu; p; p = p->next_compound) {\n"
    "                        if (p->cb) {\n"
    "                                p->cb(smb2, SMB2_STATUS_SHUTDOWN,\n"
    "                                      NULL, p->cb_data);\n"
    "                        }\n"
    "                }\n"
    "                smb2->in_queue_abort = 0;\n"
    "                /* Nested queues set this. This call did fire its own\n"
    "                 * callbacks, so its caller must not treat it as rejected. */\n"
    "                smb2->queue_rejected = 0;\n"
    "                if (!pdu->caller_frees_pdu) {\n"
    "                        smb2_free_pdu(smb2, pdu);\n"
    "                }\n"
    "                smb2_close_context(smb2);\n"
    "                return;\n",
    "                /* dart_smb2: the connection is closed first, as\n"
    "                 * smb2_destroy_context() does, so the callbacks see it\n"
    "                 * gone and queue nothing for it (see patch_wait_abort.py). */\n"
    "                smb2_close_context(smb2);\n"
    "                smb2->in_queue_abort = 1;\n"
    "                for (p = pdu; p; p = p->next_compound) {\n"
    "                        if (p->cb) {\n"
    "                                p->cb(smb2, SMB2_STATUS_SHUTDOWN,\n"
    "                                      NULL, p->cb_data);\n"
    "                        }\n"
    "                }\n"
    "                smb2->in_queue_abort = 0;\n"
    "                /* Nested queues set this. This call did fire its own\n"
    "                 * callbacks, so its caller must not treat it as rejected. */\n"
    "                smb2->queue_rejected = 0;\n"
    "                if (!pdu->caller_frees_pdu) {\n"
    "                        smb2_free_pdu(smb2, pdu);\n"
    "                }\n"
    "                return;\n",
)

# An interrupted share enumeration still closes its pipe: the CLOSE it
# queues becomes an orphan. Only with the connection gone is it skipped.
p.replace(
    "lib/smb2-share-enum.c",
    "/*\n"
    " * Close the pipe (unless the context is shutting down), report the\n"
    " * result to the caller and free the state.\n"
    " */\n"
    "static void\n"
    "share_enum_done(struct share_enum *se, int status, int smb2_status,\n"
    "                struct smb2_share_enum_reply *rep)\n"
    "{\n"
    "        struct smb2_context *smb2 = se->smb2;\n"
    "        smb2_command_cb cb = se->cb;\n"
    "        void *cb_data = se->cb_data;\n"
    "\n"
    "        if (se->file_open && smb2_status != SMB2_STATUS_SHUTDOWN &&\n"
    "            smb2_status != SMB2_STATUS_CANCELLED) {\n",
    "/*\n"
    " * Close the pipe (unless the connection is gone), report the result to\n"
    " * the caller and free the state. dart_smb2: a request completed with\n"
    " * SMB2_STATUS_SHUTDOWN on a connection that stays up, as when a sync\n"
    " * call is interrupted, still closes it (see patch_wait_abort.py).\n"
    " */\n"
    "static void\n"
    "share_enum_done(struct share_enum *se, int status, int smb2_status,\n"
    "                struct smb2_share_enum_reply *rep)\n"
    "{\n"
    "        struct smb2_context *smb2 = se->smb2;\n"
    "        smb2_command_cb cb = se->cb;\n"
    "        void *cb_data = se->cb_data;\n"
    "\n"
    "        if (se->file_open && SMB2_VALID_SOCKET(smb2->fd) &&\n"
    "            smb2_status != SMB2_STATUS_CANCELLED) {\n",
)

# smb2_connect_share() and smb2_disconnect_share() share connect_cb_data:
# cleared before each call, a disconnect after a connect waits for its
# replies, and a connect after a lost connection for its session.
p.replace(
    "lib/sync.c",
    "        cb_data = &smb2->connect_cb_data;\n"
    "\trc = smb2_connect_share_async(smb2, server, share, user, sync_connect_cb, cb_data);\n",
    "        cb_data = &smb2->connect_cb_data;\n"
    "        /* dart_smb2: cleared, as is_finished stays set from the last\n"
    "         * connect or disconnect (see patch_wait_abort.py). */\n"
    "        memset(cb_data, 0, sizeof(*cb_data));\n"
    "\trc = smb2_connect_share_async(smb2, server, share, user, sync_connect_cb, cb_data);\n",
)
p.replace(
    "lib/sync.c",
    "        cb_data = &smb2->connect_cb_data;\n"
    "\n"
    "\trc = smb2_disconnect_share_async(smb2, sync_connect_cb, cb_data);\n",
    "        cb_data = &smb2->connect_cb_data;\n"
    "        /* dart_smb2: cleared, as is_finished stays set from the last\n"
    "         * connect or disconnect (see patch_wait_abort.py). */\n"
    "        memset(cb_data, 0, sizeof(*cb_data));\n"
    "\n"
    "\trc = smb2_disconnect_share_async(smb2, sync_connect_cb, cb_data);\n",
)

# The wait checks the interrupt descriptor for POLLNVAL, which compat.h
# does not define where it provides poll() (Amiga/AROS, PS2, Xbox,
# Wii/GC/NDS); the poll() of compat.c never reports it.
p.replace(
    "lib/compat.h",
    "#ifndef ECANCELED\n"
    "#define ECANCELED 125\n"
    "#endif\n",
    "/* dart_smb2: the wait polls for it (see patch_wait_abort.py); the\n"
    " * poll() of compat.c never reports it. */\n"
    "#ifndef POLLNVAL\n"
    "#define POLLNVAL    0x0020    /* Invalid request: fd not open */\n"
    "#endif\n"
    "\n"
    "#ifndef ECANCELED\n"
    "#define ECANCELED 125\n"
    "#endif\n",
)

p.done("Patched: a failed wait completes what is queued, an interrupt orphans a sync call (libsmb2.h, libsmb2-private.h, sync.c, socket.c, smb2-share-enum.c, libsmb2.c, pdu.c, compat.h)")
