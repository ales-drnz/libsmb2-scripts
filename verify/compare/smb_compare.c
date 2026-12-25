/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * What a release library does, for compare_release.py to put beside what the
 * one before does. The library is loaded as dart_smb2 loads it, so one
 * program runs both:
 *
 *   smb_compare <library> exports <names file>
 *       "S exports <name>" for each name of the file the library has;
 *   smb_compare <library> samba <host[:port]> <share> <user> <password>
 *       the same calls on a real server for each dialect and protection, one
 *       "S <mode> <call> <what it gave>" line each. Needs a share it can
 *       write to: it works in the folder libsmb2_compare, and removes it;
 *   smb_compare <library> hostile <host:port> <calls> <timeout> <dialect> <anonymous>
 *       the calls that reach a case of hostile_server.py, by the letters of
 *       verify/hostile/harness.c. Prints "ready", then a line for each one
 *       that failed.
 *
 * The fields are separated by tabs. Exit code 0 unless it could not start:
 * the verdict is compare_release.py's. It compiles against the patched
 * headers (./build sources), and with mingw for Windows.
 */
#ifdef _WIN32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#define poll WSAPoll
#else
#include <dlfcn.h>
#include <poll.h>
#include <signal.h>
#include <unistd.h>
#endif
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <smb2/smb2.h>
#include <smb2/libsmb2.h>
#include <smb2/libsmb2-raw.h>
#include <smb2/libsmb2-share-enum.h>

static void *lib;
static void *sym(const char *name)
{
#ifdef _WIN32
        return (void *)(uintptr_t)GetProcAddress((HMODULE)lib, name);
#else
        return dlsym(lib, name);
#endif
}

/* Each function as the headers declare it, taken from the library. A release
 * that lacks one cannot be compared: these are what dart_smb2 is made of. */
#define FUNCTIONS(X) \
        X(init_context) X(destroy_context) X(set_user) X(set_password) X(set_version) \
        X(set_sign) X(set_seal) X(set_timeout) X(connect_share) X(disconnect_share) \
        X(get_error) X(get_nterror) X(get_max_read_size) X(get_max_write_size) X(echo) \
        X(opendir) X(readdir) X(closedir) X(open) X(open_read) X(close) X(pread) X(pwrite) \
        X(fsync) X(fstat) X(ftruncate) X(truncate) X(stat) X(statvfs) X(readlink) X(symlink) \
        X(unlink) X(mkdir) X(rmdir) X(utimes) X(rename2) X(read_file) X(write_file) X(batch) \
        X(share_enum_sync) X(free_data) X(pread_async) X(get_fd) X(which_events) X(service)
#define DECLARE(f) static __typeof__(smb2_##f) *p_##f;
FUNCTIONS(DECLARE)

/* smb2_read_file(), and the size of the file in *size. The last parameter is
 * a smb2_file_identity from r26 on, the size alone before: the release is
 * told by the function that came with it. */
static int read_file(struct smb2_context *c, const char *path, uint64_t offset, uint8_t *buf,
                     uint32_t count, uint64_t *size)
{
        struct smb2_file_identity id;
        int rc;
        memset(&id, 0, sizeof id);
        rc = p_read_file(c, path, offset, buf, count, &id);
        if (sym("smb2_fh_identity")) *size = id.end_of_file;
        else memcpy(size, &id, sizeof *size);
        return rc;
}

/* ── exports ──────────────────────────────────────────────────────────────── */

static int exports(const char *names)
{
        char line[256];
        FILE *f = fopen(names, "r");
        if (!f) { fprintf(stderr, "cannot read %s\n", names); return 2; }
        while (fgets(line, sizeof line, f)) {
                line[strcspn(line, "\r\n")] = 0;
                if (line[0] && sym(line)) printf("S\texports\t%s\n", line);
        }
        fclose(f);
        return 0;
}

/* ── the calls on a real server ───────────────────────────────────────────── */

#define DIR "libsmb2_compare"
#define BIG (3 * 1024 * 1024 + 7)
#define MANY 120

static const char *mode;
static struct smb2_context *smb2;

/* The result of a call: 0 or what it returned, and the server's status when
 * it failed. */
