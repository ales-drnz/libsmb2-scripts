// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
)

type tkind int

const (
	kNative    tkind = iota // bash script on the host
	kDocker                 // bash script inside a docker/Dockerfile stage image
	kImage                  // docker build of one stage image
	kAggregate              // expands to other targets
	kSelf                   // a step of the orchestrator itself
)

// Target is one buildable / publishable step. It carries everything needed to
// construct its command at run time — no Makefile in the loop.
type Target struct {
	Key       string
	Label     string
	Group     string
	Desc      string // one-line "what it does"
	Needs     string // what a tool runs with, for the Tools tab
	Note      string // more about a tool, when it is under the cursor
	AppleOnly bool   // needs macOS + Xcode
	NeedsNDK  bool   // needs the pinned Android NDK on the host
	LinuxOnly bool   // the sanitizer builds link as Linux does
	InMenu    bool   // shown in the interactive selector

	kind    tkind
	script  string
	env     []string // extra "K=V" pairs (ARCHS / ABIS selectors)
	members []string // for kAggregate
	image   string   // for kDocker / kImage: the docker/Dockerfile stage
	work    string   // the folder of the user's cache it works in, its last argument
	report  bool     // prints a line for each check of each library (report.go)
}

// hostOS is the OS the orchestrator runs on. A package var so tests can
// simulate other hosts.
var hostOS = runtime.GOOS

// ndkVersion is the Android NDK the build is pinned to: the NDK_VERSION
// default of scripts/shared/_versions.sh, the one place that names it
// (build_libsmb2_android.sh and the CI workflow read it there too).
var ndkVersion = pinnedNDKVersion()

func pinnedNDKVersion() string {
	root, err := findScriptsRoot()
	if err != nil {
		return ""
	}
	_, vars := versionDefaults(root)
	return vars["NDK_VERSION"]
}

// ndkFound reports whether build_libsmb2_android.sh will find a usable NDK.
// A package var so tests can simulate either case.
var ndkFound = findAndroidNDK

// findAndroidNDK repeats build_libsmb2_android.sh's lookup: NDK_HOME, then
// ANDROID_NDK_HOME, then ANDROID_NDK, else the usual SDK locations of
// NDK_VERSION (default ndkVersion); the NDK's source.properties must name
// that version unless ALLOW_ANY_NDK=1.
func findAndroidNDK() bool {
	version := os.Getenv("NDK_VERSION")
	if version == "" {
		version = ndkVersion
	}
	ndk := ""
	for _, v := range []string{"NDK_HOME", "ANDROID_NDK_HOME", "ANDROID_NDK"} {
		if ndk = os.Getenv(v); ndk != "" {
			break
		}
	}
	if ndk == "" {
		home, _ := os.UserHomeDir()
		for _, d := range []string{
			filepath.Join(home, "Library", "Android", "sdk", "ndk", version),
			filepath.Join(home, "Android", "Sdk", "ndk", version),
			"/opt/android-ndk-" + version,
			"/usr/local/lib/android/sdk/ndk/" + version,
		} {
			if st, err := os.Stat(d); err == nil && st.IsDir() {
				ndk = d
				break
			}
		}
	}
	if st, err := os.Stat(ndk); ndk == "" || err != nil || !st.IsDir() {
		return false
	}
	if os.Getenv("ALLOW_ANY_NDK") == "1" {
		return true
	}
	data, err := os.ReadFile(filepath.Join(ndk, "source.properties"))
	if err != nil {
		return false
	}
	for _, line := range strings.Split(string(data), "\n") {
		if k, v, ok := strings.Cut(line, "="); ok && strings.TrimSpace(k) == "Pkg.Revision" {
			return strings.TrimSpace(v) == version
		}
	}
	return false
}

// Available reports whether this target can run on the current host:
//   - Apple targets (macOS / iOS / tvOS) need macOS + Xcode.
//   - Other native scripts are bash + Unix tools — fine on macOS / Linux /
//     WSL, not on native Windows; Android also needs the pinned NDK.
//   - Docker targets (Linux / Windows cross builds) only need Docker.
func (t Target) Available() bool {
	switch {
	case t.AppleOnly:
		return hostOS == "darwin"
	case t.LinuxOnly:
		return hostOS == "linux"
	case t.kind == kNative:
		return hostOS != "windows" && (!t.NeedsNDK || ndkFound())
	default:
		return true
	}
}

// unavailReason explains, for the UI, why a target can't run here ("" when it
// can).
func (t Target) unavailReason() string {
	if t.Available() {
		return ""
	}
	if t.AppleOnly {
		return "needs macOS + Xcode"
	}
	if t.LinuxOnly {
		return "needs Linux"
	}
	if t.kind == kNative && hostOS == "windows" {
		return "needs macOS or Linux"
	}
	if t.NeedsNDK {
		version := os.Getenv("NDK_VERSION")
		if version == "" {
			version = ndkVersion
		}
		return "needs Android NDK " + version
	}
	return "unavailable on this host"
}

