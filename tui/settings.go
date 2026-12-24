// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"encoding/json"
	"os"
	"path/filepath"
)

// userSettings is the persisted build configuration, a JSON file in the
// user's config dir. Environment variables (JOBS=…, KEEP_BUILD=1, …) still
// override it per invocation: see buildCtx.knobEnv.
type userSettings struct {
	// Keep intermediate build directories after a build (KEEP_BUILD=1).
	KeepBuild bool `json:"keepBuild"`
	// Redownload the pinned tarballs even when cached (FORCE_DOWNLOAD=1).
	ForceDownload bool `json:"forceDownload"`
	// On a build failure, mark every still-queued build as skipped instead of
	// attempting it.
	SkipOnFailure bool `json:"skipOnFailure"`
}

// option is a switch of the Settings tab.
type option struct {
	title, desc string
	value       func(*userSettings) *bool
}

// options are the switches, all off by default.
func options() []option {
	return []option{
		{"Keep build trees", "leave the objects of a build in scripts/build-<platform>",
			func(s *userSettings) *bool { return &s.KeepBuild }},
		{"Force re-download", "download the libsmb2 and OpenSSL sources again",
			func(s *userSettings) *bool { return &s.ForceDownload }},
		{"Stop at a failure", "skip the builds left when one fails",
			func(s *userSettings) *bool { return &s.SkipOnFailure }},
	}
}

// settingsPath returns <user-config>/libsmb2-build/settings.json.
func settingsPath() (string, error) {
	dir, err := os.UserConfigDir()
	if err != nil {
		return "", err
	}
	return filepath.Join(dir, "libsmb2-build", "settings.json"), nil
}

// loadSettings reads the persisted settings, falling back to defaults when
// the file is absent or unreadable.
func loadSettings() userSettings {
	p, err := settingsPath()
	if err != nil {
		return userSettings{}
	}
	data, err := os.ReadFile(p)
	if err != nil {
		return userSettings{}
	}
	var us userSettings
	if json.Unmarshal(data, &us) != nil {
		return userSettings{}
	}
	return us
}

// saveSettings persists the settings, creating the config dir when needed.
func saveSettings(us userSettings) error {
	p, err := settingsPath()
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		return err
	}
	data, err := json.MarshalIndent(us, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(p, data, 0o644)
}
