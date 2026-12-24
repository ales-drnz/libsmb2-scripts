# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# What the scripts share. Source this file and _versions.sh; it sources the
# parts:
#
#   _sources.sh  the pinned tarballs and the patched libsmb2 tree
#   _openssl.sh  libcrypto, for one architecture
#   _compile.sh  the sources and flags of libsmb2, its export lists, and the
#                steps every build starts and ends with
#   _elf.sh      the link of Linux, Android, OHOS and Tizen
#   _apple.sh    the frameworks and xcframeworks of macOS, iOS and tvOS

# Globs (sources, objects to link) sort by the locale's collation, and the
# link order lands in the binary: pin it so every machine links the same.
export LC_ALL=C

# The date a build records where it has to record one (OpenSSL's build
# date, the entries of the xcframework zips): 1-1-2026 00:00 UTC unless the
# caller sets another. The one place that names the default. Not exported
# here, so the compilers and linkers of libsmb2 itself see it only when the
# caller exported it: build_libcrypto exports it for OpenSSL's build alone.
: "${SOURCE_DATE_EPOCH:=1767225600}"

# ── libsmb2-scripts repo root ────────────────────────────────────────────────
# Self-locating: this file lives at <repo>/scripts/shared/_helpers.sh, so the
# repo root is two levels up. Used to anchor release_builds/, sources/ and
# patches/.
LIBSMB2_SCRIPTS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export LIBSMB2_SCRIPTS_ROOT

# shellcheck source=scripts/shared/_sources.sh
source "$LIBSMB2_SCRIPTS_ROOT/scripts/shared/_sources.sh"
# shellcheck source=scripts/shared/_openssl.sh
source "$LIBSMB2_SCRIPTS_ROOT/scripts/shared/_openssl.sh"
# shellcheck source=scripts/shared/_compile.sh
source "$LIBSMB2_SCRIPTS_ROOT/scripts/shared/_compile.sh"
# shellcheck source=scripts/shared/_elf.sh
source "$LIBSMB2_SCRIPTS_ROOT/scripts/shared/_elf.sh"
# shellcheck source=scripts/shared/_apple.sh
source "$LIBSMB2_SCRIPTS_ROOT/scripts/shared/_apple.sh"
