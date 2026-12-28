# Developing

<p><a href="building.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_building_phone.svg" width="50%"><img src="../imgs/figures/link_building.svg" width="25%" alt="Building"></picture></a><a href="libraries.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_libraries_phone.svg" width="50%"><img src="../imgs/figures/link_libraries.svg" width="25%" alt="Libraries"></picture></a><a href="developing.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_developing_on_phone.svg" width="50%"><img src="../imgs/figures/link_developing_on.svg" width="25%" alt="Developing"></picture></a><a href="../CHANGELOG.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_changelog_phone.svg" width="50%"><img src="../imgs/figures/link_changelog.svg" width="25%" alt="Changelog"></picture></a></p>

How to change a patch of libsmb2, test it, take a new version of upstream and release the libraries. [Building](building.md) covers the menu and the platforms.

## The patches

Every patch in `patches/libsmb2/` is a Python script with a docstring that says why it exists. It finds its place by exact text and stops the build when upstream has changed underneath it.

They all edit through `patches/_patchlib.py`. A patch writes nothing unless every one of its anchors matched the number of times it expects, and one run again on a tree it has already patched says so and leaves it alone. The build applies them in alphabetical order, but any order gives the same tree. Every platform gets all of them.

`scripts/check_patches.sh` checks all of that against the pinned tree without building a library, and compiles the files the patches touch with warnings on.

| Patch | What it does |
| :--- | :--- |
| `patch_alloc_failures.py` | an open with a lease and the NTLMSSP logon fail cleanly when memory runs out |
| `patch_batch.py` | adds `smb2_batch()`, which keeps many removals, new directories or server-side copies of small files in flight on one connection, each with its own result, for the trees `dart_smb2` copies and removes |
| `patch_connect_addresses.py` | a connect tries every address of the server, closes the sockets it leaves, and can be made again on the same context after it failed, which wrote past the end of an array |
| `patch_dirent_blocks.py` | keeps the entries of a listing and their names in blocks of 32 KiB, where each took two allocations, and converts a name in one pass |
| `patch_file_compound.py` | adds `smb2_read_file()` and `smb2_write_file()`, which read or write a small file in one round trip: CREATE, READ or WRITE, and CLOSE in one compound; with `SMB2_WRITE_FILE_WHOLE` a new file is there whole or not at all, and `smb2_write_file2()` gives it its time in the same round trip |
| `patch_file_identity.py` | adds `smb2_fh_identity()`, which tells the file an open handle is on: the id it has on the server's disk, which every open now asks for in its own request, and the times and size of the reply. After a reconnect `dart_smb2` knows by it whether the path still leads to the same file |
| `patch_guest_after_password.py` | refuses a logon with a password that the server makes guest or null, as Windows does |
| `patch_ksmbd_error_signature.py` | accepts the signature ksmbd puts on a READ or TREE_CONNECT error over the wrong bytes once it verifies over those bytes, so the status reaches the caller; nothing is accepted unsigned |
| `patch_late_create.py` | a file or directory opened by a reply that comes after the timeout is closed, where its handle stayed open until the connection closed |
| `patch_read_turns.py` | `smb2_service()` returns after 1 MiB of replies, so the event loop has its turn while they keep coming, and `SO_RCVLOWAT` wakes it for up to 64 KiB of a large reply instead of for each packet |
| `patch_windows_full_socket.py` | on Windows, a write to a socket whose buffer is full waits instead of failing the connection |
| `patch_open_share_delete.py` | adds `smb2_open2()`, whose `SMB2_OPEN_SHARE_DELETE` lets one open share delete, for the temporary files `dart_smb2` writes and renames into place: a handle the server keeps for a connection that died no longer blocks their rename or removal |
| `patch_opendir_compound.py` | sends the CREATE of `opendir` with two QUERY_DIRECTORY and the CLOSE in one compound, so a small directory lists in one round trip instead of four |
| `patch_previous_session.py` | adds `smb2_set_previous_session_id()`, with which a new connection closes the session of the one that dropped, and the files it left open on the server |
| `patch_release_buffer.py` | adds `smb2_release_buffer()`, with which the bytes `dart_smb2` returns live as long as the list that has them, also in another isolate |
| `patch_remove_disposition.py` | removes a file with FileDispositionInformation, as Windows does, so that `unlink` fails on a directory with ksmbd too |
| `patch_rename_replace.py` | adds `smb2_rename2()`, whose `SMB2_RENAME_REPLACE_IF_EXISTS` replaces an existing file in one step, behind `dart_smb2`'s `rename(..., overwrite: true)` |
| `patch_scripts_release.py` | adds `smb2_scripts_release()`, which returns the release the library was built as (`LIBSMB2_RELEASE`, e.g. `"r28"`), so `dart_smb2` refuses a libsmb2 of another release or of upstream |
| `patch_seal_gcm_no_copy.py` | seals a request with AES-GCM straight from its buffers, without zeroing and copying it first, and frees the sealed copy once it is sent |
| `patch_seal_read_in_place.py` | receives a large sealed READ with AES-GCM in the buffer of its caller and decrypts it there, where it was received apart and copied; the buffer is cleared when the tag is wrong |
| `patch_seal_unsupported.py` | refuses a connection that asked for encryption when the server offers none, with a message that says so, instead of losing it at the first sealed request |
| `patch_session_setup_signed.py` | requires a signed final session setup reply on SMB 3.1.1 for a session that is not guest or null, and compares signatures in constant time |
| `patch_session_signature_failure.py` | the connection is closed when the signature of the session cannot be computed |
| `patch_signing_gmac.py` | signs with AES-GMAC on SMB 3.1.1 when the server offers it, instead of AES-CMAC |
| `patch_tcp_keepalive.py` | turns on TCP keepalive with short times (60 s idle, 10 s apart, 3 probes), so a peer gone without a FIN is found in about 90 seconds |
| `patch_time_64bit.py` | keeps the times of a file in 64 bits of seconds where `time_t` has 32, as on 32-bit ARM, so they can be after 19 January 2038 |
| `patch_timeout_progress.py` | keeps a request past its timeout while bytes arrive, or leave a socket that was full, until none did for that time or the reply to a request made after the deadline came first; interim replies, oplock breaks and replies to nothing we asked do not count, whole, in part or padded, and a server that answers nothing is found as soon as before; adds `smb2_set_strict_timeout()`, for the requests nobody waits for, which expire at their timeout all the same |
| `patch_utimes.py` | adds `smb2_utimes()`, behind `dart_smb2`'s `setFileTimes` |
| `patch_wait_abort.py` | adds `smb2_set_interrupt_fd()`, which ends the sync call in progress from another thread and keeps the connection up, its requests left to complete as orphans |