static int say(const char *what, int rc)
{
        if (rc < 0) printf("S\t%s\t%s\terror %d, status 0x%08x\n", mode, what, rc, (unsigned)p_get_nterror(smb2));
        else printf("S\t%s\t%s\t%d\n", mode, what, rc);
        return rc;
}

static int say_ptr(const char *what, const void *p)
{
        if (p) printf("S\t%s\t%s\tok\n", mode, what);
        else printf("S\t%s\t%s\terror, status 0x%08x\n", mode, what, (unsigned)p_get_nterror(smb2));
        return p != NULL;
}

static uint32_t sum(uint32_t h, const void *data, size_t n)
{
        const uint8_t *b = data;
        while (n--) h = (h ^ *b++) * 16777619u;
        return h;
}

static uint32_t sum_of(const void *data, int n)
{
        return n > 0 ? sum(2166136261u, data, (size_t)n) : 0;
}

/* A folder: how many entries, and a sum of the names with their type, and
 * the size of the files (a server gives folders any size), in any order. */
static void list(const char *what, const char *path)
{
        struct smb2dir *d = p_opendir(smb2, path);
        struct smb2dirent *e;
        uint32_t all = 0;
        int n = 0;
        if (!d) { say_ptr(what, d); return; }
        while ((e = p_readdir(smb2, d))) {
                uint64_t size = e->st.smb2_type == SMB2_TYPE_FILE ? e->st.smb2_size : 0;
                uint32_t h = sum(2166136261u, e->name, strlen(e->name));
                h = sum(h, &e->st.smb2_type, sizeof e->st.smb2_type);
                all += sum(h, &size, sizeof size);
                n++;
        }
        p_closedir(smb2, d);
        printf("S\t%s\t%s\t%d entries, sum %08x\n", mode, what, n, all);
}

static void batch(const char *what, int op, const char *from, const char *to)
{
        char *p[3][MANY];
        int st[MANY], i, k, good = 0, rc;
        for (i = 0; i < MANY; i++) {
                const char *f[3] = {from, "part", to ? to : ""};
                for (k = 0; k < 3; k++) {
                        p[k][i] = malloc(128);
                        snprintf(p[k][i], 128, DIR "/many/%s %03d", f[k], i);
                }
                st[i] = -1;
        }
        rc = p_batch(smb2, op, 0, (const char *const *)p[0], to ? (const char *const *)p[1] : NULL,
                     to ? (const char *const *)p[2] : NULL, MANY, 16, st);
        for (i = 0; i < MANY; i++) {
                good += st[i] >= 0;
                for (k = 0; k < 3; k++) free(p[k][i]);
        }
        printf("S\t%s\t%s\t%d, %d of %d done\n", mode, what, rc, good, MANY);
}

struct piece { uint8_t *buf; int rc, *left; };

static void piece_cb(struct smb2_context *c, int status, void *data, void *cb_data)
{
        struct piece *p = cb_data;
        (void)c; (void)data;
        p->rc = status;
        (*p->left)--;
}

/* Eight reads in flight, served by a loop of our own as the pipelined
 * workers of dart_smb2 do. */
static void read_async(struct smb2fh *fh, const uint8_t *want)
{
        enum { N = 8, SIZE = 65536 };
        struct piece p[N];
        int i, left = 0, bytes = 0, good = 1;
        time_t t0 = time(NULL);
        for (i = 0; i < N; i++) {
                p[i].buf = calloc(1, SIZE); p[i].rc = -1; p[i].left = &left;
                if (p_pread_async(smb2, fh, p[i].buf, SIZE, (uint64_t)i * SIZE, piece_cb, &p[i]) == 0) left++;
        }
        while (left > 0 && time(NULL) - t0 < 30) {
                struct pollfd pfd = { .fd = p_get_fd(smb2), .events = (short)p_which_events(smb2) };
                int n = poll(&pfd, 1, 1000);
                if (n < 0 || p_service(smb2, n ? pfd.revents : 0) < 0) break;
        }
        for (i = 0; i < N; i++) {
                bytes += p[i].rc > 0 ? p[i].rc : 0;
                good = good && p[i].rc == SIZE && !memcmp(p[i].buf, want + i * SIZE, SIZE);
                if (left == 0) free(p[i].buf); /* else a reply may still write there */
        }
        printf("S\t%s\tpread_async\t%d bytes, %s, %d unanswered\n", mode, bytes, good ? "right" : "WRONG", left);
}

