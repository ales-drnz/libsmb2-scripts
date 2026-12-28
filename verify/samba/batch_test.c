/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * Checks against a real server (run_samba.sh starts one) smb2_batch(), the
 * SMB2_WRITE_FILE_WHOLE of smb2_write_file() and
 * smb2_set_previous_session_id().
 *
 *   batch_test <host[:port]> <share> <version> <sign> <seal> <dir>
 *
 * <dir> must not exist; it is removed at the end. Prints FAIL lines and
 * exits 1 on a mismatch.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <smb2/smb2.h>
#include <smb2/libsmb2.h>

#define N 200
#define BIG (17u * 1024 * 1024)

static int failures;
static char **argvv;
static const char *dir;
static char *src[N], *part[N], *dst[N], *sub[N];
static int st[N];

#define FAIL(...) do { printf("FAIL "); printf(__VA_ARGS__); printf("\n"); failures++; } while (0)
#define P(l) ((const char *const *)(l))

static struct smb2_context *connect_to(uint64_t previous)
{
        struct smb2_context *smb2 = smb2_init_context();

        smb2_set_user(smb2, "testuser");
        smb2_set_password(smb2, "testpass");
        smb2_set_timeout(smb2, 30);
        smb2_set_version(smb2, strtol(argvv[3], NULL, 0));
        smb2_set_sign(smb2, atoi(argvv[4]));
        smb2_set_seal(smb2, atoi(argvv[5]));
        smb2_set_previous_session_id(smb2, previous);
        if (smb2_connect_share(smb2, argvv[1], argvv[2], "testuser") < 0) {
                printf("FAIL connect: %s\n", smb2_get_error(smb2));
                exit(1);
        }
        return smb2;
}

static char *name(const char *fmt, int i)
{
        char *s;
        char tail[64];

        snprintf(tail, sizeof tail, fmt, i);
        if (asprintf(&s, "%s/%s", dir, tail) < 0) exit(2);
        return s;
}

static uint32_t size_of(int i)
{
        switch (i) {
        case 0: return 0;
        case 1: return 1;
        case 2: return 1024 * 1024;
        case 3: return 1024 * 1024 + 1;
        case 4: return 3000000;
        default: return 100 + i * 37;
        }
}

static void fill(uint8_t *b, uint32_t n, uint32_t seed)
{
        uint32_t i;
        for (i = 0; i < n; i++) b[i] = (uint8_t)((i * 131u + seed * 7u) >> 3);
}

/* The file through the handle API: its bytes, or a -errno. */
static int64_t read_all(struct smb2_context *smb2, const char *path, uint8_t *buf, uint32_t cap)
{
        struct smb2fh *fh = smb2_open(smb2, path, O_RDONLY);
        uint32_t done = 0;
        int rc;

        if (!fh) return -nterror_to_errno(smb2_get_nterror(smb2));
        while ((rc = smb2_pread(smb2, fh, buf + done, cap - done > 65536 ? 65536 : cap - done,
                                done)) > 0) {
                done += rc;
        }
        smb2_close(smb2, fh);
        return rc < 0 ? rc : (int64_t)done;
}

static void write_all(struct smb2_context *smb2, const char *path, const uint8_t *buf, uint32_t n)
{
        struct smb2fh *fh = smb2_open(smb2, path, O_WRONLY | O_CREAT | O_TRUNC);
        uint32_t done = 0;

        if (!fh) { FAIL("create %s: %s", path, smb2_get_error(smb2)); return; }
        while (done < n) {
                int rc = smb2_pwrite(smb2, fh, buf + done, n - done > 65536 ? 65536 : n - done, done);
                if (rc <= 0) { FAIL("write %s: %s", path, smb2_get_error(smb2)); break; }
                done += rc;
        }
        smb2_close(smb2, fh);
}

static int entries(struct smb2_context *smb2, const char *path)
{
        struct smb2dir *d = smb2_opendir(smb2, path);
        struct smb2dirent *e;
        int n = 0;

        if (!d) return -1;
        while ((e = smb2_readdir(smb2, d))) {
                if (strcmp(e->name, ".") && strcmp(e->name, "..")) n++;
        }
        smb2_closedir(smb2, d);
        return n;
}

static void batch(struct smb2_context *smb2, const char *what, int op, uint32_t flags,
                  char **a, char **b, char **c, int n, int window)
{
        int rc = smb2_batch(smb2, op, flags, P(a), P(b), P(c), n, window, st);
        if (rc != 0) FAIL("%s: rc=%d %s", what, rc, smb2_get_error(smb2));
}

static void want(const char *what, int i, int errno_)
{
        if (st[i] != errno_) FAIL("%s [%d]: %d, want %d", what, i, st[i], errno_);
}

