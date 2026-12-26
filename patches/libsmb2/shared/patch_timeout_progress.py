# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""A request does not time out while bytes still move.

Every request had a deadline of its own, its timeout after it was made. On
a slow link the reply to the first of a compound, or of several requests in
flight, can take longer than that to arrive, and those behind it timed out
in the queue: a listing or a read of a whole file failed on a link that
only was slow. An encrypted reply had the same trouble alone, as its PDU is
known once the frame is whole, and so had a large write, with its bytes on
their way out.

Past its deadline a request now waits while bytes arrive, or leave a socket
that was full. It times out once nothing moved for its timeout, or once the
reply to a request made after its deadline came first: other traffic does
not keep alive a request the server will never answer. Nor do interim
replies (STATUS_PENDING), oplock breaks and replies to nothing we asked: a
server could send them for ever, whole, cut in two or padded. The late reply to a
request that has timed out counts, once each. A silent server is found as
soon as before.

The socket's buffer can hold a request for longer than the timeout too.
Where the system tells how much of it the peer has (Linux and Android
TIOCOUTQ, Apple SO_NWRITE, Windows 10 1703 and later SIO_TCP_INFO) those
bytes count as leaving; elsewhere only the writes to a full socket do.
Windows needs it most: it takes a write of any size at once.

The bytes that wait in the socket below the threshold of patch_read_turns.py
wake nobody: smb2_rcvlowat_tick(), of that patch, notes them first.

smb2_set_strict_timeout() keeps the plain deadline for the requests made
while it is on: the close after a cancelled read, or the echo that checks a
line, must not hold up the calls behind it for as long as the rest of an
abandoned reply takes.

The server side of libsmb2 keeps the plain deadline.