static void files(void)
{
        static const char deep[] = DIR "/caf\xc3\xa9 \xe6\x97\xa5\xe6\x9c\xac \xf0\x9f\x8e\xb5";
        uint8_t *want = malloc(BIG), *got = malloc(BIG);
        struct smb2_stat_64 st;
        struct smb2_statvfs vfs;
        struct smb2fh *fh = NULL;
        uint64_t size = 0;
        uint32_t i, chunk;
        char target[512] = "";
        int n, rc;

        for (i = 0; i < BIG; i++) want[i] = (uint8_t)((i * 131u + 7u) >> 3);
        say("mkdir", p_mkdir(smb2, DIR));
        say("mkdir again", p_mkdir(smb2, DIR));
        say("mkdir without a parent", p_mkdir(smb2, DIR "/none/x"));
        say("mkdir unicode", p_mkdir(smb2, deep));
        say("mkdir many", p_mkdir(smb2, DIR "/many"));
        list("opendir empty", DIR "/many");
        list("opendir missing", DIR "/none");
        say("stat missing", p_stat(smb2, DIR "/none", &st));

        /* a big file, in pieces */
        say_ptr("open missing", p_open(smb2, DIR "/none", O_RDONLY));
        fh = p_open(smb2, DIR "/big.bin", O_RDWR | O_CREAT | O_EXCL);
        if (say_ptr("create", fh)) {
                chunk = p_get_max_write_size(smb2);
                if (chunk == 0 || chunk > 1024 * 1024) chunk = 1024 * 1024;
                for (i = 0, rc = 0; i < BIG; i += (uint32_t)rc) {
                        rc = p_pwrite(smb2, fh, want + i, BIG - i < chunk ? BIG - i : chunk, i);
                        if (rc <= 0) { say("pwrite", rc); break; }
                }
                say("pwrite total", (int)i);
                say("fsync", p_fsync(smb2, fh));
                memset(&st, 0, sizeof st);
                rc = p_fstat(smb2, fh, &st);
                printf("S\t%s\tfstat\t%d, size %" PRIu64 ", type %u\n", mode, rc, st.smb2_size, st.smb2_type);
                memset(got, 0, BIG);
                for (i = 0; i < BIG; i += (uint32_t)rc) {
                        rc = p_pread(smb2, fh, got + i, BIG - i, i);
                        if (rc <= 0) { say("pread", rc); break; }
                }
                printf("S\t%s\tpread total\t%u, %s\n", mode, (unsigned)i, memcmp(want, got, BIG) ? "WRONG" : "right");
                say("pread past the end", p_pread(smb2, fh, got, 100, BIG + 100));
                n = p_pread(smb2, fh, got, 100, BIG - 10);
                printf("S\t%s\tpread across the end\t%d, sum %08x\n", mode, n, sum_of(got, n));
                read_async(fh, want);
                say("ftruncate", p_ftruncate(smb2, fh, 1000));
                say("close", p_close(smb2, fh));
        }
        say_ptr("create again", p_open(smb2, DIR "/big.bin", O_RDWR | O_CREAT | O_EXCL));

        /* small files, in one round trip */
        size = 0;
        rc = p_write_file(smb2, DIR "/small.bin", SMB2_WRITE_FILE_TRUNCATE, 0, want, 5000, &size);
        printf("S\t%s\twrite_file\t%d, size %" PRIu64 "\n", mode, rc, size);
        say("write_file exclusive", p_write_file(smb2, DIR "/small.bin", SMB2_WRITE_FILE_EXCLUSIVE, 0, want, 10, &size));
        rc = p_write_file(smb2, DIR "/whole.bin", SMB2_WRITE_FILE_EXCLUSIVE | SMB2_WRITE_FILE_WHOLE, 0, want, 4096, &size);
        say("write_file whole", rc);
        size = 0;
        n = read_file(smb2, DIR "/small.bin", 0, got, 65536, &size);
        printf("S\t%s\tread_file\t%d, size %" PRIu64 ", sum %08x\n", mode, n, size, sum_of(got, n));
        n = read_file(smb2, DIR "/small.bin", 4990, got, 100, &size);
        printf("S\t%s\tread_file across the end\t%d, sum %08x\n", mode, n, sum_of(got, n));
        say("read_file past the end", read_file(smb2, DIR "/small.bin", 9000, got, 100, &size));
        say("read_file missing", read_file(smb2, DIR "/none", 0, got, 100, &size));
        fh = NULL;
        n = p_open_read(smb2, DIR "/small.bin", 0, 0, got, 1000, &fh, &size);
        printf("S\t%s\topen_read\t%d, size %" PRIu64 ", sum %08x, %s\n", mode, n, size, sum_of(got, n), fh ? "open" : "no handle");
        if (fh) {
                n = p_pread(smb2, fh, got, 1000, 1000);
                printf("S\t%s\topen_read, read on\t%d, sum %08x\n", mode, n, sum_of(got, n));
                p_close(smb2, fh);
        }

        /* metadata and names */
        say("truncate", p_truncate(smb2, DIR "/small.bin", 4000));
        say("utimes", p_utimes(smb2, DIR "/small.bin", 1700000000000000ULL, 1600000000000000ULL));
        memset(&st, 0, sizeof st);
        rc = p_stat(smb2, DIR "/small.bin", &st);
        printf("S\t%s\tstat\t%d, size %" PRIu64 ", type %u, modified %" PRIu64 "\n", mode, rc, st.smb2_size, st.smb2_type, st.smb2_mtime);
        memset(&vfs, 0, sizeof vfs);
        rc = p_statvfs(smb2, DIR, &vfs);
        printf("S\t%s\tstatvfs\t%d, blocks of %u, %s\n", mode, rc, vfs.f_bsize, vfs.f_blocks ? "a size" : "no size");
        say("rename onto a file", p_rename2(smb2, DIR "/small.bin", DIR "/whole.bin", 0));
        say("rename replacing", p_rename2(smb2, DIR "/small.bin", DIR "/whole.bin", SMB2_RENAME_REPLACE_IF_EXISTS));
        say("rename missing", p_rename2(smb2, DIR "/small.bin", DIR "/x", 0));
        rc = p_symlink(smb2, "whole.bin", DIR "/link", 0);
        say("symlink", rc);
        if (rc == 0) {
                rc = p_readlink(smb2, DIR "/link", target, sizeof target - 1);
                printf("S\t%s\treadlink\t%d, %s\n", mode, rc, target);
                p_unlink(smb2, DIR "/link");
        }
        say("echo", p_echo(smb2));

        /* many changes in flight, and a long listing */
        batch("batch mkdir", SMB2_BATCH_MKDIR, "a folder", NULL);
        batch("batch mkdir again", SMB2_BATCH_MKDIR, "a folder", NULL);
        for (i = 0, n = 0; i < MANY; i++) {
                snprintf(target, sizeof target, DIR "/many/a file %03u", (unsigned)i);
                n += p_write_file(smb2, target, 0, 0, want, 10 + i, NULL) >= 0;
        }
        say("many files", n);
        batch("batch copy", SMB2_BATCH_COPY, "a file", "a copy");
        list("opendir many", DIR "/many");
        list("opendir", DIR);
        say("unlink a folder", p_unlink(smb2, DIR "/many"));
        say("rmdir a full folder", p_rmdir(smb2, DIR "/many"));
        batch("batch unlink copies", SMB2_BATCH_UNLINK, "a copy", NULL);
        batch("batch unlink", SMB2_BATCH_UNLINK, "a file", NULL);
        batch("batch unlink again", SMB2_BATCH_UNLINK, "a file", NULL);
        batch("batch rmdir", SMB2_BATCH_RMDIR, "a folder", NULL);
        say("rmdir many", p_rmdir(smb2, DIR "/many"));
        say("rmdir unicode", p_rmdir(smb2, deep));
        say("unlink", p_unlink(smb2, DIR "/whole.bin"));
        say("unlink again", p_unlink(smb2, DIR "/whole.bin"));
        say("unlink big", p_unlink(smb2, DIR "/big.bin"));
        say("rmdir", p_rmdir(smb2, DIR));
        free(want);
        free(got);
}

