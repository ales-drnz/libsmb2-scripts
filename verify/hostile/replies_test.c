/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * Replies that hostile_server.py cannot send: sealed ones from a server that
 * has the key and lies (patch_seal_read_in_place.py), and a late one that
 * holds up the next (patch_timeout_progress.py). Then what poll() does not
 * tell of (patch_read_turns.py), and the handles nobody waits for any more
 * (patch_late_create.py, patch_wait_abort.py). The connection is a
 * socketpair, its keys set by hand. Built and run with the sanitizers: each
 * buffer is as large as its READ asks.
 *
 * Exit code 0 when every case holds.
 */
#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <fcntl.h>
#include <unistd.h>

#include <pthread.h>

#include <openssl/evp.h>

#include "smb2.h"
#include "libsmb2.h"
#include "libsmb2-raw.h"
#include "libsmb2-private.h"

#define SESSION 0x40000000401ULL
#define SMALL (20 * 1024)
#define LARGE (100 * 1024)

static const uint8_t key[SMB2_ENC_KEY_SIZE_MAX] = "the key of the server, 32 bytes";
static int status[2], answered;

static void read_cb(struct smb2_context *smb2, int st, void *data, void *priv)
{
        (void)smb2; (void)data;
        status[(intptr_t)priv] = st;
        answered++;
}

static void put(uint8_t *at, uint64_t v, int n)
{
        while (n--) { *at++ = v & 0xff; v >>= 8; }
}

/* At p, the reply to message mid: 80 bytes and n of 'D'. */
static void plain_reply(uint8_t *p, uint64_t mid, uint32_t n)
{
        memcpy(p, "\xfeSMB", 4);
        put(p + 4, 64, 2);
        put(p + 12, SMB2_READ, 2);
        put(p + 14, 1, 2);
        put(p + 16, SMB2_FLAGS_SERVER_TO_REDIR, 4);
        put(p + 24, mid, 8);
        put(p + 40, SESSION, 8);
        put(p + 64, 17, 2);
        p[66] = 80;
        put(p + 68, n, 4);
        memset(p + 80, 'D', n);
}

/* At b, the frame of the plain bytes at from, sealed or not: its length. */
static uint32_t frame_of(uint8_t *b, const uint8_t *from, uint32_t plain, int seal, int bad_tag)
{
        uint32_t frame = (seal ? 52 : 0) + plain;
        uint8_t *th = b + 4, *p = b + 4 + frame - plain;
        EVP_CIPHER_CTX *ctx;
        int l;

        b[0] = 0; b[1] = frame >> 16; b[2] = frame >> 8; b[3] = frame;
        memcpy(p, from, plain);
        if (!seal) return 4 + frame;
        ctx = EVP_CIPHER_CTX_new();
        memset(th, 0, 52);
        memcpy(th, "\xfdSMB", 4);
        memset(th + 20, 7, 12);
        put(th + 36, plain, 4);
        put(th + 42, 1, 2);
        put(th + 44, SESSION, 8);
        if (!EVP_EncryptInit_ex(ctx, EVP_aes_128_gcm(), NULL, key, th + 20) ||
            !EVP_EncryptUpdate(ctx, NULL, &l, th + 20, 32) ||
            !EVP_EncryptUpdate(ctx, p, &l, p, plain) ||
            !EVP_EncryptFinal_ex(ctx, p + l, &l) ||
            !EVP_CIPHER_CTX_ctrl(ctx, EVP_CTRL_AEAD_GET_TAG, 16, th + 4)) abort();
        EVP_CIPHER_CTX_free(ctx);
        if (bad_tag) th[4] ^= 1;
        return 4 + frame;
}

/* The reply of n bytes to message mid, sealed, sent whole. */
static void reply(int fd, uint64_t mid, uint32_t n, int bad_tag)
{
        uint8_t *p = calloc(1, 80 + n), *b = malloc(136 + n);
        uint32_t len;

        plain_reply(p, mid, n);
        len = frame_of(b, p, 80 + n, 1, bad_tag);
        if (write(fd, b, len) != (ssize_t)len) abort();
        free(p);
        free(b);
}

static struct smb2_pdu *ask(struct smb2_context *smb2, uint8_t *buf, uint32_t n, intptr_t i)
{
        struct smb2_read_request req;
        struct smb2_pdu *pdu;

