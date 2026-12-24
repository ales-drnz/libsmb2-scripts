// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// The state of the interface, its messages, and which screen gets a key or draws.

package main

import (
	"os/exec"
	"time"

	tea "github.com/charmbracelet/bubbletea"
)

type status int

const (
	stQueued status = iota
	stBuilding
	stDone
	stFailed
	stCancelled
	stSkipped // left out after an earlier failure
)

// item is one target of a run: its state, and what it printed.
type item struct {
	t         Target
	status    status
	start     time.Time
	end       time.Time
	log       []string
	cnt       counters  // the notes, warnings and errors in the log
	cmd       *exec.Cmd // the running process, for cancel
	container string    // the container it runs in, "" for none
	cancelled bool
	step      int   // the last of buildSteps it has reached, 0 for none
	slice     int   // the slices of an Apple build before this one
	size      int64 // of the library it wrote
}

// cancel stops a running build. The container first: the process group holds
// only the docker client, and the build inside would outlive it.
func cancel(it *item) {
	killContainer(it.container)
	if it.cmd != nil {
		killGroup(it.cmd)
	}
}

type screen int

const (
	scSelect screen = iota
	scTools
	scDocker
	scDash
	scLog
	scSettings
	scPatch
	scDeps
	scReport
	scQuit // not a screen: leaving the program
)

type tickMsg struct{}

type model struct {
	targets []Target
	ctx     *buildCtx
	sub     chan tea.Msg

	screen screen
	width  int
	height int

	// a line for the user until the next key, and the key that has to be
	// pressed again (see again)
	notice          string
	armed, wasArmed string
	keysOn          bool // the list of the keys is open

	// Build tab
	cur      int          // the target under the cursor, into targets
	selected map[int]bool // by index into targets

	// Tools tab
	toolCur int

	// dashboard
	run     []*item // the chosen build queue, in order
	queue   []int   // indices into run not yet started
	running int     // index into run currently building, or -1
	runCur  int     // the build under the cursor
	follow  bool    // the cursor goes with the running build
	runFrom screen  // the tab the run was started from
	spinPos int

	// log screen
	logIdx    int
	logScroll int
	logFollow bool
	logReturn screen // screen to go back to when leaving the log (dash or report)
	logFilter string // when set, the log shows only the lines about this library

	// Settings tab
	settings    userSettings
	setTab      int // setOptions or setPatches
	setCur      int // the row under the cursor
	patches     []PatchInfo
	patchScroll int // of the text of a patch

	// Deps tab
	depScroll int
	depVers   map[string]string // the pins of scripts/shared/_versions.sh and of the toolchains

	// report screen: a run of Verify or Compare
	report    []*libReport
	reportCur int
	reportAt  *libReport // the library the last line was about

	// Docker tab
	dockerCursor   int
	dockerState    map[string]dockerImageStatus // by stage
	dockerBusy     string                       // the stage being deleted, or "all"
	dockerDaemonUp bool
	dockerChecking bool // a query is in flight
	dockerChecked  bool // one has answered

	skipNote bool // builds were skipped after a failure
}

func initialModel(ctx *buildCtx) model {
	m := model{
		targets:  menuTargets(),
		ctx:      ctx,
		sub:      make(chan tea.Msg, 256),
		screen:   scSelect,
		width:    80,
		height:   24,
		selected: map[int]bool{},
		running:  -1,
		settings: loadSettings(),
	}
	if ctx != nil {
		m.depVers = readPins(ctx.scriptsRoot)
		m.patches = scanPatches(ctx.scriptsRoot)
	}
	m.cur = m.buildable()[0]
	return m
}

func (m model) Init() tea.Cmd {
	return tea.Batch(tickCmd(), listen(m.sub))
}

// listen waits for the next message of a goroutine: a build, or a query of
// Docker.
func listen(sub chan tea.Msg) tea.Cmd {
	return func() tea.Msg { return <-sub }
}

func tickCmd() tea.Cmd {
	return tea.Tick(120*time.Millisecond, func(time.Time) tea.Msg { return tickMsg{} })
}

