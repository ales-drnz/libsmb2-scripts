## [0.7.9] - 30-12-2026

**Changed**
- The libraries are built from upstream master 0c773fc, which now has six of the patches and most of a seventh.
- `smb2_rename2()` fails with `-EINVAL` on a flag it does not know.
- The session given to `smb2_set_previous_session_id()` is replaced by the next connection alone, not by every one after it.

**Fixed**
- A request other than a read or a write that the server ends with `END_OF_FILE` fails with `-EIO`, instead of being reported as made.
- An interrupted `smb2_read_file()`, `smb2_stat()` or `smb2_opendir()` no longer leaves its file or directory open on Windows until the connection ends.
- An interrupted listing closes its directory at once, without waiting for the server to answer the query.
- A listing whose query is refused, malformed or timed out closes its directory on the server.
- A request cancelled when only a part of it was sent ends the connection, instead of leaving it out of step with the server.

## [0.7.8] - 28-12-2026

**Added**
- `smb2_batch()` with `SMB2_BATCH_COPIED` gives the bytes of each file it copied.

**Changed**
- A directory listing of 100 entries or more uses about a third less CPU in `dart_smb2`.
- The `change_events` callback can again be called for a socket that is closed, as in upstream.

**Fixed**
- A connection that asks for encryption fails with `-EACCES` when the server offers none, instead of being lost at the first request.
- `smb2_batch()` reports a copy that the server ends with `END_OF_FILE` as failed, not as made.

## [0.7.7] - 27-12-2026

**Added**
- `smb2_write_file2()` also sets the last-modified time of the file it writes, in the same round trip.
- `smb2_release_buffer()` frees a buffer from the finalizer of a Dart list that has gone to another isolate.

**Changed**
- The libraries are built from upstream master 0419ccc, which now has three of the patches.
- The Android libraries are a quarter to a third smaller, and those for Linux, Windows, HarmonyOS and Tizen a fifth to a quarter.
- A large read wakes the program some 30 times for each MB instead of 700, except on Windows.
- A large sealed read with AES-GCM is decrypted in the buffer of its caller, without a copy.

**Fixed**
- A request times out even when the server keeps sending interim replies, oplock breaks or replies to nothing it was asked, and never the answer.
- The times of a file can be after 19 January 2038 on 32-bit ARM too, where `tv_sec` of `struct smb2_timeval` now has 64 bits.
- Listing the shares and copying on the server no longer leak memory when the server answers with an unexpected status.

## [0.7.6] - 25-12-2026

**Added**
- `smb2_fh_identity()` tells which file an open handle is on: its id on the server's disk, its times and its size, all from the reply to the open.

**Changed**
- `smb2_read_file()` gives the same facts of the file it read, in place of its size alone.

**Fixed**
- On Windows, a large upload no longer loses its connection when the server is slow to take the data.
- `smb2_service()` returns while a fast server keeps the socket full, so other calls no longer wait for every read in flight.
- Replies that came before a connection was reset are read, not lost.

## [0.7.5] - 24-12-2026

**Added**
- `smb2_set_strict_timeout()` keeps a fixed deadline for the requests that need one.
- Before a release, each library is compared with the last published one on its own system, and `./build compare` does it for the library of your computer.
- `./build samba`, `./build hostile` and `./build check-patches` run the tests on the patched sources.

**Changed**
- The menu has five tabs, shows the step each build has reached, and lists the results of Verify and Compare library by library.
- An image that does not build stops only the builds that need it.

**Fixed**
- A request no longer times out while its data is still moving.
- A connect to a server with several addresses tries them all.
- Connecting again on the same context after a failure no longer writes past the end of an array.
- A file or directory that the server opens after the request has timed out is closed.
- An interrupted batch copy closes every file it had asked to open.
- A batch cut short by the connection reports that error, not one of an earlier request.
- Batch copies and signed reads of 0 bytes work on ksmbd.
- A file too long to be written in one round trip fails with `-E2BIG` before anything is sent, where Windows dropped the connection.
- A server that closes the connection while a request is sent no longer raises `SIGPIPE` on Linux, Android and Apple systems.
- A connect that cannot compute the signature of its session closes the connection.
- `stat`, `fstat`, `statvfs` and `readlink` no longer leak memory when the server answers with an error or with a reply that cannot be decoded.
- An open with a lease, or a logon, that runs out of memory fails instead of crashing.
- The `change_events` callback is no longer called for a closed socket.

## [0.7.4] - 24-12-2026

### All platforms
**Changed**
- The libraries are built from upstream master 994bc15 (libsmb2-7.0.0-131).

**Fixed**
- `patch_remove_disposition.py`: `smb2_unlink()` is sent a second time only when the server denies the open; when it denied the deletion itself, the second one could succeed and leave the file there.

