/*
 * Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
 * All rights reserved.
 * Use of this source code is governed by BSD 3-Clause license that can be
 * found in the LICENSE file.
 *
 * Static libsmb2 config header — installed as include/config.h by
 * prepare_libsmb2_sources() in place of upstream's CMake ConfigureChecks.
 * One header, per-platform #ifdef sections; every toolchain we target is
 * known, so nothing needs to be probed at configure time.
 *
 * The HAVE_ARC4RANDOM_BUF / HAVE_GETRANDOM / HAVE_DEV_URANDOM defines feed
 * smb2_random_bytes() (lib/init.c) — the CSPRNG used for the client
 * challenge, preauth salt and per-pdu nonces. Windows uses BCryptGenRandom
 * without a define. With no source, smb2_init_context() fails.
 */
#ifndef _LIBSMB2_CONFIG_H_
#define _LIBSMB2_CONFIG_H_
/* #undef HAVE_LIBKRB5 */
/* #undef HAVE_GSSAPI_GSSAPI_H */
/* #undef HAVE_DCERPC_FULL */          /* full DCE/RPC stays in libdcerpc */
#define PACKAGE "libsmb2"
/* configure.ac of the pinned commit says 7.0.0 (git describe: 7.0.0-53). */
#define PACKAGE_VERSION "7.0.0"
#define VERSION "7.0.0"
/*
 * Signing and sealing through OpenSSL 3's libcrypto, on every platform:
 * AES-128-GCM and AES-256-GCM on SMB 3.1.1, AES-128-CCM, AES-CMAC and
 * HMAC-SHA256. Each build script builds the pinned libcrypto
 * (OPENSSL_VERSION in _versions.sh) and links it statically.
 */
#define HAVE_OPENSSL 1
#if defined(__APPLE__)
/* AES through CommonCrypto (lib/aes_apple.c) instead of the reference C
 * implementation; upstream gates it on this check since 2026-08. */
#define HAVE_COMMONCRYPTO_COMMONCRYPTOR_H 1
#define HAVE_ARPA_INET_H 1
#define HAVE_ARC4RANDOM_BUF 1
#define HAVE_DLFCN_H 1
#define HAVE_FCNTL_H 1
#define HAVE_INTTYPES_H 1
#define HAVE_NETDB_H 1
#define HAVE_NETINET_IN_H 1
#define HAVE_NETINET_TCP_H 1
#define HAVE_POLL_H 1
#define HAVE_SOCKADDR_LEN 1
#define HAVE_SOCKADDR_STORAGE 1
#define HAVE_LINGER 1
#define HAVE_STDINT_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_STRINGS_H 1
#define HAVE_SYS_IOCTL_H 1
#define HAVE_SYS_POLL_H 1
#define HAVE_SYS_SOCKET_H 1
#define HAVE_SYS_STAT_H 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_SYS_UIO_H 1
#define HAVE_SYS_TIME_H 1
#define HAVE_SYS_UNISTD_H 1
#define HAVE_SYS_ERRNO_H 1
#define HAVE_TIME_H 1
#define HAVE_UNISTD_H 1
#define HAVE_ERRNO_H 1
#define STDC_HEADERS 1
#elif defined(__ANDROID__)
#define HAVE_ARPA_INET_H 1
/* bionic has arc4random_buf since API 21 — safely below our minSdk. */
#define HAVE_ARC4RANDOM_BUF 1
#define HAVE_FCNTL_H 1
#define HAVE_INTTYPES_H 1
#define HAVE_NETDB_H 1
#define HAVE_NETINET_IN_H 1
#define HAVE_NETINET_TCP_H 1
#define HAVE_POLL_H 1
#define HAVE_SOCKADDR_STORAGE 1
#define HAVE_LINGER 1
#define HAVE_STDINT_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_STRINGS_H 1
#define HAVE_SYS_IOCTL_H 1
#define HAVE_SYS_SOCKET_H 1
#define HAVE_SYS_STAT_H 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_SYS_UIO_H 1
#define HAVE_TIME_H 1
#define HAVE_UNISTD_H 1
#define HAVE_ERRNO_H 1
#define STDC_HEADERS 1
#elif defined(_WIN32)
#define HAVE_STDINT_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_FCNTL_H 1
#define HAVE_TIME_H 1
#define HAVE_ERRNO_H 1
#define HAVE_INTTYPES_H 1
#define STDC_HEADERS 1
/*
 * POSIX functions the Windows CRT does not provide. lib/compat.c ships
 * an implementation behind this NEED_* switch; without it lib/init.c
 * fails to link with an undefined getlogin_r.
 */