static struct smb2_context *context(const char *user, const char *pass, int version, int sign, int seal, int timeout)
{
        struct smb2_context *c = p_init_context();
        if (!c) { printf("init_context failed\n"); exit(2); }
        if (user) { p_set_user(c, user); p_set_password(c, pass); }
        if (version) p_set_version(c, (enum smb2_negotiate_version)version);
        p_set_timeout(c, timeout);
        if (sign) p_set_sign(c, 1);
        if (seal) p_set_seal(c, 1);
        return c;
}

/* What an interrupted run left, so that every run starts alike. */
static void clean(void)
{
        static const char *left[] = {DIR "/whole.bin", DIR "/small.bin", DIR "/big.bin", DIR "/link"};
        static const char *kind[] = {"a file", "a copy", "part", "a folder"};
        struct smb2_stat_64 st;
        char path[128];
        unsigned i, k;
        if (p_stat(smb2, DIR, &st) < 0) return;
        for (k = 0; k < 4 && p_stat(smb2, DIR "/many", &st) == 0; k++) {
                for (i = 0; i < MANY; i++) {
                        snprintf(path, sizeof path, DIR "/many/%s %03u", kind[k], i);
                        if (k == 3) p_rmdir(smb2, path); else p_unlink(smb2, path);
                }
        }
        p_rmdir(smb2, DIR "/many");
        p_rmdir(smb2, DIR "/caf\xc3\xa9 \xe6\x97\xa5\xe6\x9c\xac \xf0\x9f\x8e\xb5");
        for (i = 0; i < 4; i++) p_unlink(smb2, left[i]);
        p_rmdir(smb2, DIR);
}

