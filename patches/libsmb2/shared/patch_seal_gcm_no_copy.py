# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Seal a request with AES-GCM without zeroing and copying it first.

smb3_encrypt_pdu() builds the sealed request in pdu->crypt: it allocated
it with calloc(), copied every vector of the request into it, then
encrypted it in place. For a WRITE that is the whole payload zeroed and
copied once before it is encrypted, and the sealed copy stayed allocated
until the reply came and the request was freed, so every WRITE in flight
held its payload twice.

AES-GCM is a stream mode: what it puts out is as long as what it takes
in, and the input need not be in one piece. With OpenSSL, the AES-GCM
ciphers (SMB 3.1.1) now encrypt each vector of the request straight from
where it is into pdu->crypt, with the transform header as additional data
as before; only the transform header is cleared, and the buffer is not
zeroed. AES-CCM, which needs the whole plaintext in one buffer, and every
build without OpenSSL keep the copy.

pdu->crypt is also freed as soon as the request is on the wire: nothing
reads it once it is written (a request is never sent twice), and a WRITE
no longer holds its sealed copy until the reply.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb3-seal.c", "smb3_aesgcm_seal("))

# ── lib/smb3-seal.c — the out-of-place AES-GCM, after the in-place one ───────
p.replace(
    "lib/smb3-seal.c",
    "#define SMB3_GCM(smb2) ((smb2)->cypher == SMB2_ENCRYPTION_AES_128_GCM || \\\n",
    "/* dart_smb2: AES-GCM over every vector of a request chain, each one\n"
    " * encrypted straight into out, olen bytes in all, so the plaintext is\n"
    " * neither zeroed nor copied first (see patch_seal_gcm_no_copy.py). */\n"
    "static int smb3_aesgcm_seal(uint16_t cypher, uint8_t *key, uint8_t nonce[12],\n"
    "                            uint8_t aad[32], struct smb2_pdu *pdu,\n"
    "                            uint8_t *out, size_t olen, uint8_t tag[16])\n"
    "{\n"
    "        EVP_CIPHER_CTX *ctx;\n"
    "        struct smb2_pdu *p;\n"
    "        size_t done = 0;\n"
    "        int i, outl, rc = -1;\n"
    "\n"
    "        ctx = EVP_CIPHER_CTX_new();\n"
    "        if (ctx == NULL) {\n"
    "                return -1;\n"
    "        }\n"
    "        if (EVP_EncryptInit_ex(ctx, cypher == SMB2_ENCRYPTION_AES_256_GCM ? EVP_aes_256_gcm() : EVP_aes_128_gcm(),\n"
    "                               NULL, key, nonce) != 1 ||\n"
    "            EVP_EncryptUpdate(ctx, NULL, &outl, aad, 32) != 1) {\n"
    "                goto out;\n"
    "        }\n"
    "        for (p = pdu; p; p = p->next_compound) {\n"
    "                for (i = 0; i < p->out.niov; i++) {\n"
    "                        size_t len = p->out.iov[i].len;\n"
    "\n"
    "                        if (len == 0) {\n"
    "                                continue;\n"
    "                        }\n"
    "                        /* GCM puts out exactly what it takes in */\n"
    "                        if (len > INT_MAX || len > olen - done ||\n"
    "                            EVP_EncryptUpdate(ctx, out + done, &outl,\n"
    "                                              p->out.iov[i].buf, (int)len) != 1 ||\n"
    "                            outl != (int)len) {\n"
    "                                goto out;\n"
    "                        }\n"
    "                        done += len;\n"
    "                }\n"
    "        }\n"
    "        if (done != olen ||\n"
    "            EVP_EncryptFinal_ex(ctx, out + done, &outl) != 1 || outl != 0 ||\n"
    "            EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_AEAD_GET_TAG, 16, tag) != 1) {\n"
    "                goto out;\n"
    "        }\n"
    "        rc = 0;\n"
    " out:\n"
    "        EVP_CIPHER_CTX_free(ctx);\n"
    "        return rc;\n"
    "}\n"
    "\n"
    "#define SMB3_GCM(smb2) ((smb2)->cypher == SMB2_ENCRYPTION_AES_128_GCM || \\\n",
)

# The sealed buffer: only the transform header is cleared for AES-GCM.
p.replace(
    "lib/smb3-seal.c",
    "        pdu->crypt = calloc(spl, sizeof(uint8_t));\n",
    "        /* dart_smb2: AES-GCM writes every byte after the transform\n"
    "         * header, so only the header is cleared (see\n"
    "         * patch_seal_gcm_no_copy.py). */\n"
    "        if (SMB3_GCM(smb2)) {\n"
    "                pdu->crypt = malloc(spl);\n"
    "                if (pdu->crypt != NULL) {\n"
    "                        memset(pdu->crypt, 0, 52);\n"
    "                }\n"
    "        } else {\n"
    "                pdu->crypt = calloc(spl, sizeof(uint8_t));\n"
    "        }\n",
)

# AES-GCM from the vectors; AES-CCM copies them, then encrypts in place.
p.replace(
    "lib/smb3-seal.c",
    "        spl = 52;  /* transform header */\n"
    "        for (tmp_pdu = pdu; tmp_pdu; tmp_pdu = tmp_pdu->next_compound) {\n"
    "                for (i = 0; i < tmp_pdu->out.niov; i++) {\n"
    "                        memcpy(&pdu->crypt[spl], tmp_pdu->out.iov[i].buf,\n"
    "                               tmp_pdu->out.iov[i].len);\n"
    "                        spl += (uint32_t)tmp_pdu->out.iov[i].len;\n"
    "                }\n"
    "        }\n"
    "\n"
    "#ifdef HAVE_OPENSSL\n"
    "        if (SMB3_GCM(smb2)) {\n"
    "                rc = smb3_aesgcm(1, smb2->cypher, SEAL_KEY(smb2), &pdu->crypt[20],\n"
    "                                 &pdu->crypt[20], &pdu->crypt[52], spl - 52, &pdu->crypt[4]);\n"
    "        } else\n"
    "#endif\n"
    "        rc = aes128ccm_encrypt(SEAL_KEY(smb2),\n"
    "                               &pdu->crypt[20], 11,\n"
    "                               &pdu->crypt[20], 32,\n"
    "                               &pdu->crypt[52], spl - 52,\n"
    "                               &pdu->crypt[4], 16);\n",
    "#ifdef HAVE_OPENSSL\n"
    "        if (SMB3_GCM(smb2)) {\n"
    "                rc = smb3_aesgcm_seal(smb2->cypher, SEAL_KEY(smb2), &pdu->crypt[20],\n"
    "                                      &pdu->crypt[20], pdu, &pdu->crypt[52],\n"
    "                                      spl - 52, &pdu->crypt[4]);\n"
    "        } else\n"
    "#endif\n"
    "        {\n"
    "                spl = 52;  /* transform header */\n"
    "                for (tmp_pdu = pdu; tmp_pdu; tmp_pdu = tmp_pdu->next_compound) {\n"
    "                        for (i = 0; i < tmp_pdu->out.niov; i++) {\n"
    "                                memcpy(&pdu->crypt[spl], tmp_pdu->out.iov[i].buf,\n"
    "                                       tmp_pdu->out.iov[i].len);\n"
    "                                spl += (uint32_t)tmp_pdu->out.iov[i].len;\n"
    "                        }\n"
    "                }\n"
    "                rc = aes128ccm_encrypt(SEAL_KEY(smb2),\n"
    "                                       &pdu->crypt[20], 11,\n"
    "                                       &pdu->crypt[20], 32,\n"
    "                                       &pdu->crypt[52], spl - 52,\n"
    "                                       &pdu->crypt[4], 16);\n"
    "        }\n",
)

# ── lib/socket.c — the sealed copy goes once the request is written ──────────
p.replace(
    "lib/socket.c",
    "                if (pdu->out.num_done == SMB2_SPL_SIZE + spl) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n",
    "                if (pdu->out.num_done == SMB2_SPL_SIZE + spl) {\n"
    "                        SMB2_LIST_REMOVE(&smb2->outqueue, pdu);\n"
    "                        /* dart_smb2: written, the sealed copy is no\n"
    "                         * longer read (see patch_seal_gcm_no_copy.py). */\n"
    "                        free(pdu->crypt);\n"
    "                        pdu->crypt = NULL;\n"
    "                        pdu->crypt_len = 0;\n",
)

p.done("Patched: AES-GCM seals a request from its vectors, and the sealed copy goes once written (smb3-seal.c, socket.c)")
