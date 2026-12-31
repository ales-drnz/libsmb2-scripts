/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * Harness for the hostile-server / mutating-proxy runs: the sync libsmb2 API
 * dart_smb2 binds, one sequence per run.
 *
 *   harness <host[:port]> <share> <dir> [ops] [timeout_s] [version]
 *   harness fixture-create|fixture-remove <host[:port]> <share> <dir>
 *
 * ops: letters, run in the order given:
 *   d opendir/readdir/closedir   s stat          o open (O_RDWR|O_CREAT)
 *   r pread (1, 100, 4096, 65536, 200000, max_read)   w pwrite   f fstat
 *   t ftruncate  y fsync  c close   k readlink   v statvfs
 *   e echo   m mkdir/rmdir   u unlink (missing)   U unlink   n rename2
 *   i utimes
 *   E share enum (own context on IPC$, before the rest)
 *   R read_file (1, 4096, 65536, 300000; across and past the end)
 *   W write_file (1, 4096, 70000)   L read_file on the link
 *   D opendir_async_pdu, its pdu freed once sent, then echo
 *   P open_read (as R), then a read and a close on its handle
 *   X opendir, interrupted with the 2nd orphan's allocation failing
 *   Y an echo of its own that requeues once when it fails, then an open,
 *     interrupted with the 3rd orphan's allocation failing (a 2nd round)
 *   H write_file (4096), SMB2_WRITE_FILE_WHOLE
 *   B batches: 6 mkdir, 6 copies, 6 unlink, 6 rmdir, 3 at a time
 *   J a batch of 6 copies, interrupted, then an echo once its replies came
 *   Q fstat, interrupted, then an echo once its reply has come
 *   K readlink, interrupted, then an echo once its reply has come
 *   I read_file, A stat, N opendir, F the close of the open file: interrupted,
 *     then an echo and an unlink; aborts when the file was left open
 *   Z a read the server never answers, with echoes that it does; aborts
 *     when it has not timed out within 6 timeouts
 *   T two reads whose replies have come when poll() tells that the server
 *     has closed (POLLIN with POLLHUP); aborts when they are not given
 *   G as T, with a connection reset (POLLIN with POLLERR)
 *   S a connect of its own that asks for encryption, to a server that offers
 *     none; aborts unless it is refused with -EACCES for that
 *   V as S, to a server that offers it; aborts when it is refused for that
 * Exit code 0 whenever the library returned (errors are printed);
 * sanitizer reports abort the process.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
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
#include <smb2/libsmb2-raw.h>
#include <smb2/libsmb2-share-enum.h>

static const char *host, *share, *dir;
static int timeout_s = 3;
static int version = 0;

static void arrived_cb(struct smb2_context *smb2, int status, void *data, void *priv)
{
        (void)smb2; (void)data;
        if (status > 0) ++*(int *)priv;
}

/* Two reads sent, their replies in the socket, and one smb2_service() with
 * [revents], as poll() has it when the connection ends behind the replies. */
static int arrived(struct smb2_context *smb2, struct smb2fh *fh, int revents)
{
        uint8_t buf[2][4096];
        struct pollfd pfd;
        int got = 0, i, rc;
        for (i = 0; i < 2; i++) {
                rc = smb2_pread_async(smb2, fh, buf[i], sizeof buf[i], i * 4096, arrived_cb, &got);
                if (rc < 0) return rc;
        }
        while (smb2_which_events(smb2) & POLLOUT) {
                pfd.fd = smb2_get_fd(smb2);
                pfd.events = POLLOUT;
                if (poll(&pfd, 1, 1000) <= 0 || smb2_service(smb2, POLLOUT) < 0) return -1;
        }
        usleep(500000);
        smb2_service(smb2, revents);
        if (got != 2) {
                printf("  %d of 2 replies that had come were given\n", got);
                fflush(stdout);
                abort();
        }
        return 0;
}

static struct smb2_context *ctx_new(void);