static int samba(char **a)
{
        static const struct { const char *name; int version, sign, seal; } modes[] = {
                {"SMB 2.1, plain", 0x0210, 0, 0}, {"SMB 2.1, signed", 0x0210, 1, 0},
                {"SMB 3.0.2, plain", 0x0302, 0, 0}, {"SMB 3.0.2, signed", 0x0302, 1, 0},
                {"SMB 3.0.2, sealed", 0x0302, 0, 1}, {"SMB 3.1.1, plain", 0x0311, 0, 0},
                {"SMB 3.1.1, signed", 0x0311, 1, 0}, {"SMB 3.1.1, sealed", 0x0311, 0, 1},
        };
        size_t i;
        for (i = 0; i < sizeof modes / sizeof *modes; i++) {
                mode = modes[i].name;
                smb2 = context(a[2], a[3], modes[i].version, modes[i].sign, modes[i].seal, 30);
                if (say("connect", p_connect_share(smb2, a[0], a[1], NULL)) == 0) {
                        printf("S\t%s\tlargest read and write\t%u, %u\n", mode, (unsigned)p_get_max_read_size(smb2),
                               (unsigned)p_get_max_write_size(smb2));
                        clean();
                        files();
                        say("disconnect", p_disconnect_share(smb2));
                }
                p_destroy_context(smb2);
        }

        mode = "Refusals and shares";
        smb2 = context(a[2], "not the password", 0x0311, 1, 0, 30);
        say("a wrong password", p_connect_share(smb2, a[0], a[1], NULL));
        p_destroy_context(smb2);
        smb2 = context(a[2], a[3], 0x0311, 1, 0, 30);
        say("a missing share", p_connect_share(smb2, a[0], "libsmb2_none", NULL));
        p_destroy_context(smb2);
        smb2 = context(a[2], a[3], 0x0311, 1, 0, 30);
        if (say("connect to IPC$", p_connect_share(smb2, a[0], "IPC$", NULL)) == 0) {
                struct smb2_share_enum_reply *r = p_share_enum_sync(smb2, SMB2_SHARE_INFO_1);
                if (say_ptr("share_enum", r)) {
                        uint32_t j, found = 0;
                        for (j = 0; j < r->entries_read; j++)
                                found += r->share_info.info_1[j].netname && !strcmp(r->share_info.info_1[j].netname, a[1]);
                        printf("S\t%s\tshares\t%u, %u of them %s\n", mode, r->entries_read, found, a[1]);
                        p_free_data(smb2, r);
                }
                p_disconnect_share(smb2);
        }
        p_destroy_context(smb2);
        return 0;
}

/* ── a case of the hostile server ─────────────────────────────────────────── */

static void fails(const char *what, int rc)
{
        if (rc < 0) printf("%s: %d %s\n", what, rc, p_get_error(smb2));
}

/* More bytes than there was room for. */
static void bytes(const char *what, int rc, uint32_t room)
{
        fails(what, rc);
        if (rc > 0 && (uint32_t)rc > room) { printf("%s: OVERRUN, %d bytes for %u\n", what, rc, (unsigned)room); exit(3); }
}

