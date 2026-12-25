<picture><source media="(max-width: 640px)" srcset="imgs/figures/banner_phone.svg"><img src="imgs/figures/banner.svg" width="100%" alt="libsmb2-scripts. Patched libsmb2, built for every platform."></picture>

<p><a href="CHANGELOG.md"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_version_phone.svg" width="25%"><img src="imgs/figures/badge_version.svg" width="12.5%" alt="version 0.7.6"></picture></a><a href="https://github.com/sahlberg/libsmb2"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_libsmb2_phone.svg" width="25%"><img src="imgs/figures/badge_libsmb2.svg" width="12.5%" alt="libsmb2 r25"></picture></a><a href="https://www.openssl.org"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_openssl_phone.svg" width="25%"><img src="imgs/figures/badge_openssl.svg" width="12.5%" alt="OpenSSL 3.5.10"></picture></a><a href="LICENSE"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_license_phone.svg" width="25%"><img src="imgs/figures/badge_license.svg" width="12.5%" alt="BSD-3-Clause"></picture></a><a href="https://github.com/ales-drnz/libsmb2-scripts"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_stars_phone.svg" width="25%"><img src="imgs/figures/badge_stars.svg" width="12.5%" alt="Star"></picture></a><a href="https://discord.gg/g2Qf4Mq9MP"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_discord_phone.svg" width="25%"><img src="imgs/figures/badge_discord.svg" width="12.5%" alt="Discord"></picture></a><a href="https://www.patreon.com/cw/ales_drnz"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_patreon_phone.svg" width="25%"><img src="imgs/figures/badge_patreon.svg" width="12.5%" alt="Patreon"></picture></a><a href="https://www.buymeacoffee.com/ales.drnz"><picture><source media="(max-width: 640px)" srcset="imgs/figures/badge_coffee_phone.svg" width="25%"><img src="imgs/figures/badge_coffee.svg" width="12.5%" alt="Buy a coffee"></picture></a></p>

