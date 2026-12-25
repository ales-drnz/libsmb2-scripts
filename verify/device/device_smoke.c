/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * device_smoke <library> <release> [<host[:port]> <share>]
 *
 * Runs a release library on the device or emulator it was built for, where
 * no Dart runs: what dart_smb2 does first, then, given a server, what it
 * does with one.
 *
 *   1. dlopen(RTLD_NOW | RTLD_LOCAL), as dart_smb2 loads it, and every
 *      function below resolved from it;
 *   2. smb2_scripts_release() is <release>;
 *   3. a context is created and destroyed (the platform's CSPRNG and login
 *      name).
 *
 * With <host> and <share> (user testuser, password testpass, or SMB_USER
 * and SMB_PASS), for SMB 3.1.1 signed and then sealed (AES-GCM):
 *
 *   4. connect; a directory created, opened with SMB2_O_DIRECTORY as
 *      dart_smb2 opens one, and listed;
 *   5. 1 MiB written with pwrite in max_write pieces, read back with pread
 *      and compared; read again with smb2_read_file (the compound);
 *   6. the file and the directory removed, the share disconnected.
 *
 * Prints SMB2_DEVICE PASS on success; FAIL lines and exit 1 otherwise. The
 * functions are taken with dlsym, so the binary links against libc and
 * libdl only; it compiles against the patched tree's headers
 * (./build sources), so the structures are the library's own.
 */
#include <dlfcn.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <smb2/smb2.h>
#include <smb2/libsmb2.h>

static int failures;
#define FAIL(...) do { printf("FAIL "); printf(__VA_ARGS__); printf("\n"); failures++; } while (0)

static void *lib;
static void *sym(const char *name)
{
        void *p = dlsym(lib, name);
        if (!p) {
                printf("FAIL dlsym %s: %s\n", name, dlerror());
                exit(1);
        }
        return p;
}

/* Each function as libsmb2.h declares it, taken with dlsym. */
static __typeof__(smb2_scripts_release) *p_release;
static __typeof__(smb2_init_context) *p_init;
static __typeof__(smb2_destroy_context) *p_destroy;
static __typeof__(smb2_set_user) *p_set_user;
static __typeof__(smb2_set_password) *p_set_password;
static __typeof__(smb2_set_version) *p_set_version;
static __typeof__(smb2_set_sign) *p_set_sign;
static __typeof__(smb2_set_seal) *p_set_seal;
static __typeof__(smb2_set_timeout) *p_set_timeout;
static __typeof__(smb2_connect_share) *p_connect_share;
static __typeof__(smb2_disconnect_share) *p_disconnect_share;
static __typeof__(smb2_get_error) *p_get_error;
static __typeof__(smb2_get_max_write_size) *p_max_write;
static __typeof__(smb2_mkdir) *p_mkdir;
static __typeof__(smb2_rmdir) *p_rmdir;
static __typeof__(smb2_unlink) *p_unlink;
static __typeof__(smb2_open) *p_open;
static __typeof__(smb2_close) *p_close;
static __typeof__(smb2_pwrite) *p_pwrite;
static __typeof__(smb2_pread) *p_pread;
static __typeof__(smb2_opendir) *p_opendir;
static __typeof__(smb2_readdir) *p_readdir;
static __typeof__(smb2_closedir) *p_closedir;
static __typeof__(smb2_read_file) *p_read_file;

static void resolve(void)
{
        p_release = sym("smb2_scripts_release");
        p_init = sym("smb2_init_context");
        p_destroy = sym("smb2_destroy_context");
        p_set_user = sym("smb2_set_user");
        p_set_password = sym("smb2_set_password");
        p_set_version = sym("smb2_set_version");
        p_set_sign = sym("smb2_set_sign");
        p_set_seal = sym("smb2_set_seal");
        p_set_timeout = sym("smb2_set_timeout");
        p_connect_share = sym("smb2_connect_share");
        p_disconnect_share = sym("smb2_disconnect_share");
        p_get_error = sym("smb2_get_error");
        p_max_write = sym("smb2_get_max_write_size");
        p_mkdir = sym("smb2_mkdir");
        p_rmdir = sym("smb2_rmdir");
        p_unlink = sym("smb2_unlink");
        p_open = sym("smb2_open");
        p_close = sym("smb2_close");
        p_pwrite = sym("smb2_pwrite");
        p_pread = sym("smb2_pread");
        p_opendir = sym("smb2_opendir");
        p_readdir = sym("smb2_readdir");
        p_closedir = sym("smb2_closedir");
        p_read_file = sym("smb2_read_file");
}

#define SIZE (1024 * 1024)

static void fill(uint8_t *b, uint32_t n, uint32_t seed)
{
        uint32_t i;
        for (i = 0; i < n; i++) b[i] = (uint8_t)((i * 131u + seed * 7u) >> 3);
}