static void hostile_batch(int op)
{
        char p[3][6][32];
        const char *q[3][6];
        int st[6] = {0}, i, k, rc;
        int file = op == SMB2_BATCH_COPY || op == SMB2_BATCH_UNLINK;
        for (k = 0; k < 3; k++) for (i = 0; i < 6; i++) {
                snprintf(p[k][i], sizeof p[k][i], "dir/%c%d%s", "apd"[k], i, file ? ".bin" : "sub");
                q[k][i] = p[k][i];
        }
        rc = p_batch(smb2, op, 0, q[0], op == SMB2_BATCH_COPY ? q[1] : NULL, op == SMB2_BATCH_COPY ? q[2] : NULL, 6, 3, st);
        for (i = 0; i < 6; i++) if (rc == 0 && st[i] < 0) rc = st[i];
        fails("batch", rc);
}

static int hostile(char **a)
{
        static const char file[] = "dir/file.bin", link[] = "dir/link";
        static const uint32_t rooms[] = {1, 4096, 65536, 300000, 100, 100};
        static const uint64_t offs[] = {0, 0, 0, 0, 299990, 400000};
        const char *user = atoi(a[4]) ? NULL : "testuser", *op;
        int timeout = atoi(a[2]), version = (int)strtol(a[3], NULL, 0), i, rc;
        struct smb2fh *fh = NULL;
        struct smb2_stat_64 st;
        uint8_t *buf = calloc(1, 8 * 1024 * 1024);
        uint64_t size;

        printf("ready\n");
        fflush(stdout);
        if (strchr(a[1], 'E')) {
                smb2 = context(user, "testpass", version, 0, 0, timeout);
                rc = p_connect_share(smb2, a[0], "IPC$", "testuser");
                fails("connect to IPC$", rc);
                if (rc == 0) {
                        struct smb2_share_enum_reply *r = p_share_enum_sync(smb2, SMB2_SHARE_INFO_1);
                        uint32_t j;
                        size_t all = 0;
                        if (!r) printf("share_enum: -1 %s\n", p_get_error(smb2));
                        else {
                                for (j = 0; j < r->entries_read && r->share_info.info_1; j++) {
                                        if (r->share_info.info_1[j].netname) all += strlen(r->share_info.info_1[j].netname);
                                        if (r->share_info.info_1[j].remark) all += strlen(r->share_info.info_1[j].remark);
                                }
                                printf("  %u shares, %u bytes\n", r->entries_read, (unsigned)all);
                                p_free_data(smb2, r);
                        }
                        p_disconnect_share(smb2);
                }
                p_destroy_context(smb2);
                if (!strcmp(a[1], "E")) return 0;
        }

        smb2 = context(user, "testpass", version, 0, 0, timeout);
        rc = p_connect_share(smb2, a[0], "public", "testuser");
        fails("connect", rc);
        if (rc < 0) { p_destroy_context(smb2); return 0; }
        for (op = a[1]; *op; op++) switch (*op) {
        case 'd': {
                struct smb2dir *d = p_opendir(smb2, "dir");
                struct smb2dirent *e;
                size_t all = 0;
                if (!d) { printf("opendir: -1 %s\n", p_get_error(smb2)); break; }
                while ((e = p_readdir(smb2, d))) all += strlen(e->name);
                printf("  %u bytes of names\n", (unsigned)all);
                p_closedir(smb2, d);
                break; }
        case 's': fails("stat", p_stat(smb2, file, &st)); break;
        case 'o':
                fh = p_open(smb2, file, O_RDWR | O_CREAT);
                if (!fh) printf("open: -1 %s\n", p_get_error(smb2));
                break;
        case 'r':
                for (i = 0; fh && i < 5; i++) bytes("pread", p_pread(smb2, fh, buf, rooms[i], 0), rooms[i]);
                break;
        case 'w':
                for (i = 0; fh && i < 3; i++) bytes("pwrite", p_pwrite(smb2, fh, buf, rooms[i], 0), rooms[i]);
                break;
        case 'f': if (fh) fails("fstat", p_fstat(smb2, fh, &st)); break;
        case 't': if (fh) fails("ftruncate", p_ftruncate(smb2, fh, 300000)); break;
        case 'y': if (fh) fails("fsync", p_fsync(smb2, fh)); break;
        case 'c': if (fh) fails("close", p_close(smb2, fh)); fh = NULL; break;
        case 'k': memset(buf, 0, 4097); fails("readlink", p_readlink(smb2, link, (char *)buf, 4096)); break;
        case 'v': { struct smb2_statvfs vfs; fails("statvfs", p_statvfs(smb2, "dir", &vfs)); break; }
        case 'E': case 'l': break;
        case 'e': fails("echo", p_echo(smb2)); break;
        case 'm': fails("mkdir", p_mkdir(smb2, "dir/sub")); fails("rmdir", p_rmdir(smb2, "dir/sub")); break;
        case 'n':
                fails("rename", p_rename2(smb2, file, "dir/file2.bin", 1));
                fails("rename back", p_rename2(smb2, "dir/file2.bin", file, 1));
                break;
        case 'i': fails("utimes", p_utimes(smb2, file, 1700000000000000ULL, 1700000000000000ULL)); break;
        case 'u': p_unlink(smb2, "dir/gone.bin"); break; /* it is not there */
        case 'U': fails("unlink", p_unlink(smb2, "dir/here.bin")); break;
        case 'R':
                for (i = 0; i < 6; i++) bytes("read_file", read_file(smb2, file, offs[i], buf, rooms[i], &size), rooms[i]);
                break;
        case 'L': bytes("read_file on the link", p_read_file(smb2, link, 0, buf, 64, NULL), 64); break;
        case 'W':
                for (i = 0; i < 3; i++) bytes("write_file", p_write_file(smb2, file, 0, 0, buf, rooms[i], &size), rooms[i]);
                break;
        case 'H':
                fails("write_file whole", p_write_file(smb2, file, SMB2_WRITE_FILE_EXCLUSIVE | SMB2_WRITE_FILE_WHOLE, 0, buf, 4096, NULL));
                break;
        case 'P':
                for (i = 0; i < 6; i++) {
                        struct smb2fh *on = NULL;
                        bytes("open_read", p_open_read(smb2, file, 0, offs[i], buf, rooms[i], &on, &size), rooms[i]);
                        if (on) { bytes("read on", p_pread(smb2, on, buf, 100, 0), 100); fails("close", p_close(smb2, on)); }
                }
                break;
        case 'B':
                hostile_batch(SMB2_BATCH_MKDIR); hostile_batch(SMB2_BATCH_COPY);
                hostile_batch(SMB2_BATCH_UNLINK); hostile_batch(SMB2_BATCH_RMDIR);
                break;
        default: fprintf(stderr, "no call for %c\n", *op); return 2;
        }
        if (fh) fails("close", p_close(smb2, fh));
        fails("disconnect", p_disconnect_share(smb2));
        p_destroy_context(smb2);
        free(buf);
        return 0;
}

