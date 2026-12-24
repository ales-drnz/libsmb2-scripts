// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"strings"

	tea "github.com/charmbracelet/bubbletea"
)

func (m model) keyDeps(k string) (tea.Model, tea.Cmd) {
	page := m.room(m.depsHead(), m.foot("", ""))
	last := maxInt(0, len(m.depLines(m.w()))-page)
	switch k {
	case "esc":
		return m.leaveTo(scSelect)
	case "up", "k":
		m.depScroll--
	case "down", "j":
		m.depScroll++
	case "pgup":
		m.depScroll -= page
	case "pgdown", " ":
		m.depScroll += page
	case "home", "g":
		m.depScroll = 0
	case "end", "G":
		m.depScroll = last
	}
	m.depScroll = clampInt(m.depScroll, 0, last)
	return m, nil
}

// depLines is the whole list, for w columns.
func (m model) depLines(w int) []string {
	var lines []string
	category := ""
	for _, d := range dependencies() {
		if d.Category != category {
			if category != "" {
				lines = append(lines, "")
			}
			lines = append(lines, hdrStyle.Render(d.Category))
			category = d.Category
		}
		version := m.depVers[d.Pin]
		if version == "" {
			version = "not found"
		}
		lines = append(lines, truncate("  "+textStyle.Render(padTrunc(d.Name, 17))+accentStyle.Render(padTrunc(version, 16))+
			faintStyle.Render(padTrunc(d.License, 12))+dimStyle.Render(d.Purpose), w))
	}
	return lines
}

func (m model) depsHead() string {
	return m.head(heading("DEPENDENCIES", "each one pinned"))
}

func (m model) viewDeps() string {
	return m.layout(m.depsHead(), func(w int) string {
		return strings.Join(m.depLines(w), "\n")
	}, m.foot(dimStyle.Render("Most of the versions are in scripts/shared/_versions.sh"), ""), m.depScroll)
}
