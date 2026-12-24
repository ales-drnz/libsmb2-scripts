// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"context"
	"fmt"
	"os/exec"
	"runtime"
	"strconv"
	"strings"
	"time"
)

// dockerProgressLine turns a captured `docker build` output line into a compact
// status. BuildKit plain progress prefixes each line with a step id and an
// elapsed timestamp ("#8 12.34 Setting up …"); strip both so the bare step text
// is what shows on the dashboard. Non-BuildKit / other lines pass through.
func dockerProgressLine(s string) string {
	s = strings.TrimSpace(s)
	if !strings.HasPrefix(s, "#") {
		return s
	}
	f := strings.Fields(s)
	rest := f[1:] // drop the "#<n>" step id
	if len(rest) > 0 {
		if _, err := strconv.ParseFloat(rest[0], 64); err == nil {
			rest = rest[1:] // drop the elapsed-seconds timestamp
		}
	}
	return strings.Join(rest, " ")
}

// dockerImage is one stage of docker/Dockerfile, an image of its own.
type dockerImage struct {
	stage string
	label string
	desc  string
}

// dockerImages are the stages, in the order of the Docker tab.
// TestDockerImagesAreTheStages keeps them equal to the Dockerfile's.
func dockerImages() []dockerImage {
	return []dockerImage{
		{"linux", "Linux", "Ubuntu 20.04, GCC for both architectures; OHOS too"},
		{"windows", "Windows", "llvm-mingw, for x86_64 and arm64"},
		{"tizen", "Tizen", "clang and lld 18; the Tizen 6.0 sysroot comes per build"},
		{"verify", "Verify", "binutils and LLVM, on the glibc of Ubuntu 20.04"},
	}
}

// dockerImageStatus is one image's on-disk state for the Docker tab.
type dockerImageStatus struct {
	present bool   // the one of the current Dockerfile
	size    string // of that one
	old     int    // the ones of earlier Dockerfiles
}

// queryDockerImages reads the state of the image of each stage. It runs
// docker: not for the render path.
func (c *buildCtx) queryDockerImages() map[string]dockerImageStatus {
	out := map[string]dockerImageStatus{}
	for _, im := range dockerImages() {
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		list, err := exec.CommandContext(ctx, "docker", "images", imageRepo(im.stage),
			"--format", "{{.Repository}}:{{.Tag}}\t{{.Size}}").Output()
		cancel()
		if err == nil {
			out[im.stage] = readImages(string(list), c.imageRef(im.stage))
		}
	}
	return out
}

// readImages is the state in the lines of `docker images`, one for each tag:
// ref is the one of the current Dockerfile.
func readImages(list, ref string) (st dockerImageStatus) {
	for _, l := range strings.Split(strings.TrimSpace(list), "\n") {
		switch name, size, _ := strings.Cut(l, "\t"); name {
		case "":
		case ref:
			st.present, st.size = true, size
		default:
			st.old++
		}
	}
	return st
}

// deleteDockerImage removes every image of a stage, the ones of earlier
// Dockerfiles included.
func deleteDockerImage(stage string) error {
	list, err := exec.Command("docker", "images", "-q", imageRepo(stage)).Output()
	if err != nil {
		return err
	}
	for _, id := range strings.Fields(string(list)) {
		if e := exec.Command("docker", "rmi", "-f", id).Run(); e != nil {
			err = e
		}
	}
	return err
}

// dockerStepMsg is the human description of a prepended Docker prep step, shown
// in the dashboard / verify prep banners.
func dockerStepMsg(key string) string {
	switch {
	case key == "docker-start":
		return "starting Docker"
	case strings.HasPrefix(key, "docker-image-"):
		stage := strings.TrimPrefix(key, "docker-image-")
		return "building the " + stage + " image"
	default:
		return "preparing build environment"
	}
}

// dockerRunning is dockerDaemonRunning, a package var so tests can simulate
// either case.
var dockerRunning = dockerDaemonRunning

// dockerDaemonRunning reports whether the Docker daemon is reachable. The query
// is bounded by a short timeout so a half-started daemon can't hang the caller.
func dockerDaemonRunning() bool {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	return exec.CommandContext(ctx, "docker", "info", "--format", "{{.ServerVersion}}").Run() == nil
}

// ensureDockerRunning makes sure the Docker daemon is up: if it isn't, it
// launches Docker for the current OS and waits (streaming progress to logf)
// until the daemon answers or a timeout elapses. Safe to call when Docker is
// already running — it returns immediately.
func ensureDockerRunning(logf func(string)) error {
	if dockerDaemonRunning() {
		logf("Docker daemon already running.")
		return nil
	}
	logf("Docker daemon is not running — launching Docker…")
	if err := startDockerDaemon(); err != nil {
		return fmt.Errorf("could not start Docker automatically (%v); start Docker manually and retry", err)
	}

	const timeout = 150 * time.Second
	logf("Waiting for the Docker daemon to become ready (first launch can take a minute)…")
	start := time.Now()
	nextTick := 8
	for time.Since(start) < timeout {
		if dockerDaemonRunning() {
			logf(fmt.Sprintf("Docker daemon ready after %ds.", int(time.Since(start).Seconds())))
			return nil
		}
		time.Sleep(2 * time.Second)
		if s := int(time.Since(start).Seconds()); s >= nextTick {
			logf(fmt.Sprintf("  …still starting (%ds)", s))
			nextTick = s + 8
		}
	}
	return fmt.Errorf("timed out after %s waiting for the Docker daemon to start", timeout)
}

// startDockerDaemon launches the platform's Docker service / desktop app. It
// returns once the launch was *initiated* — readiness is polled separately.
func startDockerDaemon() error {
	switch runtime.GOOS {
	case "darwin":
		// Docker Desktop registers as the "Docker" app.
		return exec.Command("open", "-a", "Docker").Run()
	case "windows":
		for _, p := range []string{
			`C:\Program Files\Docker\Docker\Docker Desktop.exe`,
			`C:\Program Files\Docker\Docker\frontend\Docker Desktop.exe`,
		} {
			if fileExists(p) {
				return exec.Command(p).Start()
			}
		}
		return fmt.Errorf("Docker Desktop.exe not found in the default location")
	case "linux":
		// Rootful systemd service is the common case; fall back to Docker
		// Desktop's per-user service. (A rootful start may need privileges — if
		// it fails, the caller surfaces a "start it manually" message.)
		if exec.Command("systemctl", "start", "docker").Run() == nil {
			return nil
		}
		if exec.Command("systemctl", "--user", "start", "docker-desktop").Run() == nil {
			return nil
		}
		return fmt.Errorf("could not start the docker service — try: sudo systemctl start docker")
	default:
		return fmt.Errorf("automatic start is unsupported on %s", runtime.GOOS)
	}
}
