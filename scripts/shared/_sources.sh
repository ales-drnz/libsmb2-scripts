# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# The pinned sources. Sourced by _helpers.sh.

# ── Pinned tarballs ─────────────────────────────────────────────────────────
# fetch_verified_tarball <name> <url> <tarball> <expected sha256> <sha var>
#
# Downloads <url> to <tarball> in sources/cache/ unless it is already there
# (FORCE_DOWNLOAD=1 fetches it again), over HTTPS only, and checks its
# SHA-256 against <expected sha256>. <name> labels the messages and <sha var>
# names the _versions.sh variable to update after a bump.
fetch_verified_tarball() {
  local name="$1" url="$2" tarball="$3" expected="$4" sha_var="$5"

  mkdir -p "$(dirname "$tarball")"
  if [ ! -f "$tarball" ] || [ "${FORCE_DOWNLOAD:-0}" = "1" ]; then
    echo "  Fetching $name..."
    curl -fsSL --proto '=https' --tlsv1.2 --retry 3 "$url" -o "$tarball.tmp" \
      && mv "$tarball.tmp" "$tarball" \
      || { rm -f "$tarball.tmp"; echo "ERROR: could not download $url" >&2; return 1; }
  fi

  local sum
  sum="$(sha256sum "$tarball" 2>/dev/null | cut -d' ' -f1)" \
    || sum="$(shasum -a 256 "$tarball" | cut -d' ' -f1)"
  if [ "$sum" != "$expected" ]; then
    echo "ERROR: ${name%% *} tarball SHA-256 mismatch:" >&2
    echo "  expected $expected" >&2
    echo "  got      $sum" >&2
    echo "Delete $tarball and retry, or update $sha_var after a bump." >&2
    return 1
  fi
}

# extract_tarball <tarball> <dir>: a fresh copy of the tree in <dir>.
extract_tarball() {
  rm -rf "$2"
  mkdir -p "$2"
  tar xzf "$1" -C "$2" --strip-components=1
}

# ── Upstream source fetch + patch ────────────────────────────────────────────
# prepare_libsmb2_sources <build_dir>
#
# Materializes a patched libsmb2 source tree for one platform build:
#   1. Downloads the pinned GitHub codeload tarball into sources/cache/
#      (skipped when already present), verifying its SHA-256.
#   2. Extracts a FRESH copy into <build_dir>/libsmb2-src — patches are
#      applied per-build so the cache stays pristine.
#   3. Installs the static config header (scripts/shared/config/config.h).
#   4. Runs every patches/libsmb2/shared/patch_*.py, then the platform
#      overlay patches/libsmb2/$PATCH_PLATFORM/patch_*.py when set. The tree
#      is fresh, so LIBSMB2_PATCH_FRESH=1 makes a patch that finds itself
#      already applied an error (see patches/_patchlib.py).
#
# Requires _versions.sh to be sourced first. Sets SMB2_SRC to the patched
# source root on return.
prepare_libsmb2_sources() {
  local build_dir="$1"
  local tarball="$LIBSMB2_SCRIPTS_ROOT/sources/cache/libsmb2-${LIBSMB2_COMMIT}.tar.gz"

  fetch_verified_tarball "libsmb2 @ ${LIBSMB2_COMMIT:0:12}" \
    "https://github.com/sahlberg/libsmb2/archive/${LIBSMB2_COMMIT}.tar.gz" \
    "$tarball" "$LIBSMB2_TARBALL_SHA256" LIBSMB2_TARBALL_SHA256 || return 1

  export SMB2_SRC="$build_dir/libsmb2-src"
  extract_tarball "$tarball" "$SMB2_SRC"

  cp "$LIBSMB2_SCRIPTS_ROOT/scripts/shared/config/config.h" "$SMB2_SRC/include/config.h"

  local patch_dirs=("$LIBSMB2_SCRIPTS_ROOT/patches/libsmb2/shared")
  if [ -n "${PATCH_PLATFORM:-}" ]; then
    patch_dirs+=("$LIBSMB2_SCRIPTS_ROOT/patches/libsmb2/$PATCH_PLATFORM")
  fi

  local p
  for dir in "${patch_dirs[@]}"; do
    [ -d "$dir" ] || continue
    for p in "$dir"/patch_*.py; do
      [ -e "$p" ] || continue
      echo "  Applying $(basename "$p")..."
      LIBSMB2_PATCH_FRESH=1 python3 "$p" "$SMB2_SRC"
    done
  done
}