/* A connect that asks for encryption: whether it was refused as the server
 * offers none has to be [refused]. */
static int sealed(int refused)
{
        struct smb2_context *smb2 = ctx_new();
        int rc, none;

        smb2_set_seal(smb2, 1);
        rc = smb2_connect_share(smb2, host, share, NULL);
        none = strstr(smb2_get_error(smb2), "offers none on dialect") != NULL;
        printf("  sealed rc=%d %s\n", rc, rc < 0 ? smb2_get_error(smb2) : "");
        fflush(stdout);
        if (none != refused || (refused && rc != -EACCES)) abort();
        smb2_destroy_context(smb2);
        return rc;
}

static struct smb2_context *ctx_new(void)
{
        struct smb2_context *smb2 = smb2_init_context();
        if (!smb2) { printf("init_context failed\n"); exit(0); }
        /* H_ANON: an anonymous logon, for a server whose sessions are
         * guest (a logon with a password that comes back guest fails). */
        if (!getenv("H_ANON")) {
                smb2_set_user(smb2, "testuser");
                smb2_set_password(smb2, "testpass");
        }
        smb2_set_timeout(smb2, timeout_s);
        if (version) smb2_set_version(smb2, version);
        if (getenv("H_SIGN")) smb2_set_sign(smb2, 1);
        if (getenv("H_SEAL")) smb2_set_seal(smb2, 1);
        return smb2;
}

static void unanswered_cb(struct smb2_context *smb2, int status, void *data, void *cb_data)
{
        (void)smb2; (void)data;
        *(int *)cb_data = status;
}

/* The buffers are the exact size of the batch, and gone once it returns. */
static int batch(struct smb2_context *smb2, const char *what, int op)
{
        char *p[3][6];
        int *st = malloc(6 * sizeof(int));
        int i, k, rc;

        for (k = 0; k < 3; k++) {
                for (i = 0; i < 6; i++) {
                        if (asprintf(&p[k][i], "%s/%c%d%s", dir, "apd"[k], i,
                                     op == SMB2_BATCH_COPY || op == SMB2_BATCH_UNLINK ?
                                     ".bin" : "sub") < 0) abort();
                }
        }
        rc = smb2_batch(smb2, op, 0, (const char *const *)p[0],
                        op == SMB2_BATCH_COPY ? (const char *const *)p[1] : NULL,
                        op == SMB2_BATCH_COPY ? (const char *const *)p[2] : NULL, 6, 3, st);
        printf("  batch_%s rc=%d %s [", what, rc, rc < 0 ? smb2_get_error(smb2) : "");
        for (i = 0; i < 6; i++) {
                if (st[i] < 0 && rc == 0) rc = st[i];
                printf(" %d", st[i]);
        }
        printf(" ]\n");
        for (k = 0; k < 3; k++) for (i = 0; i < 6; i++) free(p[k][i]);
        free(st);
        return rc;
}

#define R(name, rc) printf("  %-10s rc=%d %s\n", name, (int)(rc), (rc) < 0 ? smb2_get_error(smb2) : "")

static void share_enum(void)
{
        struct smb2_context *smb2 = ctx_new();
        int rc = smb2_connect_share(smb2, host, "IPC$", "testuser");
        R("connectIPC", rc);
        if (rc == 0) {
                struct smb2_share_enum_reply *rep =
                        smb2_share_enum_sync(smb2, SMB2_SHARE_INFO_1);
                if (!rep) {
                        printf("  share_enum rc=-1 %s\n", smb2_get_error(smb2));
                } else {
                        uint32_t i, nulls = 0;
                        size_t tot = 0;
                        /* what the Dart side does: read every name and remark */
                        for (i = 0; i < rep->entries_read && rep->share_info.info_1; i++) {
                                if (rep->share_info.info_1[i].netname)
                                        tot += strlen(rep->share_info.info_1[i].netname);
                                else nulls++;
                                if (rep->share_info.info_1[i].remark)
                                        tot += strlen(rep->share_info.info_1[i].remark);
                                else nulls++;
                        }
                        printf("  share_enum rc=0 entries=%u strlen=%zu nullptrs=%u array=%s\n",
                               rep->entries_read, tot, nulls,
                               rep->share_info.info_1 ? "set" : "NULL");
                        smb2_free_data(smb2, rep);
                }
                smb2_disconnect_share(smb2);
        }
        smb2_destroy_context(smb2);
}

