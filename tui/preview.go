// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// ./build _preview: one screen on stdout, without a terminal.

package main

import (
	"fmt"
	"os"
	"slices"
	"strings"
	"time"

	"github.com/charmbracelet/lipgloss"
	"github.com/muesli/termenv"
)

// preview prints one scene, args being its name and "<width>x<height>": to see
// a layout, or for the pictures of the README.
func preview(ctx *buildCtx, args []string) error {
	name, w, h := "build", 100, 26
	if len(args) > 0 {
		name = args[0]
	}
	scene, ok := scenes[name]
	if !ok {
		var names []string
		for n := range scenes {
			names = append(names, n)
		}
		slices.Sort(names)
		return fmt.Errorf("no scene %q: %s", name, strings.Join(names, ", "))
	}
	if len(args) > 1 {
		if _, err := fmt.Sscanf(args[1], "%dx%d", &w, &h); err != nil {
			return fmt.Errorf("size %q is not <width>x<height>", args[1])
		}
	}
	if os.Getenv("CLICOLOR_FORCE") == "1" {
		// Every color as it is in the palette: without a terminal lipgloss
		// takes 16 at most.
		lipgloss.SetColorProfile(termenv.TrueColor)
	}
	m := previewModel(ctx, w, h)
	scene(&m)
	fmt.Println(m.View())
	return nil
}

// previewModel is the model a scene starts from: the defaults, whatever is
// saved on this computer, and an NDK.
func previewModel(ctx *buildCtx, w, h int) model {
	ndkFound = func() bool { return true }
	m := initialModel(ctx)
	m.settings = userSettings{}
	m.width, m.height = w, h
	return m
}

// pick selects targets by key.
func (m *model) pick(keys ...string) {
	for i, t := range m.targets {
		if slices.Contains(keys, t.Key) {
			m.selected[i] = true
		}
	}
}

// focusKey puts the cursor of the Build tab on a target.
func (m *model) focusKey(key string) {
	for i, t := range m.targets {
		if t.Key == key {
			m.cur = i
		}
	}
}

// focusTool puts the cursor of the Tools tab on a target.
func (m *model) focusTool(key string) {
	m.toolCur = slices.IndexFunc(tools(), func(t Target) bool { return t.Key == key })
}

// queueUp fills the run with targets, all queued.
func (m *model) queueUp(keys ...string) {
	for _, k := range keys {
		t, _ := targetByKey(k)
		m.run = append(m.run, &item{t: t})
	}
	m.screen, m.follow = scDash, true
}

// finished and going set the state of a build, with what it printed.
func (it *item) finished(st status, took time.Duration, lines ...string) {
	it.status, it.start, it.end = st, time.Now().Add(-took), time.Now()
	it.feedAll(lines)
}

func (it *item) going(since time.Duration, lines ...string) {
	it.status, it.start = stBuilding, time.Now().Add(-since)
	it.feedAll(lines)
}

func (it *item) feedAll(lines []string) {
	for _, l := range lines {
		it.feed(l)
	}
}

// showReport fills the report from lines of the script.
func (m *model) showReport(key string, lines ...string) {
	t, _ := targetByKey(key)
	it := &item{t: t}
	m.run, m.screen, m.runFrom = []*item{it}, scReport, scTools
	it.finished(stDone, 41*time.Second, lines...)
	for _, l := range lines {
		m.feedReport(l)
	}
	if m.failures() > 0 {
		it.status = stFailed
	}
}

// buildLines are the lines of a Linux build up to its objects.
var buildLines = []string{
	"=== libsmb2: preparing sources ===",
	"  Applying patch_alloc_failures.py...",
	"  Applying patch_batch.py...",
	"  Applying patch_wait_abort.py...",
	"=== libsmb2: building for Linux ===",
	"    Sources: 67 files",
	"",
	"  Configuring OpenSSL 3.5.10 (linux-x86_64)...",
	"  Building libcrypto (linux-x86_64)...",
	"  Compiling x86_64 with gcc...",
}

// scenes are the states a preview can draw. screens_test.go draws each one at
// several sizes.
var scenes map[string]func(m *model)

