// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The Docker tab: the images of the toolchains, each with its state and size.
// One is built like any target, on the screen of a run; deleting happens in
// the background. An image belongs to the Dockerfile it was built from: after a
// change it is outdated, and the next build makes a new one.

package main

import (
	"fmt"
	"strings"

	tea "github.com/charmbracelet/bubbletea"
	"github.com/charmbracelet/lipgloss"
)

// dockerActionDoneMsg signals a finished background delete so the model can
// clear the busy flag and re-read the image status.
type dockerActionDoneMsg struct{ err error }

// dockerStateMsg carries the result of a background image-status query.
type dockerStateMsg struct {
	up    bool
	state map[string]dockerImageStatus
}

// startDockerRefresh reads the state of the daemon and of the images in the
// background: they are subprocesses, and in the key handler they would stall
// the screen. The last known state shows until the answer comes.
func (m *model) startDockerRefresh() {
	if m.ctx == nil {
		return
	}
	m.dockerChecking = true
	sub, ctx := m.sub, m.ctx
	go func() {
		st := dockerStateMsg{up: dockerDaemonRunning()}
		if st.up {
			st.state = ctx.queryDockerImages()
		}
		sub <- st
	}()
}

// onDisk is true when there is an image of the stage to delete.
func (st dockerImageStatus) onDisk() bool { return st.present || st.old > 0 }

// startDockerDelete removes the given stages in the background, then posts a
// dockerActionDoneMsg so Update refreshes the status.
func (m *model) startDockerDelete(stages []string, busy string) {
	if len(stages) == 0 || m.dockerBusy != "" {
		return
	}
	m.dockerBusy = busy
	sub := m.sub
	go func() {
		var err error
		for _, s := range stages {
			if e := deleteDockerImage(s); e != nil {
				err = e
			}
		}
		sub <- dockerActionDoneMsg{err}
	}()
}

// stagesOnDisk are the stages with an image to delete.
func (m model) stagesOnDisk() []string {
	var out []string
	for _, im := range dockerImages() {
		if m.dockerState[im.stage].onDisk() {
			out = append(out, im.stage)
		}
	}
	return out
}

func (m model) keyDocker(k string) (tea.Model, tea.Cmd) {
	im := dockerImages()[m.dockerCursor]
	switch k {
	case "up", "k":
		m.dockerCursor = maxInt(0, m.dockerCursor-1)
	case "down", "j":
		m.dockerCursor = clampInt(m.dockerCursor+1, 0, len(dockerImages())-1)
	case "esc":
		return m.leaveTo(scSelect)
	case "enter", " ":
		switch {
		case m.dockerBusy != "":
		case m.dockerState[im.stage].present:
			m.notice = "The " + im.label + " image is there: x deletes it"
		default:
			m.startRun([]string{"docker-image-" + im.stage})
		}
	case "x":
		switch {
		case !m.dockerState[im.stage].onDisk() || m.dockerBusy != "":
		case m.again("x"):
			m.startDockerDelete([]string{im.stage}, im.stage)
		default:
			m.notice = "Press x again to delete the " + im.label + " image"
		}
	case "X":
		switch n := len(m.stagesOnDisk()); {
		case n == 0 || m.dockerBusy != "":
		case m.again("X"):
			m.startDockerDelete(m.stagesOnDisk(), "all")
		default:
			m.notice = fmt.Sprintf("Press X again to delete all the images (%d)", n)
		}
	}
	return m, nil
}

func (m model) viewDocker() string {
	running := lipgloss.NewStyle().Foreground(cRun)
	body := func(w int) string {
		var b strings.Builder
		present := 0
		for _, st := range m.dockerState {
			if st.present {
				present++
			}
		}
		title := ""
		if m.dockerDaemonUp {
			title = fmt.Sprintf("%d of %d present", present, len(dockerImages()))
		}
		writeLine(&b, heading("IMAGES", title))
		writeLine(&b)
		for i, im := range dockerImages() {
			st := m.dockerState[im.stage]
			focused := i == m.dockerCursor
			mark, ms, size, ns := markOff, faintStyle, "missing", textStyle
			switch {
			case st.present:
				mark, ms, size = markOn, okStyle, st.size
			case st.old > 0:
				mark, ms, size = markPart, warnStyle, "outdated"
			}
			if m.dockerBusy == im.stage || (m.dockerBusy == "all" && st.onDisk()) {
				mark, ms, size = spinnerFrames[m.spinPos], running, "deleting"
			}
			if focused {
				ns = brightStyle
			}
			writeLine(&b, line(w, focused, []seg{{mark + " ", ms}, {padTrunc(im.label, 10), ns},
				{padTrunc(size, 10), ms}, {im.desc, dimStyle}}, seg{}))
		}
		return b.String()
	}

	var left string
	switch {
	case m.notice != "":
		left = warnStyle.Render(m.notice)
	case m.dockerChecking && !m.dockerChecked:
		left = running.Render(spinnerFrames[m.spinPos] + " Asking Docker")
	case !m.dockerDaemonUp:
		left = warnStyle.Render("Docker is not running: a build starts it")
	}
	button := pill("⏎ Build image", cOK, true)
	if m.dockerState[dockerImages()[m.dockerCursor].stage].present {
		button = pill("x Delete", cFail, true)
	}
	return m.layout(m.head(""), body, m.foot(left, button), -1)
}
