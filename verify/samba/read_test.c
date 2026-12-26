/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * How large reads come in (patch_read_turns.py, patch_seal_read_in_place.py),
 * from rf/s8 of run_samba.sh: 3000000 bytes.
 *
 *   read_test <host[:port]> <share> <version> <seal> <test> [args]
 *
 *   slow <len>        a read slower than the timeout (5 s) ends well
 *   wakeups <len> <most>  one read wakes poll() at most <most> times
 *   turn              one smb2_service() gives at most 2 MiB of replies
 *   tag               a read whose reply was changed on its way fails, and the
 *                     connection with it
 *   cancel <rounds>   reads interrupted at any moment, their buffer freed at
 *                     once; the reads after them get the right bytes
 * Exit code 0 when it holds.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <smb2/smb2.h>
#include <smb2/libsmb2.h>

#define FILE_SIZE 3000000
static struct smb2_context *smb2;

static int wrong(const uint8_t *b, uint64_t at, uint32_t n)
{
        uint32_t i;
        for (i = 0; i < n; i++) {
                if (b[i] != ((((at + i) * 31 + 8) >> 2) & 0xff)) return 1;
        }
        return 0;
}

static double now(void)
{
        struct timespec t;
        clock_gettime(CLOCK_MONOTONIC, &t);
        return t.tv_sec + t.tv_nsec / 1e9;
}

static size_t given;
static int left, failed;
static void read_cb(struct smb2_context *c, int status, void *data, void *priv)
{
        (void)c; (void)data; (void)priv;
        if (status < 0) failed++; else given += status;
        left--;
}

static int slow(struct smb2fh *fh, int len)
{
        uint8_t *b = malloc(len);
        double t = now();
        int rc = smb2_pread(smb2, fh, b, len, 0);
        printf("  read of %d: %d in %.1f s %s\n", len, rc, now() - t,
               rc < 0 ? smb2_get_error(smb2) : "");
        rc = rc != len || wrong(b, 0, len) || now() - t < 6;
        free(b);
        return rc;
}

static int wakeups(struct smb2fh *fh, int len, int most)
{
        uint8_t *b = malloc(len);
        int n = 0;
        left = 1;
        if (smb2_pread_async(smb2, fh, b, len, 0, read_cb, NULL) < 0) return 1;
        while (left) {
                struct pollfd p = { smb2_get_fd(smb2), smb2_which_events(smb2), 0 };
                if (poll(&p, 1, 1000) > 0) n++;
                if (smb2_service(smb2, p.revents) < 0) return 1;
        }
        printf("  read of %d: %d wakeups\n", len, n);
        n = failed || given != (size_t)len || wrong(b, 0, len) || n > most;
        free(b);
        return n;
}

/* 16 reads of 256 KiB always in flight, and a service that comes late: the
 * socket always has more than it may take. */
static int turn(struct smb2fh *fh)
{
        const int len = 262144, count = 160;
        uint8_t *b = malloc(16 * (size_t)len);
        size_t most = 0;
        int sent = 0;
        while (sent < count || left) {
                struct pollfd p;
                size_t was = given;
                while (sent < count && left < 16) {
                        if (smb2_pread_async(smb2, fh, b + (sent % 16) * (size_t)len, len,
                                             (sent % 11) * (uint64_t)len, read_cb, NULL) < 0)
                                return 1;
                        sent++; left++;
                }
                p.fd = smb2_get_fd(smb2); p.events = smb2_which_events(smb2); p.revents = 0;
                poll(&p, 1, 1000);
                usleep(3000);
                if (smb2_service(smb2, p.revents) < 0) return 1;
                if (given - was > most) most = given - was;
        }
        printf("  at most %zu KiB a turn\n", most / 1024);
        free(b);
        return failed || given != (size_t)count * len || most > 2 * 1024 * 1024;
}

static int tag(struct smb2fh *fh)
{
        uint8_t *b = malloc(100000);
        int rc = smb2_pread(smb2, fh, b, 100000, 0);
        printf("  read: %d %s\n", rc, rc < 0 ? smb2_get_error(smb2) : "");
        free(b);
        if (rc >= 0) return 1;
        rc = smb2_echo(smb2);
        printf("  echo after it: %d\n", rc);
        return rc >= 0;
}

static int wake[2];
static const uint64_t token = 0x77;
static unsigned after_us;
static void *interrupter(void *arg)
{
        usleep(after_us);
        if (write(wake[1], &token, sizeof token) < 0) abort();
        return arg;
}

static int cancel(struct smb2fh *fh, int rounds)
{
        const int len = 1000000;
        int i, cut = 0;
        if (pipe(wake) < 0) return 1;
        fcntl(wake[0], F_SETFL, O_NONBLOCK);
        srand(7);
        for (i = 0; i < rounds; i++) {
                pthread_t th;
                uint64_t v;
                uint8_t *b = malloc(len);
                int rc, n = 100 + rand() % (len - 100);
                after_us = rand() % 60000;
                smb2_set_interrupt_fd(smb2, wake[0], token);
                pthread_create(&th, NULL, interrupter, NULL);
                rc = smb2_pread(smb2, fh, b, len, 0);
                free(b);
                pthread_join(th, NULL);
                while (read(wake[0], &v, sizeof v) == sizeof v) ;
                smb2_set_interrupt_fd(smb2, -1, 0);
                if (rc != len) cut++;
                b = malloc(n);
                rc = smb2_pread(smb2, fh, b, n, 0);
                if (rc != n || wrong(b, 0, n)) {
                        printf("  round %d: %d of %d %s\n", i, rc, n, smb2_get_error(smb2));
                        return 1;
                }
                free(b);
        }
        printf("  %d of %d reads interrupted\n", cut, rounds);
        return cut == 0;
}

int main(int argc, char **argv)
{
        struct smb2fh *fh;
        const char *test;
        int arg, rc = 2;

        if (argc < 6) { fprintf(stderr, "usage\n"); return 2; }
        setvbuf(stdout, NULL, _IOLBF, 0);
        signal(SIGPIPE, SIG_IGN);
        test = argv[5];
        arg = argc > 6 ? atoi(argv[6]) : 0;
        smb2 = smb2_init_context();
        smb2_set_user(smb2, "testuser");
        smb2_set_password(smb2, "testpass");
        smb2_set_timeout(smb2, 5);
        smb2_set_version(smb2, (int)strtol(argv[3], NULL, 0));
        if (atoi(argv[4])) smb2_set_seal(smb2, 1);
        if (smb2_connect_share(smb2, argv[1], argv[2], NULL) < 0 ||
            (fh = smb2_open(smb2, "rf/s8", O_RDONLY)) == NULL) {
                printf("  %s\n", smb2_get_error(smb2));
                return 2;
        }
        if (!strcmp(test, "slow")) rc = slow(fh, arg);
        if (!strcmp(test, "wakeups")) rc = wakeups(fh, arg, atoi(argv[7]));
        if (!strcmp(test, "turn")) rc = turn(fh);
        if (!strcmp(test, "tag")) rc = tag(fh);
        if (!strcmp(test, "cancel")) rc = cancel(fh, arg);
        smb2_close(smb2, fh);
        smb2_disconnect_share(smb2);
        smb2_destroy_context(smb2);
        return rc;
}
