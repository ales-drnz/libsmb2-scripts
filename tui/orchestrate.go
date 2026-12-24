// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
)

// buildCtx holds the resolved paths the build commands need. It replaces the
// Makefile's DOCKER_RUN machinery. Building needs only this repo: the
// binaries, manifest.json and SHA256SUMS land in release_builds/.
type buildCtx struct {
	scriptsRoot string // the libsmb2-scripts checkout (holds scripts/, docker/, tui/)
	settings    userSettings
}

func newBuildCtx() (*buildCtx, error) {
	sr, err := findScriptsRoot()
	if err != nil {
		return nil, err
	}
	return &buildCtx{scriptsRoot: sr, settings: loadSettings()}, nil
}

// imageRepo is the image name of one docker/Dockerfile stage.
func imageRepo(stage string) string { return "libsmb2-build-" + stage }

// imageRef tags a stage image with a hash of docker/Dockerfile, so editing
// the Dockerfile makes the orchestrator build a fresh image instead of
// reusing one with an older toolchain.
func (c *buildCtx) imageRef(stage string) string {
	tag := "latest"
	if data, err := os.ReadFile(filepath.Join(c.scriptsRoot, "docker", "Dockerfile")); err == nil {
		sum := sha256.Sum256(data)
		tag = hex.EncodeToString(sum[:6])
	}
	return imageRepo(stage) + ":" + tag
}

// dockerPlatform pins the linux stage to amd64: its gcc is the x86_64
// compiler and aarch64 is the cross one, so on an arm64 host it runs under
// emulation. The windows (llvm-mingw for either host arch) and verify
// stages run natively.
func dockerPlatform(stage string) []string {
	if stage == "linux" {
		return []string{"--platform=linux/amd64"}
	}
	return nil
}

// findScriptsRoot walks up from the executable and the CWD looking for the
// libsmb2-scripts checkout (identified by scripts/shared/_versions.sh).
func findScriptsRoot() (string, error) {
	roots := []string{mustGetwd()}
	if exe, err := os.Executable(); err == nil {
		roots = append(roots, filepath.Dir(exe))
	}
	for _, r := range roots {
		for dir := r; dir != "/" && dir != "."; dir = filepath.Dir(dir) {
			if fileExists(filepath.Join(dir, "scripts", "shared", "_versions.sh")) {
				return dir, nil
			}
		}
	}
	return "", fmt.Errorf("cannot locate the libsmb2-scripts root (scripts/shared/_versions.sh not found upwards of %s)", mustGetwd())
}

func mustGetwd() string {
	wd, err := os.Getwd()
	if err != nil {
		return "."
	}
	return wd
}

func fileExists(p string) bool {
	_, err := os.Stat(p)
	return err == nil
}

// knobEnv returns the session knobs as K=V pairs, from settings plus the
// environment (env wins, so `JOBS=2 ./build linux` still works).
func (c *buildCtx) knobEnv() []string {
	var env []string
	if v := os.Getenv("JOBS"); v != "" {
		env = append(env, "JOBS="+v)
	}
	if c.settings.KeepBuild || os.Getenv("KEEP_BUILD") == "1" {
		env = append(env, "KEEP_BUILD=1")
	}
	if c.settings.ForceDownload || os.Getenv("FORCE_DOWNLOAD") == "1" {
		env = append(env, "FORCE_DOWNLOAD=1")
	}
	return env
}

// pinEnv returns, as K=V pairs, what the environment overrides of the pins:
// every variable scripts/shared/_versions.sh takes from the environment
// (`${VAR:-default}`: LIBSMB2_RELEASE, LIBSMB2_COMMIT, OPENSSL_VERSION, ...)
// and SOURCE_DATE_EPOCH. A native build inherits the environment; a
// container does not, and without these `LIBSMB2_RELEASE=r99 ./build all`
// built the Docker targets as one release and the native ones as another.
func (c *buildCtx) pinEnv() []string {
	names, _ := versionDefaults(c.scriptsRoot)
	var env []string
	for _, name := range append(names, "SOURCE_DATE_EPOCH") {
		if v := os.Getenv(name); v != "" {
			env = append(env, name+"="+v)
		}
	}
	return env
}

// containerSeq numbers the containers of this process.
var containerSeq atomic.Uint64

// containerName returns a name no other container has, for the `docker run`
// of one target: the abort kills the container by it. The PID tells two
// orchestrators apart, the counter two runs of the same target.
func containerName(t Target) string {
	return fmt.Sprintf("libsmb2-build-%s-%d-%d", t.Key, os.Getpid(), containerSeq.Add(1))
}

// dockerRunArgs returns the `docker run` arguments of a kDocker target in a
// container called name. --init puts a small init at PID 1, which reaps
// what the build leaves behind and passes signals on; bash at PID 1 would
// ignore them.
func (c *buildCtx) dockerRunArgs(t Target, name string) []string {
	args := append([]string{"run", "--rm", "--init", "--name", name}, dockerPlatform(t.image)...)
	// Run as the calling user, so release_builds/ stays theirs.
	if hostOS != "windows" {
		args = append(args, "-u", fmt.Sprintf("%d:%d", os.Getuid(), os.Getgid()))
	}
	env := append(c.knobEnv(), c.pinEnv()...)
	for _, kv := range append(env, t.env...) {
		args = append(args, "-e", kv)
	}
	return append(args,
		"-v", c.scriptsRoot+":/scripts",
		"-w", "/scripts",
		c.imageRef(t.image),
		"bash", "./"+t.script,
	)
}

