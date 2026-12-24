// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"testing"
)

// TestDockerImagesAreTheStages: the Docker tab lists the stages of the
// Dockerfile, and each has its target.
func TestDockerImagesAreTheStages(t *testing.T) {
	data, err := os.ReadFile("../docker/Dockerfile")
	if err != nil {
		t.Fatal(err)
	}
	var stages, listed []string
	for _, f := range regexp.MustCompile(`(?m)^FROM \S+ AS (\S+)$`).FindAllStringSubmatch(string(data), -1) {
		stages = append(stages, f[1])
	}
	for _, im := range dockerImages() {
		listed = append(listed, im.stage)
		if _, ok := targetByKey("docker-image-" + im.stage); !ok {
			t.Errorf("no target builds the %s image", im.stage)
		}
	}
	if !slices.Equal(stages, listed) {
		t.Errorf("the tab has %v, the Dockerfile %v", listed, stages)
	}
}

// TestAnImageOfAnOldDockerfile is on disk but not the one a build uses.
func TestAnImageOfAnOldDockerfile(t *testing.T) {
	const ref = "libsmb2-build-linux:abc"
	for list, want := range map[string]dockerImageStatus{
		"":                                  {},
		"libsmb2-build-linux:abc\t612MB\n":  {present: true, size: "612MB"},
		"libsmb2-build-linux:old\t600 MB\n": {old: 1},
		"libsmb2-build-linux:abc\t612MB\nlibsmb2-build-linux:old\t600MB\n": {present: true, size: "612MB", old: 1},
	} {
		if got := readImages(list, ref); got != want {
			t.Errorf("%q: %+v, not %+v", list, got, want)
		}
	}
}

// TestDockerStartsFirst when its daemon is down, and only for a target that
// runs in it.
func TestDockerStartsFirst(t *testing.T) {
	onHost(t, "linux", true)
	was := dockerRunning
	defer func() { dockerRunning = was }()
	dockerRunning = func() bool { return false }
	c := &buildCtx{scriptsRoot: t.TempDir()}
	if err := os.MkdirAll(filepath.Join(c.scriptsRoot, "docker"), 0o755); err != nil {
		t.Fatal(err)
	}
	// A Dockerfile no image was built from.
	if err := os.WriteFile(filepath.Join(c.scriptsRoot, "docker", "Dockerfile"), []byte(c.scriptsRoot), 0o644); err != nil {
		t.Fatal(err)
	}
	got, _, err := c.expand([]string{"linux-x86_64"})
	if err != nil {
		t.Fatal(err)
	}
	var keys []string
	for _, tg := range got {
		keys = append(keys, tg.Key)
	}
	if want := []string{"docker-start", "docker-image-linux", "linux-x86_64"}; !slices.Equal(keys, want) {
		t.Errorf("%v, not %v", keys, want)
	}
	if got, _, _ := c.expand([]string{"android-x86_64"}); len(got) != 1 {
		t.Errorf("a build without Docker expands to %d steps", len(got))
	}
}

// TestEveryPinIsFound: the Deps tab reads its versions out of the scripts.
func TestEveryPinIsFound(t *testing.T) {
	pins := readPins("..")
	for _, d := range dependencies() {
		if pins[d.Pin] == "" {
			t.Errorf("%s: no version", d.Name)
		}
	}
	if !regexp.MustCompile(`^r\d+[a-z]?$`).MatchString(ndkRelease()) {
		t.Errorf("the NDK is called %q", ndkRelease())
	}
}