        memset(&req, 0, sizeof(req));
        req.length = n;
        req.buf = buf;
        pdu = smb2_cmd_read_async(smb2, &req, read_cb, (void *)i);
        if (pdu == NULL) abort();
        smb2_queue_pdu(smb2, pdu);
        return pdu;
}

/* A client with a connection to *server, sealed or not. */
static struct smb2_context *client(int *server, int seal)
{
        struct smb2_context *smb2 = smb2_init_context();
        int sv[2], big = 4 * 1024 * 1024;

        if (socketpair(AF_UNIX, SOCK_STREAM, 0, sv) < 0) abort();
        setsockopt(sv[1], SOL_SOCKET, SO_SNDBUF, &big, sizeof(big));
        fcntl(sv[0], F_SETFL, O_NONBLOCK);
        *server = sv[1];
        smb2->fd = sv[0];
        smb2->dialect = SMB2_VERSION_0311;
        smb2->session_id = SESSION;
        smb2->credits = 100;
        smb2->seal = seal;
        smb2->enc_keys_ready = seal;
        smb2->cypher = SMB2_ENCRYPTION_AES_128_GCM;
        smb2->supports_multi_credit = 1;
        smb2->max_read_size = 1024 * 1024;
        memcpy(smb2->serverin_key, key, sizeof(key));
        memcpy(smb2->serverout_key, key, sizeof(key));
        answered = 0;
        status[0] = status[1] = 1;
        return smb2;
}

/* One turn of the client's event loop, of 100 ms at most. */
static int turn(struct smb2_context *smb2)
{
        struct pollfd p = { smb2->fd, smb2_which_events(smb2), 0 };

        poll(&p, 1, 100);
        return smb2_service(smb2, p.revents);
}

/* A READ times out, and its reply comes all the same, over three seconds:
 * the READ behind it, with a timeout of one, waits. */
static int late(int seal)
{
        int server, i, rc = 0, wrong;
        struct smb2_context *smb2 = client(&server, seal);
        const int frame = 84 + SMALL + (seal ? 52 : 0);
        uint8_t *buf = calloc(2, SMALL), *wire = calloc(2, frame);
        uint8_t *plain = calloc(1, 80 + SMALL);
        uint64_t mid[2];

        smb2_set_timeout(smb2, 1);
        mid[0] = ask(smb2, buf, SMALL, 0)->header.message_id;
        for (i = 0; i < 50 && rc == 0 && !answered; i++) rc = turn(smb2);
        mid[1] = ask(smb2, buf + SMALL, SMALL, 1)->header.message_id;
        for (i = 0; i < 2; i++) {
                plain_reply(plain, mid[i], SMALL);
                frame_of(wire + i * frame, plain, 80 + SMALL, seal, 0);
        }
        for (i = 0; i < 30 && rc == 0; i++) {
                if (write(server, wire + i * (frame / 30), frame / 30) < 0) abort();
                usleep(100000);
                rc = turn(smb2);
        }
        i *= frame / 30;
        if (write(server, wire + i, 2 * frame - i) < 0) abort();
        for (i = 0; i < 50 && rc == 0 && answered < 2; i++) rc = turn(smb2);
        wrong = rc || status[0] == 0 || status[1] != 0 || buf[SMALL] != 'D';
        printf("%s a late reply over 3 s%s: service %d, status %#x, then %#x\n",
               wrong ? "FAIL" : "ok  ", seal ? ", sealed" : "", rc, status[0], status[1]);
        smb2_destroy_context(smb2);
        close(server);
        free(plain);
        free(buf);
        free(wire);
        return wrong;
}

/* "Wait" for ever, in frames of n bytes, each write ending in the middle of
 * the next: a READ with a timeout of one second must not wait for them. */