// killContainer stops a container started by command, and with it every
// process of the build inside. Killing the `docker run` client alone leaves
// the container running: the build went on writing into the build
// directory that the next run starts by removing.
func killContainer(name string) {
	if name == "" {
		return
	}
	_ = exec.Command("docker", "kill", name).Run()
}

// command builds the *exec.Cmd for one concrete (non-aggregate) target, and
// returns the name of the container it runs in ("" when it runs in none).
func (c *buildCtx) command(t Target) (*exec.Cmd, string) {
	switch t.kind {
	case kImage:
		args := append([]string{"build"}, dockerPlatform(t.image)...)
		args = append(args, "--target", t.image, "-t", c.imageRef(t.image), "./docker/")
		cmd := exec.Command("docker", args...)
		cmd.Dir = c.scriptsRoot
		return cmd, ""

	case kDocker:
		name := containerName(t)
		cmd := exec.Command("docker", c.dockerRunArgs(t, name)...)
		cmd.Dir = c.scriptsRoot
		return cmd, name

	case kSelf:
		exe, err := os.Executable()
		if err != nil {
			exe = os.Args[0]
		}
		cmd := exec.Command(exe, "_"+t.Key)
		cmd.Dir = c.scriptsRoot
		return cmd, ""

	default: // kNative
		args := []string{"./" + t.script}
		if t.work != "" {
			args = append(args, workDir(t.work))
		}
		cmd := exec.Command("bash", args...)
		cmd.Dir = c.scriptsRoot
		cmd.Env = append(os.Environ(), append(c.knobEnv(), t.env...)...)
		return cmd, ""
	}
}

// workDir is where a tool that needs a folder outside the checkout works. The
// script creates it.
func workDir(name string) string {
	base, err := os.UserCacheDir()
	if err != nil {
		base = os.TempDir()
	}
	return filepath.Join(base, "libsmb2-build", name)
}

// imageMissing reports whether a stage image needs building.
func (c *buildCtx) imageMissing(stage string) bool {
	return exec.Command("docker", "image", "inspect", c.imageRef(stage)).Run() != nil
}

// expand resolves keys → concrete targets: aggregates flatten (depth-first,
// deduped), and the docker-image-<stage> step of every missing image a
// requested target runs in is prepended once. A target this host cannot run
// is an error when it was asked for by name, and is left out when it comes
// from an aggregate (`./build all` on Linux skips macOS and iOS): skipped
// lists those, as "<key>: <reason>". An aggregate named explicitly that
// leaves nothing to run (`./build android` without the NDK) is an error too;
// `all` never is. When anything was skipped, the manifest that `all` ends
// with is left out as well, since it would describe a partial release; named
// explicitly (`./build manifest`), it still runs.
func (c *buildCtx) expand(keys []string) (out []Target, skipped []string, err error) {
	seen, skippedSeen := map[string]bool{}, map[string]bool{}
	var reasons []string // why the key being walked lost targets
	var walk func(key string, fromAggregate bool) (int, error)
	// walk returns how many targets under key can run on this host.
	walk = func(key string, fromAggregate bool) (int, error) {
		t, ok := targetByKey(key)
		if !ok {
			return 0, fmt.Errorf("unknown target %q (try: ./build list)", key)
		}
		if t.kind == kAggregate {
			n := 0
			for _, m := range t.members {
				k, err := walk(m, true)
				if err != nil {
					return 0, err
				}
				n += k
			}
			return n, nil
		}
		if !t.Available() {
			if !fromAggregate {
				return 0, fmt.Errorf("target %q: %s", key, t.unavailReason())
			}
			reasons = append(reasons, t.Key+": "+t.unavailReason())
			if !skippedSeen[t.Key] {
				skippedSeen[t.Key] = true
				skipped = append(skipped, t.Key+": "+t.unavailReason())
			}
			return 0, nil
		}
		if !seen[t.Key] {
			seen[t.Key] = true
			out = append(out, t)
		}
		return 1, nil
	}
	manifestNamed := false
	for _, k := range keys {
		k = strings.TrimSpace(k)
		reasons = nil
		n, err := walk(k, false)
		if err != nil {
			return nil, nil, err
		}
		if n == 0 && k != "all" {
			return nil, nil, fmt.Errorf("target %q: nothing in it can run on this host (%s)", k, strings.Join(reasons, "; "))
		}
		if k == "manifest" {
			manifestNamed = true
		}
	}
	if len(skipped) > 0 && seen["manifest"] && !manifestNamed {
		kept := out[:0]
		for _, t := range out {
			if t.Key != "manifest" {
				kept = append(kept, t)
			}
		}
		out = kept
		skipped = append(skipped, "manifest: the release would be partial (run ./build manifest once all fourteen binaries are in release_builds/)")
	}

	var images []Target
	for _, t := range out {
		if !t.needsDocker() {
			continue
		}
		key := "docker-image-" + t.image
		if seen[key] || !c.imageMissing(t.image) {
			continue
		}
		seen[key] = true
		img, _ := targetByKey(key)
		images = append(images, img)
	}
	// Without the daemon every image looks missing: it starts first, and an
	// image that is there builds again from its cache.
	if len(images) > 0 && !dockerRunning() {
		start, _ := targetByKey("docker-start")
		images = append([]Target{start}, images...)
	}
	out = append(images, out...)
	return out, skipped, nil
}
