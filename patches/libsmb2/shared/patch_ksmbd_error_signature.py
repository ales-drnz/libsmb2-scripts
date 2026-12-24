# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Verify the signatures ksmbd puts on some error responses.

ksmbd before Linux 7.3 (commit df3e2150f3ea, "smb/server: fix signing
when a response uses more than one iov"), which no stable or LTS kernel
carries as of 6.12, 6.18, 7.0, 7.1 and 7.2, signs two kinds of error
response over the wrong bytes, with the right key:
  - an error to a READ is signed together with the iovec before it: the
    4-byte RFC1002 length when the READ is alone, the previous response
    of the compound when it is not;
  - an error to a TREE_CONNECT is pinned twice, so the frame carries
    64 + 16 + 64 + 9 bytes and only the first 73 are signed. Since 7.3,
    and still in the Linux master of December 2026, all of them are, but
    the second copy of the header is the same memory as the first and
    carries the signature, which was not there when it was computed.
libsmb2 refused both as a wrong signature and dropped the connection, so
a read past the end of a file, a missing file read in one round trip or a
share that does not exist failed as a network error instead of reporting
its status. Debian 13 and OpenWrt 25.12 run the 6.12 LTS kernel.

A READ of 0 bytes that succeeds is signed as an error to a READ is.

When the signature of an error response without error data (the header
and an error body of 9 bytes, nothing else), or of a READ response without
data, does not verify, it is checked
again under the session's signing key over those layouts. It is accepted
only when it verifies there, so every byte the client uses is still
authenticated: nothing is accepted unsigned. Not for AES-GMAC, which ksmbd
does not offer, nor when libsmb2 is the server.

Uses smb2_signature_differs() of patch_session_setup_signed.py and the
signing_algorithm of patch_signing_gmac.py.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/socket.c", "smb2_ksmbd_error_signature"))

# The MAC of bytes as they are, the signature field left to the caller.
p.replace(
    "lib/smb2-signing.c",
    "        /* Clear the smb2 header signature field field */\n"
    "        memset(iov[0].buf + 48, 0, 16);\n",
    "        /* Clear the smb2 header signature field field */\n"
    "        memset(iov[0].buf + 48, 0, 16);\n"
    "        return smb2_calc_signature_raw(smb2, signature, iov, niov);\n"
    "}\n"
    "\n"
    "/* The MAC of the bytes as they are: the caller has cleared the\n"
    " * signature field it means to (see smb2_ksmbd_error_signature()). */\n"
    "int\n"
    "smb2_calc_signature_raw(struct smb2_context *smb2, uint8_t *signature,\n"
    "                        struct smb2_iovec *iov, size_t niov)\n"
    "{\n",
)
p.replace(
    "include/libsmb2-private.h",
    "int smb2_calc_signature(struct smb2_context *smb2, uint8_t *signature,\n",
    "int smb2_calc_signature_raw(struct smb2_context *smb2, uint8_t *signature,\n"
    "                            struct smb2_iovec *iov, size_t niov);\n"
    "int smb2_calc_signature(struct smb2_context *smb2, uint8_t *signature,\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        uint8_t signing_key[SMB2_KEY_SIZE];\n",
    "        uint8_t signing_key[SMB2_KEY_SIZE];\n"
    "        /* The previous response of the chain being read, as received,\n"
    "         * for smb2_ksmbd_error_signature(); 0 when there is none or it\n"
    "         * was too large to keep. */\n"
    "        uint8_t prev_rsp[512];\n"
    "        uint32_t prev_rsp_len;\n",
)

p.replace(
    "lib/socket.c",
    "static int\n"
    "smb2_reply_matches_request(struct smb2_context *smb2, struct smb2_pdu *pdu)\n",
    r'''/*
 * ksmbd before Linux 7.3 (df3e2150f3ea) signs some error responses over
 * the wrong bytes, with the session's signing key all the same:
 *  - an error to a READ: with the iovec before it, so the 4-byte RFC1002
 *    length when the READ is alone, the previous response of the compound
 *    when it is not;
 *  - an error to a TREE_CONNECT: the response is pinned twice, so the
 *    frame has 64 + 16 + 64 + 9 bytes and only the first 73 are signed;
 *    since 7.3 all of them are, but over the second copy of the header
 *    before the signature was written into it.
 * A READ of 0 bytes that succeeds is signed as an error to one is.
 * Accept such a signature only on an error response without error data, or
 * a READ response without data, which carry nothing but the header and its
 * status, and only when it verifies under the signing key over one of those
 * layouts: every byte the client uses is still authenticated. Returns 1 when
 * it does.
 */
static int
smb2_ksmbd_error_signature(struct smb2_context *smb2, const uint8_t *signature)
{
        uint8_t buf[sizeof(smb2->prev_rsp) + 4 + 160];
        uint8_t mac[16];
        struct smb2_iovec v;
        size_t len = 0, i;
        const uint8_t *fixed;

        if (smb2->signing_algorithm == SMB2_SIGNING_AES_GMAC ||
            smb2->header_iov + 1 >= smb2->in.niov ||
            smb2->in.iov[smb2->header_iov + 1].len < 8) {
                return 0;
        }
        fixed = smb2->in.iov[smb2->header_iov + 1].buf;
        if (smb2->hdr.command == SMB2_READ &&
            smb2->hdr.status == SMB2_STATUS_SUCCESS) {
                /* StructureSize 17 */
                if (fixed[0] != 17) {
                        return 0;
                }
        } else if ((smb2->hdr.status & 0xc0000000) != 0xc0000000 ||
                   /* StructureSize 9, ErrorContextCount 0 */
                   fixed[0] != 9 || fixed[2] != 0) {
                return 0;
        }
        /* DataLength 0, or ByteCount 0 */
        if (fixed[1] || fixed[4] || fixed[5] || fixed[6] || fixed[7]) {
                return 0;
        }
        for (i = smb2->header_iov; i < (size_t)smb2->in.niov; i++) {
                len += smb2->in.iov[i].len;
        }
        if (len < SMB2_HEADER_SIZE + 9 || len > 160) {
                return 0;
        }
        /* the response with its signature cleared, after 4 bytes of room */
        len = 0;
        for (i = smb2->header_iov; i < (size_t)smb2->in.niov; i++) {
                memcpy(buf + 4 + len, smb2->in.iov[i].buf,
                       smb2->in.iov[i].len);
                len += smb2->in.iov[i].len;
        }
        memset(buf + 4 + 48, 0, 16);

        if (smb2->hdr.command == SMB2_TREE_CONNECT &&
            len == 2 * SMB2_HEADER_SIZE + 16 + 9) {
                /* before 7.3: the first 73 bytes */
                v.buf = buf + 4;
                v.len = SMB2_HEADER_SIZE + 9;
                if (smb2_calc_signature_raw(smb2, mac, &v, 1) == 0 &&
                    !smb2_signature_differs(mac, signature)) {
                        return 1;
                }
                /* since 7.3: all of it, signed while the second copy of
                 * the header, the same memory, had no signature yet */
                memset(buf + 4 + SMB2_HEADER_SIZE + 16 + 48, 0, 16);
                v.len = len;
                return smb2_calc_signature_raw(smb2, mac, &v, 1) == 0 &&
                        !smb2_signature_differs(mac, signature);
        }
        if (smb2->hdr.command != SMB2_READ) {
                return 0;
        }
        if (smb2->prev_rsp_len == 0) {
                buf[0] = 0;
                buf[1] = (len >> 16) & 0xff;
                buf[2] = (len >> 8) & 0xff;
                buf[3] = len & 0xff;
                v.buf = buf;
                v.len = 4 + len;
        } else {
                memmove(buf + smb2->prev_rsp_len, buf + 4, len);
                memcpy(buf, smb2->prev_rsp, smb2->prev_rsp_len);
                v.buf = buf;
                v.len = smb2->prev_rsp_len + len;
        }
        return smb2_calc_signature_raw(smb2, mac, &v, 1) == 0 &&
                !smb2_signature_differs(mac, signature);
}

/* Keep the response just verified, as received, for
 * smb2_ksmbd_error_signature() on the next one of the chain. */
static void
smb2_keep_prev_rsp(struct smb2_context *smb2, const uint8_t *signature)
{
        size_t len = 0, i;

        smb2->prev_rsp_len = 0;
        if (!smb2->hdr.next_command) {
                return;
        }
        for (i = smb2->header_iov; i < (size_t)smb2->in.niov; i++) {
                if (len + smb2->in.iov[i].len > sizeof(smb2->prev_rsp)) {
                        return;
                }
                memcpy(smb2->prev_rsp + len, smb2->in.iov[i].buf,
                       smb2->in.iov[i].len);
                len += smb2->in.iov[i].len;
        }
        memcpy(smb2->prev_rsp + 48, signature, 16);
        smb2->prev_rsp_len = len;
}

static int
smb2_reply_matches_request(struct smb2_context *smb2, struct smb2_pdu *pdu)
''',
)

p.replace(
    "lib/socket.c",
    "                        smb2_set_error(smb2, \"Wrong signature in received \"\n"
    "                                       \"PDU\");\n"
    "                        return -1;\n"
    "                }\n"
    "        }\n"
    "\n"
    "        is_chained = smb2->hdr.next_command;\n",
    "                        /* ksmbd before Linux 7.3 signs some error\n"
    "                         * responses over other bytes */\n"
    "                        if (smb2_is_server(smb2) ||\n"
    "                            !smb2_ksmbd_error_signature(smb2,\n"
    "                                                        &signature[0])) {\n"
    "                                smb2_set_error(smb2, \"Wrong signature in \"\n"
    "                                               \"received PDU\");\n"
    "                                return -1;\n"
    "                        }\n"
    "                }\n"
    "                smb2_keep_prev_rsp(smb2, &signature[0]);\n"
    "        } else {\n"
    "                smb2->prev_rsp_len = 0;\n"
    "        }\n"
    "\n"
    "        is_chained = smb2->hdr.next_command;\n",
)

# A new frame has no previous response; a chain that ended on a skipped
# element must not leave one behind.
p.replace(
    "lib/socket.c",
    "        case SMB2_RECV_SPL:\n"
    "                smb2->spl = be32toh(smb2->spl);\n",
    "        case SMB2_RECV_SPL:\n"
    "                smb2->spl = be32toh(smb2->spl);\n"
    "                smb2->prev_rsp_len = 0;\n",
)

p.done("Patched: ksmbd's signatures on READ and TREE_CONNECT errors are verified over its layouts (socket.c)")