static int fixture(int create)
{
        static unsigned char b[300000];
        const char *names[] = {"file.bin", "file2.bin", "link", "gone.bin",
                "entry-0-with-a-longer-name.txt", "entry-1-with-a-longer-name.txt",
                "entry-2-with-a-longer-name.txt"};
        struct smb2_context *smb2 = ctx_new();
        struct smb2fh *f;
        char p[512];
        int i, o = 0, rc;

        if (smb2_connect_share(smb2, host, share, "testuser") < 0) {
                printf("fixture: %s\n", smb2_get_error(smb2));
                return 1;
        }
        if (create) {
                smb2_mkdir(smb2, dir);
                snprintf(p, sizeof p, "%s/file.bin", dir);
                f = smb2_open(smb2, p, O_RDWR | O_CREAT);
                if (!f) { printf("fixture: %s\n", smb2_get_error(smb2)); return 1; }
                for (i = 0; i < 300000; i++) b[i] = (unsigned char)(i * 7);
                while (o < 300000) {
                        int n = smb2_pwrite(smb2, f, b + o, 300000 - o, o);
                        if (n <= 0) break;
                        o += n;
                }
                smb2_ftruncate(smb2, f, 300000);
                smb2_close(smb2, f);
                snprintf(p, sizeof p, "%s/link", dir);
                smb2_symlink(smb2, "file.bin", p, 0);
                for (i = 4; i < 7; i++) {
                        snprintf(p, sizeof p, "%s/%s", dir, names[i]);
                        f = smb2_open(smb2, p, O_RDWR | O_CREAT);
                        if (f) smb2_close(smb2, f);
                }
                printf("fixture created (%d bytes)\n", o);
        } else {
                for (i = 0; i < 7; i++) {
                        snprintf(p, sizeof p, "%s/%s", dir, names[i]);
                        smb2_unlink(smb2, p);
                }
                snprintf(p, sizeof p, "%s/sub", dir);
                smb2_rmdir(smb2, p);
                rc = smb2_rmdir(smb2, dir);
                printf("fixture removed rc=%d %s\n", rc, rc < 0 ? smb2_get_error(smb2) : "");
        }
        smb2_disconnect_share(smb2);
        smb2_destroy_context(smb2);
        return 0;
}

/* X and Y: build_asan.sh links with -Wl,--wrap=calloc, and the n-th
 * calloc of a struct sync_orphan (24 bytes on a 64-bit host:
 * patch_wait_abort.py) after the interrupt is armed fails. Without the
 * wrap they are skipped. */
#define ORPHAN_SIZE 24
extern void *__real_calloc(size_t n, size_t s) __attribute__((weak));
static volatile int orphan_armed, orphan_seen, orphan_fail;

void *__wrap_calloc(size_t n, size_t s)
{
        if (__atomic_load_n(&orphan_armed, __ATOMIC_SEQ_CST) && n == 1 && s == ORPHAN_SIZE &&
            __atomic_add_fetch(&orphan_seen, 1, __ATOMIC_SEQ_CST) == orphan_fail) {
                printf("  calloc of orphan %d fails\n", orphan_fail);
                return NULL;
        }
        return __real_calloc(n, s);
}

static int interrupt_pipe[2];
static const uint64_t interrupt_token = 0x5eed;

static void *interrupter(void *arg)
{
        struct timespec ts = { 0, 300 * 1000 * 1000 };
        (void)arg;
        nanosleep(&ts, NULL);
        __atomic_store_n(&orphan_armed, 1, __ATOMIC_SEQ_CST);
        if (write(interrupt_pipe[1], &interrupt_token, sizeof(interrupt_token)) < 0) abort();
        return NULL;
}

