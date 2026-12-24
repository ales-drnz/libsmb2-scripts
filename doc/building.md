# Building

<p><a href="building.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_building_on_phone.svg" width="50%"><img src="../imgs/figures/link_building_on.svg" width="25%" alt="Building"></picture></a><a href="libraries.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_libraries_phone.svg" width="50%"><img src="../imgs/figures/link_libraries.svg" width="25%" alt="Libraries"></picture></a><a href="developing.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_developing_phone.svg" width="50%"><img src="../imgs/figures/link_developing.svg" width="25%" alt="Developing"></picture></a><a href="../CHANGELOG.md"><picture><source media="(max-width: 640px)" srcset="../imgs/figures/link_changelog_phone.svg" width="50%"><img src="../imgs/figures/link_changelog.svg" width="25%" alt="Changelog"></picture></a></p>

## Requirements

Building needs only this repository and the tools of the targets you pick:

| Tool | Needed for |
| :--- | :--- |
| [Go](https://go.dev/dl/) | always, it runs `./build` |
| [Docker](https://docs.docker.com/get-docker/) | Linux, Windows, OHOS, Tizen and Verify |
| Android NDK 28.2.13676358 (r28c) | Android, from the Android Studio SDK Manager |
| Xcode | macOS, iOS and tvOS |
| perl and make | Android, macOS, iOS and tvOS, for OpenSSL's `Configure` |

Xcode's command line tools have perl and make, and the Docker images bring their own.

| Host | Targets |
| :--- | :--- |
| macOS | all of them |
| Linux | all except macOS, iOS and tvOS (Android with the NDK) |
| Windows | Linux, Windows, OHOS and Tizen |

[GitHub Actions](#on-github-actions) builds everything, whatever you have.

The libraries, `manifest.json`, `SHA256SUMS` and the licence texts land in `release_builds/`. The pinned libsmb2 and OpenSSL tarballs are cached in `sources/cache/`.

---

## The menu

Run `./build`. It has five tabs, opened with the keys 1 to 5. The arrows move, the keys of each tab are at the bottom, and `?` lists all of them.

In the recordings below, the key pressed is at the top right, and `▸▸` marks a build played faster than it ran.

### Build

One row for each platform, with its architectures. Space selects one, `a` the whole platform and `A` everything your computer builds. Enter starts the builds.

Each build then has a row with its step, its time and the size of the library it wrote. The end of the log is under them, and Enter opens all of it.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="../imgs/tui_build.png">
  <img src="../imgs/tui_build.gif" width="100%" alt="Builds in progress, with the step and the time of each: the log of one is opened, and a queued one is cancelled">
</picture>

### Tools

- **Manifest** writes `manifest.json` and `SHA256SUMS`, with the licence texts.
- **Verify** checks the format, the exports and the imports of each library.
- **Compare** puts a library beside the one of the last release.
- **Samba** and **Hostile server** run the client against a real server and against one that misbehaves on purpose.
- **Check patches** applies every patch, in any order.
- **Export sources** writes the patched tree that `dart_smb2`'s `tool/ffigen.dart` reads to `sources/libsmb2-src/`.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="../imgs/tui_verify.png">
  <img src="../imgs/tui_verify.gif" width="100%" alt="Verify runs on every library, then the checks and the log of one are opened">
</picture>

### Docker

See, build or delete the Docker images. The image a build needs is created the first time, and again when `docker/Dockerfile` changes.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="../imgs/tui_docker.png">
  <img src="../imgs/tui_docker.gif" width="100%" alt="The Docker images of the toolchains, with their size: one is deleted, with a second press of x">
</picture>

### Settings

Three options: keep the build trees, download the sources again, stop at the first failure. The Patches section lists the patch set, each with the reason it exists. Every build applies all of them.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="../imgs/tui_settings.png">
  <img src="../imgs/tui_settings.gif" width="100%" alt="An option is switched on, then a patch is opened to read why it exists">
</picture>

### Dependencies

What is inside every library, and the version of each toolchain.

<img src="../imgs/tui_dependencies.png" width="100%" alt="libsmb2, OpenSSL and the toolchains, with their pinned versions">

---

## The platforms

### macOS, iOS and tvOS

On a Mac with Xcode:

```bash
# a universal xcframework
./build macos

# device and simulator
./build ios
./build tvos
```

tvOS is the iOS script with the tvOS SDKs (`APPLE_OS=tvos`).

### Android

Android builds on the host with the pinned NDK, found in the SDK folder or through `NDK_HOME` (or `ANDROID_NDK_HOME`, `ANDROID_NDK`). Another NDK version stops the build unless `ALLOW_ANY_NDK=1`. A `CC`, `CFLAGS` or other tool variable exported in the shell is ignored.

```bash
# all three ABIs
./build android

# one ABI
./build android-arm64-v8a
```

### Linux and Windows

Both build in Docker and run as your user, so `release_builds/` stays yours. Linux builds on Ubuntu 20.04, for the glibc 2.31 floor, and cross-compiles aarch64. Windows uses llvm-mingw for both architectures.

```bash
# x86_64 and aarch64
./build linux

# x86_64 and arm64
./build windows
```

### OHOS

For OpenHarmony and HarmonyOS. It runs in the Linux image as `linux/amd64` and fetches the OpenHarmony 7.0 SDK (about 1 GB, into `sources/ohos-sdk/`), whose clang builds against the musl of API 12.

```bash
# arm64-v8a and x86_64
./build ohos
```

### Tizen

It uses clang 18 of its own image against a sysroot of Tizen 6.0 packages, fetched for each build.

```bash
# armv7l for the TVs, x86_64 for the emulator
./build tizen
```

---

## Targets and variables

`./build` accepts targets as arguments and runs them in order, stopping at the first failure:

```bash
# everything this computer can build
./build all

# build Linux, then verify everything built
./build linux verify

# the library of this computer beside the last release (Docker, a C compiler and gh signed in)
./build compare

# the patched sources against a Samba container (Docker and clang)
./build samba

# the patched sources against the hostile server (clang)
./build hostile

# the patches apply in either order, and what they touch compiles (a C compiler)
./build check-patches

# the patch set
./build patches

# usage
./build help
```

`./build all` skips what this host cannot build, with a line saying why. It writes the manifest only when it skipped nothing, so a Linux machine never produces a `manifest.json` for part of a release. `ALLOW_PARTIAL=1 ./build manifest` writes one for a subset, with a warning.

A target named explicitly that cannot run here is an error, and so is a group such as `android` none of whose targets can.

These variables are passed to the builds:

| Variable | Effect |
| :--- | :--- |
| `JOBS=N` | parallel compile jobs, all cores by default |
| `FORCE_DOWNLOAD=1` | download the libsmb2 and OpenSSL tarballs again |
| `KEEP_BUILD=1` | keep the build folders |
| `LIBSMB2_RELEASE=rN`, `SOURCE_DATE_EPOCH` and the pins of `scripts/shared/_versions.sh` | override that value, in the Docker builds as in the native ones |

---

## On GitHub Actions

Every push to a `release/` branch, and every pull request, runs `.github/workflows/build.yml`. It builds all fourteen libraries on GitHub's runners, Apple included, and collects them with `manifest.json`, `SHA256SUMS` and the licence texts in a `libsmb2-release` artifact. [Developing](developing.md#in-ci) lists its checks.

---

## Troubleshooting

- **"Go not found"**: install Go and run again.
- **A Linux, Windows, OHOS, Tizen or Verify run fails right away**: Docker isn't running.
- **macOS, iOS and tvOS are greyed out**: they need a Mac with Xcode. GitHub Actions can build them instead.
- **The first Docker build is slow**: it is building the image, and later builds reuse it until `docker/Dockerfile` changes.
- **"libsmb2 tarball SHA-256 mismatch"** or **"OpenSSL tarball SHA-256 mismatch"**: the cached download is stale or corrupt. Delete `sources/cache/` and build again.
- **"perl not found"** or **"make not found"** on Android: install them with the system's package manager. OpenSSL's `Configure` needs both.
- **"Android NDK 28.2.13676358 not found"** or **"the build is pinned to"**: install that NDK with the SDK Manager, set `NDK_HOME`, or build with `ALLOW_ANY_NDK=1`.
- **"N of the 14 release assets"** from the manifest: `release_builds/` lacks some libraries. Build them, take the CI artifact, or use `ALLOW_PARTIAL=1` for a manifest that is not a release.

For a patch that fails, see [Developing](developing.md#when-a-patch-fails).