static void whole(struct smb2_context *smb2)
{
        const uint32_t flags = SMB2_WRITE_FILE_EXCLUSIVE | SMB2_WRITE_FILE_WHOLE;
        uint8_t a[5000], b[5000], got[6000];
        struct smb2_stat_64 st;
        char *path = name("whole", 0);
        uint64_t size = 0;
        int rc;

        fill(a, sizeof a, 1);
        fill(b, sizeof b, 2);
        rc = smb2_write_file(smb2, path, flags, 0, a, sizeof a, &size);
        if (rc != sizeof a || size != sizeof a)
                FAIL("whole: rc=%d size=%" PRIu64 " %s", rc, size, smb2_get_error(smb2));
        rc = smb2_write_file(smb2, path, flags, 0, b, sizeof b, NULL);
        if (rc != -EEXIST) FAIL("whole over a file: rc=%d, want %d", rc, -EEXIST);
        if (read_all(smb2, path, got, sizeof got) != sizeof a || memcmp(got, a, sizeof a))
                FAIL("whole: the file is not what was written first");
        rc = smb2_write_file(smb2, path, SMB2_WRITE_FILE_WHOLE, 0, b, sizeof b, NULL);
        if (rc != -EINVAL) FAIL("whole without exclusive: rc=%d, want %d", rc, -EINVAL);
        rc = smb2_unlink(smb2, path);
        if (rc != 0) FAIL("whole: unlink rc=%d", rc);
        rc = smb2_write_file(smb2, path, flags, 0, a, 0, NULL);
        if (rc != 0 || read_all(smb2, path, got, sizeof got) != 0) FAIL("whole, empty: rc=%d", rc);
        smb2_unlink(smb2, path);
        /* with a time of its own, which the CLOSE does not undo */
        rc = smb2_write_file2(smb2, path, flags, 0, a, sizeof a, 1000000000500000ULL, &size);
        if (rc != sizeof a || size != sizeof a)
                FAIL("whole, dated: rc=%d size=%" PRIu64 " %s", rc, size, smb2_get_error(smb2));
        rc = smb2_stat(smb2, path, &st);
        if (rc != 0 || st.smb2_mtime != 1000000000 || st.smb2_mtime_nsec / 1000000 != 500)
                FAIL("whole, dated: rc=%d mtime=%" PRIu64 ".%09" PRIu64, rc, st.smb2_mtime, st.smb2_mtime_nsec);
        if (read_all(smb2, path, got, sizeof got) != sizeof a || memcmp(got, a, sizeof a))
                FAIL("whole, dated: the file is not what was written");
        smb2_unlink(smb2, path);
        free(path);
}

static void batches(struct smb2_context *smb2, int window)
{
        uint8_t *a = malloc(BIG), *b = malloc(BIG);
        char *old = NULL;
        int i, max_write = (int)smb2_get_max_write_size(smb2);

        batch(smb2, "mkdir", SMB2_BATCH_MKDIR, 0, sub, NULL, NULL, N, window);
        for (i = 0; i < N; i++) want("mkdir", i, 0);
        batch(smb2, "mkdir again", SMB2_BATCH_MKDIR, 0, sub, NULL, NULL, 3, window);
        for (i = 0; i < 3; i++) want("mkdir again", i, -EEXIST);
        for (i = 0; i < N; i++) {
                uint32_t n = i == N - 1 ? BIG : size_of(i);
                fill(a, n, i);
                if (i == N - 2) continue; /* a source that is not there */
                if (n <= 65536 && (int)n <= max_write) {
                        int rc = smb2_write_file(smb2, src[i], 0, 0, a, n, NULL);
                        if (rc != (int)n) FAIL("write %s: %s", src[i], smb2_get_error(smb2));
                } else {
                        write_all(smb2, src[i], a, n);
                }
        }
        /* in the way of the copy of 7 */
        old = dst[7];
        smb2_write_file(smb2, old, 0, 0, (const uint8_t *)"old", 3, NULL);
        batch(smb2, "copy", SMB2_BATCH_COPY, 0, src, part, dst, N, window);
        for (i = 0; i < N; i++) {
                int e = i == N - 1 ? -E2BIG : i == N - 2 ? -ENOENT : i == 7 ? -EEXIST : 0;
                int64_t n;
                want("copy", i, e);
                n = read_all(smb2, part[i], b, BIG);
                if (n != -ENOENT) FAIL("copy [%d] left its temporary file (%" PRId64 ")", i, n);
                n = read_all(smb2, dst[i], b, BIG);
                if (i == 7) {
                        if (n != 3 || memcmp(b, "old", 3)) FAIL("copy [7] touched the file there");
                } else if (e) {
                        if (n != -ENOENT) FAIL("copy [%d] left something (%" PRId64 ")", i, n);
                } else {
                        fill(a, size_of(i), i);
                        if (n != size_of(i) || memcmp(a, b, n)) FAIL("copy [%d] differs", i);
                }
        }
        batch(smb2, "copy over", SMB2_BATCH_COPY, SMB2_BATCH_REPLACE, src, part, dst, 20, window);
        for (i = 0; i < 20; i++) want("copy over", i, 0);
        batch(smb2, "copy, told its bytes", SMB2_BATCH_COPY, SMB2_BATCH_REPLACE | SMB2_BATCH_COPIED,
              src, part, dst, N, window);
        for (i = 0; i < N; i++)
                want("copy, told its bytes", i,
                     i == N - 1 ? -E2BIG : i == N - 2 ? -ENOENT : (int)size_of(i));
        fill(a, size_of(7), 7);
        if (read_all(smb2, old, b, BIG) != size_of(7) || memcmp(a, b, size_of(7)))
                FAIL("copy over [7] differs");
        batch(smb2, "unlink", SMB2_BATCH_UNLINK, 0, src, NULL, NULL, N, window);
        for (i = 0; i < N; i++) want("unlink", i, i == N - 2 ? -ENOENT : 0);
        batch(smb2, "rmdir", SMB2_BATCH_RMDIR, 0, sub, NULL, NULL, N, window);
        for (i = 0; i < N; i++) want("rmdir", i, i < N - 2 ? -ENOTEMPTY : 0);
        batch(smb2, "unlink", SMB2_BATCH_UNLINK, 0, dst, NULL, NULL, N, window);
        for (i = 0; i < N; i++) want("unlink dst", i, i < N - 2 ? 0 : -ENOENT);
        batch(smb2, "rmdir", SMB2_BATCH_RMDIR, 0, sub, NULL, NULL, N - 2, window);
        for (i = 0; i < N - 2; i++) want("rmdir", i, 0);
        if (entries(smb2, dir) != 0) FAIL("%d entries left", entries(smb2, dir));
        free(a);
        free(b);
}