#define NEED_GETLOGIN_R 1
/*
 * The UCRT has no O_DIRECTORY, and without it smb2_open() asks for a
 * non-directory on every open, so a directory cannot be opened as a handle
 * by a caller that passes O_DIRECTORY. Any bit the UCRT's _O_* flags leave
 * free will do. dart_smb2 itself passes SMB2_O_DIRECTORY, which libsmb2
 * reads on every platform.
 */
#define O_DIRECTORY 0x00200000
#elif defined(__OHOS__)
/*
 * OpenHarmony and HarmonyOS: the OHOS clang of the native SDK defines
 * __OHOS__, and the sysroot is musl. getrandom() and <sys/random.h> are in
 * the libc of API 12, the floor build_libsmb2_ohos.sh holds the imports to.
 */
#define HAVE_ARPA_INET_H 1
#define HAVE_FCNTL_H 1
#define HAVE_GETRANDOM 1
#define HAVE_SYS_RANDOM_H 1
#define HAVE_DEV_URANDOM 1
#define HAVE_INTTYPES_H 1
#define HAVE_NETDB_H 1
#define HAVE_NETINET_IN_H 1
#define HAVE_NETINET_TCP_H 1
#define HAVE_POLL_H 1
#define HAVE_SOCKADDR_STORAGE 1
#define HAVE_LINGER 1
#define HAVE_STDINT_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_STRINGS_H 1
#define HAVE_SYS_IOCTL_H 1
#define HAVE_SYS_POLL_H 1
#define HAVE_SYS_SOCKET_H 1
#define HAVE_SYS_STAT_H 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_SYS_UIO_H 1
#define HAVE_SYS_TIME_H 1
#define HAVE_TIME_H 1
#define HAVE_UNISTD_H 1
#define HAVE_ERRNO_H 1
#define STDC_HEADERS 1
#else /* Linux (glibc — both docker cross toolchains) */
#define HAVE_ARPA_INET_H 1
#define HAVE_DLFCN_H 1
#define HAVE_FCNTL_H 1
/* glibc >= 2.25 in both docker cross toolchains. */
#define HAVE_GETRANDOM 1
#define HAVE_SYS_RANDOM_H 1
#define HAVE_DEV_URANDOM 1
#define HAVE_INTTYPES_H 1
#define HAVE_NETDB_H 1
#define HAVE_NETINET_IN_H 1
#define HAVE_NETINET_TCP_H 1
#define HAVE_POLL_H 1
#define HAVE_SOCKADDR_STORAGE 1
#define HAVE_LINGER 1
#define HAVE_STDINT_H 1
#define HAVE_STDIO_H 1
#define HAVE_STDLIB_H 1
#define HAVE_STRING_H 1
#define HAVE_STRINGS_H 1
#define HAVE_SYS_IOCTL_H 1
#define HAVE_SYS_POLL_H 1
#define HAVE_SYS_SOCKET_H 1
#define HAVE_SYS_STAT_H 1
#define HAVE_SYS_TYPES_H 1
#define HAVE_SYS_UIO_H 1
#define HAVE_SYS_TIME_H 1
#define HAVE_TIME_H 1
#define HAVE_UNISTD_H 1
#define HAVE_ERRNO_H 1
#define STDC_HEADERS 1
#endif
#ifndef _U_
#define _U_
#endif
#endif
