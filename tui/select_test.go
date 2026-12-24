// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"slices"
	"testing"
)

// TestAvailabilityByHost locks what each kind of computer can run.
func TestAvailabilityByHost(t *testing.T) {
	docker := []string{"linux-x86_64", "linux-aarch64", "windows-x86_64", "windows-arm64", "ohos-arm64-v8a", "tizen-armv7l", "verify"}
	for _, h := range []struct {
		os      string
		ndk     bool
		yes, no []string
	}{
		{"linux", true, []string{"android-x86_64", "manifest", "compare", "samba", "hostile", "sources"}, []string{"macos", "ios", "tvos"}},
		{"linux", false, []string{"manifest"}, []string{"android-x86_64", "macos"}},
		{"darwin", true, []string{"macos", "ios", "tvos", "android-x86_64", "manifest", "compare"}, []string{"samba", "hostile"}},
		{"windows", true, nil, []string{"macos", "android-x86_64", "manifest", "compare", "samba", "hostile", "sources"}},
	} {
		onHost(t, h.os, h.ndk)
		check := func(keys []string, want bool) {
			for _, k := range keys {
				tg, ok := targetByKey(k)
				if !ok {
					t.Fatalf("no target %s", k)
				}
				if tg.Available() != want || (tg.unavailReason() == "") != want {
					t.Errorf("%s on %s (NDK %v): %v, %q", k, h.os, h.ndk, tg.Available(), tg.unavailReason())
				}
			}
		}
		check(append(slices.Clone(docker), h.yes...), true)
		check(h.no, false)
	}
}

// keysOf is what a build of the selection would run.
func keysOf(m model) []string {
	_, keys := m.selection()
	return keys
}

// TestSelecting: Space an architecture, a its platform, A all this computer
// builds; the same key again clears them.
func TestSelecting(t *testing.T) {
	onHost(t, "linux", false)
	m := newTestModel()
	m.focusKey("windows-arm64")
	if m = press(m, " "); !slices.Equal(keysOf(m), []string{"windows-arm64"}) {
		t.Errorf("Space selects %v", keysOf(m))
	}
	if m = press(m, "a"); !slices.Equal(keysOf(m), []string{"windows-x86_64", "windows-arm64"}) {
		t.Errorf("a selects %v", keysOf(m))
	}
	if m = press(m, "a"); len(keysOf(m)) != 0 {
		t.Errorf("a again leaves %v", keysOf(m))
	}
	want := []string{"linux-x86_64", "linux-aarch64", "windows-x86_64", "windows-arm64", "ohos-arm64-v8a", "ohos-x86_64", "tizen-armv7l", "tizen-x86_64"}
	if m = press(m, "A"); !slices.Equal(keysOf(m), want) {
		t.Errorf("A selects %v, not %v", keysOf(m), want)
	}
	if m = press(m, "A"); len(keysOf(m)) != 0 {
		t.Errorf("A again leaves %v", keysOf(m))
	}
}

// TestAnUnavailableTargetIsNotSelected, and its row says what it needs.
func TestAnUnavailableTargetIsNotSelected(t *testing.T) {
	onHost(t, "linux", false)
	m := newTestModel()
	m.focusKey("android-x86_64")
	if m = press(m, " "); len(keysOf(m)) != 0 {
		t.Errorf("Space selected %v", keysOf(m))
	}
	for _, s := range []string{"needs the NDK " + ndkRelease(), "needs a Mac", "NOT ON THIS COMPUTER"} {
		if !viewHas(m, s) {
			t.Errorf("no %q on screen:\n%s", s, m.View())
		}
	}
}

// TestEveryLibraryIsInTheList: the Build tab has the fourteen of a release.
func TestEveryLibraryIsInTheList(t *testing.T) {
	m := newTestModel()
	n := 0
	for _, p := range m.platforms() {
		for _, i := range p.archs {
			if m.targets[i].assetName() == "" {
				t.Errorf("%s leaves no library", m.targets[i].Key)
			}
			n++
		}
	}
	if _, all := m.ctx.libraries(); n != 14 || all != 14 {
		t.Errorf("%d in the list, %d in a release, not 14", n, all)
	}
}

// TestEnterWithNothingSelected says so, and starts nothing.
func TestEnterWithNothingSelected(t *testing.T) {
	m := pressKey(newTestModel(), enterKey)
	if m.screen != scSelect || !viewHas(m, "Nothing selected: Space") {
		t.Errorf("screen %d:\n%s", m.screen, m.View())
	}
}
