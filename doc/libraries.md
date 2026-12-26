# Libraries

<p><a href="building.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_building_phone.svg" width="50%"><img src="../imgs/figures/link_building.svg" width="25%" alt="Building"></picture></a><a href="libraries.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_libraries_on_phone.svg" width="50%"><img src="../imgs/figures/link_libraries_on.svg" width="25%" alt="Libraries"></picture></a><a href="developing.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_developing_phone.svg" width="50%"><img src="../imgs/figures/link_developing.svg" width="25%" alt="Developing"></picture></a><a href="../CHANGELOG.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_changelog_phone.svg" width="50%"><img src="../imgs/figures/link_changelog.svg" width="25%" alt="Changelog"></picture></a></p>

## The files

| Platform | Architectures | File in `release_builds/` |
| :--- | :--- | :--- |
| macOS | arm64 and x86_64, universal | `libsmb2_macos.xcframework.zip` |
| iOS | arm64 device, arm64 and x86_64 simulator | `libsmb2_ios.xcframework.zip` |
| tvOS | arm64 device, arm64 and x86_64 simulator | `libsmb2_tvos.xcframework.zip` |
| Android | arm64-v8a, armeabi-v7a, x86_64 | `libsmb2_android-<abi>.so` |
| Linux | x86_64, aarch64 | `libsmb2_linux-<arch>.so` |
| Windows | x86_64, arm64 | `libsmb2_windows-<arch>.dll` |
| OHOS | arm64-v8a, x86_64 for the emulators | `libsmb2_ohos-<abi>.so` |
| Tizen | armv7l for the TVs, x86_64 for the emulator | `libsmb2_tizen-<arch>.so` |

They export libsmb2's public API (`lib/libsmb2.syms`) and nothing else, and are stripped. They have no SONAME, so the app bundles each one under its own name.

### The release inside

`smb2_scripts_release()` returns the release a library was built as (`"r27"`), the same string on every platform. `dart_smb2` refuses a libsmb2 that names another release or lacks the call.

### OpenSSL inside

libsmb2 signs and seals through OpenSSL's libcrypto, with AES-128-GCM and AES-256-GCM on SMB 3.1.1. Each library has it inside, built from the pinned release with only what libsmb2 uses and with OpenSSL's assembly for its architecture. None of its symbols are exported. It takes a library from about 0.25 MB to between 1.0 and 3.0 MB per architecture.

---

## What each one needs

| Platform | Minimum | Links against |
| :--- | :--- | :--- |
| macOS | macOS 10.15 | system libraries |
| iOS and tvOS | 13.0 | system libraries |
| Android | API 24 | libc, with 64-bit segments aligned to 16 KB |
| Linux | glibc 2.31 | glibc, no symbol newer than 2.25 |
| Windows | Windows 10 | system DLLs |
| OHOS | API 12 (HarmonyOS 5.0) | musl's `libc.so`, with segments aligned to 16 KB |
| Tizen | Tizen 6.0 | glibc, no symbol newer than 2.30 |

The armv7l library of Tizen uses the TVs' softfp calling convention. LG TVs with webOS 26 or later run the same file, so there is none for webOS. The Apple ones leave room in their header for an install name of any length, which Flutter writes.

---

## The same bytes on any machine

Every input is pinned:

- the libsmb2 commit, the OpenSSL version and the SHA-256 of both tarballs, in `scripts/shared/_versions.sh`;
- the Docker base images by digest, and llvm-mingw by SHA-256;
- the apt packages of the Linux and Verify images, the LLVM of the Tizen image and the Android NDK by version;
- the OpenHarmony SDK and the Tizen 6.0 packages by SHA-256 (`scripts/ohos/ohos_sdk.sh`, `scripts/tizen/tizen_sysroot.sha256`).

Linux, Android, OHOS, Tizen and Windows builds give the same bytes on any machine.

The Apple libraries give the same bytes only for the same Xcode. Each slice records the SDK and linker version (`LC_BUILD_VERSION`), and the compiler differs between Xcode releases. The xcframework zips list their entries in byte order with every time set to `SOURCE_DATE_EPOCH` (1-1-2026 when unset), and sort the slices in `Info.plist`, so neither the build time nor the checkout time reaches them.

---

## Records

`./build manifest` writes `release_builds/manifest.json` and `SHA256SUMS` once all fourteen libraries are there. The manifest names the release, the libsmb2 and OpenSSL pins, the source commit, the patches, the verified symbols and the hash of every library. The licence texts are copied beside them, and the xcframework zips carry them too.

---

## Installing into dart_smb2

`dart_smb2` gets libsmb2 through a build hook (`hook/build.dart`). When an app builds, the hook downloads the library for the target from the package's `libsmb2-rN` GitHub release and checks its SHA-256. To point the package at a release, run this in `dart_smb2`:

```bash
# a published release
tool/update_libsmb2.sh r27

# before publishing it
tool/update_libsmb2.sh r27 path/to/manifest.json
```

It writes the release and the hashes from `manifest.json` into the hook.

---

## Checking them

`./build verify` checks every library in `release_builds/`, in the `verify` Docker image:

- all fourteen are there, for the right machine, stripped, and `SHA256SUMS` matches;
- they export every function in `verify/symbols.txt` (the ones `dart_smb2` binds), nothing outside `verify/exports.txt` (libsmb2's public API with the functions the patches add) and none of libcrypto's;
- the licence texts of libsmb2 and OpenSSL are there and in the xcframework zips;
- the Linux, Android, OHOS and Tizen libraries are hardened: a stack protector and full RELRO;
- each platform keeps to its limits: the glibc floor of Linux and Tizen, the 16 KB alignment and the imports of Android and OHOS, the softfp ABI of Tizen, the system DLLs of Windows, the slices and the minimum system of Apple.

The library for the host's architecture is also loaded. Its symbols are resolved, `smb2_scripts_release()` must return `LIBSMB2_RELEASE`, and a context is created and destroyed.