static int padded_interim(uint32_t n)
{
        int server, i, rc = 0, wrong;
        struct smb2_context *smb2 = client(&server, 1);
        uint8_t buf[100], *plain = calloc(1, n), *wire = calloc(1, 56 + n);
        uint32_t len;

        smb2_set_timeout(smb2, 1);
        plain_reply(plain, ask(smb2, buf, sizeof(buf), 0)->header.message_id, 0);
        put(plain + 8, SMB2_STATUS_PENDING, 4);
        put(plain + 16, SMB2_FLAGS_SERVER_TO_REDIR | SMB2_FLAGS_ASYNC_COMMAND, 4);
        len = frame_of(wire, plain, n, 1, 0);
        while (rc == 0 && smb2->outqueue) rc = smb2_service(smb2, POLLOUT);
        if (write(server, wire, len / 2) < 0) abort();
        for (i = 0; i < 25 && rc == 0 && !answered; i++) {
                usleep(200000);
                rc = turn(smb2);
                if (write(server, wire + len / 2, len - len / 2) < 0 ||
                    write(server, wire, len / 2) < 0) abort();
        }
        wrong = rc || !answered || status[0] == 0;
        printf("%s \"wait\" for ever in %u bytes: service %d, status %#x after %d ms\n",
               wrong ? "FAIL" : "ok  ", n, rc, status[0], i * 200);
        smb2_destroy_context(smb2);
        close(server);
        free(plain);
        free(wire);
        return wrong;
}

/* A reply of the 1 MiB that ends a turn and a small one come together: the
 * small one is read by then, and no poll() tells of it. */
static int left_over(void)
{
        const uint32_t n[2] = { 1024 * 1024, 100 };
        int server, i, rc = 0, wrong;
        struct smb2_context *smb2 = client(&server, 0);
        uint8_t *buf[2] = { malloc(n[0]), malloc(n[1]) };
        uint8_t *wire = calloc(1, n[0] + n[1] + 2 * 84), *b = wire;

        for (i = 0; i < 2; i++) {
                uint64_t mid = ask(smb2, buf[i], n[i], i)->header.message_id;

                b[1] = (80 + n[i]) >> 16; b[2] = (80 + n[i]) >> 8; b[3] = 80 + n[i];
                plain_reply(b + 4, mid, n[i]);
                b += 84 + n[i];
        }
        while (rc == 0 && smb2->outqueue) rc = smb2_service(smb2, POLLOUT);
        if (write(server, wire, b - wire) != b - wire) abort();
        for (i = 0; i < 20 && rc == 0 && answered < 2; i++) {
                struct pollfd p = { smb2->fd, POLLIN, 0 };

                if (poll(&p, 1, 100) > 0) rc = smb2_service(smb2, p.revents);
        }
        wrong = rc || status[0] || status[1];
        printf("%s a small reply behind the end of a turn: service %d, status %#x, then %#x\n",
               wrong ? "FAIL" : "ok  ", rc, status[0], status[1]);
        smb2_destroy_context(smb2);
        close(server);
        free(buf[0]);
        free(buf[1]);
        free(wire);
        return wrong;
}

/* A large reply stops with less waiting than what wakes the program, as in a
 * receive buffer that is full below it: within seconds it is read. Over TCP,
 * as poll() has no threshold on a socketpair. */
static int below_threshold(void)
{
        int server, one, i, rc = 0, wrong;
        struct sockaddr_in at = { .sin_family = AF_INET };
        socklen_t len = sizeof(at);
        struct smb2_context *smb2 = client(&server, 0);
        uint8_t *buf = malloc(LARGE), *wire = calloc(1, 84 + LARGE);
        size_t before;

        close(server);
        close(smb2->fd);
        at.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
        one = socket(AF_INET, SOCK_STREAM, 0);
        smb2->fd = socket(AF_INET, SOCK_STREAM, 0);
        if (bind(one, (void *)&at, len) || listen(one, 1) ||
            getsockname(one, (void *)&at, &len) ||
            connect(smb2->fd, (void *)&at, len)) abort();
        server = accept(one, NULL, NULL);
        close(one);
        fcntl(smb2->fd, F_SETFL, O_NONBLOCK);

        wire[1] = (80 + LARGE) >> 16; wire[2] = ((80 + LARGE) >> 8) & 0xff; wire[3] = (80 + LARGE) & 0xff;
        plain_reply(wire + 4, ask(smb2, buf, LARGE, 0)->header.message_id, LARGE);
        while (rc == 0 && smb2->outqueue) rc = smb2_service(smb2, POLLOUT);
        if (write(server, wire, 10000) != 10000) abort();
        for (i = 0; i < 5 && rc == 0; i++) rc = turn(smb2);
        before = smb2->in.num_done;
        if (write(server, wire + 10000, 1000) != 1000) abort();
        for (i = 0; i < 50 && rc == 0 && smb2->in.num_done == before; i++) rc = turn(smb2);
        wrong = rc || before == 0 || i < 2 || smb2->in.num_done != before + 1000;
        printf("%s fewer bytes than wake the program: service %d, read after %d ms\n",
               wrong ? "FAIL" : "ok  ", rc, i * 100);
        smb2_destroy_context(smb2);
        close(server);
        free(buf);
        free(wire);
        return wrong;
}

