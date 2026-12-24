// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The report of Verify and of Compare: a row for each library, and the checks
// of the one under the cursor, the failures first. Both scripts print a line
// for each check,
//
//	OK   libsmb2_linux-x86_64.so: stripped
//	WARN …   FAIL …   SKIP …
//
// which feedReport reads as they come. The other lines are only in the log.

package main

import (
	"fmt"
	"path"
	"regexp"
	"strings"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
)

// The results of a check, in the order the report lists them.
const (
	resFail = iota
	resWarn
	resSkip
	resOK
)

var results = []struct {
	word, glyph string
	style       lipgloss.Style
}{
	{"FAIL", "✗", failStyle},
	{"WARN", "⚠", warnStyle},
	{"SKIP", "∅", faintStyle},
	{"OK", "✓", okStyle},
}

// releaseFiles is the row of what is not about one library: the licences and
// the checksums.
const releaseFiles = "release files"

// libReport is what the checks said of one library.
type libReport struct {
	name   string
	checks [4][]string // by result
	log    []string    // every line about it
}

var (
	reCheck = regexp.MustCompile(`^(FAIL|WARN|SKIP|OK) +(.*)$`)
	reAsset = regexp.MustCompile(`^libsmb2_([A-Za-z0-9_-]+)\.(?:so|dll|dylib|xcframework\.zip)$`)
	reSlice = regexp.MustCompile(`^(ios|tvos|macos)(?:[-/ ]|$)`)
)

// libraryOf is the row a label belongs to, "" for a label that names none.
// own is false when the label says more than the library, as the slice of a
// framework does.
func libraryOf(label string) (name string, own bool) {
	if f := reAsset.FindStringSubmatch(path.Base(label)); f != nil {
		return f[1], true
	}
	if f := reSlice.FindStringSubmatch(label); f != nil {
		return f[1], label == f[1]
	}
	if label == "release" || strings.HasPrefix(label, "SHA256SUMS") {
		return releaseFiles, label == "release"
	}
	return "", false
}

// feedReport reads a line of the script into the report.
func (m *model) feedReport(l string) {
	f := reCheck.FindStringSubmatch(l)
	if f == nil {
		if m.reportAt != nil {
			m.reportAt.log = append(m.reportAt.log, l)
		}
		return
	}
	text := f[2]
	label, rest, ok := strings.Cut(text, ": ")
	name, own := libraryOf(label)
	if ok && own {
		text = rest
	}
	if name != "" {
		m.reportAt = m.reportRow(name)
	} else if m.reportAt == nil {
		m.reportAt = m.reportRow(releaseFiles)
	}
	r := m.reportAt
	r.log = append(r.log, l)
	for i, res := range results {
		if res.word == f[1] {
			r.checks[i] = append(r.checks[i], strings.TrimSpace(text))
		}
	}
}

// reportRow is the row of a library, a new one the first time.
func (m *model) reportRow(name string) *libReport {
	for _, r := range m.report {
		if r.name == name {
			return r
		}
	}
	r := &libReport{name: name}
	m.report = append(m.report, r)
	return r
}

// reportItem is the run item of the script itself.
func (m model) reportItem() *item {
	for _, it := range m.run {
		if it.t.report {
			return it
		}
	}
	return nil
}

func (m model) keyReport(k string) (tea.Model, tea.Cmd) {
	switch k {
	case "up", "k":
		m.reportCur = maxInt(0, m.reportCur-1)
	case "down", "j":
		m.reportCur = clampInt(m.reportCur+1, 0, maxInt(0, len(m.report)-1))
	case "enter":
		// What prepares the check, while it runs or when it failed.
		for _, it := range m.prepItems() {
			if it.status == stBuilding || it.status == stFailed {
				m.openLog(m.indexOf(it), "", scReport)
				return m, nil
			}
		}
		filter := ""
		if m.reportCur < len(m.report) {
			filter = m.report[m.reportCur].name
		}
		m.openLog(m.indexOf(m.reportItem()), filter, scReport)
	case "L":
		m.openLog(m.indexOf(m.reportItem()), "", scReport)
	case "x":
		switch {
		case !m.buildActive():
		case m.again("x"):
			m.abortAll()
		default:
			m.notice = "Press x again to stop the check"
		}
	case "esc":
		if !m.buildActive() {
			return m.leaveTo(m.runFrom)
		}
	}
	return m, nil
}