### Links to directories

`unlink` opens the link itself (`FILE_OPEN_REPARSE_POINT`) and asks for a non-directory. On Windows a directory junction or a directory symlink is therefore not removed by `unlink`, which fails with `STATUS_FILE_IS_A_DIRECTORY`. `rmdir` removes the link and leaves its target alone.

Samba follows symlinks on the server, and libsmb2 does not negotiate the SMB3 POSIX extensions. A Samba symlink to a directory cannot be removed over SMB2 at all: `unlink` fails as above, `rmdir` with `STATUS_DIRECTORY_NOT_EMPTY` or `STATUS_NOT_A_DIRECTORY`. A symlink to a file is still removed by `unlink`.

### When a patch fails

- **"anchor found 0 time(s) instead of 1"**: upstream moved under the patch. Update the anchor in the named `patch_*.py`; `scripts/check_patches.sh` tries them all in a few seconds.
- **"already has the patch's sentinel"**: the text the patch recognises itself by is in the tree before it ran. Either upstream now has it, so drop or rework the patch, or another patch adds it.

---

## Testing against servers

### A server that misbehaves

`verify/hostile` checks the client against a server that misbehaves on purpose: `hostile_server.py`, with one case of `hostile_cases.py` per misbehaviour. The client is an ASan and UBSan build of the patched tree.

```bash
./build hostile
```

It builds the client, runs every case and compares each outcome with `expected.tsv` (`check_sweep.py --strict`). A case that ended well fails when it now ends in a sanitizer report, a crash or a call that never returns. So does a known-bad case, listed with its reason, that ends badly in another way.

`timeout` and `clean-error` count as one outcome, since a few cases land either side of the library's timeout. With `check_sweep.py`, `--results <out_dir>` reuses an earlier run of `run_cases.py`, and `--update` rewrites `expected.tsv`.

### A real server

`./build samba` (`verify/samba/run_samba.sh`) runs listings, batches, interrupted calls and large reads against a Samba container, on SMB 2.1, 3.0.2 and 3.1.1.

### The last release

`./build compare` runs the library of your computer, taken from `release_builds/`, beside the one of the last published release. Both make the same calls to a Samba container and to the hostile server. Something gone or different is a failure, unless `verify/compare/expected_changes.txt` names it for that release.

---

## How a library is built

