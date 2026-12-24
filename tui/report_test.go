// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"os"
	"regexp"
	"slices"
	"strings"
	"testing"
)

// TestALineGoesToItsLibrary: the labels verify_binaries.sh prints.
func TestALineGoesToItsLibrary(t *testing.T) {
	for _, c := range []struct{ line, name, text string }{
		{"OK   libsmb2_linux-x86_64.so: stripped", "linux-x86_64", "stripped"},
		{"OK   /scripts/release_builds/libsmb2_linux-x86_64.so: loaded, 72 symbols resolved", "linux-x86_64", "loaded, 72 symbols resolved"},
		{"FAIL libsmb2_windows-arm64.dll: not stripped (3 COFF symbols)", "windows-arm64", "not stripped (3 COFF symbols)"},
		{"OK   libsmb2_ios.xcframework.zip: OpenSSL licence", "ios", "OpenSSL licence"},
		{"OK   ios-simulator/arm64 (minos 14.0): no libcrypto symbol exported", "ios", "ios-simulator/arm64 (minos 14.0): no libcrypto symbol exported"},
		{"OK   tvos-arm64: platform tvos", "tvos", "tvos-arm64: platform tvos"},
		{"OK   macos: framework symlinks preserved", "macos", "framework symlinks preserved"},
		{"OK   macos/x86_64: stripped", "macos", "macos/x86_64: stripped"},
		{"SKIP SHA256SUMS: not written yet (./build manifest)", releaseFiles, "SHA256SUMS: not written yet (./build manifest)"},
		{"FAIL SHA256SUMS does not match the files (rerun ./build manifest)", releaseFiles, "SHA256SUMS does not match the files (rerun ./build manifest)"},
	} {
		var m model
		m.feedReport(c.line)
		if len(m.report) != 1 || m.report[0].name != c.name {
			t.Errorf("%q: %+v", c.line, m.report)
			continue
		}
		if got := slices.Concat(m.report[0].checks[:]...); !slices.Equal(got, []string{c.text}) {
			t.Errorf("%q: %q", c.line, got)
		}
	}
}

// TestALineWithoutALabel is about the library of the line before it: what
// dlopen_test prints, and the end of a diff.
func TestALineWithoutALabel(t *testing.T) {
	m := newTestModel()
	m.showReport("verify", "OK   libsmb2_linux-x86_64.so: stripped", "FAIL missing symbol: smb2_batch", "a line of the log",
		"OK   libsmb2_linux-aarch64.so: stripped")
	r := m.report[0]
	if len(m.report) != 2 || !slices.Equal(r.checks[resFail], []string{"missing symbol: smb2_batch"}) || len(r.log) != 3 {
		t.Errorf("%+v", r)
	}
	// Enter shows the lines of that library, L all of them.
	if one := pressKey(m, enterKey); !viewHas(one, "a line of the log") || viewHas(one, "aarch64") {
		t.Errorf("the log of the library:\n%s", one.View())
	}
	if all := press(m, "L"); !viewHas(all, "libsmb2_linux-aarch64.so") {
		t.Errorf("the whole log:\n%s", all.View())
	}
}

// TestTheReportShowsTheFailuresFirst, and marks their library.
func TestTheReportShowsTheFailuresFirst(t *testing.T) {
	m := previewModel(repoCtx(t), 100, 30)
	scenes["compare"](&m)
	v := m.View()
	bad, good := strings.Index(v, "readdir ls5000"), strings.Index(v, "216 kept")
	if bad < 0 || good < bad || !strings.Contains(v, "✗ linux-x86_64") {
		t.Errorf("failure at %d, a check that passed at %d:\n%s", bad, good, v)
	}
}

// TestAReportThatDoesNotStart shows why at the bottom, and Enter its log.
func TestAReportThatDoesNotStart(t *testing.T) {
	m := newTestModel()
	m.showReport("compare")
	m.run[0].status = stFailed
	m.run[0].feed("error: gh is not signed in")
	if !viewHas(m, "gh is not signed in") {
		t.Errorf("no reason:\n%s", m.View())
	}
	if m = pressKey(m, enterKey); m.screen != scLog || !viewHas(m, "gh is not signed in") {
		t.Errorf("Enter:\n%s", m.View())
	}
}

// TestTheVerifyScriptsPrintWhatTheReportReads: every result goes through ok
// and fail, or starts with a word the report knows.
func TestTheVerifyScriptsPrintWhatTheReportReads(t *testing.T) {
	data, err := os.ReadFile("../scripts/verify/common.sh")
	if err != nil {
		t.Fatal(err)
	}
	for _, w := range regexp.MustCompile(`(?:ok|fail)\(\) \{ echo "([A-Z]+ +)\$\*"`).FindAllStringSubmatch(string(data), -1) {
		if !reCheck.MatchString(w[1] + "x") {
			t.Errorf("the report does not know %q", w[1])
		}
	}
	if !strings.Contains(string(data), `ok() { echo "OK   $*"; }`) {
		t.Error("ok() prints something else")
	}
}