**Removed**
- `patch_echo_sessionless.py` (sahlberg/libsmb2#571), which upstream merged.

### Checks
**Fixed**
- The hostile server sweep fails on every outcome that is not the expected one: a client that reached no case at all passed.
- `run_cases.py` counts the errors of `smb2_unlink()`, and the cases without a reply of their own as reached.
- `credit_check.sh` fails when it cannot check, reads `closes` followed by a URL, and asks for no credit for bots.

## [0.7.3] - 23-12-2026

### All platforms
**Changed**
- The libraries are built from upstream master cd6862a (libsmb2-7.0.0-129): a failed share enumeration records its status, and an anonymous session is opened only without a user name or with `SMB2_SEC_NONE`.
- `patch_guest_tree_connect.py` is now `patch_guest_after_password.py`: a logon with a password that the server makes guest or null is refused; the unsigned TREE_CONNECT of such a session is upstream's.
- `patch_remove_disposition.py` is only what `smb2_unlink()` needs to refuse a directory on ksmbd.

**Removed**
- `patch_directory_share_delete.py`, `patch_share_enum_empty.py`, `patch_windows_sockets.py` (sahlberg/libsmb2#569), `patch_truncate_non_directory.py` and `patch_unlink_mkdir_status.py` (sahlberg/libsmb2#570), which upstream merged; `libsmb2.h` no longer defines `WIN32_LEAN_AND_MEAN` on Windows.

## [0.7.2] - 23-12-2026

### Contributions
- [@kingwill101](https://github.com/kingwill101): found that the macOS library had no room in its header for a long install name, and proposed `-headerpad_max_install_names` ([dart_smb2#7](https://github.com/ales-drnz/dart_smb2/issues/7)).

### macOS, iOS and tvOS
**Fixed**
- The libraries are linked with `-headerpad_max_install_names`: `flutter test` on macOS writes the library's absolute path into its header, and `install_name_tool` failed when the project's path was long (ales-drnz/dart_smb2#7).

**Added**
- `verify_binaries.sh` checks that every Apple slice has at least 1024 bytes free in its header.

## [0.7.1] - 22-12-2026

### All platforms
**Changed**
- The libraries are built with OpenSSL 3.5.10 instead of 3.5.9.

**Fixed**
- `patch_utimes.py`: the three requests of `smb2_utimes()` share one state that is freed when the last of them completes. A line that stalled in the middle of the reply had the timeout free it under the request being read.
- `patch_echo_sessionless.py`: a reply to an ECHO that has timed out no longer closes an encrypted connection; only `smb2_echo_async()` sends outside the session, not a raw `smb2_cmd_echo_async()`, whose compound would go out in the clear with it; an interim reply in the clear is refused; and libsmb2's own server answers an ECHO that has no session.
- `patch_remove_disposition.py`: `smb2_rmdir()` and `smb2_unlink()` work in passthrough mode too.

**Added**
- `verify/hostile`: a `smb2_utimes()` whose reply stops halfway.

## [0.7.0] - 22-12-2026

### All platforms
**Changed**
- The libraries are built from upstream master e6b47fe (libsmb2-7.0.0-94): the NTLMv2 timestamp is taken from the server's challenge, so a server whose clock is off no longer refuses the session; SHA-256 runs over whole blocks; `SMB2_MAX_VECTORS` can be set by the build and is 32 by default; every disconnect closes the context and clears its credits; oplock and lease break notifications are accepted on signed and encrypted sessions; a rename acts on a symlink, not on what it points to.
- `patch_wait_abort.py` is only the interruption of a sync call: an interrupted call closes the handles it opened (on the tree they were opened on, a change notify and a share enumeration included), frees the reply data of its orphans, sends one CLOSE each, and leaves no orphan to a new connection.
- A sync call whose wait fails keeps the result of a call that already finished, and `smb2_connect_share()` and `smb2_disconnect_share()` start from cleared sync data, so a disconnect waits for its reply. Both are upstream's now.

**Removed**
- `patch_reply_stall_timeout.py` (sahlberg/libsmb2#566), `patch_cancel_message_id.py` (sahlberg/libsmb2#567) and the failed-wait part of `patch_wait_abort.py` (sahlberg/libsmb2#568), which upstream merged.

**Added**
- `patch_tcp_keepalive.py`: the client's socket has TCP keepalive, the first probe after 60 seconds without traffic, then every 10 seconds, the connection given up after 3; a peer gone without a FIN is found in about 90 seconds.
- `patch_batch.py`: `smb2_batch()` keeps many removals, new directories or server-side copies of files up to 16 MiB in flight on one connection, each with its own result.
- `patch_file_compound.py`: `SMB2_WRITE_FILE_WHOLE` writes a new file that nobody else opens before it is complete, and removes it when its WRITE fails or is short, or its CLOSE fails.
- `patch_previous_session.py`: `smb2_set_previous_session_id()` makes a new connection close the session of the one that dropped, with the files it had open.
- `patch_share_enum_empty.py`: a share enumeration whose first reply is empty no longer does arithmetic on a null pointer, undefined behaviour that UBSan of clang 18 reports.
- `verify/samba/batch_test.c` checks the batches, the whole-file writes and the previous session against Samba on every dialect.
- `verify/hostile`: interrupt cases for an allocation that fails while a call is interrupted, and for orphan replies with a warning status; the cases of batches and of whole writes against broken, refused, late and missing replies.

## [0.6.1] - 20-12-2026

### Windows
**Changed**
- `build_libsmb2_windows.sh` builds the arm64 libcrypto with OpenSSL's aarch64 assembly, through the `mingwarm64` target of `openssl-mingw-arm64.conf`.
- The arm64 assembly puts its constants in a read-only `.rdata` section, as OpenSSL's master does since openssl/openssl#33877.

### All platforms
**Changed**
- The libraries are `libsmb2-r19`, on the same upstream commit as r18.
- `patch_opendir_compound.py` sends the CLOSE in the listing's compound, after the CREATE and two QUERY_DIRECTORY: a small directory takes one round trip.
- `verify/symbols.txt` lists `smb2_set_interrupt_fd` and `smb2_open_read`, which `dart_smb2` 0.6.1 binds, and `verify/exports.txt` the three functions the patches add, `smb2_open_read_async` included.

**Added**
- `patch_wait_abort.py`: `smb2_set_interrupt_fd` lets a token on a descriptor end the sync call in progress, its requests left to complete as orphans.
- `patch_file_compound.py`: `smb2_open_read` opens a file and reads its first part in one compound, and leaves the handle open for the rest.
- `verify/samba/interrupt_test.c` interrupts every sync call on every dialect, at once and in the middle of a reply, also with a CLOSE of an earlier call still in flight, and checks nothing stays open.
- `verify/samba/slow_proxy.py` delays the replies and logs the frames, and `run_samba.sh` checks the round trips of a listing and of `smb2_open_read`.
- `verify/hostile`: the cases of a listing whose CLOSE or second CREATE fails, and of `smb2_open_read` against broken, short and reordered replies.
- `verify/hostile`: `read_short_first`, a first READ that returns fewer bytes than the file has there, as a server may.

## [0.6.0] - 15-12-2026

### OHOS
**Added**
- `build_libsmb2_ohos.sh` builds arm64-v8a and x86_64 with the OpenHarmony 7.0 SDK, pinned by SHA-256 in `scripts/ohos/ohos_sdk.sh`.
- The libraries depend on musl's `libc.so` alone, import nothing the libc of API 12 lacks, and align their segments to 16 KB.
- `config.h` has an `__OHOS__` section with the Linux features that the musl of the OpenHarmony SDK provides.
- The `ohos-emulator` job runs `device_smoke` on the Oniro emulator, x86_64 with KVM and arm64-v8a under TCG.

### Tizen
**Added**
- `build_libsmb2_tizen.sh` builds the armv7l TVs and the x86_64 emulator with clang 18, in the new `tizen` Docker stage.
- `scripts/tizen/tizen_sysroot.py` unpacks Tizen 6.0's glibc 2.30, libgcc and kernel headers, every package checked against its SHA-256.
- The `tizen-device` job starts `device_smoke` through the loader of Tizen's glibc 2.30, with armv7l under qemu-arm.
- `build_libsmb2_tizen.sh` refuses a compiler that calls with hard floats, which the linked library's ARM attributes cannot reveal.

### tvOS
**Added**
- `build_libsmb2_ios.sh` takes `APPLE_OS=tvos`, which `build_libsmb2_tvos.sh` sets, for an Apple TV and simulator xcframework from tvOS 13.0.
- The Apple job loads the simulator slice with `device_smoke` in an Apple TV simulator of the runner's newest tvOS.

### All platforms
**Added**
- `verify/device/device_smoke.c` loads a library where no Dart runs and talks SMB 3.1.1, signed and sealed, to a Samba container.
- `verify_binaries.sh` checks the OHOS, Tizen and tvOS libraries, and `write_manifest.sh` expects fourteen of them.
- The orchestrator has tvOS, OHOS and Tizen columns; OHOS runs in the Linux image, which now carries `unzip` for the SDK.

**Changed**
- The libraries are `libsmb2-r18`, built from upstream master of 14-12-2026, which carries the aligned allocations and the compound skip sent from here.
- `patch_alloc_align.py` and `patch_compound_skip_element.py` are gone, because upstream merged both of them with the same effect.
- `patch_echo_sessionless.py` anchors on `smb2_read_data()` as upstream now declares it, without the `has_xfrmhdr` argument.
- `verify/hostile/regressions.tsv` keeps the compound skip cases, now under upstream 6923153 instead of the removed patch.

## [0.5.3] - 14-12-2026

### All platforms
**Changed**
- The libraries are `libsmb2-r17`, built from upstream master of 05-12-2026, which carries the listing length, the half-written timeout and the UTF-16 reads sent from here.
- `patch_query_directory_length.py`, `patch_timeout_partial_write.py` and `patch_unicode_unaligned.py` are gone, because upstream merged all three of them as they were.
- `smb2_init_context()` fails when the system has no random source ready, instead of falling back to a weak generator.
- A failure that upstream reports only as `STATUS_FILE_IS_A_DIRECTORY` now gives the errno `EISDIR` instead of `EPERM`.
- `verify/exports.txt` lists `smb2_set_random_provider`, the function upstream now exports so a caller can replace its random source.
- `verify/hostile/hostile_server.py` says its SMB 3.1.1 sessions are guest, since nothing it sends back is ever signed.
- `smb2_read_file()` keeps a compound read under the server's `MaxTransactSize`, past which ksmbd drops the CLOSE reply, and refuses it with `E2BIG`.
- `patch_rmdir_disposition.py` is now `patch_remove_disposition.py` and also takes over `patch_unlink_non_directory.py`, so files are removed by disposition too.
- `unlink` sends CREATE, SET_INFO and CLOSE like Windows' `DeleteFile`, so ksmbd no longer deletes a directory that `unlink` is given.
- On ksmbd a symbolic link that the plain open refuses is removed with delete on close, the only open ksmbd allows on one.
- `patch_guest_tree_connect.py`: a logon with a password or Kerberos that comes back guest fails with `EACCES`, since a forged flag turns signing off.

**Added**
- `patch_alloc_align.py`: the decoded replies are aligned as `malloc()` gives them, where on 32-bit targets their `uint64_t` fields sat 4 bytes off, a SIGBUS on ARMv7.
- `patch_compound_skip_element.py`: a reply with no request, or an interim one, inside a compound skips only its own element of the chain.
- `patch_compound_skip_element.py`: a buffer that does not fit in the 256 input vectors is no longer freed a second time.
- `patch_session_setup_signed.py`: on SMB 3.1.1 the final session setup reply must be signed unless the session is guest or null.
- `patch_session_setup_signed.py`: signatures are compared in constant time, wherever in the 16 bytes of the signature they differ.
- `patch_cipher_order.py`: AES-128-GCM is offered ahead of AES-256-GCM, cheaper with the same 128-bit session key, for servers that follow the client's order.
- `patch_echo_sessionless.py`: ECHO goes outside the session, unsigned and in the clear as Samba and the Linux client send it, so old ksmbd answers.
- `patch_ksmbd_error_signature.py`: the signature ksmbd puts on a READ or TREE_CONNECT error over the wrong bytes is accepted once it verifies over those bytes.
- `patch_directory_share_delete.py`: a directory open for a listing or a watch shares delete, as on Windows, so ksmbd no longer refuses renames inside a watched directory.
- `verify/hostile`: the case `ss_final_unsigned_311`, and the expected outcomes of the compound cases the skip changes.
- `verify/hostile`: 127 replies nobody waits for ahead of a real one, and the unlink compound failing at each of its members.
- `verify/hostile`: the harness logs on anonymously on SMB 3.1.1, where the server's sessions are guest, and the cases of a guest flag after a password.

### Windows
**Changed**
- `patch_windows_csprng.py` is gone: upstream draws from `BCryptGenRandom` itself, and fails rather than fall back to `random()`, which is `rand()` underneath.

## [0.5.2] - 30-11-2026

### All platforms
**Changed**
- The libraries are `libsmb2-r16`, on the same upstream commit as r15.
- `verify/symbols.txt` lists the async calls, `smb2_close_context`, the server-side copy, `smb2_read_file()` and `smb2_write_file()`, which `dart_smb2` 0.5.2 binds.

**Added**
- `patch_unicode_unaligned.py`: the UTF-16 names of a reply, as in an NTLMSSP challenge, are read without an unaligned load, which faults on 32-bit ARM.
- `patch_file_compound.py`: `smb2_read_file()` and `smb2_write_file()` read or write a small file in one round trip instead of three, and refuse with `E2BIG` what does not fit in one compound.
- `patch_opendir_compound.py`: a listing sends its first two queries with the open of the directory, so a small directory takes two round trips instead of four.
- `patch_seal_gcm_no_copy.py`: a request sealed with AES-GCM (SMB 3.1.1) is encrypted straight from its buffers, without being zeroed and copied first, and every sealed copy is freed as soon as it is sent.
- `verify/samba`: the compounds checked against a Samba container on SMB 2.1, 3.0.2 and 3.1.1, plain, signed and sealed, with ASan and UBSan.
- `verify/hostile`: 39 cases for the new compounds, and `harness.c` runs `smb2_read_file()`, `smb2_write_file()` and a cancelled opendir.
- `verify/hostile/check_sweep.py`: every hostile-server case against the outcome `verify/hostile/expected.tsv` records for it, in a new `sweep` job of the Build workflow, with `run_cases.py --jobs` to run cases at once.
- `.github/workflows/nightly.yml`: `verify/samba/run_samba.sh` and a 200-iteration mutation campaign against Samba, every night, failing on any finding `verify/hostile/check_campaign.py` does not know of.

## [0.5.1] - 29-11-2026

### All platforms
**Changed**
- The libraries are `libsmb2-r15`, on the same upstream commit as r14.

**Added**
- `patch_query_directory_length.py`: a listing asks for as much as the server negotiated instead of 64 KiB, so a large directory takes far fewer round trips.
- `patch_timeout_partial_write.py`: a request that times out half written closes the connection, instead of corrupting the next one.
- `patch_signing_gmac.py`: on SMB 3.1.1, signing uses AES-GMAC when the server offers it, several times faster than AES-CMAC.
- `patch_cancel_message_id.py`: the CANCEL of an asynchronous request keeps that request's MessageId, so Samba accepts it when signed with AES-GMAC.

## [0.5.0] - 21-11-2026

### All platforms
**Changed**
- The libraries are `libsmb2-r14`, built from upstream master of 20-11-2026: the `libsmb2-7.0.0` release, the first since 6.2, and the fixes after it. Upstream changed its API and ABI, but not in any call `dart_smb2` binds: its bindings regenerate unchanged.
- Upstream now carries seven of the patches, which are gone: `patch_oplock_break_ack_callback.py`, `patch_read_write_eof.py`, `patch_session_setup_legs.py`, `patch_create_data_leaks.py` and `patch_poll_eintr.py` were sent upstream from here and merged as they were; `patch_compound_callbacks.py` gave way to upstream's reference-counted compound callbacks; `patch_timestamps_before_epoch.py` to upstream's conversion of times before 1970.
- A session setup that needs more than sixteen legs fails with `EACCES`, as upstream fails every other session setup, instead of `ECONNREFUSED`.
- A time before 1970, such as the 0 of a time the server does not keep, is a negative number of seconds, as upstream gives it, instead of 0.
- `patch_nterror_reporting.py` only records the NT status of a timeout: upstream records the one of a failed open.
- `patch_unlink_mkdir_status.py` only records the NT status of a CLOSE that fails after its CREATE succeeded: upstream now reports the first failure of the compound.
- `patch_wait_abort.py` leaves `stat`, `fstat` and `statvfs` alone: upstream frees their data itself when the wait fails after the reply came.
- `verify/exports.txt` lists `smb2_decode_filenotifychangeinformation` and `smb2_get_libsmb2Version`, which upstream now exports.
- `verify/hostile/regressions.tsv` keeps the cases of the patches upstream took, under the upstream commit that answers for them.

### Windows
**Changed**
- `patch_windows_csprng.py` follows upstream's new layout of `smb2_random_bytes()`; Windows still has no strong source upstream.
- `patch_windows_headers.py` no longer adds `config.h` to `compat.c`, and `patch_windows_sockets.py` no longer scopes the `struct linger` fallback: upstream does both since its native MinGW build.

## [0.4.1] - 15-11-2026

### All platforms
**Added**
- `verify/hostile`: a fake SMB2 server that answers one request with a malformed reply (`hostile_server.py`, 902 cases), a proxy that mutates the replies of a real server, and a harness built with ASan and UBSan against the patched tree (`build_asan.sh`).
- `verify/hostile/check_regressions.py` runs the cases of `regressions.tsv`, the ones each patch below answers for; the lint job of CI runs it.

**Changed**
- The libraries are `libsmb2-r13`.

**Fixed**
- `patch_oplock_break_ack_callback.py`: a server could stop the process with a few oplock break notifications nobody asked for. libsmb2 acknowledged each one with a request that had no callback, and the reply to it made the client call address 0. Found with the hostile server; no memory is written.
- `patch_wait_abort.py`: after a reply that could not be parsed, `smb2_destroy_context()` ran the callbacks of requests still queued on data freed long before, a use after free. A sync call whose wait fails now completes what is queued, and a call on a connection that is gone fails at once instead of after its timeout.
- `patch_reply_stall_timeout.py`: a reply that stopped arriving after its header, or that announced more bytes than it sent, kept the call waiting for ever whatever `smb2_set_timeout()` said, during the connect too. It now times out and the connection is closed; a large reply that keeps arriving is not cut.
- `patch_session_setup_legs.py`: a server that answered every leg of the session setup with `STATUS_MORE_PROCESSING_REQUIRED` kept the connect going for ever. It ends after sixteen legs.
- `patch_guest_tree_connect.py`: on SMB 3.1.1 a logon the server maps to guest was refused the share with `STATUS_ACCESS_DENIED`, because libsmb2 signed the TREE_CONNECT of a session that has no key. It goes unsigned unless signing was asked for.
- `smb2_utimes()` and `smb2_rename2()` free their call data when their wait fails after the request completed.

## [0.4.0] - 14-11-2026

### Contributions
- [@KuZaRV99](https://github.com/KuZaRV99): found that a handle the server keeps for a dead connection blocks the rename of an upload's temporary file, and proposed sharing delete ([#1](https://github.com/ales-drnz/libsmb2-scripts/pull/1)).

### All platforms
**Added**
- `patch_open_share_delete.py` adds `smb2_open2()`, whose `SMB2_OPEN_SHARE_DELETE` adds `FILE_SHARE_DELETE` to that one open, for dart_smb2's temporary files. `smb2_open()` and every other open keep their share access.
- `patch_read_write_eof.py`: `pread` and `pwrite` report 0 at the end of the file without reading the error reply as a read or write reply.
- `patch_unlink_mkdir_status.py`: `unlink` and `mkdir` report the first failure of their CREATE + CLOSE, and record its NT status.
- `patch_timestamps_before_epoch.py`: a FILETIME of 0, or before 1970, converts to 0 instead of wrapping to a far future date.
- `patches/_patchlib.py`, which every patch uses: a patch writes nothing unless every anchor matched, counts its anchors, and does nothing on a second run.
- `scripts/check_patches.sh` applies the patch set twice and in both orders to a fresh tree, and compiles the files it touches.
- `verify/exports.txt` lists every symbol a library may export, and `verify` fails on any other.
- `verify` fails on a Linux or Android library without a stack protector or full RELRO.
- CI has a lint job: gofmt, `go vet`, `go test`, ShellCheck and `check_patches.sh`.

**Changed**
- The libraries are `libsmb2-r12`.
- Every library is compiled with `-fstack-protector-strong`, `-D_FORTIFY_SOURCE=2` and a section per function and object.
- A build fails when a patch finds its own change in a tree it has just extracted.
- `verify/symbols.txt` lists `smb2_open2` and no longer `smb2_rename`, which is still exported.
- The pins overridden in the environment (`LIBSMB2_RELEASE`, `LIBSMB2_COMMIT`, ...) reach the Docker builds.
- The NDK version and the `SOURCE_DATE_EPOCH` default are each set in one place.
- `tui/main.go` is split by screen.

**Fixed**
- `pread` and `pwrite` free their call data when the request cannot be built.
- `smb2_utimes_async()` does not call the callback when it returns an error.
- Aborting a Docker build from the TUI, or with Ctrl-C in a headless build, stops the container and not only the docker client.
- `patch_compound_callbacks.py` and `patch_utimes.py` no longer apply a second time to a tree they patched.
- A checkout with CRLF line endings no longer breaks `verify`: `.gitattributes` keeps the lists in `verify/`, `*.conf` and `build` at LF.

### Linux and Android
**Changed**
- The libraries are linked with `-z relro -z now` and `--no-undefined`.

### macOS
**Added**
- CI loads the macOS library it built and checks the release it reports.

## [0.3.0] - 8-11-2026

### All platforms
**Added**
- `patch_rename_replace.py` adds `smb2_rename2()`, whose `SMB2_RENAME_REPLACE_IF_EXISTS` replaces an existing file in one step, for dart_smb2's `rename(..., overwrite: true)`.
- `smb2_rename2()` ignores its other flag bits for now; a later release will refuse them with `-EINVAL`.
- `verify` fails when a binary exports any libcrypto symbol (`EVP_`, `OSSL_`, `OPENSSL_`, `CRYPTO_`, `ERR_`, `BIO_`, ...).
- OpenSSL's licence ships with the binaries: `LICENSE-OpenSSL.txt` beside them, in `SHA256SUMS` and under `licenses` in `manifest.json`, and `licenses/openssl/` in both xcframework zips.
- `verify` checks that the OpenSSL licence is there.
- `manifest.json` records the OpenSSL version and tarball hash under `openssl`, and the licence of libcrypto under `licenseNotes`.
- `verify/symbols.txt` lists `smb2_link`, `smb2_symlink`, `smb2_rename2` and the change notification calls.
- `patch_scripts_release.py` adds `smb2_scripts_release()`, which returns the release the library was built as (`"r11"`), the same on every platform.
- `verify` checks that the host library's `smb2_scripts_release()` returns `LIBSMB2_RELEASE`.

**Changed**
- libsmb2 is upstream master of 7-11-2026 (a52c157).
- Every library links OpenSSL 3.5.9's libcrypto statically, built from the pinned release tarball with only what libsmb2 uses.
- No libcrypto symbol is exported.
- libsmb2 signs and seals through libcrypto.
- SMB 3.1.1 sessions offer AES-256-GCM and AES-128-GCM ahead of AES-128-CCM.
- The libraries are 1.3 to 3.5 MB per architecture instead of about 0.25 MB, because of libcrypto.
- The libraries are `libsmb2-r11`.

**Fixed**
- Zero-length reads and writes no longer fail, and keep a CreditCharge of 1.
- A copychunk error reply is told by its size.
- Lease and oplock breaks and their acknowledgements are encoded and decoded correctly.
- `patch_rename_replace.py` writes nothing unless every anchor matched.
- `patch_rename_replace.py` leaves a tree it already patched alone.
- Both tarballs are downloaded over HTTPS only, with TLS 1.2 or later and three retries.
- A failed download says so and leaves no partial file.

### Linux
**Changed**
- The Docker image installs perl and make for OpenSSL's `Configure`.

### Android
**Changed**
- Building needs perl and make on the host.
- A `CC`, `CFLAGS` or other tool variable exported in the shell no longer reaches OpenSSL's `Configure`.

### Windows
**Added**
- `config.h` defines `O_DIRECTORY`, which the UCRT lacks, so `smb2_open()` can open a directory, as dart_smb2's watches need.

**Changed**
- The DLLs also import `user32` and `advapi32`, which libcrypto uses, and `verify` allows them.
- libcrypto for arm64 builds with `scripts/shared/config/openssl-mingw-arm64.conf`, without assembly, as OpenSSL has no mingw target for arm64.

### macOS and iOS
**Changed**
- Building needs perl and make, which Xcode's command line tools have.
- CI builds both xcframeworks on `macos-26` with Xcode 26.6, and `verify` checks them.

**Fixed**
- Two builds of the same commit give the same xcframework zips, instead of zips that differ only in their timestamps.
- The zip entries are in byte order, with every time set to `SOURCE_DATE_EPOCH`.
- The slices in `Info.plist` are sorted, as `xcodebuild -create-xcframework` lists them in no fixed order.

## [0.2.5] - 5-11-2026

### All platforms
**Changed**
- libsmb2 is upstream master of 5-11-2026, which carries the context list and closed connection fixes: `patch_active_contexts_lock.py` and `patch_socket_close_guard.py` are gone.
- The libraries are `libsmb2-r10`.

**Fixed**
- A PDU on a sealed session is never sent in the clear.
- A READ reply longer than requested, or a reply for another command, is refused, and the decoders keep payloads within the PDU.
- The NTLM AUTHENTICATE no longer carries uninitialised heap.

### Android
**Fixed**
- A logon with a password and no user no longer reads out of bounds in NTLMv2 on `armeabi-v7a`.

## [0.2.0] - 13-10-2026

### Breaking
- `./build checksums`, `./build bump` and the `lib-local` / `lib-remote` / `lib-clean` switch are gone: a build ends in `release_builds/` with `manifest.json`, and dart_smb2 takes the hashes into its build hook with `tool/update_libsmb2.sh`. Building needs no dart_smb2 checkout.
- `src/smb2_wrapper.c`, unused since dart_smb2 0.1.0, is gone; each binary exports libsmb2's public API only.

### Added
- `.github/workflows/build.yml`: every push to a `release/` branch builds all nine binaries on GitHub's runners, Apple included (on `macos-26`, with Xcode 26.6 pinned through `DEVELOPER_DIR`), and verifies them on x86_64 and arm64. Its actions are pinned by commit SHA, on Node 24, and every job has a timeout.
- `manifest.json` and `SHA256SUMS` (`./build manifest`), written only when `release_builds/` holds exactly the nine binaries (`ALLOW_PARTIAL=1` writes one for a subset, with a warning); a refused set also removes the manifest of an earlier build.
- libsmb2's `COPYING` and `LICENCE-LGPL-2.1.txt` in `licenses/libsmb2/` and in every release: beside the binaries, listed in `SHA256SUMS` and under the `licenses` key of `manifest.json` (`assets` lists the binaries only), and inside both xcframework zips under `licenses/libsmb2/`. `verify` checks them.
- `patch_active_contexts_lock.py`: a lock around libsmb2's global context list, which dart_smb2's worker isolates change from several threads; `smb2_context_active()` takes it too, and so does the seed counter of `smb2_init_context()`, which ThreadSanitizer reported.
- `patch_rmdir_disposition.py`: `rmdir` fails with `STATUS_DIRECTORY_NOT_EMPTY` on a directory with entries and with `STATUS_NOT_A_DIRECTORY` on a file, instead of returning success and keeping the directory, or deleting the file.
- `patch_unlink_non_directory.py`: `unlink` on a directory fails with `STATUS_FILE_IS_A_DIRECTORY` (`-EPERM`) instead of deleting an empty one and returning success on one with entries. So does a link to a directory: on Windows a directory junction or symlink is now removed with `rmdir` (which removes the link, not its target), and a Samba symlink to a directory cannot be removed over SMB2 at all, since Samba follows it and libsmb2 does not negotiate the POSIX extensions. A symlink to a file is still removed.
- `patch_truncate_non_directory.py`: `truncate` on a directory fails with `STATUS_FILE_IS_A_DIRECTORY` instead of returning success and changing nothing.
- `patch_compound_callbacks.py`: a compound that times out or is dropped by `smb2_destroy_context()` before it is sent calls every PDU's callback, not the first only, so rmdir and unlink (and mkdir, stat, fstat, truncate, rename) report the timeout once and free their data, and the synchronous calls return `-ETIMEDOUT` instead of polling forever. `fstat`'s second callback, which read the reply before checking the status, now checks for one first: with the reply NULL on those paths, it was a NULL dereference (an ASan build crashed).
- `patch_create_data_leaks.py`: `unlink`, `mkdir` and `ftruncate` free their call data when their first request cannot be built (out of memory, or a path that is not valid UTF-8).

### Changed
- libsmb2 is upstream master of 11-10-2026 (e94eee9). Binaries: `libsmb2-r9`.
- `patch_nterror_reporting.py` also records the NT status of rename / link and echo failures, and the timeout sweep records `SMB2_STATUS_IO_TIMEOUT`, so a failure never reports the status of an earlier one.
- `verify` checks all nine binaries: exported symbols (`verify/symbols.txt`), machine, glibc floor, stripped libraries on every platform, Android alignment and dependencies, Windows imports, Apple slices and minimum OS, and the licence texts and `SHA256SUMS` of a release. It runs in its own Docker image.
- Docker has one stage per job, base images pinned by digest, llvm-mingw by SHA-256 and the Linux and Verify stages' apt packages at exact versions (the Windows stage's helper packages stay unpinned, and the Dockerfile says why); images are tagged with a hash of the Dockerfile and rebuilt when it changes, and containers run as the calling user.
- Linux builds on Ubuntu 20.04: the libraries reference no glibc symbol newer than `GLIBC_2.25` and are verified on 2.31, the floor `verify` enforces (r8 needed 2.38).
- Every library is stripped: Linux and Android keep only `.dynsym`, the Windows DLLs lose the static runtime's DWARF and their COFF symbol table (their export table stays), and the Apple frameworks link with `-Wl,-x`, which drops the local symbols as `strip -x` does.
- Windows builds both architectures with llvm-mingw and without a PE timestamp; with `LC_ALL=C` link order, Linux, Android and Windows builds are byte for byte reproducible.
- Android requires the pinned NDK unless `ALLOW_ANY_NDK=1`, and links libc only. Apple targets iOS 13.0 and macOS 10.15 and uses CommonCrypto for AES.
- `./build all` builds what this host can and skips the rest with a line saying why (Android too, when the pinned NDK is missing); it writes the manifest only when nothing was skipped. A target named explicitly that cannot run still fails, and so does a group named explicitly none of whose targets can.
- `JOBS` applies to every platform, and a failed compile stops the build.
- `export_sources.sh` points at dart_smb2's `tool/ffigen.dart` and `tool/bindings_drift.dart`.
- Each patch script states that its code is added to libsmb2 under the LGPL-2.1. The patches apply in any order with the same result; `patch_compound_callbacks.py` no longer needs to run before `patch_nterror_reporting.py`.

### Fixed
- `patch_windows_sockets.py` no longer widens `maxfd` in the server loop, which broke the build against upstream's new `extra_fdset` hook.

### Removed
- `patch_timeout_caller_frees.py` and `patch_sync_open_cb_data_leak.py`: upstream carries both fixes (b0b1e42, 7905719).
- `patch_windows_dcerpc_interface.py` and the `<io.h>` reordering of `patch_windows_headers.py`: they only mattered for the DCE/RPC code upstream moved to libdcerpc.

## [0.1.3] - 19-09-2026

### Fixed
- `smb2_timeout_pdus()` freed timed-out requests that the synchronous `smb2_open()` / `smb2_opendir()` still owned, so an open or directory listing that hit the timeout was freed twice and aborted the process (dart_smb2 [#3](https://github.com/ales-drnz/dart_smb2/issues/3), upstream [sahlberg/libsmb2#484](https://github.com/sahlberg/libsmb2/issues/484)). `patch_timeout_caller_frees.py` applies the `caller_frees_pdu` guard the reply path already uses.
- Every synchronous `smb2_open()` leaked its callback data: upstream takes a `free_cb` it never stores. `patch_sync_open_cb_data_leak.py` frees it in `smb2_open()`, which owns it.

### Added
- Libs source switch, as in libmpv-scripts: `lib-local` (install the built libs and never download), `lib-remote` (download from GitHub Releases) and `lib-clean` (remove the bundled libs), in the Tools row and on the command line. It comments / uncomments the `smb2kit:` marker regions it adds to dart_smb2's `build.gradle.kts`, both `CMakeLists.txt`, both podspecs and both `Package.swift`, so a locally built library is no longer silently replaced by the published one because its SHA-256 differs.

### Changed
- dart_smb2 `0.1.3`, binaries `libsmb2-r8`.

## [0.1.2] - 24-08-2026

### Changed
- libsmb2 is now fetched at build time from a pinned, SHA-256-verified upstream commit (master 2026-08-14) instead of a vendored tree, picking up upstream's August 2026 security hardening and the rewritten minimal DCE/RPC ([dart_smb2#2](https://github.com/ales-drnz/dart_smb2/issues/2)). Every local modification is a standalone, documented patch under `patches/libsmb2/`, applied at build time and failing loudly on upstream drift.

### Added
- `./build`: Go / Bubble Tea orchestrator with headless CLI, replacing the Makefile. Includes `verify` (dlopen + FFI-symbol audit) and `sources` (export the patched tree for dart_smb2's ffigen).

### Fixed
- Windows: build the r7 minimal DCE/RPC path against llvm-mingw. Upstream never compiles it there, so four collisions surfaced only here — `interface` is a reserved macro in mingw's `<rpc.h>`, the `asprintf`/`vasprintf` fallbacks redefine what modern mingw declares, `<io.h>` must precede the `close()` → `closesocket()` remap, and `compat.c` never included `config.h`.
- `generate_checksums.sh` silently skipped the Android SHA-256s (the regex assumed single-space alignment, and `perl` exits 0 either way). It now tolerates the spacing and verifies the hash landed.

### Security
- Windows: `smb2_random_bytes()` had no strong entropy source and fell back to `rand()`. Added CNG's `BCryptGenRandom` alongside upstream's `arc4random` / `getrandom` / `/dev/urandom`.

## [0.1.1] - 19-07-2026

### Added
- `smb2_utimes` / `smb2_utimes_async` patch backing dart_smb2's `setFileTimes`. Binaries: `libsmb2-r6`.

## [0.1.0] - 28-05-2026

### Added
- Initial build infrastructure, split out of `dart_smb2/scripts/`. Binaries: `libsmb2-r5`.