/* The plain reply to a CREATE (its file id all 'F'), or an empty one of n
 * bytes to the request mid. */
static void answer(int fd, int cmd, uint64_t mid, uint32_t status, int size, int n)
{
        uint8_t b[4 + 64 + 88] = { 0 }, *p = b + 4;

        b[3] = 64 + n;
        memcpy(p, "\xfeSMB", 4);
        put(p + 4, 64, 2);
        put(p + 8, status, 4);
        put(p + 12, cmd, 2);
        put(p + 14, 10, 2);
        put(p + 16, SMB2_FLAGS_SERVER_TO_REDIR, 4);
        put(p + 24, mid, 8);
        put(p + 40, SESSION, 8);
        put(p + 64, size, 2);
        if (cmd == SMB2_CREATE) memset(p + 64 + 64, 'F', SMB2_FD_SIZE);
        if (write(fd, b, 68 + n) != 68 + n) abort();
}

/* Reads what the client has sent within ms: how many requests of each
 * command, compounds included, and the id of the last of each. */
static void sent(int fd, int ms, int count[19], uint64_t mid[19])
{
        struct pollfd p = { fd, POLLIN, 0 };
        uint8_t *b = malloc(LARGE), h[4];

        while (poll(&p, 1, ms) > 0 && read(fd, h, 4) == 4) {
                uint32_t len = h[1] << 16 | h[2] << 8 | h[3], at = 0, next;
                uint32_t got = 0;

                while (got < len) got += read(fd, b + got, len - got);
                do {
                        int cmd = b[at + 12];

                        memcpy(&next, b + at + 20, 4);
                        if (cmd < 19) {
                                count[cmd]++;
                                memcpy(&mid[cmd], b + at + 24, 8);
                        }
                        at += next;
                } while (next);
        }
        free(b);
}

/* A CREATE of any call, not of smb2_open() alone, times out and is answered
 * after that: the handle is closed, once, also when a call that came later
 * was interrupted meanwhile. One whose own compound closes it is not. */
static int late_create(const char *name, int closes, int interrupt)
{
        int server, i, rc = 0, wrong, n[19] = { 0 }, tell[2];
        struct smb2_context *smb2 = client(&server, 0);
        struct smb2_create_request req = { .name = "f" };
        struct smb2_close_request creq = { 0 };
        struct smb2_pdu *pdu;
        uint64_t mid[19], token = 5;

        smb2_set_timeout(smb2, 1);
        pdu = smb2_cmd_create_async(smb2, &req, read_cb, (void *)0);
        if (closes) {
                memset(creq.file_id, 0xff, SMB2_FD_SIZE);
                smb2_add_compound_pdu(smb2, pdu, smb2_cmd_close_async(smb2,
                                      &creq, read_cb, (void *)1));
        }
        smb2_queue_pdu(smb2, pdu);
        for (i = 0; i < 50 && rc == 0 && answered < 1 + closes; i++) rc = turn(smb2);
        if (interrupt) {
                if (pipe(tell) || write(tell[1], &token, 8) != 8) abort();
                fcntl(tell[0], F_SETFL, O_NONBLOCK);
                smb2_set_interrupt_fd(smb2, tell[0], token);
                if (smb2_echo(smb2) != -ECANCELED) rc = -1;
                smb2_set_interrupt_fd(smb2, -1, 0);
        }
        for (i = 0; i < 2 && rc == 0; i++) rc = turn(smb2);
        sent(server, 100, n, mid);
        answer(server, SMB2_CREATE, mid[SMB2_CREATE], 0, 89, 88);
        for (i = 0; i < 3 && rc == 0; i++) rc = turn(smb2);
        sent(server, 100, n, mid);
        wrong = rc || status[0] == 0 || n[SMB2_CLOSE] != 1 ||
                n[SMB2_CANCEL] != interrupt;
        printf("%s %s: service %d, status %#x, %d CLOSE, %d CANCEL\n",
               wrong ? "FAIL" : "ok  ", name, rc, status[0], n[SMB2_CLOSE], n[SMB2_CANCEL]);
        smb2_destroy_context(smb2);
        if (interrupt) {
                close(tell[0]);
                close(tell[1]);
        }
        close(server);
        return wrong;
}