`./build` is a small Go program ([Bubble Tea](https://github.com/charmbracelet/bubbletea)) that runs the shell scripts in `scripts/`, one per platform. What they share is in `scripts/shared/`:

| File | What it has |
| :--- | :--- |
| `_versions.sh` | The pinned versions and checksums |
| `_sources.sh` | The checked downloads, and the patched libsmb2 tree |
| `_openssl.sh` | libcrypto, for one architecture |
| `_compile.sh` | The compiler flags of libsmb2 |
| `_elf.sh` | The link of the Linux, Android, OHOS and Tizen libraries |
| `_apple.sh` | The frameworks of macOS, iOS and tvOS |
| `config/` | The static `config.h`, and OpenSSL's target for Windows arm64 |

Each build:

1. downloads the pinned tarballs, checks their SHA-256 and extracts a fresh tree;
2. installs the static `config.h` and applies the patches;
3. builds a static libcrypto per architecture with OpenSSL's own `Configure` and `make`: no shared library, engines, legacy provider or algorithms libsmb2 never asks for;
4. compiles `lib/*.c`, all of libsmb2 except the Kerberos wrapper, with `-O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2` and one section per function and object;
5. links one library that exports `lib/libsmb2.syms`, with libcrypto inside. The ELF links add `-z relro -z now` and `--no-undefined`.

The link order is fixed (`LC_ALL=C`), so the same sources give the same bytes.

---

## Taking a new libsmb2

1. Set `LIBSMB2_COMMIT` and `LIBSMB2_TARBALL_SHA256` in `scripts/shared/_versions.sh`, and `LIBSMB2_RELEASE` to the next `rN`. OpenSSL is bumped the same way, with `OPENSSL_VERSION` and `OPENSSL_TARBALL_SHA256`; copy its `LICENSE.txt` to `licenses/openssl/` if it changed.
2. Build: every patch applies again to the new tree, and one whose anchor moved stops the build. Drop the patches upstream now carries.
3. When upstream's `lib/libsmb2.syms` or a patch changes the exports, copy the patched tree's `lib/libsmb2.syms` (`KEEP_BUILD=1`) over the list in `verify/exports.txt`, or `./build verify` fails on the new ones.
4. Run `./build sources`, then `dart run tool/ffigen.dart` and `dart run tool/bindings_drift.dart` in `dart_smb2`.
5. Push a `release/` branch and publish as in [Releases](#releases).

---

## In CI

`.github/workflows/build.yml` runs on every push to a `release/` branch and on every pull request:

- the builds of all fourteen libraries, Apple on `macos-26` with Xcode 26.6 pinned through `DEVELOPER_DIR`;
- `./build verify` on an x86_64 and an arm64 runner, so both Linux libraries are also loaded on glibc 2.31. The macOS job loads the library it has built, and the tvOS job loads its simulator slice in an Apple TV simulator;
- `ohos-emulator` boots the OpenHarmony emulator (Oniro, x86_64 with KVM and arm64 under TCG), and `tizen-device` starts the Tizen libraries through the loader of Tizen's glibc 2.30 (armv7l under qemu-arm). `webos-device` runs the armv7l one on the glibc 2.39 of LG's webOS 26 TVs, which use the same file. In all three, `verify/device/device_smoke.c` connects to a Samba container over SMB 3.1.1, signed and then sealed, and writes, reads back and lists 1 MiB;
- `lint` runs `gofmt`, `go vet` and `go test` on the menu, ShellCheck on the scripts, `scripts/check_patches.sh` and `.github/scripts/credit_check.sh`, which fails when someone whose issue the version closes is not credited in the CHANGELOG;
- `sweep` runs every case of `verify/hostile`, eight at a time;
- `compare` runs each library beside the one of the last published release, on its own system (`.github/workflows/compare.yml`; OHOS and Tizen do it in the jobs above);
- `gate` is red when a library was not built, checked or compared.

`.github/workflows/nightly.yml` runs every night `verify/samba/run_samba.sh`, then 200 iterations of `verify/hostile/fuzz_campaign.py` with a fixed seed against that Samba. It fails on any sanitizer report, crash or client that never returns, apart from the upstream leaks `expected.tsv` already knows of (`verify/hostile/check_campaign.py`).

---

## Releases

1. Build all fourteen libraries, usually by pushing a `release/` branch.
2. In `dart_smb2`, run `tool/update_libsmb2.sh rN path/to/manifest.json` with the manifest of that Build, and push its own `release/` branch. While `libsmb2-rN` is not published, its CI finds the latest successful Build of rN by itself and tests its libraries. It needs the secret `LIBSMB2_SCRIPTS_TOKEN` (see `dart_smb2`'s `.github/workflows/ci.yml`).
3. Run `.github/ci/release_gate.sh <run id>` on the Build: it refuses one in which a library was not compared, or any job is not green.
4. Tag the commit `libsmb2-rN` in this repository.
5. Create the `libsmb2-rN` release on `dart_smb2` and upload the libraries, `COPYING`, `LICENCE-LGPL-2.1.txt`, `LICENSE-OpenSSL.txt`, `manifest.json` and `SHA256SUMS`, naming this repository's commit in its notes. From then on `dart_smb2`'s CI takes the published release.
