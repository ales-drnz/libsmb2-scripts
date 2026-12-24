// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"path/filepath"
	"strings"
	"testing"

	tea "github.com/charmbracelet/bubbletea"
)

func TestSettingsRoundTrip(t *testing.T) {
	// Point the user config dir at a temp dir so the test never touches the
	// real settings file.
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())

	if got := loadSettings(); got != (userSettings{}) {
		t.Fatalf("fresh loadSettings() = %+v, want defaults", got)
	}

	want := userSettings{KeepBuild: true, ForceDownload: false, SkipOnFailure: true}
	if err := saveSettings(want); err != nil {
		t.Fatal(err)
	}
	if got := loadSettings(); got != want {
		t.Fatalf("loadSettings() after save = %+v, want %+v", got, want)
	}
}

// TestTheOptionsAreSavedAtOnce: Space switches the one under the cursor and
// nothing else, and the next start finds it.
func TestTheOptionsAreSavedAtOnce(t *testing.T) {
	for i, o := range options() {
		t.Setenv("XDG_CONFIG_HOME", t.TempDir())
		m := press(initialModel(repoCtx(t)), "4")
		for range i {
			m = pressKey(m, downKey)
		}
		m = press(m, " ")
		var want userSettings
		*o.value(&want) = true
		if m.settings != want {
			t.Errorf("%s: %+v", o.title, m.settings)
		}
		if got := loadSettings(); got != want {
			t.Errorf("%s: saved %+v", o.title, got)
		}
	}
}

// TestEveryPatchCanBeRead: the list has each file of patches/, with a name and
// a sentence, and Enter opens the whole text.
func TestEveryPatchCanBeRead(t *testing.T) {
	m := press(initialModel(repoCtx(t)), "4")
	m = pressKey(m, tea.KeyRight)
	files, _ := filepath.Glob("../patches/libsmb2/*/patch_*.py")
	if len(files) == 0 || len(m.patches) != len(files) {
		t.Fatalf("%d patches for %d files", len(m.patches), len(files))
	}
	for i, p := range m.patches {
		if p.Label() == "" || len(p.Summary()) < 10 || strings.Contains(p.Summary(), "\n") {
			t.Errorf("%s: %q, %q", p.Name, p.Label(), p.Summary())
		}
		m.setCur = i
		open := pressKey(m, enterKey)
		if open.screen != scPatch || !viewHas(open, p.Label()) {
			t.Fatalf("Enter on %s opens screen %d", p.Name, open.screen)
		}
		if back := pressKey(open, tea.KeyEsc); back.screen != scSettings || back.setCur != i {
			t.Errorf("Esc from %s goes to screen %d, row %d", p.Name, back.screen, back.setCur)
		}
	}
}
