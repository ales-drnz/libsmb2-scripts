// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The step a build is at, read from the lines its script prints.

package main

import (
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// buildSteps are the parts of a build, in the order the scripts go through
// them, each with how its lines start. An Apple build goes through the last
// three once for each slice. TestTheStepsMatchTheScripts keeps the starts
// equal to what the scripts print.
var buildSteps = []struct {
	name   string
	starts []string
}{
	{"sources", []string{"=== libsmb2: preparing sources", "Fetching "}},
	{"patches", []string{"Applying "}},
	{"OpenSSL", []string{"Configuring OpenSSL", "Building libcrypto"}},
	{"libsmb2", []string{"Compiling "}},
	{"link", []string{"Linking "}},
}

const stepOpenSSL = 3 // in buildSteps, counted from 1

var ansiRe = regexp.MustCompile(`\x1b\[[0-9;?]*[A-Za-z]`)

// plainLine is a line of a build without its colors, and with what a carriage
// return wrote over left out.
func plainLine(s string) string {
	s = ansiRe.ReplaceAllString(strings.TrimRight(s, "\r"), "")
	if i := strings.LastIndexByte(s, '\r'); i >= 0 {
		s = s[i+1:]
	}
	return strings.ReplaceAll(s, "\t", "    ")
}

// feed adds a line to the log of a build, its counts and its step.
func (it *item) feed(raw string) {
	l := plainLine(raw)
	it.log = append(it.log, l)
	it.cnt.add(classify(l))
	for i, s := range buildSteps {
		for _, start := range s.starts {
			if !strings.HasPrefix(strings.TrimSpace(l), start) {
				continue
			}
			n := i + 1
			switch {
			case n > it.step:
				it.step = n
			case n == stepOpenSSL && it.step > n && it.t.AppleOnly: // the next slice
				it.slice++
				it.step = n
			}
			return
		}
	}
}

// stateText is the state of a build in a few words.
func (it *item) stateText() string {
	switch {
	case it.status == stDone && it.size > 0:
		return "done, " + humanSize(it.size)
	case it.status != stBuilding:
		return statusWord(it.status)
	case it.t.kind == kImage:
		if l := dockerProgressLine(lastLogLine(it)); l != "" {
			return l
		}
	case it.t.Group == "Tools":
		return "running"
	case it.step > 0:
		s := fmt.Sprintf("%s, %d of %d", buildSteps[it.step-1].name, it.step, len(buildSteps))
		if it.t.AppleOnly && it.step >= stepOpenSSL {
			s = fmt.Sprintf("%d: %s", it.slice+1, s)
		}
		return s
	}
	return "starting"
}

// stepBar is a thin bar of the steps of a build. It says how many are behind,
// not how much time is left.
func (it *item) stepBar(w int, c lipgloss.TerminalColor) []seg {
	done := 0
	switch {
	case it.status == stDone:
		done = w
	case it.step > 0:
		done = w * it.step / (len(buildSteps) + 1)
	}
	return []seg{
		{strings.Repeat("━", done), lipgloss.NewStyle().Foreground(c)},
		{strings.Repeat("━", w-done), lipgloss.NewStyle().Foreground(cBorder)},
	}
}

// assetName is the file a target leaves in release_builds, "" for one that
// leaves no library.
func (t Target) assetName() string {
	switch {
	case t.kind == kAggregate:
		return ""
	case t.AppleOnly:
		return "libsmb2_" + t.Key + ".xcframework.zip"
	case t.Group == "Windows":
		return "libsmb2_" + t.Key + ".dll"
	case t.Group == "Android" || t.Group == "Linux" || t.Group == "OHOS" || t.Group == "Tizen":
		return "libsmb2_" + t.Key + ".so"
	}
	return ""
}

// releaseSize is the size of the library a build has just written, 0 for a
// target that writes none.
func releaseSize(ctx *buildCtx, it *item) int64 {
	name := it.t.assetName()
	if ctx == nil || name == "" {
		return 0
	}
	fi, err := os.Stat(filepath.Join(ctx.scriptsRoot, "release_builds", name))
	if err != nil || fi.ModTime().Before(it.start) {
		return 0
	}
	return fi.Size()
}

// libraries counts the libraries of a release in release_builds, and all of
// them.
func (c *buildCtx) libraries() (here, all int) {
	for _, t := range allTargets() {
		if name := t.assetName(); name != "" {
			all++
			if c != nil && fileExists(filepath.Join(c.scriptsRoot, "release_builds", name)) {
				here++
			}
		}
	}
	return here, all
}

func humanSize(b int64) string {
	const unit = 1024
	if b < unit {
		return fmt.Sprintf("%d B", b)
	}
	div, exp := int64(unit), 0
	for n := b / unit; n >= unit; n /= unit {
		div *= unit
		exp++
	}
	return fmt.Sprintf("%.1f %cB", float64(b)/float64(div), "KMGTPE"[exp])
}