static int echo_requeued;

static void echo_requeue_cb(struct smb2_context *smb2, int status,
                            void *command_data, void *private_data)
{
        (void)command_data; (void)private_data;
        printf("  echo_async status=%d\n", status);
        if (status != 0 && !echo_requeued) {
                echo_requeued = 1;
                smb2_echo_async(smb2, echo_requeue_cb, NULL);
        }
}

static int interrupt_start(struct smb2_context *smb2, int fail, pthread_t *th)
{
        if (fail && !__real_calloc) { printf("  interrupt  skipped: no calloc wrap\n"); return -1; }
        if (pipe(interrupt_pipe) < 0) return -1;
        fcntl(interrupt_pipe[0], F_SETFL, O_NONBLOCK);
        smb2_set_interrupt_fd(smb2, interrupt_pipe[0], interrupt_token);
        orphan_seen = 0; orphan_armed = 0; orphan_fail = fail;
        return pthread_create(th, NULL, interrupter, NULL);
}

static void interrupt_end(struct smb2_context *smb2, pthread_t th)
{
        pthread_join(th, NULL);
        orphan_armed = 0;
        smb2_set_interrupt_fd(smb2, -1, 0);
        close(interrupt_pipe[0]); close(interrupt_pipe[1]);
        if (orphan_seen < orphan_fail) {
                printf("  orphan %d was never allocated: is ORPHAN_SIZE right?\n", orphan_fail);
                exit(3);
        }
}

/* Q and K: the interrupted call's reply comes after it returned; an echo
 * reads it, and LeakSanitizer sees what the orphan left. */
static void echo_later(struct smb2_context *smb2)
{
        struct timespec ts = { 1, 500 * 1000 * 1000 };
        int rc;
        nanosleep(&ts, NULL);
        rc = smb2_echo(smb2); R("echo_later", rc);
}

/* I, A, N and F: what the interrupted call opened, or was closing, is closed
 * once its replies have been read, so the file can be removed. */
static void closed_later(struct smb2_context *smb2)
{
        char here[512];
        int rc;

        echo_later(smb2);
        snprintf(here, sizeof here, "%s/here.bin", dir);
        rc = smb2_unlink(smb2, here); R("unlink", rc);
        if (rc < 0) {
                printf("  the interrupted call left its file open\n");
                abort();
        }
}

static void opendir_never_cb(struct smb2_context *smb2, int status,
                             void *command_data, void *private_data)
{
        (void)smb2; (void)command_data; (void)private_data;
        printf("  opendir_pdu callback ran after the cancel: status=%d\n", status);
}