func init() { // not an initialiser: some scenes start from another
	scenes = map[string]func(m *model){
		"build": func(m *model) {
			m.pick("android-arm64-v8a", "linux-x86_64", "windows-x86_64")
			m.focusKey("android-armeabi-v7a")
		},
		"build-none": func(m *model) {},
		"build-all": func(m *model) {
			m.toggleSet(m.buildable())
			m.focusKey("tizen-x86_64")
		},
		"build-windows": func(m *model) { hostOS = "windows"; m.cur = m.buildable()[0] },
		"build-mac":     func(m *model) { hostOS = "darwin"; m.pick("macos", "ios"); m.focusKey("ios") },
		"tools":         func(m *model) { m.screen = scTools; m.focusTool("compare") },
		"keys":          func(m *model) { m.keysOn = true },
		"dash": func(m *model) {
			m.queueUp("android-arm64-v8a", "linux-x86_64", "windows-x86_64")
			m.run[0].finished(stDone, 58*time.Second, "  Linking arm64-v8a...")
			m.run[0].start, m.run[0].end = m.run[0].start.Add(-54*time.Second), m.run[0].end.Add(-54*time.Second)
			m.run[0].size = 1_992_294
			m.run[1].going(54*time.Second, buildLines...)
			m.running, m.runCur = 1, 1
		},
		"dash-all": func(m *model) { // more builds than rows
			m.queueUp("docker-image-linux", "docker-image-windows", "android-arm64-v8a", "android-armeabi-v7a", "android-x86_64",
				"linux-x86_64", "linux-aarch64", "windows-x86_64", "windows-arm64", "ohos-arm64-v8a", "ohos-x86_64", "tizen-armv7l", "tizen-x86_64")
			m.run[0].going(40*time.Second, "#7 12.5 Get:42 http://archive.ubuntu.com/ubuntu focal/main amd64 gcc-9 amd64 9.4.0 [7452 kB]")
			m.running = 0
		},
		"dash-apple": func(m *model) {
			m.queueUp("ios")
			m.run[0].going(3*time.Minute, "  Configuring OpenSSL 3.5.10 (ios64-xcrun)...", "  Compiling device/arm64 (arm64-apple-ios13.0)...",
				"  Linking device/arm64...", "  Configuring OpenSSL 3.5.10 (iossimulator-arm64-xcrun)...", "  Compiling simulator/arm64 (arm64-apple-ios14.0-simulator)...")
			m.running = 0
		},
		"dash-failed": func(m *model) {
			m.queueUp("docker-image-linux", "linux-x86_64", "android-arm64-v8a")
			m.run[0].finished(stDone, 70*time.Second)
			m.run[1].finished(stFailed, 40*time.Second, append(slices.Clone(buildLines),
				"lib/smb2-batch.c:212: undefined reference to `smb2_batch_next'", "collect2: error: ld returned 1 exit status")...)
			m.run[2].status = stSkipped
			m.runCur, m.follow, m.skipNote = 1, false, true
		},
		"log": func(m *model) {
			scenes["dash-failed"](m)
			for i := range 100 {
				m.run[1].feed(fmt.Sprintf("[%d/100] a line of the compiler that is much wider than the narrow terminals of the tests: -I/usr/include -O2 -fPIC -DNDEBUG", i+1))
			}
			m.openLog(1, "", scDash)
		},
		"settings":         func(m *model) { m.screen = scSettings; m.settings.SkipOnFailure = true },
		"settings-patches": func(m *model) { m.screen = scSettings; m.setTab = setPatches },
		"patch":            func(m *model) { scenes["settings-patches"](m); m.setCur = 1; m.screen = scPatch },
		"deps":             func(m *model) { m.screen = scDeps },
		"docker": func(m *model) {
			m.screen = scDocker
			m.dockerDaemonUp, m.dockerChecked = true, true
			m.dockerState = map[string]dockerImageStatus{
				"linux": {present: true, size: "612MB"}, "windows": {old: 1}, "verify": {present: true, size: "1.1GB"},
			}
			m.dockerCursor = 1
		},
		"docker-off": func(m *model) { m.screen = scDocker; m.dockerChecked = true },
		"verify": func(m *model) { // every library of a release
			lines := []string{"OK   release: COPYING and LICENCE-LGPL-2.1.txt", "OK   release: OpenSSL licence", "OK   SHA256SUMS: 17 files match"}
			for _, t := range allTargets() {
				if f := t.assetName(); f != "" {
					for _, c := range []string{"stripped", "stack protector, full RELRO (BIND_NOW)", "newest glibc symbol 2.25 (floor 2.31)",
						"exports all 72 bound symbols", "its 217 exports are all in verify/exports.txt", "no libcrypto symbol exported"} {
						lines = append(lines, "OK   "+f+": "+c)
					}
					if t.Key == "linux-aarch64" {
						lines = append(lines, "SKIP "+f+": dlopen needs an aarch64 host")
					}
				}
			}
			m.showReport("verify", lines...)
			m.reportCur = 11
		},
		"verify-failed": func(m *model) {
			m.showReport("verify",
				"OK   release: OpenSSL licence",
				"OK   libsmb2_linux-x86_64.so: stripped",
				"FAIL libsmb2_linux-x86_64.so: needs glibc 2.34, above the 2.31 floor",
				"FAIL missing symbol: smb2_batch",
				"OK   ios-arm64/arm64 (minos 13.0): exports all 72 bound symbols")
			m.reportCur = 1
		},
		"verify-prep": func(m *model) {
			m.queueUp("docker-image-verify", "verify")
			m.screen, m.runFrom = scReport, scTools
			m.run[0].going(12 * time.Second)
			m.running = 0
		},
		"compare": func(m *model) {
			m.showReport("compare",
				"OK   libsmb2_linux-x86_64.so: exports: 216 kept, 1 new",
				"OK   libsmb2_linux-x86_64.so: SMB 2.1, plain: 41 calls the same",
				"OK   libsmb2_linux-x86_64.so: SMB 2.1, signed: 41 calls the same",
				"OK   libsmb2_linux-x86_64.so: SMB 3.0.2, sealed: 41 calls the same",
				"WARN libsmb2_linux-x86_64.so: hostile slow_reply: was timeout, is accepted (expected)",
				"FAIL libsmb2_linux-x86_64.so: SMB 3.1.1, sealed: readdir ls5000: was 5002 entries, is 4988")
		},
	}
}
