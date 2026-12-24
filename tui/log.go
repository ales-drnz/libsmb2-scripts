// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The log of a build, live or finished.

package main

import (
	"fmt"

	tea "github.com/charmbracelet/bubbletea"
)

func (m model) keyLog(k string) (tea.Model, tea.Cmd) {
	it := m.run[m.logIdx]
	page := m.logViewHeight()
	switch k {
	case "esc", "left", "h", "q":
		m.screen = m.logReturn
	case "up", "k":
		if m.logScroll > 0 {
			m.logScroll--
		}
		m.logFollow = false
	case "down", "j":
		if m.logScroll < m.maxScroll(it) {
			m.logScroll++
		}
		m.logFollow = m.logScroll >= m.maxScroll(it)
	case "pgup":
		m.logScroll -= page
		if m.logScroll < 0 {
			m.logScroll = 0
		}
		m.logFollow = false
	case "pgdown", " ":
		m.logScroll += page
		if m.logScroll > m.maxScroll(it) {
			m.logScroll = m.maxScroll(it)
		}
		m.logFollow = m.logScroll >= m.maxScroll(it)
	case "home", "g":
		m.logScroll = 0
		m.logFollow = false
	case "end", "G":
		m.logScroll = m.maxScroll(it)
		m.logFollow = true
	}
	return m, nil
}

func (m model) logHead() string {
	it := m.run[m.logIdx]
	if m.logFilter != "" {
		return m.head(titleStyle.Render(m.logFilter) + dimStyle.Render("   its part of the log of "+it.name()))
	}
	glyph, gs := m.glyphFor(it.status)
	return m.head(gs.Render(glyph) + " " + titleStyle.Render(it.name()) + dimStyle.Render("   "+it.stateText()+"   "+it.took()))
}

func (m model) viewLog() string {
	lines := m.logLines(m.run[m.logIdx])
	h := m.logViewHeight()
	start := clampInt(m.logScroll, 0, maxInt(0, len(lines)-h))
	pos := fmt.Sprintf("Lines %d to %d of %d", minInt(start+1, len(lines)), minInt(start+h, len(lines)), len(lines))
	right := ""
	if m.logFollow {
		right = accentStyle.Render("following")
	}
	return m.layout(m.logHead(), func(w int) string {
		out := make([]string, len(lines))
		for i := start; i < minInt(start+h, len(lines)); i++ { // the others are not drawn
			out[i] = logLine(lines[i], w-2, false)
		}
		return scrollView(out, h, start, w)
	}, m.foot(dimStyle.Render(pos), right), 0)
}

// logLine is a line of a log, colored by what it says. The last one of a
// running build is bright.
func logLine(l string, w int, last bool) string {
	st := logStyle
	switch classify(l) {
	case clErr:
		st = failStyle
	case clWarn:
		st = warnStyle
	case clInfo:
		st = accentStyle
	default:
		if last {
			st = textStyle
		}
	}
	return st.Render(truncate(plainLine(l), w))
}

func (m model) logViewHeight() int { return m.room(m.logHead(), m.foot("", "")) }

func (m model) maxScroll(it *item) int {
	return maxInt(0, len(m.logLines(it))-m.logViewHeight())
}

// logLines returns the lines to show: the whole log, or with logFilter set
// (Enter on a library of a report) the ones about that library.
func (m model) logLines(it *item) []string {
	if m.logFilter != "" {
		for _, r := range m.report {
			if r.name == m.logFilter {
				return r.log
			}
		}
	}
	return it.log
}

// openLog switches to the log screen for run item ri, optionally only the
// lines about one library (filter), and remembers ret to return to on exit.
func (m *model) openLog(ri int, filter string, ret screen) {
	if ri < 0 || ri >= len(m.run) {
		return
	}
	m.screen = scLog
	m.logReturn = ret
	m.logFilter = filter
	m.logIdx = ri
	m.logFollow = true
	m.logScroll = m.maxScroll(m.run[ri])
}
