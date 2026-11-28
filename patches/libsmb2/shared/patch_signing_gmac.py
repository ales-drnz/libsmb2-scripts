# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

"""Sign with AES-GMAC on SMB 3.1.1 when the server offers it.

libsmb2 signed every SMB 3.x message with AES-CMAC: it sent no
SIGNING_CAPABILITIES negotiate context (MS-SMB2 2.2.3.1.7), and ignored
the server's. AES-CMAC is a CBC chain, one AES block after the other, so
it is the slowest part of a signed transfer: in loopback a signed read
ran at 376 MiB/s against 697 MiB/s sealed with AES-GCM. AES-GMAC, the
GCM tag over the message, runs at several times the speed (1 610 MiB/s
against 10 300 MiB/s for 1 MiB through OpenSSL on the build machine).

With OpenSSL (HAVE_OPENSSL, as for the GCM ciphers), a 3.1.1 negotiate
now offers AES-GMAC, then AES-CMAC. The algorithm the server picks is
kept in the context, and a message of a 3.1.1 connection that picked
AES-GMAC is signed with AES-128-GCM over the whole message as additional
data: the nonce is the MessageId, then 4 bytes with bit 0 set for a
message from the server and bit 1 for a CANCEL (MS-SMB2 3.1.4.1). A
server that sends no signing context, and a dialect before 3.1.1, keep
AES-CMAC (HMAC-SHA256 before 3.0). A reply with a signing context that is
malformed, repeated, or names an algorithm we did not offer fails the
negotiate (MS-SMB2 3.2.5.2). Without OpenSSL nothing is offered and a
signing context in the reply is ignored, as before.

The encryption and signing contexts are both a count and a list of 16 bit
ids: one function, smb2_encode_ids_context(), now encodes both. The
encryption context keeps the DataLength it always had, which counts its
padding.

The script is BSD-3-Clause; the code it adds to libsmb2 is distributed
under libsmb2's LGPL-2.1-or-later.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from _patchlib import Patch  # noqa: E402

p = Patch(sys.argv[1], sentinel=("lib/smb2-signing.c", "smb2_openssl_gmac("))

# The algorithm ids of MS-SMB2 2.2.3.1.7 that we offer.
p.replace(
    "include/smb2/smb2.h",
    "#define SMB2_ENCRYPTION_AES_256_GCM        0x0004\n",
    "#define SMB2_ENCRYPTION_AES_256_GCM        0x0004\n"
    "\n"
    "#define SMB2_SIGNING_AES_CMAC              0x0001\n"
    "#define SMB2_SIGNING_AES_GMAC              0x0002\n",
)

p.replace(
    "include/libsmb2-private.h",
    "        uint16_t cypher;\n"
    "        uint8_t preauthhash[SMB2_PREAUTH_HASH_SIZE];\n",
    "        uint16_t cypher;\n"
    "        /* dart_smb2: the signing algorithm a 3.1.1 server picked, 0 when\n"
    "         * it sent none (see patch_signing_gmac.py). */\n"
    "        uint16_t signing_algorithm;\n"
    "        uint8_t preauthhash[SMB2_PREAUTH_HASH_SIZE];\n",
)

# One encoder for the contexts of a count and a list of ids.
p.replace(
    "lib/smb2-cmd-negotiate.c",
    "static int\n"
    "smb2_encode_encryption_context(struct smb2_context *smb2, struct smb2_pdu *pdu, int reply)\n"
    "{\n"
    "        uint8_t *buf;\n"
    "        int len, data_len, i, n = 0;\n"
    "        struct smb2_iovec *iov;\n"
    "        uint16_t ciphers[3];\n",
    "/* dart_smb2: a negotiate context of a count and a list of 16 bit ids,\n"
    " * DataLength data_len (see patch_signing_gmac.py). */\n"
    "static int\n"
    "smb2_encode_ids_context(struct smb2_context *smb2, struct smb2_pdu *pdu,\n"
    "                        uint16_t type, const uint16_t *ids, int n,\n"
    "                        int data_len)\n"
    "{\n"
    "        uint8_t *buf;\n"
    "        int len, i;\n"
    "        struct smb2_iovec *iov;\n"
    "\n"
    "        len = PAD_TO_64BIT(8 + data_len);\n"
    "        buf = calloc(1, len);\n"
    "        if (buf == NULL) {\n"
    "                smb2_set_error(smb2, \"Failed to allocate negotiate context\");\n"
    "                return -1;\n"
    "        }\n"
    "\n"
    "        iov = smb2_add_iovector(smb2, &pdu->out, buf, len, free);\n"
    "        if (iov == NULL) {\n"
    "                return -1;\n"
    "        }\n"
    "        smb2_set_uint16(iov, 0, type);\n"
    "        smb2_set_uint16(iov, 2, data_len);\n"
    "        smb2_set_uint16(iov, 8, n);\n"
    "        for (i = 0; i < n; i++) {\n"
    "                smb2_set_uint16(iov, 10 + 2 * i, ids[i]);\n"
    "        }\n"
    "\n"
    "        return 0;\n"
    "}\n"
    "\n"
    "static int\n"
    "smb2_encode_encryption_context(struct smb2_context *smb2, struct smb2_pdu *pdu, int reply)\n"
    "{\n"
    "        int n = 0;\n"
    "        uint16_t ciphers[3];\n",
)
p.replace(
    "lib/smb2-cmd-negotiate.c",
    "                ciphers[n++] = SMB2_ENCRYPTION_AES_128_CCM;\n"
    "        }\n"
    "\n"
    "        data_len = PAD_TO_64BIT(2 + 2 * n);\n"
    "        len = 8 + data_len;\n"
    "        len = PAD_TO_64BIT(len);\n"
    "        buf = malloc(len);\n"
    "        if (buf == NULL) {\n"
    "                smb2_set_error(smb2, \"Failed to allocate encryption context\");\n"
    "                return -1;\n"
    "        }\n"
    "        memset(buf, 0, len);\n"
    "\n"
    "        iov = smb2_add_iovector(smb2, &pdu->out, buf, len, free);\n"
    "        if (iov == NULL) {\n"
    "                return -1;\n"
    "        }\n"
    "        smb2_set_uint16(iov, 0, SMB2_ENCRYPTION_CAP);\n"
    "        smb2_set_uint16(iov, 2, data_len);\n"
    "        smb2_set_uint16(iov, 8, n);\n"
    "        for (i = 0; i < n; i++) {\n"
    "                smb2_set_uint16(iov, 10 + 2 * i, ciphers[i]);\n"
    "        }\n"
    "\n"
    "        return 0;\n"
    "}\n",
    "                ciphers[n++] = SMB2_ENCRYPTION_AES_128_CCM;\n"
    "        }\n"
    "\n"
    "        /* Its DataLength counts the padding, as it always has */\n"
    "        return smb2_encode_ids_context(smb2, pdu, SMB2_ENCRYPTION_CAP,\n"
    "                                       ciphers, n, PAD_TO_64BIT(2 + 2 * n));\n"
    "}\n"
    "\n"
    "#ifdef HAVE_OPENSSL\n"
    "/* dart_smb2: AES-GMAC first, then AES-CMAC (see patch_signing_gmac.py). */\n"
    "static int\n"
    "smb2_encode_signing_context(struct smb2_context *smb2, struct smb2_pdu *pdu)\n"
    "{\n"
    "        static const uint16_t algorithms[] = {\n"
    "                SMB2_SIGNING_AES_GMAC, SMB2_SIGNING_AES_CMAC,\n"
    "        };\n"
    "\n"
    "        return smb2_encode_ids_context(smb2, pdu, SMB2_SIGNING_CAP,\n"
    "                                       algorithms, 2, 2 + 2 * 2);\n"
    "}\n"
    "#endif\n",
)
p.replace(
    "lib/smb2-cmd-negotiate.c",
    "                if (req->capabilities & SMB2_GLOBAL_CAP_ENCRYPTION) {\n"
    "                        if (smb2_encode_encryption_context(smb2, pdu, 0)) {\n"
    "                                return -1;\n"
    "                        }\n"
    "                        req->negotiate_context_count++;\n"
    "                }\n",
    "                if (req->capabilities & SMB2_GLOBAL_CAP_ENCRYPTION) {\n"
    "                        if (smb2_encode_encryption_context(smb2, pdu, 0)) {\n"
    "                                return -1;\n"
    "                        }\n"
    "                        req->negotiate_context_count++;\n"
    "                }\n"
    "\n"
    "                smb2->signing_algorithm = 0;\n"
    "#ifdef HAVE_OPENSSL\n"
    "                if (smb2_encode_signing_context(smb2, pdu)) {\n"
    "                        return -1;\n"
    "                }\n"
    "                req->negotiate_context_count++;\n"
    "#endif\n",
)

# The server's choice, in the reply.
p.replace(
    "lib/smb2-cmd-negotiate.c",
    "static int\n"
    "smb2_parse_negotiate_contexts(struct smb2_context *smb2,\n",
    "#ifdef HAVE_OPENSSL\n"
    "/* dart_smb2: the signing algorithm the server picked: one context, one\n"
    " * algorithm, one we offered (see patch_signing_gmac.py). */\n"
    "static int\n"
    "smb2_parse_signing_context(struct smb2_context *smb2,\n"
    "                           struct smb2_iovec *iov,\n"
    "                           int offset, int len)\n"
    "{\n"
    "        uint16_t count, algorithm;\n"
    "\n"
    "        if (smb2->signing_algorithm) {\n"
    "                smb2_set_error(smb2, \"More than one signing context\");\n"
    "                return -1;\n"
    "        }\n"
    "        if (len < 4) {\n"
    "                smb2_set_error(smb2, \"Signing context too short\");\n"
    "                return -1;\n"
    "        }\n"
    "        smb2_get_uint16(iov, offset, &count);\n"
    "        smb2_get_uint16(iov, offset + 2, &algorithm);\n"
    "        if (count != 1) {\n"
    "                smb2_set_error(smb2, \"Server selected %d signing \"\n"
    "                               \"algorithms\", count);\n"
    "                return -1;\n"
    "        }\n"
    "        if (algorithm != SMB2_SIGNING_AES_CMAC &&\n"
    "            algorithm != SMB2_SIGNING_AES_GMAC) {\n"
    "                smb2_set_error(smb2, \"Server selected signing algorithm \"\n"
    "                               \"0x%04x that we did not offer\", algorithm);\n"
    "                return -1;\n"
    "        }\n"
    "        smb2->signing_algorithm = algorithm;\n"
    "        return 0;\n"
    "}\n"
    "#endif\n"
    "\n"
    "static int\n"
    "smb2_parse_negotiate_contexts(struct smb2_context *smb2,\n",
)
p.replace(
    "lib/smb2-cmd-negotiate.c",
    "                case SMB2_SIGNING_CAP:\n"
    "                case SMB2_COMPRESSION_CAP:\n"
    "                case SMB2_NETNAME_NEGOTIATE_CONTEXT_ID:\n",
    "                case SMB2_SIGNING_CAP:\n"
    "#ifdef HAVE_OPENSSL\n"
    "                        if (smb2_parse_signing_context(smb2, iov,\n"
    "                                                       offset + 8, len)) {\n"
    "                                return -1;\n"
    "                        }\n"
    "                        break;\n"
    "#endif\n"
    "                case SMB2_COMPRESSION_CAP:\n"
    "                case SMB2_NETNAME_NEGOTIATE_CONTEXT_ID:\n",
)

# AES-GMAC itself, and the choice in smb2_calc_signature().
p.replace(
    "lib/smb2-signing.c",
    "int\n"
    "smb2_calc_signature(struct smb2_context *smb2, uint8_t *signature,\n",
    "#ifdef HAVE_OPENSSL\n"
    "/* dart_smb2: AES-128-GCM with the message as additional data, its tag\n"
    " * the signature; the nonce is the MessageId, then the server and\n"
    " * cancel bits (MS-SMB2 3.1.4.1, see patch_signing_gmac.py). */\n"
    "static int smb2_openssl_gmac(const uint8_t key[SMB2_KEY_SIZE],\n"
    "                             const struct smb2_iovec *iov, size_t niov,\n"
    "                             uint8_t mac[16])\n"
    "{\n"
    "        EVP_CIPHER *cipher;\n"
    "        EVP_CIPHER_CTX *ctx = NULL;\n"
    "        uint8_t nonce[12] = {0};\n"
    "        uint8_t tail[16];\n"
    "        size_t i;\n"
    "        int len, rc = -1;\n"
    "\n"
    "        memcpy(nonce, iov[0].buf + 24, 8);\n"
    "        if (iov[0].buf[16] & SMB2_FLAGS_SERVER_TO_REDIR) {\n"
    "                nonce[8] |= 0x01;\n"
    "        }\n"
    "        if (iov[0].buf[12] == SMB2_CANCEL && iov[0].buf[13] == 0) {\n"
    "                nonce[8] |= 0x02;\n"
    "        }\n"
    "\n"
    "        cipher = EVP_CIPHER_fetch(NULL, \"AES-128-GCM\", NULL);\n"
    "        if (cipher == NULL) {\n"
    "                return -1;\n"
    "        }\n"
    "        ctx = EVP_CIPHER_CTX_new();\n"
    "        if (ctx == NULL ||\n"
    "            EVP_EncryptInit_ex(ctx, cipher, NULL, key, nonce) != 1) {\n"
    "                goto out;\n"
    "        }\n"
    "        for (i = 0; i < niov; i++) {\n"
    "                if (iov[i].len &&\n"
    "                    EVP_EncryptUpdate(ctx, NULL, &len, iov[i].buf,\n"
    "                                      (int)iov[i].len) != 1) {\n"
    "                        goto out;\n"
    "                }\n"
    "        }\n"
    "        if (EVP_EncryptFinal_ex(ctx, tail, &len) != 1 ||\n"
    "            EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_GCM_GET_TAG, 16, mac) != 1) {\n"
    "                goto out;\n"
    "        }\n"
    "        rc = 0;\n"
    " out:\n"
    "        EVP_CIPHER_CTX_free(ctx);\n"
    "        EVP_CIPHER_free(cipher);\n"
    "        return rc;\n"
    "}\n"
    "#endif\n"
    "\n"
    "int\n"
    "smb2_calc_signature(struct smb2_context *smb2, uint8_t *signature,\n",
)
p.replace(
    "lib/smb2-signing.c",
    "                if (smb2->dialect > SMB2_VERSION_0210) {\n"
    "                        rc = smb2_openssl_mac(OSSL_MAC_NAME_CMAC,",
    "                if (smb2->dialect == SMB2_VERSION_0311 &&\n"
    "                    smb2->signing_algorithm == SMB2_SIGNING_AES_GMAC) {\n"
    "                        rc = smb2_openssl_gmac(smb2->signing_key, iov,\n"
    "                                               niov, mac);\n"
    "                } else if (smb2->dialect > SMB2_VERSION_0210) {\n"
    "                        rc = smb2_openssl_mac(OSSL_MAC_NAME_CMAC,",
)

p.done("Patched: AES-GMAC signing on SMB 3.1.1 (smb2.h, libsmb2-private.h, smb2-cmd-negotiate.c, smb2-signing.c)")
