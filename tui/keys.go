// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The keys of each screen: the ones at the bottom of it, and all of them on ?.

package main

import (
	"strings"

	"github.com/charmbracelet/lipgloss"
)

// keyDoc is a key and what it does. brief is its text at the bottom of the
// screen, empty for a key that only ? lists.
type keyDoc struct{ key, brief, full string }

func (m model) keyDocs() []keyDoc {
	screens := keyDoc{"1-5", "tabs", "open a tab; Tab goes to the next one"}
	quit := keyDoc{"q", "quit", "quit, stopping what is running"}
	back := keyDoc{"esc", "back", "go back"}
	switch m.screen {
	case scTools:
		return []keyDoc{{"↑↓", "move", "move"}, {"⏎", "run", "run the tool"}, screens, quit}
	case scDocker:
		return []keyDoc{
			{"↑↓", "move", "move"}, {"⏎", "build", "build an image that is missing"},
			{"x", "delete", "delete the image; press it twice"}, {"X", "delete all", "delete every image; press it twice"},
			screens, quit}
	case scSettings:
		if m.setTab == setPatches {
			return []keyDoc{{"↑↓", "move", "move; PgUp, PgDn, Home and End too"}, {"←→", "section", "change section"},
				{"⏎", "read it whole", "read what the patch does, and why"}, screens, quit}
		}
		return []keyDoc{{"↑↓", "move", "move"}, {"←→", "section", "change section"},
			{"space", "switch", "switch the option; it is saved at once"}, screens, quit}
	case scPatch:
		return []keyDoc{{"↑↓", "scroll", "scroll; PgUp, PgDn, Home and End too"}, back, screens, quit}
	case scDeps:
		return []keyDoc{{"↑↓", "scroll", "scroll; PgUp, PgDn, Home and End too"}, screens, quit}
	case scDash:
		docs := []keyDoc{{"↑↓", "move", "move; the cursor follows the build again when it is back on it"}, {"⏎", "full log", "open the log"}}
		if m.buildActive() {
			return append(docs, keyDoc{"c", "cancel this", "cancel the build under the cursor; press it twice"},
				keyDoc{"x", "stop all", "stop every build; press it twice"}, quit)
		}
		return append(docs, back, screens, quit)
	case scReport:
		docs := []keyDoc{{"↑↓", "library", "change library"}, {"⏎", "log", "open the log of the library"}, {"L", "full log", "open the whole log"}}
		if m.buildActive() {
			return append(docs, keyDoc{"x", "stop", "stop the check; press it twice"}, quit)
		}
		return append(docs, back, screens, quit)
	case scLog:
		return []keyDoc{{"↑↓", "scroll", "scroll; PgUp, PgDn and Home too"}, {"End", "follow", "go to the end and follow it"}, back}
	}
	return []keyDoc{
		{"↑↓←→", "move", "move between platforms and architectures"}, {"space", "select", "select the architecture"},
		{"a", "platform", "select the whole platform"}, {"A", "all", "select everything this computer builds"},
		{"⏎", "", "build what is selected"}, screens, quit}
}

// helpLine is the keys at the bottom of the screen.
func (m model) helpLine() string {
	var pairs [][2]string
	for _, d := range m.keyDocs() {
		if d.brief != "" {
			pairs = append(pairs, [2]string{d.key, d.brief})
		}
	}
	return helpBar(m.w(), append(pairs, [2]string{"?", "keys"})...)
}

func (m model) viewKeys() string {
	var rows []string
	for _, d := range m.keyDocs() {
		rows = append(rows, keyCapStyle.Render(padTrunc(d.key, 8))+textStyle.Render(d.full))
	}
	return m.dialog("Keys", cAccent, strings.Join(rows, "\n"), nil, 0, [2]string{"any key", "closes"})
}

// dialog is a box in the middle of the screen, with its buttons.
func (m model) dialog(title string, c lipgloss.Color, body string, buttons []string, cur int, keys ...[2]string) string {
	w := maxInt(1, m.w()-8) // the borders and the padding
	if lipgloss.Width(body) > w {
		body = lipgloss.NewStyle().Width(w).Render(body)
	}
	parts := []string{lipgloss.NewStyle().Bold(true).Foreground(c).Render(title), "", body}
	if len(buttons) > 0 {
		cells := make([]string, len(buttons))
		for i, b := range buttons {
			cells[i] = pill(b, cAccent, i == cur)
		}
		parts = append(parts, "", strings.Join(cells, " "))
	}
	parts = append(parts, "", helpBar(w, keys...))
	box := lipgloss.NewStyle().Border(lipgloss.RoundedBorder()).BorderForeground(c).
		Padding(clampInt((m.height-18)/4, 0, 1), 3).Render(strings.Join(parts, "\n"))
	return lipgloss.Place(m.width, m.height, lipgloss.Center, lipgloss.Center, box)
}
