// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The Settings tab: the options of a build, and the patches every build
// applies. An option is saved as it is switched; the patches are there to be
// read, as dart_smb2 needs each one.

package main

import (
	"fmt"
	"strings"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
)

const (
	setOptions = iota
	setPatches
	setTabs // how many there are
)

// setRows is how many rows the open section has.
func (m model) setRows() int {
	if m.setTab == setPatches {
		return len(m.patches)
	}
	return len(options())
}

func (m model) keySettings(k string) (tea.Model, tea.Cmd) {
	last := maxInt(0, m.setRows()-1)
	switch k {
	case "esc":
		return m.leaveTo(scSelect)
	case "right", "l":
		m.setTab, m.setCur = (m.setTab+1)%setTabs, 0
	case "left", "h":
		m.setTab, m.setCur = (m.setTab+setTabs-1)%setTabs, 0
	case "up", "k":
		m.setCur = maxInt(0, m.setCur-1)
	case "down", "j":
		m.setCur = clampInt(m.setCur+1, 0, last)
	case "pgup":
		m.setCur = maxInt(0, m.setCur-8)
	case "pgdown":
		m.setCur = clampInt(m.setCur+8, 0, last)
	case "home", "g":
		m.setCur = 0
	case "end", "G":
		m.setCur = last
	case " ", "enter":
		if m.setTab == setPatches {
			if len(m.patches) > 0 {
				m.screen, m.patchScroll = scPatch, 0
			}
			break
		}
		v := options()[m.setCur].value(&m.settings)
		*v = !*v
		if m.ctx == nil {
			break
		}
		if err := saveSettings(m.settings); err != nil {
			m.notice = "Not saved: " + err.Error()
		}
	}
	return m, nil
}

func (m model) viewSettings() string {
	on := 0
	for _, o := range options() {
		if *o.value(&m.settings) {
			on++
		}
	}
	// The sections: the open one bright.
	var strip string
	for i, s := range [][2]string{
		{"Options", fmt.Sprintf(" %d/%d", on, len(options()))},
		{"Patches", fmt.Sprintf(" %d", len(m.patches))},
	} {
		ns, cs := dimStyle, faintStyle
		if i == m.setTab {
			ns, cs = titleStyle.Underline(true), accentStyle
		}
		strip += ns.Render(s[0]) + cs.Render(s[1]) + "   "
	}

	body := func(w int) string {
		var b strings.Builder
		name := func(i int) lipgloss.Style {
			if i == m.setCur {
				return brightStyle
			}
			return textStyle
		}
		if m.setTab == setPatches {
			for i, p := range m.patches {
				writeLine(&b, line(w, i == m.setCur, []seg{{padTrunc(p.Label(), 27), name(i)}, {p.Summary(), dimStyle}}, seg{}))
			}
			return b.String()
		}
		for i, o := range options() {
			mark, ms := markOff, dimStyle
			if *o.value(&m.settings) {
				mark, ms = markOn, okStyle
			}
			writeLine(&b, line(w, i == m.setCur, []seg{{mark + " ", ms}, {padTrunc(o.title, 21), name(i)}, {o.desc, dimStyle}}, seg{}))
		}
		return b.String()
	}

	left, button := dimStyle.Render("An option is saved as you switch it"), pill("⏎ Switch", cAccent, true)
	if m.setTab == setPatches {
		left, button = dimStyle.Render("Every build applies all of them: dart_smb2 needs each one"), pill("⏎ Read", cAccent, true)
	}
	if m.notice != "" {
		left = warnStyle.Render(m.notice)
	}
	return m.layout(m.head(strings.TrimRight(strip, " ")), body, m.foot(left, button), -1)
}

// ── the text of a patch ──────────────────────────────────────────────────────

func (m model) patchHead() string {
	p := m.patches[m.setCur]
	return m.head(titleStyle.Render(p.Label()) + dimStyle.Render("   "+p.Path()))
}

// patchLines is the text of the patch under the cursor, for w columns.
func (m model) patchLines(w int) []string {
	p := m.patches[m.setCur]
	return strings.Split(lipgloss.NewStyle().Width(maxInt(1, w)).Render(strings.TrimSpace(p.Title+"\n"+p.Body)), "\n")
}

func (m model) keyPatch(k string) (tea.Model, tea.Cmd) {
	page := m.room(m.patchHead(), m.foot("", ""))
	last := maxInt(0, len(m.patchLines(m.w()-2))-page)
	switch k {
	case "esc", "left", "h", "enter":
		m.screen = scSettings
	case "up", "k":
		m.patchScroll--
	case "down", "j":
		m.patchScroll++
	case "pgup":
		m.patchScroll -= page
	case "pgdown", " ":
		m.patchScroll += page
	case "home", "g":
		m.patchScroll = 0
	case "end", "G":
		m.patchScroll = last
	}
	m.patchScroll = clampInt(m.patchScroll, 0, last)
	return m, nil
}

func (m model) viewPatch() string {
	return m.layout(m.patchHead(), func(int) string {
		lines := m.patchLines(m.w() - 2)
		for i, l := range lines {
			lines[i] = textStyle.Render(strings.TrimRight(l, " "))
		}
		return strings.Join(lines, "\n")
	}, m.foot("", pill("esc Back", cAccent, true)), m.patchScroll)
}
