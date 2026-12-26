# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# libcrypto, which every library links. Sourced by _helpers.sh.

# ── OpenSSL (libcrypto) ──────────────────────────────────────────────────────
# prepare_openssl_sources <build_dir>
#
# Downloads the pinned OpenSSL tarball into sources/cache/ (skipped when
# already there), checks its SHA-256 and extracts it into
# <build_dir>/openssl-src. Each architecture then builds out of tree with
# build_libcrypto, so one extracted copy serves them all. Sets OPENSSL_SRC.
prepare_openssl_sources() {
  local build_dir="$1"
  local tarball="$LIBSMB2_SCRIPTS_ROOT/sources/cache/openssl-${OPENSSL_VERSION}.tar.gz"

  fetch_verified_tarball "OpenSSL ${OPENSSL_VERSION}" \
    "https://github.com/openssl/openssl/releases/download/openssl-${OPENSSL_VERSION}/openssl-${OPENSSL_VERSION}.tar.gz" \
    "$tarball" "$OPENSSL_TARBALL_SHA256" OPENSSL_TARBALL_SHA256 || return 1

  export OPENSSL_SRC="$build_dir/openssl-src"
  extract_tarball "$tarball" "$OPENSSL_SRC"
}

# The Configure options every libcrypto is built with: a static library
# with only what libsmb2's EVP calls need around it — no shared library,
# engines, loadable modules or legacy provider, no apps, tests or docs, and
# no config file read at startup. -fPIC, as it lands in a shared library.
OPENSSL_CONFIGURE_OPTIONS=(
  no-shared no-module no-dso no-engine no-legacy no-deprecated
  no-apps no-tests no-docs no-ui-console no-autoload-config no-comp
  no-async no-ssl-trace no-filenames
  # Algorithms libsmb2 never asks for: the default provider links in every
  # one it is built with, so each one left out shrinks the library.
  no-aria no-bf no-blake2 no-camellia no-cast no-chacha no-cmp no-cms
  no-ct no-des no-dh no-dsa no-ec no-ecx no-idea no-md4 no-mdc2 no-ocb
  no-ocsp no-poly1305 no-rc2 no-rc4 no-rmd160 no-scrypt no-seed no-siphash
  no-sm2 no-sm3 no-sm4 no-srp no-ts no-whirlpool no-argon2 no-ml-dsa
  no-ml-kem no-slh-dsa
  -fPIC
  # One section per function and per object, as LIBSMB2_CFLAGS has: an
  # archive is linked by whole objects, and the links' --gc-sections /
  # -dead_strip then drop what of each nothing references.
  -ffunction-sections -fdata-sections
)

# build_libcrypto <out_dir> <Configure target> [Configure options...]
#
# Builds libcrypto.a for one architecture in <out_dir> from OPENSSL_SRC,
# with the compiler and tools the caller exports (CC, AR, RANLIB, ...).
# Leaves <out_dir>/libcrypto.a and the generated headers in
# <out_dir>/include, and sets OPENSSL_INCLUDES (generated headers first,
# then the source tree's) and LIBCRYPTO for the compile and link steps.
#
# SOURCE_DATE_EPOCH (its default is at the top of this file) pins the build
# date OpenSSL records in the library, so the same sources give the same
# bytes.
build_libcrypto() {
  local out="$1" target="$2"; shift 2
  local jobs="${JOBS:-$(nproc 2>/dev/null || sysctl -n hw.logicalcpu 2>/dev/null || echo 4)}"
  rm -rf "$out"
  mkdir -p "$out"
  echo "  Configuring OpenSSL ${OPENSSL_VERSION} ($target)..."
  (
    cd "$out" || exit 1
    export SOURCE_DATE_EPOCH
    perl "$OPENSSL_SRC/Configure" "$target" \
      "${OPENSSL_CONFIGURE_OPTIONS[@]}" "$@" > configure.log 2>&1 \
      || { cat configure.log >&2; exit 1; }
    echo "  Building libcrypto ($target)..."
    make -j"$jobs" build_generated > build.log 2>&1 \
      && make -j"$jobs" libcrypto.a >> build.log 2>&1 \
      || { tail -n 60 build.log >&2; exit 1; }
  )
  # shellcheck disable=SC2034  # read by the build scripts that source this
  OPENSSL_INCLUDES=("-I$out/include" "-I$OPENSSL_SRC/include")
  LIBCRYPTO="$out/libcrypto.a"
  [ -f "$LIBCRYPTO" ] || { echo "error: $LIBCRYPTO was not built" >&2; return 1; }
}