// ndkRelease is the name of the pinned NDK as its download page has it:
// 28.2.13676358 is r28c.
func ndkRelease() string {
	major, rest, ok := strings.Cut(ndkVersion, ".")
	minor, _, _ := strings.Cut(rest, ".")
	n, err := strconv.Atoi(minor)
	switch {
	case !ok || err != nil || n < 0 || n > 25:
		return ndkVersion
	case n == 0:
		return "r" + major
	}
	return "r" + major + string(rune('a'+n))
}

func (t Target) needsDocker() bool { return t.kind == kDocker }

// needs reports whether t cannot run after prep, a step of the Docker group,
// has failed.
func (t Target) needs(prep Target) bool {
	switch {
	case prep.kind == kImage:
		return t.kind == kDocker && t.image == prep.image
	case prep.kind == kSelf:
		return t.kind == kDocker || t.kind == kImage
	}
	return false
}

// fullLabel is the unambiguous name for flat views (logs / CLI), where there
// is no section header to provide the OS context.
func (t Target) fullLabel() string {
	if t.Group == "Tools" || t.Group == "Docker" {
		return t.Label
	}
	return t.Group + " " + t.Label
}

func allTargets() []Target {
	const (
		sMac     = "scripts/build_libsmb2_macos.sh"
		sIOS     = "scripts/build_libsmb2_ios.sh"
		sTVOS    = "scripts/build_libsmb2_tvos.sh"
		sOHOS    = "scripts/build_libsmb2_ohos.sh"
		sTizen   = "scripts/build_libsmb2_tizen.sh"
		sAndroid = "scripts/build_libsmb2_android.sh"
		sLinux   = "scripts/build_libsmb2_linux.sh"
		sWin     = "scripts/build_libsmb2_windows.sh"
	)
	return []Target{
		// ── macOS / iOS / tvOS (xcframeworks lipo into one artifact → single target) ──
		{Key: "macos", Label: "universal", Group: "macOS", AppleOnly: true, InMenu: true, kind: kNative, script: sMac,
			Desc: "arm64 + x86_64 universal xcframework"},
		{Key: "ios", Label: "device and simulator", Group: "iOS", AppleOnly: true, InMenu: true, kind: kNative, script: sIOS,
			Desc: "device arm64 + simulator arm64/x86_64 xcframework"},
		{Key: "tvos", Label: "device and simulator", Group: "tvOS", AppleOnly: true, InMenu: true, kind: kNative, script: sTVOS,
			Desc: "Apple TV arm64 + simulator arm64/x86_64 xcframework"},

		// ── Android (native — NDK on the host) ──
		{Key: "android-arm64-v8a", Label: "arm64-v8a", Group: "Android", InMenu: true, NeedsNDK: true, kind: kNative, script: sAndroid, env: []string{"ABIS=arm64-v8a"}},
		{Key: "android-armeabi-v7a", Label: "armeabi-v7a", Group: "Android", InMenu: true, NeedsNDK: true, kind: kNative, script: sAndroid, env: []string{"ABIS=armeabi-v7a"}},
		{Key: "android-x86_64", Label: "x86_64", Group: "Android", InMenu: true, NeedsNDK: true, kind: kNative, script: sAndroid, env: []string{"ABIS=x86_64"}},
		{Key: "android", Label: "all", Group: "Android", InMenu: true, kind: kAggregate,
			members: []string{"android-arm64-v8a", "android-armeabi-v7a", "android-x86_64"}},

		// ── OHOS (Docker — any host: the Linux image, linux/amd64 because the
		//    OpenHarmony SDK, which the script fetches, has x86_64 tools only) ──
		{Key: "ohos-arm64-v8a", Label: "arm64-v8a", Group: "OHOS", InMenu: true, kind: kDocker, image: "linux", script: sOHOS, env: []string{"ABIS=arm64-v8a"}},
		{Key: "ohos-x86_64", Label: "x86_64", Group: "OHOS", InMenu: true, kind: kDocker, image: "linux", script: sOHOS, env: []string{"ABIS=x86_64"}},
		{Key: "ohos", Label: "all", Group: "OHOS", InMenu: true, kind: kAggregate,
			members: []string{"ohos-arm64-v8a", "ohos-x86_64"}},

		// ── Tizen (Docker — any host: clang 18 against a sysroot of Tizen 6.0
		//    packages; armv7l is the TVs, x86_64 their emulator) ──
		{Key: "tizen-armv7l", Label: "armv7l", Group: "Tizen", InMenu: true, kind: kDocker, image: "tizen", script: sTizen, env: []string{"ARCHS=armv7l"}},
		{Key: "tizen-x86_64", Label: "x86_64", Group: "Tizen", InMenu: true, kind: kDocker, image: "tizen", script: sTizen, env: []string{"ARCHS=x86_64"}},
		{Key: "tizen", Label: "all", Group: "Tizen", InMenu: true, kind: kAggregate,
			members: []string{"tizen-armv7l", "tizen-x86_64"}},

		// ── Linux (Docker — any host; the ubuntu:20.04 stage keeps glibc 2.31) ──
		{Key: "linux-x86_64", Label: "x86_64", Group: "Linux", InMenu: true, kind: kDocker, image: "linux", script: sLinux, env: []string{"ARCHS=x86_64"}},
		{Key: "linux-aarch64", Label: "aarch64", Group: "Linux", InMenu: true, kind: kDocker, image: "linux", script: sLinux, env: []string{"ARCHS=aarch64"}},
		{Key: "linux", Label: "all", Group: "Linux", InMenu: true, kind: kAggregate,
			members: []string{"linux-x86_64", "linux-aarch64"}},

		// ── Windows (Docker — any host) ──
		{Key: "windows-x86_64", Label: "x86_64", Group: "Windows", InMenu: true, kind: kDocker, image: "windows", script: sWin, env: []string{"ARCHS=x86_64"}},
		{Key: "windows-arm64", Label: "arm64", Group: "Windows", InMenu: true, kind: kDocker, image: "windows", script: sWin, env: []string{"ARCHS=arm64"}},
		{Key: "windows", Label: "all", Group: "Windows", InMenu: true, kind: kAggregate,
			members: []string{"windows-x86_64", "windows-arm64"}},

		// ── Tools: a release, the servers and the sources (tools.go) ──
		{Key: "manifest", Label: "Manifest", Group: "Tools", kind: kNative, script: "scripts/write_manifest.sh",
			Desc: "write manifest.json and the checksums",
			Note: "Needs the fourteen libraries in release_builds"},
		{Key: "verify", Label: "Verify", Group: "Tools", kind: kDocker, image: "verify", script: "scripts/verify_binaries.sh", report: true,
			Desc: "the format, exports and imports of each", Needs: "Docker",
			Note: "Loads the libraries of this computer too"},
		{Key: "compare", Label: "Compare", Group: "Tools", kind: kNative, script: "verify/compare/run_local.sh", work: "compare", report: true,
			Desc: "what a library does beside the last release", Needs: "Docker",
			Note: "The library of this computer; the Build compares them all"},
		{Key: "samba", Label: "Samba", Group: "Tools", LinuxOnly: true, kind: kNative, script: "verify/samba/run_samba.sh", work: "samba",
			Desc: "listings, batches and interrupted calls", Needs: "Docker and clang",
			Note: "The patched sources with sanitizers, on SMB 2.1, 3.0.2 and 3.1.1"},
		{Key: "hostile", Label: "Hostile server", Group: "Tools", LinuxOnly: true, kind: kNative, script: "verify/hostile/run_sweep.sh", work: "hostile",
			Desc: "broken replies a client has to survive", Needs: "clang",
			Note: "The patched sources with sanitizers, one server for each case"},
		{Key: "check-patches", Label: "Check patches", Group: "Tools", kind: kNative, script: "scripts/check_patches.sh",
			Desc: "each patch applies, in any order", Needs: "a C compiler",
			Note: "On the pinned libsmb2, and what they touch compiles without warnings"},
		{Key: "sources", Label: "Export sources", Group: "Tools", kind: kNative, script: "scripts/export_sources.sh",
			Desc: "the patched tree dart_smb2 is bound to",
			Note: "Goes to sources/libsmb2-src"},

		// ── Non-menu (CLI / internal) ──
		{Key: "docker-image-linux", Label: "Build the Linux build image", Group: "Docker", kind: kImage, image: "linux"},
		{Key: "docker-image-windows", Label: "Build the Windows build image", Group: "Docker", kind: kImage, image: "windows"},
		{Key: "docker-image-tizen", Label: "Build the Tizen build image", Group: "Docker", kind: kImage, image: "tizen"},
		{Key: "docker-image-verify", Label: "Build the Verify image", Group: "Docker", kind: kImage, image: "verify"},
		{Key: "docker-start", Label: "Start Docker", Group: "Docker", kind: kSelf},

		// ── Aggregates (CLI convenience) ──
		{Key: "desktop-all", Label: "All desktop targets", Group: "Aggregate", kind: kAggregate, members: []string{"linux", "windows"}},
		{Key: "all", Label: "Everything + manifest", Group: "Aggregate", kind: kAggregate,
			members: []string{"macos", "ios", "tvos", "android", "ohos", "tizen", "desktop-all", "manifest"}},
	}
}

func targetByKey(key string) (Target, bool) {
	for _, t := range allTargets() {
		if t.Key == key {
			return t, true
		}
	}
	return Target{}, false
}

// menuTargets returns the targets of the Build tab.
func menuTargets() []Target {
	var out []Target
	for _, t := range allTargets() {
		if t.InMenu {
			out = append(out, t)
		}
	}
	return out
}