// reportHead is how the check is going, and its counts.
func (m model) reportHead() string {
	it := m.reportItem()
	var n [4]int
	for _, r := range m.report {
		for i, c := range r.checks {
			n[i] += len(c)
		}
	}
	glyph, gs := m.glyphFor(it.status)
	return m.head(gs.Render(glyph) + " " + titleStyle.Render(it.t.Label) + dimStyle.Render(
		"   "+it.stateText()+strings.TrimRight("   "+it.took(), " ")+"   ") + renderSegs(tally(n)))
}

func (m model) viewReport() string {
	it := m.reportItem()
	left, right := dimStyle.Render("Enter opens the log of the library"), pill("esc Back", cAccent, true)
	switch {
	case m.notice != "":
		left = warnStyle.Render(m.notice)
	case it.status == stFailed && len(it.log) > 0 && m.failures() == 0: // it stopped before a check
		left = failStyle.Render(lastLogLine(it))
	}
	if m.buildActive() {
		right = pill("x Stop", cFail, true)
	}
	head, foot := m.reportHead(), m.foot(left, right)
	room := m.room(head, foot)

	return m.layout(head, func(w int) string {
		var out []string
		for _, p := range m.prepItems() {
			glyph, gs := m.glyphFor(p.status)
			out = append(out, gs.Render(glyph+" "+dockerStepMsg(p.t.Key))+dimStyle.Render("   "+p.took()))
		}
		if len(m.report) == 0 {
			return strings.Join(append(out, "", dimStyle.Render("no check yet")), "\n")
		}

		// The libraries take at most half of the room, around the cursor.
		most := maxInt(3, (room-len(out)-2)/2)
		rowW := w
		if len(m.report) > most {
			rowW -= 2
		}
		var rows []string
		for i, r := range m.report {
			rows = append(rows, m.reportLine(r, rowW, i == m.reportCur))
		}
		if len(rows) > most {
			rows = strings.Split(scrollView(rows, most, clampInt(m.reportCur-most/2, 0, len(rows)-most), w), "\n")
		}
		r := m.report[clampInt(m.reportCur, 0, len(m.report)-1)]
		out = append(append(out, rows...), "", divider(r.name, "", w))

		var checks []string
		for i, res := range results {
			for _, c := range r.checks[i] {
				checks = append(checks, truncate(res.style.Render(res.glyph)+" "+textStyle.Render(c), w))
			}
		}
		if left := maxInt(1, room-len(out)); len(checks) > left {
			more := len(checks) - left + 1
			checks = append(checks[:left-1], dimStyle.Render(fmt.Sprintf("and %d more: Enter shows them", more)))
		}
		return strings.Join(append(out, checks...), "\n")
	}, foot, 0)
}

// failures counts the checks that failed.
func (m model) failures() (n int) {
	for _, r := range m.report {
		n += len(r.checks[resFail])
	}
	return n
}

// reportLine is the row of a library: its worst result, and its counts.
func (m model) reportLine(r *libReport, w int, cursor bool) string {
	var n [4]int
	worst := resOK
	for i := len(results) - 1; i >= 0; i-- {
		if n[i] = len(r.checks[i]); n[i] > 0 && i != resSkip {
			worst = i
		}
	}
	glyph, gs := results[worst].glyph, results[worst].style
	if r == m.reportAt && m.buildActive() {
		glyph, gs = m.glyphFor(stBuilding)
	}
	name := textStyle
	if cursor {
		name = brightStyle
	}
	return line(w, cursor, append([]seg{{glyph + " ", gs}, {padTrunc(r.name, 22), name}}, tally(n)...), seg{})
}

// tally is the counts of a row, one column for each result, so that they line
// up from row to row. A result with none is blank.
func tally(n [4]int) []seg {
	var out []seg
	for _, i := range []int{resOK, resWarn, resFail, resSkip} {
		text := strings.Repeat(" ", 8)
		if n[i] > 0 {
			text = fmt.Sprintf("%4d %s  ", n[i], results[i].glyph)
		}
		out = append(out, seg{text, results[i].style})
	}
	return out
}

func renderSegs(segs []seg) string {
	var b strings.Builder
	for _, s := range segs {
		b.WriteString(s.style.Render(s.text))
	}
	return b.String()
}