func (m model) Update(msg tea.Msg) (tea.Model, tea.Cmd) {
	switch msg := msg.(type) {
	case tea.WindowSizeMsg:
		m.width, m.height = msg.Width, msg.Height
		if m.screen == scLog && m.logFollow {
			m.logScroll = m.maxScroll(m.run[m.logIdx])
		}
		return m, nil

	case tickMsg:
		m.spinPos = (m.spinPos + 1) % len(spinnerFrames)
		return m, tickCmd()

	case logLineMsg:
		if it := m.byKey(msg.key); it != nil {
			it.feed(msg.line)
			if it.t.report {
				m.feedReport(plainLine(msg.line))
			}
			if m.screen == scLog && m.run[m.logIdx] == it && m.logFollow {
				m.logScroll = m.maxScroll(it)
			}
		}
		return m, listen(m.sub)

	case procDoneMsg:
		m.finish(msg)
		m.startNext()
		return m, listen(m.sub)

	case dockerActionDoneMsg:
		m.dockerBusy = ""
		if msg.err != nil {
			m.notice = "Docker did not delete it: " + msg.err.Error()
		}
		m.startDockerRefresh()
		return m, listen(m.sub)

	case dockerStateMsg:
		m.dockerDaemonUp = msg.up
		m.dockerState = msg.state
		m.dockerChecking = false
		m.dockerChecked = true
		return m, listen(m.sub)

	case tea.KeyMsg:
		return m.handleKey(msg)
	}
	return m, nil
}

// finish records how a build ended. After a failure the ones left are skipped
// when the settings say so, and the ones that needed it always; a build the
// user cancelled skips none.
func (m *model) finish(msg procDoneMsg) {
	m.running = -1
	it := m.byKey(msg.key)
	if it == nil {
		return
	}
	it.end = time.Now()
	switch {
	case it.cancelled:
		it.status = stCancelled
	case msg.err == nil:
		it.status = stDone
		it.size = releaseSize(m.ctx, it)
	default:
		it.status = stFailed
		if len(it.log) == 0 { // it did not even start
			it.feed("error: " + msg.err.Error())
		}
		var left []int
		for _, i := range m.queue {
			if m.settings.SkipOnFailure || m.run[i].t.needs(it.t) {
				m.run[i].status = stSkipped
				m.skipNote = true
			} else {
				left = append(left, i)
			}
		}
		m.queue = left
	}
}

func (m model) handleKey(msg tea.KeyMsg) (tea.Model, tea.Cmd) {
	k := msg.String()
	if k == "ctrl+c" {
		m.killAll()
		return m, tea.Quit
	}
	m.wasArmed, m.armed, m.notice = m.armed, "", ""
	if m.keysOn {
		m.keysOn = false
		return m, nil
	}
	if k == "?" {
		m.keysOn = true
		return m, nil
	}
	if m.idle() {
		if dest, ok := m.tabKey(k); ok {
			return m.leaveTo(dest)
		}
	}
	if k == "q" && m.screen != scLog {
		if m.buildActive() && !m.again("q") {
			m.notice = "Press q again to stop the builds and quit"
			return m, nil
		}
		return m.leaveTo(scQuit)
	}
	switch m.screen {
	case scSelect:
		return m.keySelect(k)
	case scTools:
		return m.keyTools(k)
	case scDocker:
		return m.keyDocker(k)
	case scDash:
		return m.keyDash(k)
	case scLog:
		return m.keyLog(k)
	case scSettings:
		return m.keySettings(k)
	case scPatch:
		return m.keyPatch(k)
	case scDeps:
		return m.keyDeps(k)
	case scReport:
		return m.keyReport(k)
	}
	return m, nil
}

func (m *model) byKey(key string) *item {
	for _, it := range m.run {
		if it.t.Key == key {
			return it
		}
	}
	return nil
}

func (m model) View() string {
	if m.keysOn {
		return m.viewKeys()
	}
	switch m.screen {
	case scSelect:
		return m.viewSelect()
	case scTools:
		return m.viewTools()
	case scDocker:
		return m.viewDocker()
	case scDash:
		return m.viewDash()
	case scLog:
		return m.viewLog()
	case scSettings:
		return m.viewSettings()
	case scPatch:
		return m.viewPatch()
	case scDeps:
		return m.viewDeps()
	case scReport:
		return m.viewReport()
	}
	return ""
}
