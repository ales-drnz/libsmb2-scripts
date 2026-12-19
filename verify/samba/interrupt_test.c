/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * Checks smb2_set_interrupt_fd() against a real server behind
 * slow_proxy.py, which sends every reply in two halves <half_ms> apart: a
 * token written halfway through a call's wait finds half of a reply read.
 * Each sync call is interrupted, before it sends anything and in the
 * middle of its reply, and the connection must go on: the same handle
 * reads the right bytes after an interrupted read, a write's buffer is
 * freed at once (ASan catches a late use), and a token of a call already
 * over interrupts nothing. run_samba.sh then checks with smbstatus that
 * no handle is left open on the server.
 *
 *   interrupt_test <host[:port]> <share> <version> <sign> <seal> <half_ms>
 *
 * Uses rf/s8 (3000000 bytes, byte i = ((i * 31 + 8) >> 2) & 0xff), ls50000
 * and the directory wf of run_samba.sh's share. Prints FAIL lines and
 * exits 1 on a mismatch.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <smb2/smb2.h>
#include <smb2/libsmb2.h>

static struct smb2_context *smb2;
static int failures;
static int pfd[2];
static int half_ms;
static uint64_t next_token = 1000;

#define FAIL(...) do { printf("FAIL "); printf(__VA_ARGS__); printf("\n"); failures++; } while (0)

#define S8_SIZE 3000000u

static uint8_t s8_byte(uint64_t i)
{
        return (uint8_t)(((i * 31 + 8) >> 2) & 0xff);
}

