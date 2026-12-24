# Licences

## This repository

The scripts, the patch scripts and the menu are BSD-3-Clause ([`LICENSE`](../LICENSE)). The code the patches add to libsmb2 is under libsmb2's own terms.

## The libraries

The libraries are **LGPL-2.1-or-later**, like libsmb2's `lib/` and `include/`. The texts are in [`licenses/libsmb2/`](../licenses/libsmb2/).

From r11 each one links OpenSSL's libcrypto statically, built from the unmodified release tarball. OpenSSL is under the Apache License 2.0; its text is in [`licenses/openssl/`](../licenses/openssl/).

## The source of a release

Each `libsmb2-rN` release names, in its `manifest.json`, the commit of this repository it was built from. That commit, with the upstream tarballs it pins, is the corresponding source of the release's binaries.

## The texts in a release

| Text | Beside the binaries | In the xcframework zips |
| :--- | :--- | :--- |
| libsmb2's statement | `COPYING` | `licenses/libsmb2/COPYING` |
| LGPL-2.1 | `LICENCE-LGPL-2.1.txt` | `licenses/libsmb2/LICENCE-LGPL-2.1.txt` |
| Apache-2.0 | `LICENSE-OpenSSL.txt` | `licenses/openssl/LICENSE.txt` |

The first two ship from r9, OpenSSL's from r11.