struct listing { int server, tell, n[19]; };

/* Opens the directory, and interrupts its listing at the first query. */
static void *listing_server(void *arg)
{
        struct listing *l = arg;
        uint64_t mid[19], token = 5;

        while (!l->n[SMB2_CREATE]) sent(l->server, 50, l->n, mid);
        answer(l->server, SMB2_CREATE, mid[SMB2_CREATE], 0, 89, 88);
        while (!l->n[SMB2_QUERY_DIRECTORY]) sent(l->server, 50, l->n, mid);
        if (write(l->tell, &token, 8) != 8) abort();
        sent(l->server, 300, l->n, mid);
        answer(l->server, SMB2_QUERY_DIRECTORY, mid[SMB2_QUERY_DIRECTORY],
               SMB2_STATUS_CANCELLED, 9, 9);
        return NULL;
}

/* An interrupted listing closes its directory once. */
static int listing_closed(void)
{
        struct listing l = { 0 };
        int i, rc = 0, wrong, tell[2];
        struct smb2_context *smb2 = client(&l.server, 0);
        struct smb2dir *dir;
        uint64_t mid[19];
        pthread_t th;

        smb2->credits = 2; /* too few for the compound */
        if (pipe(tell)) abort();
        fcntl(tell[0], F_SETFL, O_NONBLOCK);
        l.tell = tell[1];
        smb2_set_interrupt_fd(smb2, tell[0], 5);
        pthread_create(&th, NULL, listing_server, &l);
        dir = smb2_opendir(smb2, "");
        pthread_join(th, NULL);
        for (i = 0; i < 3 && rc == 0; i++) rc = turn(smb2);
        sent(l.server, 100, l.n, mid);
        wrong = rc || dir || l.n[SMB2_CLOSE] != 1;
        printf("%s an interrupted listing: service %d, %d CLOSE\n",
               wrong ? "FAIL" : "ok  ", rc, l.n[SMB2_CLOSE]);
        smb2_destroy_context(smb2);
        close(tell[0]);
        close(tell[1]);
        close(l.server);
        return wrong;
}

/* Two READs wait, of SMALL and LARGE bytes, and n bytes answer the one that
 * which names. ok: the status and the bytes the caller must find. */
static int run(const char *name, int which, uint32_t n, int bad_tag, int ok)
{
        int server, rc = 0, wrong;
        struct smb2_context *smb2 = client(&server, 1);
        uint8_t *buf[2] = { calloc(1, SMALL), calloc(1, LARGE) };
        uint32_t size[2] = { SMALL, LARGE }, i, seen = 0;
        uint64_t mid[2];

        for (i = 0; i < 2; i++) {
                mid[i] = ask(smb2, buf[i], size[i], i)->header.message_id;
        }
        while (rc == 0 && smb2->outqueue) rc = smb2_service(smb2, POLLOUT);
        reply(server, mid[which], n, bad_tag);
        for (i = 0; i < 100 && rc == 0 && !answered; i++) rc = turn(smb2);
        for (i = 0; i < size[which]; i++) seen += buf[which][i] != 0;
        wrong = ok ? status[which] != 0 || seen != n || rc
                   : (status[which] == 0) || (bad_tag && seen) || (!rc && !answered);
        printf("%s %s: service %d, status %d, %u bytes in the buffer\n",
               wrong ? "FAIL" : "ok  ", name, rc, status[which], seen);
        smb2_destroy_context(smb2);
        close(server);
        free(buf[0]);
        free(buf[1]);
        return wrong;
}

int main(void)
{
        int bad = 0;

        bad += run("the whole of the small one", 0, SMALL, 0, 1);
        bad += run("the whole of the large one", 1, LARGE, 0, 1);
        bad += run("a part of the large one", 1, SMALL, 0, 1);
        bad += run("more than the small one asked for", 0, LARGE, 0, 0);
        bad += run("a wrong tag", 1, LARGE, 1, 0);
        bad += late(0);
        bad += late(1);
        bad += padded_interim(100);
        bad += padded_interim(2000);
        bad += left_over();
        bad += below_threshold();
        bad += late_create("a CREATE answered after its timeout", 0, 0);
        bad += late_create("one its own compound closes", 1, 0);
        bad += late_create("one with a call interrupted meanwhile", 0, 1);
        bad += listing_closed();
        return bad != 0;
}