int main(int argc, char **argv)
{
        const char *ops = "dsorwfcklve";
        char path[512], path2[512];
        struct smb2_context *smb2;
        struct smb2fh *fh = NULL;
        const char *p;
        int rc;

        setvbuf(stdout, NULL, _IOLBF, 0);
        /* as the Dart VM does; libsmb2 writes with writev(), no MSG_NOSIGNAL */
        if (!getenv("H_SIGPIPE")) signal(SIGPIPE, SIG_IGN);
        if (argc >= 5 && !strncmp(argv[1], "fixture-", 8)) {
                host = argv[2]; share = argv[3]; dir = argv[4];
                timeout_s = 10;
                return fixture(!strcmp(argv[1], "fixture-create"));
        }
        if (argc < 4) { fprintf(stderr, "usage\n"); return 2; }
        host = argv[1]; share = argv[2]; dir = argv[3];
        if (argc > 4) ops = argv[4];
        if (argc > 5) timeout_s = atoi(argv[5]);
        if (argc > 6) version = (int)strtol(argv[6], NULL, 0);

        if (strchr(ops, 'E')) share_enum();
        if (!strcmp(ops, "E")) { printf("  done\n"); return 0; }

        smb2 = ctx_new();
        rc = smb2_connect_share(smb2, host, share, "testuser");
        R("connect", rc);
        if (rc < 0) { smb2_destroy_context(smb2); printf("  done\n"); return 0; }
        printf("  max_read=%u max_write=%u\n", smb2_get_max_read_size(smb2),
               smb2_get_max_write_size(smb2));

        snprintf(path, sizeof path, "%s/file.bin", dir);
        for (p = ops; *p; p++) {
                switch (*p) {
                case 'd': {
                        struct smb2dir *d = smb2_opendir(smb2, dir);
                        struct smb2dirent *e; int n = 0; size_t tot = 0; uint64_t sz = 0;
                        if (!d) { printf("  opendir    rc=-1 %s\n", smb2_get_error(smb2)); break; }
                        while ((e = smb2_readdir(smb2, d)) != NULL) {
                                n++; tot += strlen(e->name); sz += e->st.smb2_size;
                        }
                        printf("  readdir    rc=0 n=%d namebytes=%zu size=%" PRIu64 "\n", n, tot, sz);
                        smb2_closedir(smb2, d);
                        break; }
                case 's': {
                        struct smb2_stat_64 st; memset(&st, 0, sizeof st);
                        rc = smb2_stat(smb2, path, &st); R("stat", rc);
                        if (rc == 0) printf("    size=%" PRIu64 " type=%u mtime=%" PRIu64 "\n",
                                            st.smb2_size, st.smb2_type, st.smb2_mtime);
                        break; }
                case 'o':
                        fh = smb2_open(smb2, path, O_RDWR | O_CREAT);
                        if (!fh) printf("  open       rc=-1 %s\n", smb2_get_error(smb2));
                        else printf("  open       rc=0\n");
                        break;
                case 'r': {
                        uint32_t sizes[] = {1, 100, 4096, 65536, 200000, 0};
                        int i;
                        if (!fh) break;
                        sizes[5] = smb2_get_max_read_size(smb2);
                        for (i = 0; i < 6; i++) {
                                /* exact-size heap buffer: ASan sees any byte past it */
                                uint32_t want = sizes[i] ? sizes[i] : 1;
                                uint8_t *buf = malloc(want);
                                rc = smb2_pread(smb2, fh, buf, want, 0);
                                printf("  pread(%u) rc=%d %s%s\n", want, rc,
                                       rc < 0 ? smb2_get_error(smb2) : "",
                                       rc > 0 && (uint32_t)rc > want ? " OVERRUN-REPORTED" : "");
                                if (rc > 0 && (uint32_t)rc <= want) {
                                        volatile uint8_t x = 0; int j;
                                        for (j = 0; j < rc; j++) x ^= buf[j];
                                        (void)x;
                                }
                                free(buf);
                        }
                        break; }
                case 'w': {
                        uint32_t sizes[] = {1, 4096, 70000};
                        int i;
                        if (!fh) break;
                        for (i = 0; i < 3; i++) {
                                uint8_t *buf = malloc(sizes[i]);
                                memset(buf, 'A' + i, sizes[i]);
                                rc = smb2_pwrite(smb2, fh, buf, sizes[i], 0);
                                printf("  pwrite(%u) rc=%d %s%s\n", sizes[i], rc,
                                       rc < 0 ? smb2_get_error(smb2) : "",
                                       rc > 0 && (uint32_t)rc > sizes[i] ? " OVERRUN-REPORTED" : "");
                                free(buf);
                        }
                        break; }
                case 'f': {
                        struct smb2_stat_64 st; memset(&st, 0, sizeof st);
                        if (!fh) break;
                        rc = smb2_fstat(smb2, fh, &st); R("fstat", rc);
                        break; }
                case 't':
                        if (!fh) break;
                        rc = smb2_ftruncate(smb2, fh, 300000); R("ftruncate", rc);
                        break;
                case 'y':
                        if (!fh) break;
                        rc = smb2_fsync(smb2, fh); R("fsync", rc);
                        break;
                case 'c':
                        if (!fh) break;
                        rc = smb2_close(smb2, fh); R("close", rc); fh = NULL;
                        break;
                case 'k': {
                        /* as the Dart side: zeroed buffer, one byte more than told */
                        uint32_t len = 4096;
                        char *buf = calloc(1, len + 1);
                        snprintf(path2, sizeof path2, "%s/link", dir);
                        rc = smb2_readlink(smb2, path2, buf, len); R("readlink", rc);
                        if (rc == 0) printf("    target len=%zu\n", strlen(buf));
                        free(buf);
                        break; }
                case 'v': {
                        struct smb2_statvfs vfs; memset(&vfs, 0, sizeof vfs);
                        rc = smb2_statvfs(smb2, dir, &vfs); R("statvfs", rc);
                        if (rc == 0) printf("    bsize=%u blocks=%" PRIu64 "\n", vfs.f_bsize, (uint64_t)vfs.f_blocks);
                        break; }
                case 'e':
                        rc = smb2_echo(smb2); R("echo", rc);
                        break;
                case 'm':
                        snprintf(path2, sizeof path2, "%s/sub", dir);
                        rc = smb2_mkdir(smb2, path2); R("mkdir", rc);
                        rc = smb2_rmdir(smb2, path2); R("rmdir", rc);
                        break;
                case 'n':
                        snprintf(path2, sizeof path2, "%s/file2.bin", dir);
                        rc = smb2_rename2(smb2, path, path2, 1); R("rename2", rc);
                        rc = smb2_rename2(smb2, path2, path, 1); R("rename2b", rc);
                        break;
                case 'i':
                        rc = smb2_utimes(smb2, path, 1700000000000000ULL, 1700000000000000ULL); R("utimes", rc);
                        break;
                case 'R': {
                        uint32_t sizes[] = {1, 4096, 65536, 300000, 100, 100};
                        uint64_t offs[] = {0, 0, 0, 0, 299990, 400000};
                        int i;
                        for (i = 0; i < 6; i++) {
                                /* exact-size heap buffer: ASan sees any byte past it */
                                uint8_t *buf = malloc(sizes[i]);
                                struct smb2_file_identity id = {0};
                                uint64_t size;
                                rc = smb2_read_file(smb2, path, offs[i], buf, sizes[i], &id);
                                size = id.end_of_file;
                                printf("  read_file(%u@%" PRIu64 ") rc=%d size=%" PRIu64 " %s%s\n",
                                       sizes[i], offs[i], rc, size,
                                       rc < 0 ? smb2_get_error(smb2) : "",
                                       rc > 0 && (uint32_t)rc > sizes[i] ? " OVERRUN-REPORTED" : "");
                                if (rc > 0 && (uint32_t)rc <= sizes[i]) {
                                        volatile uint8_t x = 0; int j;
                                        for (j = 0; j < rc; j++) x ^= buf[j];
                                        (void)x;
                                }
                                free(buf);
                        }
                        break; }
                case 'P': {
                        uint32_t sizes[] = {1, 4096, 65536, 300000, 100, 100};
                        uint64_t offs[] = {0, 0, 0, 0, 299990, 400000};
                        int i;
                        for (i = 0; i < 6; i++) {
                                uint8_t *buf = malloc(sizes[i]), more[100];
                                struct smb2fh *ofh = NULL;
                                uint64_t size = 0;
                                rc = smb2_open_read(smb2, path, 0, offs[i], buf, sizes[i],
                                                    &ofh, &size);
                                printf("  open_read(%u@%" PRIu64 ") rc=%d size=%" PRIu64 " %s%s%s\n",
                                       sizes[i], offs[i], rc, size,
                                       rc < 0 ? smb2_get_error(smb2) : "",
                                       rc > 0 && (uint32_t)rc > sizes[i] ? " OVERRUN-REPORTED" : "",
                                       (rc >= 0) != (ofh != NULL) ? " HANDLE-MISMATCH" : "");
                                if (rc > 0 && (uint32_t)rc <= sizes[i]) {
                                        volatile uint8_t x = 0; int j;
                                        for (j = 0; j < rc; j++) x ^= buf[j];
                                        (void)x;
                                }
                                free(buf);
                                if (ofh) {
                                        rc = smb2_read(smb2, ofh, more, sizeof more); R("read_on", rc);
                                        rc = smb2_close(smb2, ofh); R("close_on", rc);
                                }
                        }
                        break; }
                case 'W': {
                        uint32_t sizes[] = {1, 4096, 70000};
                        uint64_t size = 0;
                        int i;
                        for (i = 0; i < 3; i++) {
                                uint8_t *buf = malloc(sizes[i]);
                                memset(buf, 'A' + i, sizes[i]);
                                rc = smb2_write_file(smb2, path, 0, 0, buf, sizes[i], &size);
                                printf("  write_file(%u) rc=%d size=%" PRIu64 " %s%s\n", sizes[i], rc,
                                       size, rc < 0 ? smb2_get_error(smb2) : "",
                                       rc > 0 && (uint32_t)rc > sizes[i] ? " OVERRUN-REPORTED" : "");
                                free(buf);
                        }
                        break; }
                case 'L': {
                        uint8_t buf[64];
                        snprintf(path2, sizeof path2, "%s/link", dir);
                        rc = smb2_read_file(smb2, path2, 0, buf, sizeof buf, NULL);
                        R("read_link", rc);
                        break; }
                case 'D': {
                        /* freeing the pdu once the compound is sent cancels
                         * the opendir; the replies still come */
                        struct smb2_pdu *pdu = smb2_opendir_async_pdu(smb2, dir,
                                                                      opendir_never_cb, NULL, NULL);
                        if (!pdu) { printf("  opendir_pdu rc=-1 %s\n", smb2_get_error(smb2)); break; }
                        smb2_free_pdu(smb2, pdu);
                        rc = smb2_echo(smb2); R("echo_after", rc);
                        rc = smb2_echo(smb2); R("echo_after2", rc);
                        break; }
                case 'X': {
                        pthread_t th;
                        struct smb2dir *d;
                        if (interrupt_start(smb2, 2, &th) < 0) break;
                        d = smb2_opendir(smb2, dir);
                        printf("  opendir_x  rc=%d %s\n", d ? 0 : -1, d ? "" : smb2_get_error(smb2));
                        if (d) smb2_closedir(smb2, d);
                        interrupt_end(smb2, th);
                        break; }
                case 'Y': {
                        pthread_t th;
                        struct smb2fh *f;
                        if (interrupt_start(smb2, 3, &th) < 0) break;
                        echo_requeued = 0;
                        smb2_echo_async(smb2, echo_requeue_cb, NULL);
                        f = smb2_open(smb2, path, O_RDONLY);
                        printf("  open_y     rc=%d %s\n", f ? 0 : -1, f ? "" : smb2_get_error(smb2));
                        if (f) smb2_close(smb2, f);
                        interrupt_end(smb2, th);
                        break; }
                case 'H': {
                        uint8_t *buf = calloc(1, 4096);
                        rc = smb2_write_file(smb2, path,
                                             SMB2_WRITE_FILE_EXCLUSIVE | SMB2_WRITE_FILE_WHOLE,
                                             0, buf, 4096, NULL);
                        free(buf);
                        R("write_whole", rc);
                        break; }
                case 'M': {
                        uint8_t *buf = calloc(1, 4096);
                        rc = smb2_write_file2(smb2, path,
                                              SMB2_WRITE_FILE_EXCLUSIVE | SMB2_WRITE_FILE_WHOLE,
                                              0, buf, 4096, 1000000000000000ULL, NULL);
                        free(buf);
                        R("write_dated", rc);
                        break; }
                case 'B':
                        rc = batch(smb2, "mkdir", SMB2_BATCH_MKDIR); R("batch", rc);
                        rc = batch(smb2, "copy", SMB2_BATCH_COPY); R("batch", rc);
                        rc = batch(smb2, "unlink", SMB2_BATCH_UNLINK); R("batch", rc);
                        rc = batch(smb2, "rmdir", SMB2_BATCH_RMDIR); R("batch", rc);
                        break;
                case 'J': {
                        pthread_t th;
                        if (interrupt_start(smb2, 0, &th) < 0) break;
                        rc = batch(smb2, "copy_j", SMB2_BATCH_COPY); R("batch_j", rc);
                        interrupt_end(smb2, th);
                        echo_later(smb2);
                        break; }
                case 'Q': {
                        pthread_t th;
                        struct smb2_stat_64 st;
                        if (!fh || interrupt_start(smb2, 0, &th) < 0) break;
                        rc = smb2_fstat(smb2, fh, &st); R("fstat_q", rc);
                        interrupt_end(smb2, th);
                        echo_later(smb2);
                        break; }
                case 'Z': {
                        uint8_t buf[100];
                        time_t t0 = time(NULL);
                        int got = 1;
                        if (!fh) break;
                        rc = smb2_pread_async(smb2, fh, buf, sizeof buf, 0, unanswered_cb, &got);
                        R("pread_z", rc);
                        while (rc == 0 && got == 1) {
                                if (time(NULL) - t0 > 6 * timeout_s) {
                                        printf("  the read never timed out\n");
                                        abort();
                                }
                                if (smb2_echo(smb2) < 0) break;
                                usleep(300000);
                        }
                        R("answer_z", got);
                        break; }
                case 'T':
                case 'G':
                        if (!fh) break;
                        rc = arrived(smb2, fh, POLLIN | (*p == 'T' ? POLLHUP : POLLERR));
                        R("arrived", rc);
                        break;
                case 'S':
                case 'V':
                        sealed(*p == 'S');
                        break;
                case 'K': {
                        pthread_t th;
                        char buf[256];
                        if (interrupt_start(smb2, 0, &th) < 0) break;
                        snprintf(path2, sizeof path2, "%s/link", dir);
                        rc = smb2_readlink(smb2, path2, buf, sizeof buf); R("readlink_k", rc);
                        interrupt_end(smb2, th);
                        echo_later(smb2);
                        break; }
                case 'I':
                case 'A':
                case 'N':
                case 'F': {
                        pthread_t th;
                        uint8_t buf[4096];
                        struct smb2_stat_64 st;
                        struct smb2dir *d;
                        if ((*p == 'F' && !fh) || interrupt_start(smb2, 0, &th) < 0) break;
                        if (*p == 'I') {
                                rc = smb2_read_file(smb2, path, 0, buf, sizeof buf, NULL);
                                R("read_i", rc);
                        } else if (*p == 'A') {
                                rc = smb2_stat(smb2, path, &st); R("stat_i", rc);
                        } else if (*p == 'N') {
                                d = smb2_opendir(smb2, dir);
                                rc = d ? 0 : -1; R("opendir_i", rc);
                                if (d) smb2_closedir(smb2, d);
                        } else {
                                rc = smb2_close(smb2, fh); fh = NULL; R("close_i", rc);
                        }
                        interrupt_end(smb2, th);
                        closed_later(smb2);
                        break; }
                case 'u':
                        snprintf(path2, sizeof path2, "%s/gone.bin", dir);
                        rc = smb2_unlink(smb2, path2); R("unlink_gone", rc);
                        break;
                case 'U':
                        snprintf(path2, sizeof path2, "%s/here.bin", dir);
                        rc = smb2_unlink(smb2, path2); R("unlink", rc);
                        break;
                default: break;
                }
        }
        if (fh) { rc = smb2_close(smb2, fh); R("close", rc); }
        rc = smb2_disconnect_share(smb2); R("disconnect", rc);
        smb2_destroy_context(smb2);
        printf("  done\n");
        return 0;
}
