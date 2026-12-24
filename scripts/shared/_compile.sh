# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# Compiling libsmb2. Sourced by _helpers.sh.

# ── Shared compile + link pieces ─────────────────────────────────────────────
# Every platform compiles the same sources with the same flags; only the
# compiler, the target flags and the link step differ.

# libsmb2_sources — sets SOURCES to every lib/*.c of the patched tree except
# the Kerberos wrapper (no GSSAPI here). Call after prepare_libsmb2_sources.
libsmb2_sources() {
  SOURCES=()
  local f
  for f in "$SMB2_SRC"/lib/*.c; do
    case "$(basename "$f")" in
      krb5-wrapper.c) continue ;;
      *) SOURCES+=("$f") ;;
    esac
  done
  LIBSMB2_INCLUDES=(
    "-I$SMB2_SRC/include"
    "-I$SMB2_SRC/include/smb2"
    "-I$SMB2_SRC/lib"
  )
  # -w: upstream's own warnings (mostly unused parameters and signed
  # comparisons) are not ours to fix and fill the build log. It hides those
  # of the patched-in code as well: scripts/check_patches.sh compiles the
  # files the patches touch with warnings on, and CI runs it.
  #
  # Hardening: libsmb2 parses what a server it does not trust sends.
  # -fstack-protector-strong puts a canary in every function with an array
  # or an address taken, and _FORTIFY_SOURCE=2 (which needs -O2) checks the
  # memcpy / strcpy family against the sizes the compiler knows. The -U
  # comes first because some compilers (Ubuntu's gcc) define it already.
  # One section per function and per object lets the links' --gc-sections
  # / -dead_strip drop what nothing references.
  LIBSMB2_CFLAGS=(-O2 -DHAVE_CONFIG_H=1 -fPIC -w
    -fstack-protector-strong -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=2
    -ffunction-sections -fdata-sections)
}

# compile_objects <out_dir> <cc...> -- <flags...>
# Compiles SOURCES into <out_dir>/<name>.o, JOBS compilers at a time. The
# compiler may be several words (`xcrun clang`); `--` ends it. Waits on each
# PID so a failing compile stops the build, and avoids `wait -n`, which the
# bash 3.2 that macOS ships does not have.
compile_objects() {
  local out="$1"; shift
  local compiler=()
  while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do compiler+=("$1"); shift; done
  [ "$#" -gt 0 ] && shift
  local jobs="${JOBS:-$(nproc 2>/dev/null || sysctl -n hw.logicalcpu 2>/dev/null || echo 4)}"
  mkdir -p "$out"
  local pids=() status=0 src pid
  for src in "${SOURCES[@]}"; do
    "${compiler[@]}" -c "$src" "${LIBSMB2_INCLUDES[@]}" "${LIBSMB2_CFLAGS[@]}" "$@" \
      -o "$out/$(basename "${src%.c}").o" &
    pids+=($!)
    if [ "${#pids[@]}" -ge "$jobs" ]; then
      for pid in "${pids[@]}"; do wait "$pid" || status=1; done
      pids=()
    fi
  done
  for pid in "${pids[@]+"${pids[@]}"}"; do wait "$pid" || status=1; done
  [ "$status" -eq 0 ] || { echo "error: compilation failed" >&2; return 1; }
}

# write_export_lists <dir>
# Turns lib/libsmb2.syms of the patched tree (every public function of
# upstream, plus the ones the patches add: smb2_utimes, smb2_rename2,
# smb2_open2 and their _async forms, smb2_scripts_release) into the three
# linker formats, so each binary exports libsmb2's public API and nothing
# else:
#   <dir>/exports.ver  ELF version script (Linux, Android)
#   <dir>/exports.def  module-definition file (Windows)
#   <dir>/exports.txt  exported-symbols list (Apple, leading underscore)
write_export_lists() {
  local dir="$1" syms="$SMB2_SRC/lib/libsmb2.syms"
  [ -f "$syms" ] || { echo "error: $syms not found" >&2; return 1; }
  mkdir -p "$dir"
  {
    echo "{"
    echo "  global:"
    sed -e '/^[[:space:]]*$/d' -e 's/.*/    &;/' "$syms"
    echo "  local: *;"
    echo "};"
  } > "$dir/exports.ver"
  { echo "EXPORTS"; sed -e '/^[[:space:]]*$/d' -e 's/^/    /' "$syms"; } > "$dir/exports.def"
  sed -e '/^[[:space:]]*$/d' -e 's/^/_/' "$syms" > "$dir/exports.txt"
}

# ── The steps every build shares ─────────────────────────────────────────────

# need_tools <where they come from> <tool...>: stops the build when one is
# not there.
need_tools() {
  local where="$1" tool; shift
  for tool in "$@"; do
    command -v "$tool" >/dev/null || { echo "error: $tool not found ($where)." >&2; exit 1; }
  done
}

# clear_toolchain_env: OpenSSL's Configure reads the compiler, tools and flags
# from the environment. This drops any the caller exported, so libcrypto is
# built with those of the script alone, as in CI.
clear_toolchain_env() {
  unset CC CXX CPP AS LD AR RANLIB CROSS_COMPILE \
    CFLAGS CXXFLAGS CPPFLAGS ASFLAGS LDFLAGS LDLIBS ARFLAGS
}

# begin_build <name>: an empty BUILD_DIR (scripts/build-<name> unless the
# caller names one) with the patched libsmb2, OpenSSL and the export lists in
# it. Sets OUTPUT_DIR, where the libraries go.
begin_build() {
  BUILD_DIR="${BUILD_DIR:-$LIBSMB2_SCRIPTS_ROOT/scripts/build-$1}"
  OUTPUT_DIR="$LIBSMB2_SCRIPTS_ROOT/release_builds"
  echo "=== libsmb2: preparing sources ==="
  rm -rf "$BUILD_DIR"
  mkdir -p "$BUILD_DIR" "$OUTPUT_DIR"
  prepare_libsmb2_sources "$BUILD_DIR"
  prepare_openssl_sources "$BUILD_DIR"
  libsmb2_sources
  write_export_lists "$BUILD_DIR"
}

# build_each <function> <comma-separated list>: the function for each
# architecture of the list.
build_each() {
  local list one
  IFS=',' read -ra list <<< "$2"
  for one in "${list[@]}"; do
    echo ""
    "$1" "$one"
  done
}

# keep_library <built file> <name>: the library in OUTPUT_DIR.
keep_library() {
  cp "$1" "$OUTPUT_DIR/$2"
  echo "  Output: $OUTPUT_DIR/$2 ($(du -h "$OUTPUT_DIR/$2" | cut -f1))"
}

# end_build <what it left>: removes BUILD_DIR, unless KEEP_BUILD=1.
end_build() {
  echo ""
  echo "=== Done ==="
  echo "Output: $OUTPUT_DIR/$1"
  if [ "${KEEP_BUILD:-0}" != "1" ]; then rm -rf "$BUILD_DIR"; fi
}