int main(int argc, char **argv)
{
#ifdef _WIN32
        WSADATA wsa;
        WSAStartup(MAKEWORD(2, 2), &wsa);
        SetErrorMode(SEM_FAILCRITICALERRORS | SEM_NOGPFAULTERRORBOX);
#else
        signal(SIGPIPE, SIG_IGN); /* as the Dart VM does */
#endif
        if (argc < 4) { fprintf(stderr, "usage: %s <library> exports|samba|hostile ...\n", argv[0]); return 2; }
#ifdef _WIN32
        lib = (void *)LoadLibraryA(argv[1]);
        if (!lib) { fprintf(stderr, "LoadLibrary %s: error %lu\n", argv[1], GetLastError()); return 2; }
#else
        lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
        if (!lib) { fprintf(stderr, "dlopen: %s\n", dlerror()); return 2; }
#endif
        if (!strcmp(argv[2], "exports")) return exports(argv[3]);
#define LOAD(f) if (!(p_##f = (__typeof__(p_##f))sym("smb2_" #f))) { fprintf(stderr, "no smb2_" #f "\n"); return 2; }
        FUNCTIONS(LOAD)
        if (!strcmp(argv[2], "samba") && argc == 7) return samba(argv + 3);
        if (!strcmp(argv[2], "hostile") && argc == 8) return hostile(argv + 3);
        fprintf(stderr, "unknown: %s\n", argv[2]);
        return 2;
}
