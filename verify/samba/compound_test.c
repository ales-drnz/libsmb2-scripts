/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * Checks the compounds of the patched libsmb2 against a real server
 * (run_samba.sh starts one): smb2_read_file / smb2_write_file /
 * smb2_open_read against smb2_open + smb2_pread / smb2_pwrite + smb2_close
 * (the handle smb2_open_read leaves open reads on and knows the size of
 * the file), and listings, which
 * run_samba.sh compares with the share's directory on the host.
 *
 *   compound_test <host[:port]> <share> <version> <sign> <seal> <cmd> [args]
 *
 *   list <dir> <out>      every entry but . and .., "name<TAB>size" per line
 *   rf <dir>              read_file of every file of <dir>, whole, in part,
 *                         at and past the end, against the handle API
 *   wf <dir>              write_file and its flags, read back
 *   err <dir>             what read_file, write_file and open_read refuse
 *   or <file>             one open_read of 1000 bytes, then a close
 *   id <dir>              the identity of a handle, and that of a file put in
 *                         the place of another
 *   time_rf <n> <file>    n read_file, then n open + pread + close
 *   time_ls <n> <dir>     n listings
 *   time_wr <MiB> <file>  pwrite of MiB MiB in max_write requests: CPU, faults
 *
 * Prints FAIL lines and exits 1 on a mismatch.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>

#include <smb2/smb2.h>
#include <smb2/libsmb2.h>

static struct smb2_context *smb2;
static int failures;

#define FAIL(...) do { printf("FAIL "); printf(__VA_ARGS__); printf("\n"); failures++; } while (0)