Touches:
  include/libsmb2-private.h  — what moved last, in the context and the PDU
  include/smb2/libsmb2.h     — what smb2_set_timeout() says
  lib/pdu.c                  — smb2_pdu_timed_out(), smb2_note_delivered()
  lib/socket.c               — notes the bytes, smb2_unsent_bytes()

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/pdu.c", "smb2_pdu_timed_out("))

p.replace(
    "include/libsmb2-private.h",
    "        const struct addrinfo *next_addrinfo;\n"
    "\n"
    "        int timeout;\n"
    "        /* When we last received bytes, to time out a stalled reply */\n"
    "        time_t last_read;\n"
    "\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        /* \"quic\" URL argument: SMB2 over QUIC (MS-SMB2 2.1) using the\n",
    "        const struct addrinfo *next_addrinfo;\n"
    "\n"
    "        int timeout;\n"
    "        /* When bytes last arrived, or left a full socket */\n"
    "        time_t last_io;\n"
    "        /* When the newest request that has had a reply was created */\n"
    "        time_t newest_answered;\n"
    "\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        /* \"quic\" URL argument: SMB2 over QUIC (MS-SMB2 2.1) using the\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        uint8_t seal:1;\n"
    "        uint32_t crypt_len;\n"
    "        unsigned char *crypt;\n"
    "        time_t timeout;\n",
    "        uint8_t seal:1;\n"
    "        uint32_t crypt_len;\n"
    "        unsigned char *crypt;\n"
    "        time_t created;\n"
    "        time_t timeout;\n",
)
p.replace(
    "lib/pdu.c",
    "                }\n"
    "        }\n"
    "\n"
    "        if (smb2->timeout) {\n"
    "                pdu->timeout = time(NULL) + smb2->timeout;\n"
    "        }\n"
    "\n"
    "        return pdu;\n",
    "                }\n"
    "        }\n"
    "\n"
    "        pdu->created = time(NULL);\n"
    "        if (smb2->timeout) {\n"
    "                pdu->timeout = pdu->created + smb2->timeout;\n"
    "        }\n"
    "\n"
    "        return pdu;\n",
)
p.replace(
    "lib/pdu.c",
    "        }\n"
    "}\n"
    "\n"
    "void smb2_timeout_pdus(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_pdu *pdu, *next;\n",
    "        }\n"
    "}\n"
    "\n"
    "/*\n"
    " * A reply, or a large request, can take longer than the timeout to cross a\n"
    " * slow link, and holds up those behind it. So past its deadline a pdu still\n"
    " * waits while bytes move, until nothing did for its timeout or the reply to\n"
    " * a request made after its deadline has overtaken it.\n"
    " */\n"
    "static int\n"
    "smb2_pdu_timed_out(struct smb2_context *smb2, struct smb2_pdu *pdu, time_t t)\n"
    "{\n"
    "        if (!pdu->timeout || pdu->timeout >= t) {\n"
    "                return 0;\n"
    "        }\n"
    "        if (smb2_is_server(smb2) || !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu && smb2->newest_answered > pdu->timeout) {\n"
    "                return 1;\n"
    "        }\n"
    "        return smb2->last_io + (pdu->timeout - pdu->created) < t;\n"
    "}\n"
    "\n"
    "void smb2_timeout_pdus(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_pdu *pdu, *next;\n",
)
p.replace(
    "lib/pdu.c",
    "        pdu = smb2->outqueue;\n"
    "        while (pdu) {\n"
    "                next = pdu->next;\n"
    "                if (pdu->timeout && pdu->timeout < t) {\n"
    "                        struct smb2_pdu *p;\n"
    "\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
    "        pdu = smb2->outqueue;\n"
    "        while (pdu) {\n"
    "                next = pdu->next;\n"
    "                if (smb2_pdu_timed_out(smb2, pdu, t)) {\n"
    "                        struct smb2_pdu *p;\n"
    "\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
)
p.replace(
    "lib/pdu.c",
    "                if (pdu->timeout && pdu->timeout < t) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n",
    "                if (smb2_pdu_timed_out(smb2, pdu, t)) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n",
)
p.replace(
    "lib/pdu.c",
    "         * stream cannot be read from the middle of it.\n"
    "         */\n"
    "        pdu = smb2->pdu;\n"
    "        if (!smb2_is_server(smb2) && pdu && pdu->timeout &&\n"
    "            pdu->timeout < t && smb2->last_read + smb2->timeout < t) {\n"
    "                smb2->pdu = NULL;\n"
    "                smb2_close_context(smb2);\n"
    "                smb2_free_iovector(smb2, &smb2->in);\n",
    "         * stream cannot be read from the middle of it.\n"
    "         */\n"
    "        pdu = smb2->pdu;\n"
    "        if (!smb2_is_server(smb2) && pdu && smb2_pdu_timed_out(smb2, pdu, t)) {\n"
    "                smb2->pdu = NULL;\n"
    "                smb2_close_context(smb2);\n"
    "                smb2_free_iovector(smb2, &smb2->in);\n",
)
p.replace(
    "lib/socket.c",
    "                        return -1;\n"
    "                }\n"
    "\n"
    "                pdu->out.num_done += (size_t)count;\n"
    "\n"
    "                if (pdu->out.num_done == SMB2_SPL_SIZE + spl) {\n",
    "                        return -1;\n"
    "                }\n"
    "\n"
    "                /* The socket was full and has drained */\n"
    "                if (pdu->out.num_done) {\n"
    "                        smb2->last_io = time(NULL);\n"
    "                }\n"
    "                pdu->out.num_done += (size_t)count;\n"
    "\n"
    "                if (pdu->out.num_done == SMB2_SPL_SIZE + spl) {\n",
)
p.replace(
    "lib/socket.c",
    "                return -1;\n"
    "        }\n"
    "        if (count > 0) {\n"
    "                smb2->last_read = time(NULL);\n"
    "        }\n"
    "        if (count == 0) {\n"
    "                /* remote side has closed the socket. */\n",
    "                return -1;\n"
    "        }\n"
    "        if (count > 0) {\n"
    "                smb2->last_io = time(NULL);\n"
    "        }\n"
    "        if (count == 0) {\n"
    "                /* remote side has closed the socket. */\n",
)
p.replace(
    "lib/socket.c",
    "                                }\n"
    "\n"
    "                                SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n"
    "                        } else {\n"
    "                                /* oplock and lease break notifications won't have a pdu so make one\n"
    "                                 * oplock replies (that are NOT notifications, i.e. have a valid message_id)\n",
    "                                }\n"
    "\n"
    "                                SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n"
    "                                if (pdu->created > smb2->newest_answered) {\n"
    "                                        smb2->newest_answered = pdu->created;\n"
    "                                }\n"
    "                        } else {\n"
    "                                /* oplock and lease break notifications won't have a pdu so make one\n"
    "                                 * oplock replies (that are NOT notifications, i.e. have a valid message_id)\n",
)

# ── the bytes still in the buffer of the socket ──────────────────────────────
p.replace(
    "include/libsmb2-private.h",
    "        time_t last_io;\n"
    "        /* When the newest request that has had a reply was created */\n"
    "        time_t newest_answered;\n"
    "\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        /* \"quic\" URL argument: SMB2 over QUIC (MS-SMB2 2.1) using the\n",
    "        time_t last_io;\n"
    "        /* When the newest request that has had a reply was created */\n"
    "        time_t newest_answered;\n"
    "        /* Bytes given to the socket, and those of them the peer has */\n"
    "        uint64_t written;\n"
    "        uint64_t delivered;\n"
    "        int leaving;  /* some was still unsent when we last looked */\n"
    "\n"
    "#ifdef HAVE_LIBQUIC\n"
    "        /* \"quic\" URL argument: SMB2 over QUIC (MS-SMB2 2.1) using the\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        uint32_t crypt_len;\n"
    "        unsigned char *crypt;\n"
    "        time_t created;\n"
    "        time_t timeout;\n",
    "        uint32_t crypt_len;\n"
    "        unsigned char *crypt;\n"
    "        time_t created;\n"
    "        uint64_t written_end;   /* smb2->written after its last byte */\n"
    "        time_t last_delivered;  /* when we last saw some of it delivered */\n"
    "        time_t timeout;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "int smb2_read_from_buf(struct smb2_context *smb2);\n"
    "void smb2_change_events(struct smb2_context *smb2, t_socket fd, int events);\n"
    "void smb2_timeout_pdus(struct smb2_context *smb2);\n"
    "\n"
    "struct connect_data;                                           /* defined in libsmb2.c */\n"
    "void free_c_data(struct smb2_context*, struct connect_data*);  /* defined in libsmb2.c */\n",
    "int smb2_read_from_buf(struct smb2_context *smb2);\n"
    "void smb2_change_events(struct smb2_context *smb2, t_socket fd, int events);\n"
    "void smb2_timeout_pdus(struct smb2_context *smb2);\n"
    "int smb2_unsent_bytes(struct smb2_context *smb2);\n"
    "\n"
    "struct connect_data;                                           /* defined in libsmb2.c */\n"
    "void free_c_data(struct smb2_context*, struct connect_data*);  /* defined in libsmb2.c */\n",
)
p.replace(
    "lib/pdu.c",
    "        if (pdu != smb2->pdu && smb2->newest_answered > pdu->timeout) {\n"
    "                return 1;\n"
    "        }\n"
    "        return smb2->last_io + (pdu->timeout - pdu->created) < t;\n"
    "}\n"
    "\n"
    "void smb2_timeout_pdus(struct smb2_context *smb2)\n",
    "        if (pdu != smb2->pdu && smb2->newest_answered > pdu->timeout) {\n"
    "                return 1;\n"
    "        }\n"
    "        t -= pdu->timeout - pdu->created;\n"
    "        return smb2_last_progress(smb2) < t && pdu->last_delivered < t;\n"
    "}\n"
    "\n"
    "/*\n"
    " * The socket buffer can hold a request for longer than the timeout after\n"
    " * we have written all of it: note which requests are still leaving it.\n"
    " */\n"
    "static void\n"
    "smb2_note_delivered(struct smb2_context *smb2, time_t t)\n"
    "{\n"
    "        struct smb2_pdu *pdu;\n"
    "        int unsent, leaving;\n"
    "\n"
    "        if (smb2_is_server(smb2) || smb2->delivered == smb2->written) {\n"
    "                return;\n"
    "        }\n"
    "        unsent = smb2_unsent_bytes(smb2);\n"
    "        /* What went at once left when we wrote it, not now */\n"
    "        leaving = smb2->leaving || unsent > 0;\n"
    "        smb2->leaving = unsent > 0;\n"
    "        if (unsent < 0 || smb2->written - unsent <= smb2->delivered) {\n"
    "                return;\n"
    "        }\n"
    "        for (pdu = smb2->waitqueue; pdu && leaving; pdu = pdu->next) {\n"
    "                if (pdu->written_end > smb2->delivered) {\n"
    "                        pdu->last_delivered = t;\n"
    "                }\n"
    "        }\n"
    "        smb2->delivered = smb2->written - unsent;\n"
    "}\n"
    "\n"
    "void smb2_timeout_pdus(struct smb2_context *smb2)\n",
)
p.replace(
    "lib/pdu.c",
    "        struct smb2_pdu *pdu, *next;\n"
    "        time_t t = time(NULL);\n"
    "\n"
    "        pdu = smb2->outqueue;\n"
    "        while (pdu) {\n"
    "                next = pdu->next;\n",
    "        struct smb2_pdu *pdu, *next;\n"
    "        time_t t = time(NULL);\n"
    "\n"
    "        smb2_note_delivered(smb2, t);\n"
    "        smb2_rcvlowat_tick(smb2, t);\n"
    "\n"
    "        pdu = smb2->outqueue;\n"
    "        while (pdu) {\n"
    "                next = pdu->next;\n",
)
p.replace(
    "lib/socket.c",
    "#include <unistd.h>\n"
    "#endif\n"
    "\n"
    "#ifdef HAVE_SYS_UNISTD_H\n"
    "#include <sys/unistd.h>\n"
    "#endif\n",
    "#include <unistd.h>\n"
    "#endif\n"
    "\n"
    "#ifdef __linux__\n"
    "#include <sys/ioctl.h>\n"
    "#endif\n"
    "\n"
    "#ifdef HAVE_SYS_UNISTD_H\n"
    "#include <sys/unistd.h>\n"
    "#endif\n",
)
p.replace(
    "lib/socket.c",
    "        return writev(fd, iov, niov);\n"
    "#endif\n"
    "}\n"
    "\n"
    "int\n"
    "smb2_write_to_socket(struct smb2_context *smb2)\n"
    "{\n",
    "        return writev(fd, iov, niov);\n"
    "#endif\n"
    "}\n"
    "\n"
    "/* Bytes written to the socket that the peer has not acknowledged, or -1\n"
    " * where the system does not tell. */\n"
    "int\n"
    "smb2_unsent_bytes(struct smb2_context *smb2)\n"
    "{\n"
    "        int n = -1;\n"
    "#if defined(__linux__)\n"
    "        if (ioctl(smb2->fd, TIOCOUTQ, &n) != 0) {\n"
    "                return -1;\n"
    "        }\n"
    "#elif defined(SO_NWRITE)\n"
    "        socklen_t len = sizeof(n);\n"
    "\n"
    "        if (getsockopt(smb2->fd, SOL_SOCKET, SO_NWRITE, &n, &len) != 0) {\n"
    "                return -1;\n"
    "        }\n"
    "#elif defined(_WIN32) && !defined(_XBOX)\n"
    "        /* SIO_TCP_INFO and its TCP_INFO_v0, which not every SDK has */\n"
    "        struct {\n"
    "                int32_t state;\n"
    "                uint32_t mss;\n"
    "                uint64_t connection_time_ms;\n"
    "                uint8_t timestamps_enabled;\n"
    "                uint32_t rtt_us, min_rtt_us, bytes_in_flight, cwnd;\n"
    "                uint32_t snd_wnd, rcv_wnd, rcv_buf;\n"
    "                uint64_t bytes_out, bytes_in;\n"
    "                uint32_t bytes_reordered, bytes_retrans, fast_retrans;\n"
    "                uint32_t dup_acks_in, timeout_episodes;\n"
    "                uint8_t syn_retrans;\n"
    "        } info;\n"
    "        DWORD version = 0, len = 0;\n"
    "        uint64_t lost;\n"
    "\n"
    "        if (WSAIoctl(smb2->fd, 0xd8000027, &version, sizeof(version),\n"
    "                     &info, sizeof(info), &len, NULL, NULL) != 0) {\n"
    "                return -1;\n"
    "        }\n"
    "        /* what was sent again has not arrived twice */\n"
    "        lost = (uint64_t)info.bytes_in_flight + info.bytes_retrans;\n"
    "        if (info.bytes_out < lost) {\n"
    "                return -1;\n"
    "        }\n"
    "        if (info.bytes_out - lost < smb2->written) {\n"
    "                uint64_t left = smb2->written - (info.bytes_out - lost);\n"
    "\n"
    "                n = left > INT32_MAX ? INT32_MAX : (int)left;\n"
    "        } else {\n"
    "                n = 0;\n"
    "        }\n"
    "#endif\n"
    "        return n;\n"
    "}\n"
    "\n"
    "int\n"
    "smb2_write_to_socket(struct smb2_context *smb2)\n"
    "{\n",
)
p.replace(
    "lib/socket.c",
    "                        smb2->last_io = time(NULL);\n"
    "                }\n"
    "                pdu->out.num_done += (size_t)count;\n"
    "\n"
    "                if (pdu->out.num_done == SMB2_SPL_SIZE + spl) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
    "                        smb2->last_io = time(NULL);\n"
    "                }\n"
    "                pdu->out.num_done += (size_t)count;\n"
    "                smb2->written += (uint64_t)count;\n"
    "\n"
    "                if (pdu->out.num_done == SMB2_SPL_SIZE + spl) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
)
p.replace(
    "lib/socket.c",
    "                                 * PDUs as individual PDUs.\n"
    "                                 */\n"
    "                                pdu->next_compound = NULL;\n"
    "\n",
    "                                 * PDUs as individual PDUs.\n"
    "                                 */\n"
    "                                pdu->next_compound = NULL;\n"
    "                                pdu->written_end = smb2->written;\n"
    "\n",
)
p.replace(
    "lib/socket.c",
    "                }\n"
    "                smb2->fd = fd;\n",
    "                }\n"
    "                smb2->fd = fd;\n"
    "                smb2->written = 0;\n"
    "                smb2->delivered = 0;\n"
    "                smb2->leaving = 0;\n"
    "                smb2->awaited = 0;\n"
    "                smb2->frame_interim = 0;\n"
    "                smb2->frame_reply = 0;\n"
    "                smb2->padded = 0;\n",
)

# ── what the API promises ────────────────────────────────────────────────────
p.replace(
    "include/smb2/libsmb2.h",
    " * SMB2_STATUS_IO_TIMEOUT.\n"
    " * If you use timeouts",
    " * SMB2_STATUS_IO_TIMEOUT.\n"
    " * A command waits longer while bytes still arrive, or leave a socket that\n"
    " * was full: until none did for that time, or the reply to a command queued\n"
    " * after it had expired came first.\n"
    " * If you use timeouts",
)

# ── interim replies and oplock breaks are not progress ───────────────────────
p.replace(
    "include/libsmb2-private.h",
    "        time_t last_io;\n",
    "        time_t last_io;\n"
    "        /* last_io without the frame being read, and what that frame has: an\n"
    "         * interim reply or an oplock break, a reply to a request */\n"
    "        time_t frame_io;\n"
    "        uint32_t awaited;  /* requests sent less the replies that came */\n"
    "        uint8_t frame_interim:1;\n"
    "        uint8_t frame_reply:1;\n"
    "        uint8_t padded:1;  /* the last large frame had no reply */\n",
)
p.replace(
    "lib/socket.c",
    "                        smb2->last_io = time(NULL);\n"
    "                }\n"
    "                pdu->out.num_done += (size_t)count;\n",
    "                        smb2->last_io = time(NULL);\n"
    "                        smb2->frame_io = smb2->last_io;\n"
    "                }\n"
    "                pdu->out.num_done += (size_t)count;\n",
)
p.replace(
    "lib/socket.c",
    "                if (smb2->hdr.status == SMB2_STATUS_PENDING) {\n",
    "                if (smb2->hdr.status == SMB2_STATUS_PENDING) {\n"
    "                        smb2->frame_interim = 1;\n",
)
p.replace(
    "lib/socket.c",
    "                                        smb2->newest_answered = pdu->created;\n"
    "                                }\n"
    "                        } else {\n",
    "                                        smb2->newest_answered = pdu->created;\n"
    "                                }\n"
    "                                smb2->frame_reply = 1;\n"
    "                        } else {\n"
    "                                smb2->frame_interim = 1;\n",
)
p.replace(
    "lib/socket.c",
    "                        smb2->recv_state = SMB2_RECV_SPL;\n"
    "                        smb2->spl = 0;\n"
    "\n"
    "                        smb2_free_iovector(smb2, &smb2->in);\n",
    "                        smb2->recv_state = SMB2_RECV_SPL;\n"
    "                        /* spl is less the transform header here */\n"
    "                        if (smb2->frame_reply) {\n"
    "                                smb2->padded = 0;\n"
    "                        } else if (smb2->frame_interim &&\n"
    "                                   smb2->spl > 1024 - 52) {\n"
    "                                smb2->padded = 1;\n"
    "                        }\n"
    "                        smb2->spl = 0;\n"
    "                        /* A server can send these for ever and answer\n"
    "                         * nothing: as if the last frame had not come */\n"
    "                        if (smb2->frame_interim && !smb2->frame_reply) {\n"
    "                                smb2->last_io = smb2->frame_io;\n"
    "                        }\n"
    "                        smb2->frame_io = smb2->last_io;\n"
    "                        smb2->frame_interim = 0;\n"
    "                        smb2->frame_reply = 0;\n"
    "\n"
    "                        smb2_free_iovector(smb2, &smb2->in);\n",
)

p.replace(
    "lib/pdu.c",
    "/*\n"
    " * A reply, or a large request, can take longer than the timeout to cross a\n",
    "/*\n"
    " * last_io, less a frame of which only a part is here and nothing says yet\n"
    " * that it answers a request. A sealed one does not tell before it is whole:\n"
    " * a small one crosses any link at once, so it is not waited for. Nor is a\n"
    " * large one after another that turned out to be padding, until a reply.\n"
    " */\n"
    "static time_t\n"
    "smb2_last_progress(struct smb2_context *smb2)\n"
    "{\n"
    "        if (smb2->in.num_done == 0 || smb2->frame_reply) {\n"
    "                return smb2->last_io;\n"
    "        }\n"
    "        if (smb2->spl > 1024 && !smb2->padded &&\n"
    "            (smb2->recv_state == SMB2_RECV_TRFM ||\n"
    "             smb2->recv_state == SMB2_RECV_TRFM_HEAD)) {\n"
    "                return smb2->last_io;\n"
    "        }\n"
    "        return smb2->frame_io;\n"
    "}\n"
    "\n"
    "/*\n"
    " * A reply, or a large request, can take longer than the timeout to cross a\n",
)
p.replace(
    "lib/socket.c",
    "                                /* queue requests we send to correlate replies with */\n",
    "                                smb2->awaited++;\n"
    "                                /* queue requests we send to correlate replies with */\n",
)
p.replace(
    "lib/socket.c",
    "                                smb2->frame_reply = 1;\n"
    "                        } else {\n",
    "                                smb2->frame_reply = 1;\n"
    "                                if (smb2->awaited) {\n"
    "                                        smb2->awaited--;\n"
    "                                }\n"
    "                        } else {\n",
)
p.replace(
    "lib/socket.c",
    "                                if (pdu == NULL) {\n"
    "                                        len = smb2_pdu_bytes_left(smb2);\n",
    "                                if (pdu == NULL) {\n"
    "                                        smb2_note_unknown_reply(smb2);\n"
    "                                        len = smb2_pdu_bytes_left(smb2);\n",
)
p.replace(
    "lib/socket.c",
    "static int smb2_read_data(struct smb2_context *smb2, read_func func)\n",
    "/*\n"
    " * A reply to no request that waits: the late one of a request that has timed\n"
    " * out, which holds up those behind it while it arrives, or one to nothing we\n"
    " * sent, which is no more a sign of life than an interim reply.\n"
    " */\n"
    "static void\n"
    "smb2_note_unknown_reply(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_pdu *pdu;\n"
    "        uint32_t waiting = 0;\n"
    "\n"
    "        for (pdu = smb2->waitqueue; pdu; pdu = pdu->next) {\n"
    "                waiting++;\n"
    "        }\n"
    "        if (smb2->awaited > waiting) {\n"
    "                smb2->awaited--;\n"
    "                smb2->frame_reply = 1;\n"
    "        } else {\n"
    "                smb2->frame_interim = 1;\n"
    "        }\n"
    "}\n"
    "\n"
    "static int smb2_read_data(struct smb2_context *smb2, read_func func)\n",
)

# smb2_set_strict_timeout()
p.replace(
    "include/libsmb2-private.h",
    "        int timeout;\n",
    "        int timeout;\n"
    "        /* dart_smb2: the pdus made while it is set are strict_timeout */\n"
    "        int strict_timeout;\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        time_t created;\n",
    "        uint8_t strict_timeout:1;\n"
    "        time_t created;\n",
)
p.replace(
    "include/smb2/libsmb2.h",
    "/*\n"
    " * Set passthrough-enable.  Passthrough allows command packers\n",
    "/*\n"
    " * dart_smb2: with strict != 0 the commands made from now on are aborted at\n"
    " * their timeout even while bytes arrive. For a command that holds up others\n"
    " * and can do without its reply.\n"
    " *\n"
    " * Default is 0.\n"
    " */\n"
    "void smb2_set_strict_timeout(struct smb2_context *smb2, int strict);\n"
    "\n"
    "/*\n"
    " * Set passthrough-enable.  Passthrough allows command packers\n",
)
p.replace(
    "lib/pdu.c",
    "        pdu->created = time(NULL);\n",
    "        pdu->created = time(NULL);\n"
    "        pdu->strict_timeout = smb2->strict_timeout != 0;\n",
)
p.replace(
    "lib/pdu.c",
    "        if (smb2_is_server(smb2) || !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu &&",
    "        if (smb2_is_server(smb2) || !SMB2_VALID_SOCKET(smb2->fd)) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu && pdu->strict_timeout) {\n"
    "                return 1;\n"
    "        }\n"
    "        if (pdu != smb2->pdu &&",
)
p.replace(
    "lib/init.c",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds)\n"
    "{\n"
    "        smb2->timeout = seconds;\n"
    "}\n",
    "void smb2_set_timeout(struct smb2_context *smb2, int seconds)\n"
    "{\n"
    "        smb2->timeout = seconds;\n"
    "}\n"
    "\n"
    "void smb2_set_strict_timeout(struct smb2_context *smb2, int strict)\n"
    "{\n"
    "        smb2->strict_timeout = strict;\n"
    "}\n",
)
p.replace(
    "lib/libsmb2.syms",
    "smb2_set_sign\n",
    "smb2_set_sign\n"
    "smb2_set_strict_timeout\n",
)
p.done("Patched the timeouts: a request waits while bytes move")