static double now(void)
{
        struct timespec ts;
        clock_gettime(CLOCK_MONOTONIC, &ts);
        return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void put_token(uint64_t token)
{
        if (write(pfd[1], &token, sizeof(token)) != sizeof(token)) {
                FAIL("write token");
        }
}

struct arm {
        int ms;
        uint64_t token;
};

static void *arm_thread(void *p)
{
        struct arm a = *(struct arm *)p;

        free(p);
        usleep(a.ms * 1000);
        put_token(a.token);
        return NULL;
}

/* A fresh token for the next call, written to the pipe ms from now (at
 * once when ms is 0). */
static uint64_t arm(int ms)
{
        uint64_t token = next_token++;
        struct arm *a;
        pthread_t t;

        if (ms == 0) {
                put_token(token);
        } else {
                a = malloc(sizeof(*a));
                a->ms = ms;
                a->token = token;
                pthread_create(&t, NULL, arm_thread, a);
                pthread_detach(t);
        }
        smb2_set_interrupt_fd(smb2, pfd[0], token);
        return token;
}

static void disarm(void)
{
        smb2_set_interrupt_fd(smb2, -1, 0);
}

static void close_done(struct smb2_context *ctx, int status, void *data,
                       void *cb_data)
{
        (void)ctx; (void)status; (void)data; (void)cb_data;
}

/* The call failed as interrupted, and soon. */
static void interrupted(const char *what, int rc, double t0)
{
        double took = now() - t0;

        if (rc != -ECANCELED) {
                FAIL("%s: rc=%d (%s), want -ECANCELED", what, rc,
                     smb2_get_error(smb2));
        } else if (smb2_get_nterror(smb2) != SMB2_STATUS_CANCELLED) {
                FAIL("%s: nterror 0x%08x, want STATUS_CANCELLED", what,
                     smb2_get_nterror(smb2));
        } else if (took > 1.5 * half_ms / 1000 + 0.5) {
                FAIL("%s: interrupted after %.0f ms", what, took * 1000);
        } else {
                printf("ok   %-28s interrupted after %4.0f ms\n", what,
                       took * 1000);
        }
}

/* The connection still works. */
static void alive(const char *after)
{
        if (smb2_echo(smb2) < 0) {
                FAIL("echo after %s: %s", after, smb2_get_error(smb2));
        }
}

static void check_s8(const char *what, const uint8_t *buf, uint64_t off,
                     uint32_t n)
{
        uint32_t i;

        for (i = 0; i < n; i++) {
                if (buf[i] != s8_byte(off + i)) {
                        FAIL("%s: byte %" PRIu64 " is %u, want %u", what,
                             off + i, buf[i], s8_byte(off + i));
                        return;
                }
        }
}

int main(int argc, char **argv)
{
        struct smb2_stat_64 st;
        struct smb2fh *fh;
        struct smb2dir *dir;
        uint8_t *buf;
        uint32_t chunk;
        double t0;
        int rc, i;

        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc < 7) {
                fprintf(stderr, "usage: see the header of interrupt_test.c\n");
                return 2;
        }
        half_ms = atoi(argv[6]);
        if (pipe2(pfd, O_NONBLOCK | O_CLOEXEC) < 0) {
                perror("pipe2");
                return 2;
        }
        smb2 = smb2_init_context();
        smb2_set_user(smb2, getenv("SMB_USER") ? getenv("SMB_USER") : "testuser");
        smb2_set_password(smb2, getenv("SMB_PASS") ? getenv("SMB_PASS") : "testpass");
        smb2_set_timeout(smb2, 30);
        smb2_set_version(smb2, (enum smb2_negotiate_version)strtol(argv[3], NULL, 0));
        if (atoi(argv[4])) smb2_set_sign(smb2, 1);
        if (atoi(argv[5])) smb2_set_seal(smb2, 1);
        /* A token waiting before the connect: a connect is not
         * interrupted, and the token is dropped by the first call. */
        smb2_set_interrupt_fd(smb2, pfd[0], 1);
        put_token(1);
        if (smb2_connect_share(smb2, argv[1], argv[2], NULL) < 0) {
                printf("FAIL connect: %s\n", smb2_get_error(smb2));
                return 1;
        }
        chunk = smb2_get_max_read_size(smb2);
        if (chunk > 1024 * 1024) {
                chunk = 1024 * 1024;
        }

        /* A token of a call already over interrupts nothing. */
        put_token(next_token++);
        smb2_set_interrupt_fd(smb2, pfd[0], next_token++);
        if (smb2_stat(smb2, "rf/s8", &st) < 0 || st.smb2_size != S8_SIZE) {
                FAIL("stat with a stale token: %s", smb2_get_error(smb2));
        } else {
                printf("ok   %-28s not interrupted\n", "stale token");
        }

        /* Interrupted before a byte is sent, then halfway through the
         * reply: each sync call the pool makes interruptible. */
        for (i = 0; i < 2; i++) {
                int ms = i == 0 ? 0 : half_ms / 2;
                const char *when = i == 0 ? "at once" : "mid-reply";
                char what[64];

                snprintf(what, sizeof(what), "stat %s", when);
                arm(ms);
                t0 = now();
                interrupted(what, smb2_stat(smb2, "rf/s8", &st), t0);
                disarm();
                alive(what);

                snprintf(what, sizeof(what), "open %s", when);
                arm(ms);
                t0 = now();
                fh = smb2_open(smb2, "rf/s8", O_RDONLY);
                interrupted(what, fh == NULL ? smb2_get_nterror(smb2) ==
                            SMB2_STATUS_CANCELLED ? -ECANCELED : -EIO : 0, t0);
                if (fh) smb2_close(smb2, fh);
                disarm();
                alive(what);

                snprintf(what, sizeof(what), "opendir %s", when);
                arm(ms);
                t0 = now();
                dir = smb2_opendir(smb2, "ls50000");
                interrupted(what, dir == NULL ? smb2_get_nterror(smb2) ==
                            SMB2_STATUS_CANCELLED ? -ECANCELED : -EIO : 0, t0);
                if (dir) smb2_closedir(smb2, dir);
                disarm();
                alive(what);

                snprintf(what, sizeof(what), "read_file %s", when);
                buf = malloc(chunk);
                arm(ms);
                t0 = now();
                rc = smb2_read_file(smb2, "rf/s8", 4096, buf, chunk, NULL);
                memset(buf, 0xa5, chunk);
                free(buf);
                interrupted(what, rc, t0);
                disarm();
                alive(what);

                /* The handle the CREATE may have opened before the
                 * token is closed: smbstatus sees no rf/s8. */
                snprintf(what, sizeof(what), "open_read %s", when);
                buf = malloc(chunk);
                fh = NULL;
                arm(ms);
                t0 = now();
                rc = smb2_open_read(smb2, "rf/s8", 0, 4096, buf, chunk, &fh,
                                    NULL);
                memset(buf, 0xa5, chunk);
                free(buf);
                interrupted(what, rc, t0);
                if (fh) {
                        FAIL("%s: a handle came back", what);
                        smb2_close(smb2, fh);
                }
                disarm();
                alive(what);

                snprintf(what, sizeof(what), "write_file %s", when);
                buf = malloc(chunk);
                memset(buf, 0x5a, chunk);
                arm(ms);
                t0 = now();
                rc = smb2_write_file(smb2, "wf/intr", 0, 0, buf, chunk, NULL);
                memset(buf, 0xa5, chunk);
                free(buf);
                interrupted(what, rc, t0);
                disarm();
                alive(what);

                /* A READ into the caller's buffer, which is gone at once;
                 * the handle then reads the right bytes. */
                snprintf(what, sizeof(what), "pread %s", when);
                fh = smb2_open(smb2, "rf/s8", O_RDONLY);
                if (fh == NULL) {
                        FAIL("open rf/s8: %s", smb2_get_error(smb2));
                        continue;
                }
                buf = malloc(chunk);
                arm(ms);
                t0 = now();
                rc = smb2_pread(smb2, fh, buf, chunk, 65536);
                memset(buf, 0xa5, chunk);
                free(buf);
                interrupted(what, rc, t0);
                disarm();
                alive(what);
                buf = malloc(chunk);
                rc = smb2_pread(smb2, fh, buf, chunk, 131072);
                if (rc != (int)chunk) {
                        FAIL("pread after %s: rc=%d %s", what, rc,
                             smb2_get_error(smb2));
                } else {
                        check_s8(what, buf, 131072, chunk);
                }
                free(buf);

                snprintf(what, sizeof(what), "fstat %s", when);
                arm(ms);
                t0 = now();
                interrupted(what, smb2_fstat(smb2, fh, &st), t0);
                disarm();
                alive(what);
                smb2_close(smb2, fh);

                /* A WRITE of the caller's buffer, which is gone at once. */
                snprintf(what, sizeof(what), "pwrite %s", when);
                fh = smb2_open(smb2, "wf/intr", O_RDWR | O_CREAT);
                if (fh == NULL) {
                        FAIL("open wf/intr: %s", smb2_get_error(smb2));
                        continue;
                }
                buf = malloc(chunk);
                memset(buf, 0x5a, chunk);
                arm(ms);
                t0 = now();
                rc = smb2_pwrite(smb2, fh, buf, chunk, 0);
                memset(buf, 0xa5, chunk);
                free(buf);
                interrupted(what, rc, t0);
                disarm();
                alive(what);
                buf = malloc(4096);
                memset(buf, 0x3c, 4096);
                if (smb2_pwrite(smb2, fh, buf, 4096, 0) != 4096) {
                        FAIL("pwrite after %s: %s", what,
                             smb2_get_error(smb2));
                }
                free(buf);
                smb2_close(smb2, fh);

                snprintf(what, sizeof(what), "statvfs %s", when);
                {
                        struct smb2_statvfs vfs;

                        arm(ms);
                        t0 = now();
                        interrupted(what, smb2_statvfs(smb2, "", &vfs), t0);
                        disarm();
                        alive(what);
                }

                snprintf(what, sizeof(what), "echo %s", when);
                arm(ms);
                t0 = now();
                interrupted(what, smb2_echo(smb2), t0);
                disarm();
                alive(what);
        }

        /* A CLOSE an earlier call left in flight (as smb2_open_read does
         * when its READ fails) is no CLOSE of the interrupted open: the
         * handle the open's CREATE gets is still closed. */
        fh = smb2_open(smb2, "wf/intr2", O_RDWR | O_CREAT);
        if (fh == NULL) {
                FAIL("open wf/intr2: %s", smb2_get_error(smb2));
        } else {
                struct smb2fh *opened;

                if (smb2_close_async(smb2, fh, close_done, NULL) < 0) {
                        FAIL("close_async: %s", smb2_get_error(smb2));
                }
                arm(half_ms / 2);
                t0 = now();
                opened = smb2_open(smb2, "rf/s8", O_RDONLY);
                interrupted("open with a CLOSE in flight", opened == NULL ?
                            smb2_get_nterror(smb2) == SMB2_STATUS_CANCELLED ?
                            -ECANCELED : -EIO : 0, t0);
                if (opened) smb2_close(smb2, opened);
                disarm();
                alive("open with a CLOSE in flight");
        }

        /* Every orphan answered, and every CLOSE they queued with it. */
        alive("the orphans");
        alive("the orphans' closes");
        if (smb2_stat(smb2, "rf/s8", &st) < 0 || st.smb2_size != S8_SIZE) {
                FAIL("stat at the end: %s", smb2_get_error(smb2));
        }
        smb2_unlink(smb2, "wf/intr");
        smb2_unlink(smb2, "wf/intr2");
        if (failures == 0) {
                printf("OK: every call interrupted, the connection kept\n");
        }
        /* The connection stays up while run_samba.sh lists what is open:
         * it waits for a line on stdin. */
        if (getenv("HOLD")) {
                char line[8];

                printf("HOLDING\n");
                if (fgets(line, sizeof(line), stdin) == NULL) {
                        /* nothing to read: carry on */
                }
        }
        smb2_disconnect_share(smb2);
        smb2_destroy_context(smb2);
        close(pfd[0]);
        close(pfd[1]);
        return failures ? 1 : 0;
}