The build scripts for the libsmb2 inside [`dart_smb2`](https://pub.dev/packages/dart_smb2). They compile a pinned commit of [libsmb2](https://github.com/sahlberg/libsmb2) with the patches the package relies on: signing with AES-GMAC, listings in one round trip, batches, safer sessions and more. Each library has the libcrypto of [OpenSSL](https://www.openssl.org) inside. The targets are macOS, iOS, tvOS, Android, Linux, Windows, OHOS (OpenHarmony and HarmonyOS) and Tizen.

<p><a href="doc/building.md"><picture><source media="(max-width: 640px)" srcset="imgs/figures/link_building_phone.svg" width="50%"><img src="imgs/figures/link_building.svg" width="25%" alt="Building"></picture></a><a href="doc/libraries.md"><picture><source media="(max-width: 640px)" srcset="imgs/figures/link_libraries_phone.svg" width="50%"><img src="imgs/figures/link_libraries.svg" width="25%" alt="Libraries"></picture></a><a href="doc/developing.md"><picture><source media="(max-width: 640px)" srcset="imgs/figures/link_developing_phone.svg" width="50%"><img src="imgs/figures/link_developing.svg" width="25%" alt="Developing"></picture></a><a href="CHANGELOG.md"><picture><source media="(max-width: 640px)" srcset="imgs/figures/link_changelog_phone.svg" width="50%"><img src="imgs/figures/link_changelog.svg" width="25%" alt="Changelog"></picture></a></p>

```bash
git clone https://github.com/ales-drnz/libsmb2-scripts
cd libsmb2-scripts
./build
```

On Windows use `build.cmd`. You need [Go](https://go.dev/dl/), and the toolchain of the targets you pick: [Docker](https://docs.docker.com/get-docker/), Xcode for Apple, the NDK for Android.

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="imgs/tui_targets.png">
  <img src="imgs/tui_targets.gif" width="100%" alt="The menu in use: three platforms chosen, their builds followed to the end, then the other four tabs">
</picture>

---

## What it produces

<picture><source media="(max-width: 640px)" srcset="imgs/figures/libraries_phone.svg"><img src="imgs/figures/libraries.svg" width="100%" alt="The 14 files of release_builds, in MB: libsmb2_macos.xcframework.zip 1.38, libsmb2_ios.xcframework.zip 1.96, libsmb2_tvos.xcframework.zip 1.96, libsmb2_android-arm64-v8a.so 2.54, libsmb2_android-armeabi-v7a.so 1.90, libsmb2_android-x86_64.so 3.46, libsmb2_linux-x86_64.so 3.74, libsmb2_linux-aarch64.so 2.77, libsmb2_windows-x86_64.dll 3.06, libsmb2_windows-arm64.dll 1.94, libsmb2_ohos-arm64-v8a.so 2.16, libsmb2_ohos-x86_64.so 3.12, libsmb2_tizen-armv7l.so 1.38, libsmb2_tizen-x86_64.so 3.49"></picture>

<picture><source media="(max-width: 640px)" srcset="imgs/figures/needs_phone.svg"><img src="imgs/figures/needs.svg" width="100%" alt="What each platform needs, and what the library links against. macOS: macOS 10.15; system libraries. iOS: iOS 13.0; system libraries. tvOS: tvOS 13.0; system libraries. Android: API 24; libc. Linux: glibc 2.31; glibc. Windows: Windows 10; system DLLs. OHOS: API 12; the libc.so of musl. Tizen: Tizen 6.0; glibc"></picture>

What each file exports and links against is in [Libraries](doc/libraries.md).

---

## How a build works

<picture><source media="(max-width: 640px)" srcset="imgs/figures/build_flow_phone.svg"><img src="imgs/figures/build_flow.svg" width="100%" alt="A build in six steps. Download the pinned sources, checked by SHA-256. Apply the patch scripts. Build each target in its own toolchain: Xcode and the Android NDK on the host, the others in a Docker image. Record manifest.json and SHA256SUMS. Verify every library. Release libsmb2-r26 for dart_smb2."></picture>

Every patch finds its place by exact text, and stops the build when upstream has changed underneath it. The versions and the checksums of the sources are in `scripts/shared/_versions.sh`.

[GitHub Actions](doc/building.md#on-github-actions) builds all fourteen files, whatever computer you have.

---

## From the command line

<picture><source media="(max-width: 640px)" srcset="imgs/figures/command_phone.svg"><img src="imgs/figures/command.svg" width="100%" alt="./build android-arm64-v8a verify. ./build opens the menu, and with a target builds it. android is the platform: on its own, all its architectures. -arm64-v8a is one architecture. verify is what runs next: a failure stops the run."></picture>

```bash
# every target
./build list

# everything this computer can build
./build all

# one library, then the checks
./build android-arm64-v8a verify
```

---

## Documentation

- [Building](doc/building.md): requirements, the menu, each platform, variables, GitHub Actions and troubleshooting
- [Libraries](doc/libraries.md): what each file exports and needs, the records of a build, installing into dart_smb2
- [Developing](doc/developing.md): the patches, their tests, new versions of libsmb2, CI and releases
- [Licences](doc/licenses.md): the terms of the libraries, and where their texts are
- [CHANGELOG](CHANGELOG.md)

---

## Licences

The scripts, the patch scripts and the menu are BSD-3-Clause ([`LICENSE`](LICENSE)). The libraries are **LGPL-2.1-or-later**, like libsmb2, with OpenSSL's libcrypto (Apache-2.0) inside. This repository is their corresponding source: the `manifest.json` of each release names the commit it was built from.

[Licences](doc/licenses.md) has the details.

libsmb2 and OpenSSL belong to their own projects, and libsmb2-scripts is not affiliated with them.

If these scripts help you, you can support the work on [Patreon](https://www.patreon.com/cw/ales_drnz) or [Buy Me a Coffee](https://www.buymeacoffee.com/ales.drnz).

<p><a href="https://ales-drnz.com"><picture><source media="(max-width: 640px)" srcset="imgs/figures/foot_author_phone.svg" width="50%"><img src="imgs/figures/foot_author.svg" width="50%" alt="Alessandro Di Ronza"></picture></a><a href="https://claude.com/claude-code"><picture><source media="(max-width: 640px)" srcset="imgs/figures/foot_claude_phone.svg" width="50%"><img src="imgs/figures/foot_claude.svg" width="50%" alt="Made with Claude"></picture></a></p>
