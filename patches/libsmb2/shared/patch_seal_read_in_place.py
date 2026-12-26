# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Receive a sealed READ in the buffer of its caller, and decrypt it there.

A sealed reply was received whole into a buffer of its own, decrypted in it
and then copied to where it belongs: every MiB read went through memory once
more than it does in the clear, and was allocated twice while it did.

With AES-GCM (SMB 3.1.1) and OpenSSL, the first 80 bytes of a long reply, its
SMB2 header and the fixed part of a READ reply, are now decrypted on their own.
When they are those of the READ of a caller whose buffer has room for it, the
rest of the ciphertext is received straight into that buffer and decrypted in
place. Any other reply, compounds included, goes on as before, and is read
where it was decrypted instead of copied once more.

Those 80 bytes are not authenticated yet when they are looked at. All they
decide is which of the buffers that wait for data the ciphertext goes to,
within its size, as the header of a reply in the clear does. The reply is
processed only after the tag of the whole has been verified: with a wrong one
the connection closes, the READ fails and what was decrypted is cleared.

AES-CCM wants the ciphertext in one piece and keeps the copy, and so does
every build without OpenSSL.

Touches:
  include/libsmb2-private.h  — where the payload is, the state that looks at it
  lib/smb3-seal.h            — the two functions socket.c calls
  lib/smb3-seal.c            — smb3_read_in_place(), smb3_do_decrypt_pdu()
  lib/socket.c               — smb2_read_data(), smb2_readv_from_buf()

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb3-seal.c", "smb3_read_in_place("))

p.replace(
    "include/libsmb2-private.h",
    "        SMB2_RECV_PAD,\n"
    "        SMB2_RECV_TRFM,\n",
    "        SMB2_RECV_PAD,\n"
    "        SMB2_RECV_TRFM_HEAD,\n"
    "        SMB2_RECV_TRFM,\n",
)
p.replace(
    "include/libsmb2-private.h",
    "        int enc_pos;\n"
    "        /* How many transform headers deep we currently are. SMB3 never\n",
    "        int enc_pos;\n"
    "        /* The payload of a sealed READ reply, decrypted in the buffer of its\n"
    "         * caller; enc is then the first SMB3_READ_HEAD bytes alone */\n"
    "        uint8_t *enc_data;\n"
    "        /* How many transform headers deep we currently are. SMB3 never\n",
)
p.replace(
    "lib/smb3-seal.h",
    "smb3_decrypt_pdu(struct smb2_context *smb2);\n"
    "\n"
    "#ifdef __cplusplus\n",
    "smb3_decrypt_pdu(struct smb2_context *smb2);\n"
    "\n"
    "/* The SMB2 header and the fixed part of a READ reply */\n"
    "#define SMB3_READ_HEAD 80\n"
    "int smb3_can_read_in_place(struct smb2_context *smb2, uint32_t len);\n"
    "int smb3_read_in_place(struct smb2_context *smb2);\n"
    "\n"
    "#ifdef __cplusplus\n",
)
p.replace(
    "lib/smb3-seal.c",
    "\n"
    "static int\n"
    "smb3_do_decrypt_pdu(struct smb2_context *smb2)\n",
    "\n"
    "#ifdef HAVE_OPENSSL\n"
    "/* One AES-GCM message in two pieces, decrypted in place. With no tag, only\n"
    " * head is decrypted, into out, and nothing is authenticated. */\n"
    "static int smb3_aesgcm_open2(uint16_t cypher, uint8_t *key, uint8_t *nonce,\n"
    "                             uint8_t *head, uint8_t *out, uint8_t *data,\n"
    "                             size_t dlen, uint8_t *tag)\n"
    "{\n"
    "        EVP_CIPHER_CTX *ctx = EVP_CIPHER_CTX_new();\n"
    "        int outl, rc = -1;\n"
    "\n"
    "        if (ctx == NULL) {\n"
    "                return -1;\n"
    "        }\n"
    "        if (EVP_DecryptInit_ex(ctx, cypher == SMB2_ENCRYPTION_AES_256_GCM ? EVP_aes_256_gcm() : EVP_aes_128_gcm(),\n"
    "                               NULL, key, nonce) == 1 &&\n"
    "            EVP_DecryptUpdate(ctx, NULL, &outl, nonce, 32) == 1 &&\n"
    "            EVP_DecryptUpdate(ctx, out, &outl, head, SMB3_READ_HEAD) == 1 &&\n"
    "            (tag == NULL ||\n"
    "             (dlen <= INT_MAX &&\n"
    "              EVP_DecryptUpdate(ctx, data, &outl, data, (int)dlen) == 1 &&\n"
    "              EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_AEAD_SET_TAG, 16, tag) == 1 &&\n"
    "              EVP_DecryptFinal_ex(ctx, data + outl, &outl) == 1))) {\n"
    "                rc = 0;\n"
    "        } else if (tag != NULL) {\n"
    "                /* nobody is to see bytes that were not authenticated */\n"
    "                memset(data, 0, dlen);\n"
    "        }\n"
    "        EVP_CIPHER_CTX_free(ctx);\n"
    "        return rc;\n"
    "}\n"
    "#endif\n"
    "\n"
    "/* Worth a look: a sealed reply of len bytes, long, with a READ waiting. */\n"
    "int\n"
    "smb3_can_read_in_place(struct smb2_context *smb2, uint32_t len)\n"
    "{\n"
    "        struct smb2_pdu *pdu;\n"
    "\n"
    "        if (!SMB3_GCM(smb2) || smb2_is_server(smb2) || smb2->pdu != NULL ||\n"
    "            len < 16 * 1024) {\n"
    "                return 0;\n"
    "        }\n"
    "        for (pdu = smb2->waitqueue; pdu; pdu = pdu->next) {\n"
    "                if (pdu->header.command == SMB2_READ && pdu->in.niov == 1 &&\n"
    "                    pdu->in.iov[0].len >= len - SMB3_READ_HEAD) {\n"
    "                        return 1;\n"
    "                }\n"
    "        }\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "/*\n"
    " * The first SMB3_READ_HEAD bytes of a sealed reply are here. When they are\n"
    " * those of a READ, the rest is received in the buffer of its caller, and\n"
    " * decrypted there, instead of in one of ours. They are not authenticated\n"
    " * yet: all they decide is which of the buffers waiting for data the\n"
    " * ciphertext goes to, within its size, as a reply in the clear does. The\n"
    " * reply is processed only once the tag of the whole has been verified; when\n"
    " * it is wrong the connection closes and the READ fails.\n"
    " */\n"
    "int\n"
    "smb3_read_in_place(struct smb2_context *smb2)\n"
    "{\n"
    "        struct smb2_iovec *head = &smb2->in.iov[smb2->in.niov - 1];\n"
    "        size_t len = smb2->spl - 52, dlen = len - SMB3_READ_HEAD;\n"
    "        uint8_t *tmp;\n"
    "#ifdef HAVE_OPENSSL\n"
    "        uint8_t *th = smb2->in.iov[smb2->in.niov - 2].buf;\n"
    "        uint8_t plain[SMB3_READ_HEAD];\n"
    "        struct smb2_iovec v;\n"
    "        struct smb2_pdu *pdu;\n"
    "        uint32_t status, next, n;\n"
    "        uint16_t command, size;\n"
    "        uint64_t mid;\n"
    "\n"
    "        if (smb3_aesgcm_open2(smb2->cypher, UNSEAL_KEY(smb2), &th[20],\n"
    "                              head->buf, plain, NULL, 0, NULL)) {\n"
    "                smb2_set_error(smb2, \"Failed to decrypt PDU\");\n"
    "                return -1;\n"
    "        }\n"
    "        v.buf = plain;\n"
    "        v.len = sizeof(plain);\n"
    "        smb2_get_uint32(&v, 8, &status);\n"
    "        smb2_get_uint16(&v, 12, &command);\n"
    "        smb2_get_uint32(&v, 20, &next);\n"
    "        smb2_get_uint64(&v, 24, &mid);\n"
    "        smb2_get_uint16(&v, 64, &size);\n"
    "        smb2_get_uint32(&v, 68, &n);\n"
    "        pdu = smb2_find_pdu(smb2, mid);\n"
    "        if (pdu != NULL && pdu->header.command == SMB2_READ &&\n"
    "            command == SMB2_READ && status == SMB2_STATUS_SUCCESS &&\n"
    "            next == 0 && size == SMB2_READ_REPLY_SIZE &&\n"
    "            plain[66] == SMB3_READ_HEAD && n == dlen &&\n"
    "            pdu->in.niov == 1 && pdu->in.iov[0].len >= dlen &&\n"
    "            !pdu->prev_compound_mid) {\n"
    "                if (smb2_add_iovector(smb2, &smb2->in, pdu->in.iov[0].buf,\n"
    "                                      dlen, NULL) == NULL) {\n"
    "                        return -1;\n"
    "                }\n"
    "                /* being received, as for a reply in the clear */\n"
    "                SMB2_LIST_REMOVE(&smb2->waitqueue, pdu);\n"
    "                smb2->pdu = pdu;\n"
    "                return 0;\n"
    "        }\n"
    "#endif\n"
    "        tmp = malloc(len);\n"
    "        if (tmp == NULL) {\n"
    "                smb2_set_error(smb2, \"malloc failed while adding TRFM payload\");\n"
    "                return -1;\n"
    "        }\n"
    "        memcpy(tmp, head->buf, SMB3_READ_HEAD);\n"
    "        free(head->buf);\n"
    "        head->buf = tmp;\n"
    "        head->len = len;\n"
    "        smb2->in.total_size += dlen;\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "static int\n"
    "smb3_do_decrypt_pdu(struct smb2_context *smb2)\n",
)
p.replace(
    "lib/smb3-seal.c",
    "        struct smb2_iovec *data = &smb2->in.iov[smb2->in.niov - 1];\n"
    "        int rc;\n",
    "        struct smb2_iovec *data = &smb2->in.iov[smb2->in.niov - 1];\n"
    "        uint8_t *in_place = NULL;\n"
    "        int rc;\n",
)
p.replace(
    "lib/smb3-seal.c",
    "#ifdef HAVE_OPENSSL\n"
    "        if (SMB3_GCM(smb2)) {\n"
    "                rc = smb3_aesgcm(0, smb2->cypher, UNSEAL_KEY(smb2), &hdr[20], &hdr[20],\n",
    "#ifdef HAVE_OPENSSL\n"
    "        if (smb2->pdu != NULL && !smb2_is_server(smb2)) {\n"
    "                /* see smb3_read_in_place() */\n"
    "                uint8_t *head = hdr;\n"
    "                struct smb2_pdu *pdu = smb2->pdu;\n"
    "\n"
    "                hdr = smb2->in.iov[smb2->in.niov - 3].buf;\n"
    "                rc = smb3_aesgcm_open2(smb2->cypher, UNSEAL_KEY(smb2),\n"
    "                                       &hdr[20], head, head, data->buf,\n"
    "                                       data->len, &hdr[4]);\n"
    "                smb2->pdu = NULL;\n"
    "                SMB2_LIST_ADD(&smb2->waitqueue, pdu);\n"
    "                in_place = data->buf;\n"
    "                data = &smb2->in.iov[smb2->in.niov - 2];\n"
    "        } else if (SMB3_GCM(smb2)) {\n"
    "                rc = smb3_aesgcm(0, smb2->cypher, UNSEAL_KEY(smb2), &hdr[20], &hdr[20],\n",
)
p.replace(
    "lib/smb3-seal.c",
    "        if (smb2->in.num_done == 0) {\n"
    "                smb2->enc = smb2->in.iov[smb2->in.niov - 1].buf;\n"
    "                smb2->enc_len = smb2->in.iov[smb2->in.niov - 1].len;\n"
    "                smb2->enc_pos = 0;\n"
    "                smb2->in.iov[smb2->in.niov - 1].free = NULL;\n"
    "                smb2_free_iovector(smb2, &smb2->in);\n",
    "        if (smb2->in.num_done == 0) {\n"
    "                smb2->enc = data->buf;\n"
    "                smb2->enc_len = data->len;\n"
    "                if (in_place != NULL) {\n"
    "                        smb2->enc_len = smb2->spl - 52;\n"
    "                }\n"
    "                smb2->enc_data = in_place;\n"
    "                smb2->enc_pos = 0;\n"
    "                data->free = NULL;\n"
    "                smb2_free_iovector(smb2, &smb2->in);\n",
)
p.replace(
    "lib/smb3-seal.c",
    "        rc = smb2_read_from_buf(smb2);\n"
    "        free(smb2->enc);\n",
    "        rc = smb2_read_from_buf(smb2);\n"
    "        smb2->enc_data = NULL;\n"
    "        free(smb2->enc);\n",
)
p.replace(
    "lib/socket.c",
    "                        smb2->in.total_size -= 12;\n"
    "                        {\n",
    "                        smb2->in.total_size -= 12;\n"
    "                        /* dart_smb2: look at the start first, the reply to\n"
    "                         * a READ can go where the caller wants it */\n"
    "                        smb2->recv_state = SMB2_RECV_TRFM;\n"
    "                        if (smb3_can_read_in_place(smb2, (uint32_t)len)) {\n"
    "                                smb2->recv_state = SMB2_RECV_TRFM_HEAD;\n"
    "                                len = SMB3_READ_HEAD;\n"
    "                        }\n"
    "                        {\n",
)
p.replace(
    "lib/socket.c",
    "                               &smb2->in.iov[smb2->in.niov - 2].buf[52], 12);\n"
    "                        smb2->recv_state = SMB2_RECV_TRFM;\n"
    "                        goto read_more_data;\n",
    "                               &smb2->in.iov[smb2->in.niov - 2].buf[52], 12);\n"
    "                        goto read_more_data;\n",
)
p.replace(
    "lib/socket.c",
    "                                {\n"
    "                                        uint8_t *tmp = malloc(len);\n"
    "                                        if (tmp == NULL) {\n",
    "                                {\n"
    "                                        uint8_t *tmp;\n"
    "                                        int in_enc = smb2->enc != NULL &&\n"
    "                                                smb2->enc_data == NULL &&\n"
    "                                                pdu->in.niov == 0 &&\n"
    "                                                (size_t)len <= smb2->enc_len - smb2->enc_pos;\n"
    "\n"
    "                                        /* dart_smb2: decrypted already, it\n"
    "                                         * is read where it is (see\n"
    "                                         * patch_seal_read_in_place.py) */\n"
    "                                        tmp = in_enc ? &smb2->enc[smb2->enc_pos] :\n"
    "                                                malloc(len);\n"
    "                                        if (tmp == NULL) {\n",
)
p.replace(
    "lib/socket.c",
    "                                                  tmp,\n"
    "                                                  len, free) == NULL) {\n"
    "                                                return -1;\n",
    "                                                  tmp,\n"
    "                                                  len, in_enc ? NULL : free) == NULL) {\n"
    "                                                return -1;\n",
)
p.replace(
    "lib/socket.c",
    "                break;\n"
    "        case SMB2_RECV_TRFM:\n",
    "                break;\n"
    "        case SMB2_RECV_TRFM_HEAD:\n"
    "                if (smb3_read_in_place(smb2) < 0) {\n"
    "                        return -1;\n"
    "                }\n"
    "                smb2->recv_state = SMB2_RECV_TRFM;\n"
    "                goto read_more_data;\n"
    "        case SMB2_RECV_TRFM:\n",
)
p.replace(
    "lib/socket.c",
    "                }\n"
    "                memcpy(iov[i].iov_base, &smb2->enc[smb2->enc_pos], len);\n"
    "                smb2->enc_pos += (int)len;\n",
    "                }\n"
    "                if (smb2->enc_data != NULL) {\n"
    "                        size_t done = 0, n;\n"
    "\n"
    "                        if (smb2->enc_pos < SMB3_READ_HEAD) {\n"
    "                                n = SMB3_READ_HEAD - smb2->enc_pos;\n"
    "                                if (n > len) {\n"
    "                                        n = len;\n"
    "                                }\n"
    "                                memcpy(iov[i].iov_base,\n"
    "                                       &smb2->enc[smb2->enc_pos], n);\n"
    "                                done = n;\n"
    "                        }\n"
    "                        if (done < len) {\n"
    "                                uint8_t *from = smb2->enc_data +\n"
    "                                        (smb2->enc_pos + done - SMB3_READ_HEAD);\n"
    "                                uint8_t *to = (uint8_t *)iov[i].iov_base + done;\n"
    "\n"
    "                                /* in its place already, as a rule */\n"
    "                                if (to != from) {\n"
    "                                        memmove(to, from, len - done);\n"
    "                                }\n"
    "                        }\n"
    "                } else if (iov[i].iov_base != &smb2->enc[smb2->enc_pos]) {\n"
    "                        memcpy(iov[i].iov_base, &smb2->enc[smb2->enc_pos], len);\n"
    "                }\n"
    "                smb2->enc_pos += (int)len;\n",
)

p.done("Patched smb3-seal.c, socket.c: a sealed READ is decrypted in the buffer of its caller")
