// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"
)

// TestTheStepOfABuild reads the lines the scripts print.
func TestTheStepOfABuild(t *testing.T) {
	android, _ := targetByKey("android-arm64-v8a")
	it := &item{t: android, status: stBuilding}
	if got := it.stateText(); got != "starting" {
		t.Errorf("before the first line: %q", got)
	}
	for _, c := range [][2]string{
		{"=== libsmb2: preparing sources ===", "sources, 1 of 5"},
		{"  Applying patch_batch.py...", "patches, 2 of 5"},
		{"  Fetching OpenSSL 3.5.10...", "patches, 2 of 5"}, // no step back
		{"  Configuring OpenSSL 3.5.10 (android-arm64)...", "OpenSSL, 3 of 5"},
		{"  Compiling arm64-v8a...", "libsmb2, 4 of 5"},
		{"lib/sync.c: In function 'x'", "libsmb2, 4 of 5"},
		{"  Linking arm64-v8a...", "link, 5 of 5"},
	} {
		if it.feed(c[0]); it.stateText() != c[1] {
			t.Errorf("after %q: %q, not %q", c[0], it.stateText(), c[1])
		}
	}
	// An Apple build makes OpenSSL and libsmb2 once for each slice.
	ios, _ := targetByKey("ios")
	it = &item{t: ios, status: stBuilding}
	for _, l := range []string{"  Configuring OpenSSL 3.5.10 (ios64-xcrun)...", "  Building libcrypto (ios64-xcrun)...", "  Linking device/arm64...",
		"  Configuring OpenSSL 3.5.10 (iossimulator-arm64-xcrun)...", "  Building libcrypto (iossimulator-arm64-xcrun)..."} {
		it.feed(l)
	}
	if got := it.stateText(); got != "2: OpenSSL, 3 of 5" {
		t.Errorf("in the second slice: %q", got)
	}
}

// TestTheStepsMatchTheScripts: a step is known by a line of the scripts, so
// each start is one they print.
func TestTheStepsMatchTheScripts(t *testing.T) {
	var all strings.Builder
	files, _ := filepath.Glob("../scripts/build_*.sh")
	shared, _ := filepath.Glob("../scripts/shared/*.sh")
	for _, f := range append(files, shared...) {
		data, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		all.Write(data)
	}
	for _, s := range buildSteps {
		for _, start := range s.starts {
			if !regexp.MustCompile(`echo " *` + regexp.QuoteMeta(start)).MatchString(all.String()) {
				t.Errorf("%s: no script prints %q", s.name, start)
			}
		}
	}
}

// TestTheLogHasNoEscapes: the colors and the tabs of a compiler moved the rest
// of the line, and a progress line kept all its versions.
func TestTheLogHasNoEscapes(t *testing.T) {
	it := &item{}
	it.feed("\x1b[1mmain.c:\x1b[0m\x1b[31m error:\x1b[0m no\tsuch file")
	it.feed(" 10%\r 50%\r100%\r")
	if it.log[0] != "main.c: error: no    such file" || it.log[1] != "100%" {
		t.Errorf("%q", it.log)
	}
	if it.cnt.errs != 1 {
		t.Errorf("%d errors", it.cnt.errs)
	}
}

// TestTheCursorFollowsTheBuild until it is moved off it.
func TestTheCursorFollowsTheBuild(t *testing.T) {
	m := running()
	if m = press(m, "k"); m.follow || m.runCur != 0 {
		t.Errorf("up: follow %v, row %d", m.follow, m.runCur)
	}
	if m = press(m, "j"); !m.follow || m.runCur != 1 {
		t.Errorf("back on the build: follow %v, row %d", m.follow, m.runCur)
	}
}

// TestTheRunShowsTheEndOfTheLog of the build under the cursor.
func TestTheRunShowsTheEndOfTheLog(t *testing.T) {
	m := running()
	if !viewHas(m, "Compiling x86_64 with gcc") {
		t.Errorf("no last line:\n%s", m.View())
	}
	m.run[1].feed("  Linking x86_64...")
	if !viewHas(m, "Linking x86_64") {
		t.Error("a new line does not show")
	}
	if m = press(m, "k"); viewHas(m, "Linking x86_64") {
		t.Error("the log of a build shows under another")
	}
}

// TestAKeyOnAnEmptyRun does not panic.
func TestAKeyOnAnEmptyRun(t *testing.T) {
	for _, k := range []string{"j", "k", "c", "x", " "} {
		m := newTestModel()
		m.screen = scDash
		_ = press(m, k).View()
	}
}

// TestTheTimeOfARun is from the first start to the last end.
func TestTheTimeOfARun(t *testing.T) {
	m := previewModel(nil, 80, 24)
	at := time.Now().Add(-time.Hour)
	m.run = []*item{
		{status: stDone, start: at, end: at.Add(2 * time.Minute)},
		{status: stDone, start: at.Add(2 * time.Minute), end: at.Add(5 * time.Minute)},
	}
	if got := m.runTitle(60); !strings.Contains(got, "5m 00s") || !strings.Contains(got, "2 of 2 done") {
		t.Errorf("%q", got)
	}
}

// TestAFailureSkipsWhatNeededIt: without the Linux image Linux cannot build,
// Windows and Android can. With the option on, nothing goes on.
func TestAFailureSkipsWhatNeededIt(t *testing.T) {
	for _, stop := range []bool{false, true} {
		m := previewModel(nil, 80, 24)
		m.queueUp("docker-image-linux", "linux-x86_64", "windows-x86_64", "android-x86_64")
		m.queue, m.settings.SkipOnFailure = []int{1, 2, 3}, stop
		m.finish(procDoneMsg{key: "docker-image-linux", err: errors.New("exit status 1")})
		want := []status{stFailed, stSkipped, stQueued, stQueued}
		if stop {
			want = []status{stFailed, stSkipped, stSkipped, stSkipped}
		}
		for i, it := range m.run {
			if it.status != want[i] {
				t.Errorf("option %v: %s is %s, not %s", stop, it.t.Key, statusWord(it.status), statusWord(want[i]))
			}
		}
		if len(m.queue) != 2 && !stop || len(m.queue) != 0 && stop {
			t.Errorf("option %v: %v left in the queue", stop, m.queue)
		}
	}
}

// The screen is drawn again at every line: it must not read the whole log each
// time, or a long build slows down with its own output.
func TestALongLogIsNotReadAtEveryLine(t *testing.T) {
	it := &item{status: stBuilding}
	for i := 0; i < 20000; i++ {
		it.log = append(it.log, "clang -O2 -fstack-protector-strong -c lib/smb2-cmd-negotiate.c -o negotiate.o")
	}
	start := time.Now()
	for i := 0; i < 100; i++ {
		if e := it.firstError(); e != "" {
			t.Fatalf("a build that has not failed shows %q", e)
		}
	}
	if took := time.Since(start); took > 200*time.Millisecond {
		t.Errorf("100 looks at a log of 20000 lines took %s", took)
	}
	it.log = append(it.log, "✗ the build stopped")
	it.status = stFailed
	if e := it.firstError(); e != "✗ the build stopped" {
		t.Errorf("the error of a failed build is %q", e)
	}
}