/* One session: connect with the given protection, and the round above. */
static void session(const char *host, const char *share, int seal, const char *dir)
{
        const char *mode = seal ? "sealed" : "signed";
        int failures_before = failures;
        struct smb2_context *smb2 = p_init();
        uint8_t *want = malloc(SIZE), *got = malloc(SIZE);
        char file[256];
        struct smb2fh *fh;
        struct smb2dir *d;
        struct smb2dirent *e;
        uint32_t off, chunk;
        uint64_t size = 0;
        struct smb2_file_identity id = {0};
        int found = 0, n;

        if (!smb2 || !want || !got) { FAIL("%s: out of memory", mode); exit(1); }
        p_set_user(smb2, getenv("SMB_USER") ? getenv("SMB_USER") : "testuser");
        p_set_password(smb2, getenv("SMB_PASS") ? getenv("SMB_PASS") : "testpass");
        p_set_version(smb2, SMB2_VERSION_0311);
        p_set_timeout(smb2, 30);
        p_set_sign(smb2, 1);
        if (seal) p_set_seal(smb2, 1);
        if (p_connect_share(smb2, host, share, NULL) < 0) {
                FAIL("%s: connect %s/%s: %s", mode, host, share, p_get_error(smb2));
                goto out;
        }

        if (p_mkdir(smb2, dir) < 0) FAIL("%s: mkdir %s: %s", mode, dir, p_get_error(smb2));
        fh = p_open(smb2, dir, SMB2_O_DIRECTORY);
        if (!fh) FAIL("%s: open %s as a directory: %s", mode, dir, p_get_error(smb2));
        else p_close(smb2, fh);

        snprintf(file, sizeof(file), "%s\\data.bin", dir);
        fill(want, SIZE, (uint32_t)seal + 1);
        fh = p_open(smb2, file, O_WRONLY | O_CREAT | O_TRUNC);
        if (!fh) { FAIL("%s: create %s: %s", mode, file, p_get_error(smb2)); goto cleanup; }
        chunk = p_max_write(smb2);
        if (chunk == 0 || chunk > SIZE) chunk = SIZE;
        for (off = 0; off < SIZE; off += (uint32_t)n) {
                uint32_t len = SIZE - off < chunk ? SIZE - off : chunk;
                n = p_pwrite(smb2, fh, want + off, len, off);
                if (n <= 0) { FAIL("%s: pwrite at %u: %s", mode, off, p_get_error(smb2)); break; }
        }
        p_close(smb2, fh);

        fh = p_open(smb2, file, O_RDONLY);
        if (!fh) { FAIL("%s: open %s: %s", mode, file, p_get_error(smb2)); goto cleanup; }
        memset(got, 0, SIZE);
        for (off = 0; off < SIZE; off += (uint32_t)n) {
                n = p_pread(smb2, fh, got + off, SIZE - off, off);
                if (n <= 0) { FAIL("%s: pread at %u: %s", mode, off, p_get_error(smb2)); break; }
        }
        p_close(smb2, fh);
        if (memcmp(want, got, SIZE)) FAIL("%s: pread gave other bytes than pwrite wrote", mode);

        memset(got, 0, SIZE);
        n = p_read_file(smb2, file, 0, got, 65536, &id);
        size = id.end_of_file;
        if (n != 65536 || size != SIZE || memcmp(want, got, 65536))
                FAIL("%s: read_file gave %d bytes of a %llu-byte file", mode, n,
                     (unsigned long long)size);

        d = p_opendir(smb2, dir);
        if (!d) {
                FAIL("%s: opendir %s: %s", mode, dir, p_get_error(smb2));
        } else {
                while ((e = p_readdir(smb2, d)))
                        if (!strcmp(e->name, "data.bin") && e->st.smb2_size == SIZE) found = 1;
                p_closedir(smb2, d);
                if (!found) FAIL("%s: data.bin of %d bytes not listed", mode, SIZE);
        }

cleanup:
        if (p_unlink(smb2, file) < 0) FAIL("%s: unlink: %s", mode, p_get_error(smb2));
        if (p_rmdir(smb2, dir) < 0) FAIL("%s: rmdir: %s", mode, p_get_error(smb2));
        p_disconnect_share(smb2);
        if (failures == failures_before) printf("OK   %s SMB 3.1.1: 1 MiB written, read back and listed\n", mode);
out:
        p_destroy(smb2);
        free(want);
        free(got);
}

int main(int argc, char **argv)
{
        struct smb2_context *smb2;
        char dir[64];

        if (argc != 3 && argc != 5) {
                fprintf(stderr, "usage: %s <library> <release> [<host[:port]> <share>]\n", argv[0]);
                return 2;
        }
        lib = dlopen(argv[1], RTLD_NOW | RTLD_LOCAL);
        if (!lib) { printf("FAIL dlopen: %s\n", dlerror()); return 1; }
        resolve();
        if (strcmp(p_release(), argv[2])) {
                printf("FAIL smb2_scripts_release() is %s, not %s\n", p_release(), argv[2]);
                return 1;
        }
        smb2 = p_init();
        if (!smb2) { printf("FAIL smb2_init_context\n"); return 1; }
        p_destroy(smb2);
        printf("OK   loaded, release %s, context created\n", argv[2]);

        if (argc == 5) {
                snprintf(dir, sizeof(dir), "device_smoke_%ld_%d", (long)time(NULL), (int)getpid());
                session(argv[3], argv[4], 0, dir);
                session(argv[3], argv[4], 1, dir);
        }
        if (failures) return 1;
        printf("SMB2_DEVICE PASS\n");
        return 0;
}