static double now(void)
{
        struct timespec ts;
        clock_gettime(CLOCK_MONOTONIC, &ts);
        return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void fill(uint8_t *b, uint32_t n, uint32_t seed)
{
        uint32_t i;
        for (i = 0; i < n; i++) b[i] = (uint8_t)((i * 131u + seed * 7u) >> 3);
}

/* The handle API: open, pread until count or the end, close. */
static int classic_read(const char *path, uint64_t off, uint8_t *buf, uint32_t count,
                        uint64_t *size)
{
        struct smb2fh *fh = smb2_open(smb2, path, O_RDONLY);
        struct smb2_stat_64 st;
        uint32_t done = 0;
        int rc;

        if (!fh) {
                int nt = smb2_get_nterror(smb2);
                return nt ? -nterror_to_errno(nt) : -EIO;
        }
        if (smb2_fstat(smb2, fh, &st) == 0) *size = st.smb2_size;
        while (done < count) {
                uint32_t want = count - done;
                if (want > smb2_get_max_read_size(smb2)) want = smb2_get_max_read_size(smb2);
                rc = smb2_pread(smb2, fh, buf + done, want, off + done);
                if (rc < 0) { smb2_close(smb2, fh); return rc; }
                if (rc == 0) break;
                done += rc;
        }
        smb2_close(smb2, fh);
        return (int)done;
}

/* smb2_open_read() reads what smb2_read_file() read; its handle reads on
 * from there, as the handle API does, and seeks to the size of the file. */
static void or_one(const char *path, uint64_t size, uint64_t off, uint32_t count,
                   const uint8_t *want, int want_rc)
{
        uint8_t *c = malloc(count ? count : 1), next[64], next_want[64];
        struct smb2fh *fh = (struct smb2fh *)1;
        uint64_t so = 0, sn = 0;
        int rc, rn, rw;

        rc = smb2_open_read(smb2, path, SMB2_OPEN_SHARE_DELETE, off, c, count, &fh, &so);
        if (rc != want_rc || (rc > 0 && memcmp(c, want, rc)) ||
            (rc >= 0 && (so != size || fh == NULL)) || (rc < 0 && fh != NULL)) {
                FAIL("open_read %s @%" PRIu64 " +%u: rc=%d size=%" PRIu64 " fh=%p, "
                     "read_file rc=%d (%s)", path, off, count, rc, so, (void *)fh,
                     want_rc, rc < 0 ? smb2_get_error(smb2) : "");
                if (rc < 0) fh = NULL;
        }
        if (fh != NULL && rc >= 0) {
                rn = smb2_read(smb2, fh, next, sizeof next);
                rw = classic_read(path, off + rc, next_want, sizeof next_want, &sn);
                if (rn != rw || (rn > 0 && memcmp(next, next_want, rn)))
                        FAIL("open_read %s @%" PRIu64 " +%u: the handle read on rc=%d, "
                             "want %d", path, off, count, rn, rw);
                if (smb2_lseek(smb2, fh, 0, SEEK_END, NULL) != (int64_t)size)
                        FAIL("open_read %s: SEEK_END is not %" PRIu64, path, size);
                if (smb2_close(smb2, fh) < 0)
                        FAIL("open_read %s: close: %s", path, smb2_get_error(smb2));
        }
        free(c);
}

static void rf_one(const char *path, uint64_t size, uint64_t off, uint32_t count)
{
        uint8_t *a = malloc(count ? count : 1), *b = malloc(count ? count : 1);
        struct smb2_file_identity ia = {0}, io = {0};
        struct smb2fh *fh;
        uint64_t sa, sb = 0;
        int ra, rb;

        ra = smb2_read_file(smb2, path, off, a, count, &ia);
        sa = ia.end_of_file;
        if (ra == -E2BIG) {
                printf("  %s @%" PRIu64 " +%u: E2BIG (%s)\n", path, off, count, smb2_get_error(smb2));
                goto out;
        }
        rb = classic_read(path, off, b, count, &sb);
        if (ra != rb || (ra > 0 && memcmp(a, b, ra)) || (ra >= 0 && sa != size)) {
                FAIL("read_file %s @%" PRIu64 " +%u: rc=%d size=%" PRIu64
                     ", handle API rc=%d size=%" PRIu64 " (%s)", path, off, count, ra, sa, rb,
                     sb, ra < 0 ? smb2_get_error(smb2) : "");
        }
        or_one(path, size, off, count, a, ra);
        /* the same file as an open of its own tells */
        fh = smb2_open(smb2, path, O_RDONLY);
        if (fh != NULL && ra >= 0) {
                smb2_fh_identity(fh, &io);
                if (ia.disk_id != io.disk_id || ia.volume_id != io.volume_id ||
                    ia.last_write_time != io.last_write_time)
                        FAIL("read_file %s: disk id %" PRIx64 ", open %" PRIx64, path,
                             ia.disk_id, io.disk_id);
        }
        if (fh != NULL) smb2_close(smb2, fh);
 out:
        free(a);
        free(b);
}

static int cmd_rf(const char *dir)
{
        struct smb2dir *d = smb2_opendir(smb2, dir);
        struct smb2dirent *e;
        char path[1024];
        int n = 0;

        if (!d) { FAIL("opendir %s: %s", dir, smb2_get_error(smb2)); return 1; }
        while ((e = smb2_readdir(smb2, d))) {
                uint64_t sz = e->st.smb2_size;
                uint32_t max = smb2_get_max_read_size(smb2);
                if (e->st.smb2_type != SMB2_TYPE_FILE) continue;
                snprintf(path, sizeof path, "%s/%s", dir, e->name);
                rf_one(path, sz, 0, sz <= max ? (uint32_t)sz : max);
                rf_one(path, sz, 0, sz + 100 <= max ? (uint32_t)sz + 100 : max);
                rf_one(path, sz, sz / 2, 1000);
                rf_one(path, sz, sz, 100);
                rf_one(path, sz, sz + 4096, 100);
                rf_one(path, sz, 0, 0);
                n++;
        }
        smb2_closedir(smb2, d);
        printf("rf %s: %d files\n", dir, n);
        return 0;
}

static void wf_check(const char *path, const uint8_t *want, uint32_t n, uint64_t want_size)
{
        uint8_t *got = malloc(n + 1);
        uint64_t sz = 0;
        int rc = classic_read(path, 0, got, n, &sz);
        if (rc != (int)n || memcmp(got, want, n) || sz != want_size)
                FAIL("write_file %s: read back rc=%d size=%" PRIu64 ", expected %u size=%" PRIu64,
                     path, rc, sz, n, want_size);
        free(got);
}

static int cmd_wf(const char *dir)
{
        uint32_t sizes[] = {0, 1, 4095, 65536, 65537, 1048576, 0};
        uint32_t maxw = smb2_get_max_write_size(smb2);
        char path[1024];
        uint8_t *buf, *tmp;
        uint64_t sz;
        int i, rc;

        sizes[6] = maxw;
        buf = malloc(maxw + 1);
        tmp = malloc(maxw + 1);
        for (i = 0; i < 7; i++) {
                uint32_t n = sizes[i];
                snprintf(path, sizeof path, "%s/w%d.bin", dir, i);
                fill(buf, n, i + 1);
                sz = 12345;
                rc = smb2_write_file(smb2, path, SMB2_WRITE_FILE_TRUNCATE, 0, buf, n, &sz);
                if (rc == -E2BIG) {
                        printf("  %s +%u: E2BIG (%s)\n", path, n, smb2_get_error(smb2));
                        continue;
                }
                if (rc != (int)n || sz != n) {
                        FAIL("write_file %s +%u: rc=%d size=%" PRIu64 " %s", path, n, rc, sz,
                             rc < 0 ? smb2_get_error(smb2) : "");
                        continue;
                }
                wf_check(path, buf, n, n);
        }
        /* no flag: the tail stays; at an offset; truncate shrinks */
        snprintf(path, sizeof path, "%s/keep.bin", dir);
        fill(buf, 10000, 9);
        rc = smb2_write_file(smb2, path, SMB2_WRITE_FILE_TRUNCATE, 0, buf, 10000, &sz);
        if (rc != 10000) FAIL("keep: rc=%d", rc);
        fill(tmp, 100, 10);
        rc = smb2_write_file(smb2, path, 0, 0, tmp, 100, &sz);
        memcpy(buf, tmp, 100);
        if (rc != 100 || sz != 10000) FAIL("keep: overwrite rc=%d size=%" PRIu64, rc, sz);
        wf_check(path, buf, 10000, 10000);
        rc = smb2_write_file(smb2, path, 0, 12000, tmp, 100, &sz);
        if (rc != 100 || sz != 12100) FAIL("keep: at 12000 rc=%d size=%" PRIu64, rc, sz);
        rc = smb2_write_file(smb2, path, SMB2_WRITE_FILE_TRUNCATE, 0, tmp, 100, &sz);
        if (rc != 100 || sz != 100) FAIL("keep: truncate rc=%d size=%" PRIu64, rc, sz);
        wf_check(path, tmp, 100, 100);
        /* exclusive */
        rc = smb2_write_file(smb2, path, SMB2_WRITE_FILE_EXCLUSIVE, 0, tmp, 1, &sz);
        if (rc != -EEXIST) FAIL("exclusive on an existing file: rc=%d %s", rc, smb2_get_error(smb2));
        snprintf(path, sizeof path, "%s/excl.bin", dir);
        smb2_unlink(smb2, path);
        rc = smb2_write_file(smb2, path, SMB2_WRITE_FILE_EXCLUSIVE | SMB2_WRITE_FILE_SHARE_DELETE,
                             0, tmp, 7, &sz);
        if (rc != 7 || sz != 7) FAIL("exclusive, share delete: rc=%d size=%" PRIu64, rc, sz);
        wf_check(path, tmp, 7, 7);
        smb2_unlink(smb2, path);
        printf("wf %s: done\n", dir);
        free(buf);
        free(tmp);
        return 0;
}

static int cmd_err(const char *dir)
{
        uint32_t maxr = smb2_get_max_read_size(smb2), maxw = smb2_get_max_write_size(smb2);
        uint8_t *buf = malloc((maxr > maxw ? maxr : maxw) + 1);
        char path[1024];
        uint64_t sz;
        int rc;
        struct smb2fh *fh;

        snprintf(path, sizeof path, "%s/missing.bin", dir);
        rc = smb2_read_file(smb2, path, 0, buf, 10, NULL);
        printf("  read_file missing: rc=%d %s\n", rc, smb2_get_error(smb2));
        if (rc != -ENOENT) FAIL("read_file missing: rc=%d", rc);
        rc = smb2_read_file(smb2, dir, 0, buf, 10, NULL);
        fh = smb2_open(smb2, dir, O_RDONLY);
        printf("  read_file a directory: rc=%d %s (smb2_open: %s)\n", rc, smb2_get_error(smb2),
               fh ? "opens" : "fails");
        if (fh) smb2_close(smb2, fh);
        if (rc >= 0) FAIL("read_file a directory: rc=%d", rc);
        snprintf(path, sizeof path, "%s/s1", dir);
        rc = smb2_read_file(smb2, path, 0, buf, maxr + 1, NULL);
        if (rc != -E2BIG) FAIL("read_file max_read + 1: rc=%d", rc);
        rc = smb2_write_file(smb2, path, 0, 0, buf, maxw + 1, &sz);
        if (rc != -E2BIG) FAIL("write_file max_write + 1: rc=%d", rc);
        rc = smb2_write_file(smb2, path, 0x80, 0, buf, 1, &sz);
        if (rc != -EINVAL) FAIL("write_file unknown flag: rc=%d", rc);
        fh = (struct smb2fh *)1;
        rc = smb2_open_read(smb2, path, 0, 0, buf, maxr + 1, &fh, &sz);
        if (rc != -E2BIG || fh != NULL) FAIL("open_read max_read + 1: rc=%d", rc);
        rc = smb2_open_read(smb2, path, 0x2, 0, buf, 1, &fh, &sz);
        if (rc != -EINVAL || fh != NULL) FAIL("open_read unknown flag: rc=%d", rc);
        rc = smb2_open_read(smb2, path, 0, 0, buf, 1, NULL, &sz);
        if (rc != -EINVAL) FAIL("open_read no fh: rc=%d", rc);
        snprintf(path, sizeof path, "%s/missing.bin", dir);
        rc = smb2_open_read(smb2, path, 0, 0, buf, 10, &fh, &sz);
        if (rc != -ENOENT || fh != NULL) FAIL("open_read missing: rc=%d", rc);
        rc = smb2_open_read(smb2, dir, 0, 0, buf, 10, &fh, &sz);
        printf("  open_read a directory: rc=%d %s\n", rc, smb2_get_error(smb2));
        if (rc >= 0 || fh != NULL) FAIL("open_read a directory: rc=%d", rc);
        snprintf(path, sizeof path, "%s/lnk", dir);
        rc = smb2_open_read(smb2, path, 0, 0, buf, 10, &fh, &sz);
        printf("  open_read the link: rc=%d %s\n", rc, rc < 0 ? smb2_get_error(smb2) : "");
        if (rc < 0 && rc != -ENOLINK) FAIL("open_read the link: rc=%d", rc);
        if (fh) smb2_close(smb2, fh);
        rc = smb2_read_file(smb2, path, 0, buf, 10, NULL);
        printf("  read_file the link: rc=%d %s\n", rc, rc < 0 ? smb2_get_error(smb2) : "");
        if (rc < 0 && rc != -ENOLINK) FAIL("read_file the link: rc=%d", rc);
        printf("err %s: done\n", dir);
        free(buf);
        return 0;
}

static int cmd_list(const char *dir, const char *out)
{
        struct smb2dir *d = smb2_opendir(smb2, dir);
        struct smb2dirent *e;
        FILE *f;
        int n = 0;

        if (!d) { FAIL("opendir %s: %s", dir, smb2_get_error(smb2)); return 1; }
        f = fopen(out, "w");
        while ((e = smb2_readdir(smb2, d))) {
                if (!strcmp(e->name, ".") || !strcmp(e->name, "..")) continue;
                fprintf(f, "%s\t%" PRIu64 "\n", e->name,
                        e->st.smb2_type == SMB2_TYPE_DIRECTORY ? 0 : e->st.smb2_size);
                n++;
        }
        fclose(f);
        smb2_closedir(smb2, d);
        printf("list %s: %d entries\n", dir, n);
        return 0;
}

static void usage_report(const char *what, int n, double t0, struct rusage *r0)
{
        struct rusage r1;
        double t = now() - t0;
        getrusage(RUSAGE_SELF, &r1);
        printf("%s: %d in %.3fs, %.2f ms each, user %.3fs sys %.3fs, minflt %ld\n", what, n, t,
               1000 * t / n,
               (r1.ru_utime.tv_sec - r0->ru_utime.tv_sec) + (r1.ru_utime.tv_usec - r0->ru_utime.tv_usec) / 1e6,
               (r1.ru_stime.tv_sec - r0->ru_stime.tv_sec) + (r1.ru_stime.tv_usec - r0->ru_stime.tv_usec) / 1e6,
               r1.ru_minflt - r0->ru_minflt);
}

/* What smb2_fh_identity() says of a handle opened with each call. */
static struct smb2_file_identity id_of(const char *path, int how)
{
        struct smb2_file_identity id;
        struct smb2fh *fh = NULL;
        uint8_t b[8];

        memset(&id, 0, sizeof id);
        if (how == 0) fh = smb2_open(smb2, path, O_RDONLY);
        if (how == 1) fh = smb2_open2(smb2, path, O_WRONLY, SMB2_OPEN_SHARE_DELETE);
        if (how == 2) smb2_open_read(smb2, path, 0, 0, b, sizeof b, &fh, NULL);
        if (fh == NULL) {
                FAIL("id %s, open %d: %s", path, how, smb2_get_error(smb2));
                return id;
        }
        smb2_fh_identity(fh, &id);
        smb2_close(smb2, fh);
        return id;
}

static int cmd_id(const char *dir)
{
        struct smb2_file_identity first, id;
        char a[512], b[512];
        uint8_t data[3000];
        int how;

        snprintf(a, sizeof a, "%s/a", dir);
        snprintf(b, sizeof b, "%s/b", dir);
        smb2_unlink(smb2, a);
        smb2_unlink(smb2, b);
        fill(data, sizeof data, 1);
        if (smb2_write_file(smb2, a, SMB2_WRITE_FILE_TRUNCATE, 0, data, 1000, NULL) != 1000 ||
            smb2_write_file(smb2, b, SMB2_WRITE_FILE_TRUNCATE, 0, data, 1000, NULL) != 1000) {
                FAIL("id: write: %s", smb2_get_error(smb2));
                return 1;
        }
        first = id_of(a, 0);
        printf("disk id %016" PRIx64 " volume %016" PRIx64 " created %" PRIu64 " written %"
               PRIu64 " size %" PRIu64 "\n", first.disk_id, first.volume_id,
               first.creation_time, first.last_write_time, first.end_of_file);
        if (first.disk_id == 0) FAIL("id: the server gave none");
        if (first.end_of_file != 1000) FAIL("id: size %" PRIu64, first.end_of_file);
        if (first.last_write_time == 0) FAIL("id: no time");
        for (how = 1; how < 3; how++) {
                id = id_of(a, how);
                if (id.disk_id != first.disk_id || id.volume_id != first.volume_id)
                        FAIL("id: open %d gives another one", how);
        }
        /* grown: the same file */
        smb2_write_file(smb2, a, 0, 1000, data, 2000, NULL);
        id = id_of(a, 2);
        if (id.disk_id != first.disk_id || id.end_of_file != 3000)
                FAIL("id: a file that grew is another one");
        /* replaced: another one, while the old file is still there */
        if (smb2_rename2(smb2, b, a, SMB2_RENAME_REPLACE_IF_EXISTS) < 0)
                FAIL("id: rename: %s", smb2_get_error(smb2));
        id = id_of(a, 0);
        if (id.disk_id == first.disk_id) FAIL("id: a replaced file is the same one");
        smb2_unlink(smb2, a);
        return failures != 0;
}

int main(int argc, char **argv)
{
        const char *cmd;
        int rc = 0;

        setvbuf(stdout, NULL, _IOLBF, 0);
        if (argc < 7) { fprintf(stderr, "usage: see the header of compound_test.c\n"); return 2; }
        smb2 = smb2_init_context();
        smb2_set_user(smb2, getenv("SMB_USER") ? getenv("SMB_USER") : "testuser");
        smb2_set_password(smb2, getenv("SMB_PASS") ? getenv("SMB_PASS") : "testpass");
        smb2_set_timeout(smb2, 30);
        smb2_set_version(smb2, (enum smb2_negotiate_version)strtol(argv[3], NULL, 0));
        if (atoi(argv[4])) smb2_set_sign(smb2, 1);
        if (atoi(argv[5])) smb2_set_seal(smb2, 1);
        if (smb2_connect_share(smb2, argv[1], argv[2], NULL) < 0) {
                printf("FAIL connect: %s\n", smb2_get_error(smb2));
                return 1;
        }
        cmd = argv[6];
        if (!strcmp(cmd, "list") && argc > 8) rc = cmd_list(argv[7], argv[8]);
        else if (!strcmp(cmd, "rf") && argc > 7) rc = cmd_rf(argv[7]);
        else if (!strcmp(cmd, "wf") && argc > 7) rc = cmd_wf(argv[7]);
        else if (!strcmp(cmd, "err") && argc > 7) rc = cmd_err(argv[7]);
        else if (!strcmp(cmd, "id") && argc > 7) rc = cmd_id(argv[7]);
        else if (!strcmp(cmd, "or") && argc > 7) {
                uint8_t b[1000];
                struct smb2fh *fh = NULL;

                rc = smb2_open_read(smb2, argv[7], 0, 0, b, sizeof b, &fh, NULL) < 0;
                if (rc) FAIL("open_read %s: %s", argv[7], smb2_get_error(smb2));
                if (fh) smb2_close(smb2, fh);
        }
        else if (!strcmp(cmd, "time_rf") && argc > 8) {
                int n = atoi(argv[7]), i;
                uint8_t buf[4096];
                uint64_t sz;
                struct rusage r0;
                double t0;
                getrusage(RUSAGE_SELF, &r0); t0 = now();
                for (i = 0; i < n; i++)
                        if (smb2_read_file(smb2, argv[8], 0, buf, sizeof buf, NULL) < 0) FAIL("read_file");
                usage_report("read_file", n, t0, &r0);
                getrusage(RUSAGE_SELF, &r0); t0 = now();
                for (i = 0; i < n; i++)
                        if (classic_read(argv[8], 0, buf, sizeof buf, &sz) < 0) FAIL("open+pread");
                usage_report("open+fstat+pread+close", n, t0, &r0);
        } else if (!strcmp(cmd, "time_ls") && argc > 8) {
                int n = atoi(argv[7]), i;
                struct rusage r0;
                double t0;
                getrusage(RUSAGE_SELF, &r0); t0 = now();
                for (i = 0; i < n; i++) {
                        struct smb2dir *d = smb2_opendir(smb2, argv[8]);
                        if (!d) { FAIL("opendir: %s", smb2_get_error(smb2)); break; }
                        smb2_closedir(smb2, d);
                }
                usage_report("opendir", n, t0, &r0);
        } else if (!strcmp(cmd, "time_wr") && argc > 8) {
                uint64_t total = (uint64_t)atoi(argv[7]) << 20, off = 0;
                uint32_t chunk = smb2_get_max_write_size(smb2);
                uint8_t *buf = malloc(chunk);
                struct smb2fh *fh = smb2_open(smb2, argv[8], O_WRONLY | O_CREAT | O_TRUNC);
                struct rusage r0;
                double t0;
                if (!fh) { FAIL("open: %s", smb2_get_error(smb2)); return 1; }
                fill(buf, chunk, 3);
                getrusage(RUSAGE_SELF, &r0); t0 = now();
                while (off < total) {
                        int n = smb2_pwrite(smb2, fh, buf, chunk, off);
                        if (n <= 0) { FAIL("pwrite: %s", smb2_get_error(smb2)); break; }
                        off += n;
                }
                usage_report("pwrite MiB", (int)(off >> 20), t0, &r0);
                smb2_close(smb2, fh);
                free(buf);
        } else {
                fprintf(stderr, "unknown command %s\n", cmd);
                rc = 2;
        }
        smb2_disconnect_share(smb2);
        smb2_destroy_context(smb2);
        return rc ? rc : (failures ? 1 : 0);
}
