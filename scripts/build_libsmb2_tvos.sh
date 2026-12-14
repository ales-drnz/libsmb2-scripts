#!/usr/bin/env bash
# Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
# All rights reserved.
# Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

# =============================================================================
# build_libsmb2_tvos.sh
#
# build_libsmb2_ios.sh for tvOS (APPLE_OS=tvos), with the same options.
#
# Output: release_builds/libsmb2_tvos.xcframework.zip, with the slices
#   tvos-arm64                    (Apple TV)
#   tvos-arm64_x86_64-simulator   (Apple TV Simulator)
# =============================================================================

APPLE_OS=tvos exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/build_libsmb2_ios.sh" "$@"
