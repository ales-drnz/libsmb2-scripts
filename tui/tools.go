// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The Tools tab: what is done with the libraries of a release, and with the
// sources they are built from.

package main

import (
	"fmt"
	"strings"

	tea "github.com/charmbracelet/bubbletea"
)

// toolSections are the lists of the tab, each with the keys of its targets.
var toolSections = []struct {
	title string
	keys  []string
}{
	{"RELEASE", []string{"manifest", "verify", "compare"}},
	{"SERVERS", []string{"samba", "hostile"}},
	{"SOURCES", []string{"check-patches", "sources"}},
}

// tools are the targets of the tab, in the order of its rows.
func tools() []Target {
	var out []Target
	for _, s := range toolSections {
		for _, k := range s.keys {
			t, _ := targetByKey(k)
			out = append(out, t)
		}
	}
	return out
}

func (m model) keyTools(k string) (tea.Model, tea.Cmd) {
	rows := tools()
	switch k {
	case "up", "k":
		m.toolCur = maxInt(0, m.toolCur-1)
	case "down", "j":
		m.toolCur = clampInt(m.toolCur+1, 0, len(rows)-1)
	case "esc":
		return m.leaveTo(scSelect)
	case " ", "enter":
		t := rows[m.toolCur]
		if !t.Available() {
			m.notice = t.Label + " " + t.unavailReason()
			break
		}
		m.startRun([]string{t.Key})
	}
	return m, nil
}

// toolNote is what a tool needs, or for the manifest how much of a release is
// there.
func (m model) toolNote(t Target) string {
	switch {
	case !t.Available():
		return t.unavailReason()
	case t.Key == "manifest":
		here, all := m.ctx.libraries()
		return fmt.Sprintf("%d of %d libraries", here, all)
	}
	return t.Needs
}

func (m model) viewTools() string {
	body := func(w int) string {
		var b strings.Builder
		i := 0
		for n, s := range toolSections {
			if n > 0 {
				writeLine(&b)
			}
			writeLine(&b, heading(s.title, ""))
			writeLine(&b)
			for _, k := range s.keys {
				t, _ := targetByKey(k)
				mark, ms, ls := "→", accentStyle, textStyle
				if !t.Available() {
					mark, ms, ls = markNA, faintStyle, faintStyle
				}
				if i == m.toolCur {
					ls = brightStyle
				}
				writeLine(&b, line(w, i == m.toolCur, []seg{
					{mark + " ", ms}, {padTrunc(t.Label, 16), ls}, {t.Desc, dimStyle},
				}, seg{m.toolNote(t), faintStyle}))
				i++
			}
		}
		return b.String()
	}
	t := tools()[m.toolCur]
	button := pill("⏎ Run", cOK, true)
	if !t.Available() {
		button = pill("⏎ Run", cFaint, false)
	}
	left := dimStyle.Render(t.Note)
	if m.notice != "" {
		left = warnStyle.Render(m.notice)
	}
	return m.layout(m.head(""), body, m.foot(left, button), -1)
}