/* A session whose client is gone keeps its file until one names it. */
static void previous(void)
{
        struct smb2_context *lost = connect_to(0), *next;
        char *path = name("held", 0);
        struct smb2fh *fh = smb2_open(lost, path, O_RDWR | O_CREAT);
        uint64_t id = 0;
        int rc;

        if (!fh) { FAIL("open: %s", smb2_get_error(lost)); return; }
        smb2_get_session_id(lost, &id);
        if (id == 0) FAIL("no session id");
        next = connect_to(0);
        rc = smb2_unlink(next, path);
        if (rc == 0) FAIL("the file was not held: the check proves nothing");
        smb2_disconnect_share(next);
        smb2_destroy_context(next);
        next = connect_to(id);
        rc = smb2_unlink(next, path);
        if (rc != 0) FAIL("the lost session still holds its file: %s", smb2_get_error(next));
        rc = smb2_pwrite(lost, fh, (const uint8_t *)"x", 1, 0);
        if (rc >= 0) FAIL("the lost session still writes");
        /* a second connection that names a session that is gone */
        smb2_disconnect_share(next);
        smb2_destroy_context(next);
        next = connect_to(id);
        smb2_disconnect_share(next);
        smb2_destroy_context(next);
        smb2_close(lost, fh);
        smb2_destroy_context(lost);
        free(path);
}

int main(int argc, char **argv)
{
        struct smb2_context *smb2;
        int i;

        if (argc != 7) { fprintf(stderr, "usage: see the top of batch_test.c\n"); return 2; }
        argvv = argv;
        dir = argv[6];
        for (i = 0; i < N; i++) {
                sub[i] = name("d%d", i);
                src[i] = name("s%d", i);
                part[i] = name("d0/p%d", i);
                /* a name with a directory: '/' in the rename too */
                if (asprintf(&dst[i], "%s/d%d/f\xc3\xa9%d", dir, i, i) < 0) return 2;
        }
        smb2 = connect_to(0);
        if (smb2_mkdir(smb2, dir) < 0) { FAIL("mkdir %s: %s", dir, smb2_get_error(smb2)); return 1; }
        whole(smb2);
        batches(smb2, 64);
        batches(smb2, 1);
        previous();
        if (smb2_batch(smb2, 9, 0, P(src), NULL, NULL, 1, 1, st) != -EINVAL) FAIL("op 9 was taken");
        if (smb2_batch(smb2, SMB2_BATCH_COPY, 0, P(src), NULL, NULL, 1, 1, st) != -EINVAL)
                FAIL("a copy to nowhere was taken");
        if (smb2_rmdir(smb2, dir) < 0) FAIL("rmdir %s: %s", dir, smb2_get_error(smb2));
        smb2_disconnect_share(smb2);
        if (smb2_batch(smb2, SMB2_BATCH_UNLINK, 0, P(src), NULL, NULL, 3, 1, st) != -ENOTCONN ||
            st[2] != -ECANCELED)
                FAIL("a batch with no connection");
        smb2_destroy_context(smb2);
        for (i = 0; i < N; i++) { free(sub[i]); free(src[i]); free(part[i]); free(dst[i]); }
        printf(failures ? "%d failures\n" : "ok\n", failures);
        return failures ? 1 : 0;
}
