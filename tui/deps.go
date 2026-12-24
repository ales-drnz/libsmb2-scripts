// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

// Dep is one pinned input of a build, for the Deps tab.
type Dep struct {
	Name     string
	Pin      string // the pin that names its version, in readPins
	License  string
	Category string
	Purpose  string
}

// dependencies are the pinned inputs, in the order of the tab.
func dependencies() []Dep {
	return []Dep{
		{"libsmb2", "LIBSMB2_VERSION", "LGPL-2.1+", "In every library", "the SMB2 and SMB3 client, with our patches"},
		{"OpenSSL", "OPENSSL_VERSION", "Apache-2.0", "In every library", "its libcrypto, linked inside"},
		{"Android NDK", "NDK_VERSION", "", "Toolchains", "Android; on this computer, not in Docker"},
		{"OpenHarmony SDK", "OHOS_SDK_VERSION", "", "Toolchains", "OHOS; downloaded by the first build"},
		{"llvm-mingw", "LLVM_MINGW_RELEASE", "", "Toolchains", "Windows; in its image"},
		{"Linux system", "linux", "", "Toolchains", "Linux; the oldest glibc the library loads on"},
		{"Tizen packages", "tizen", "", "Toolchains", "Tizen; the sysroot, for TVs from 2021"},
	}
}

var (
	reVersionVar = regexp.MustCompile(`export ([A-Z0-9_]+)="\$\{[A-Z0-9_]+:-([^}]*)\}"`)
	reOhosSDK    = regexp.MustCompile(`(?m)^OHOS_SDK_VERSION="([^"]+)"`)
	reMingw      = regexp.MustCompile(`(?m)^ARG LLVM_MINGW_RELEASE=(\S+)`)
	reLinuxImage = regexp.MustCompile(`(?m)^FROM ubuntu:([0-9.]+)@\S+ AS linux$`)
	reTizen      = regexp.MustCompile(`Builds the sysroot of the Tizen build from (Tizen [0-9.]+) packages`)
)

// versionDefaults parses the `export VAR="${VAR:-default}"` lines of
// _versions.sh: the variables in file order, and the default of each.
func versionDefaults(scriptsRoot string) (names []string, vars map[string]string) {
	vars = map[string]string{}
	data, err := os.ReadFile(filepath.Join(scriptsRoot, "scripts", "shared", "_versions.sh"))
	if err != nil {
		return nil, vars
	}
	for _, mch := range reVersionVar.FindAllStringSubmatch(string(data), -1) {
		names = append(names, mch[1])
		vars[mch[1]] = mch[2]
	}
	return names, vars
}

// readPins reads every pin where the build itself reads it, so that the Deps
// tab says what a build uses.
func readPins(scriptsRoot string) map[string]string {
	_, pins := versionDefaults(scriptsRoot)
	for _, p := range []struct {
		pin, file string
		re        *regexp.Regexp
		before    string
	}{
		{"OHOS_SDK_VERSION", "scripts/ohos/ohos_sdk.sh", reOhosSDK, ""},
		{"LLVM_MINGW_RELEASE", "docker/Dockerfile", reMingw, ""},
		{"linux", "docker/Dockerfile", reLinuxImage, "Ubuntu "},
		{"tizen", "scripts/tizen/tizen_sysroot.py", reTizen, ""},
	} {
		data, err := os.ReadFile(filepath.Join(scriptsRoot, filepath.FromSlash(p.file)))
		if err != nil {
			continue
		}
		if f := p.re.FindStringSubmatch(string(data)); f != nil {
			pins[p.pin] = p.before + f[1]
		}
	}
	// 7.0.0+git20261223.994bc15 is a commit of master.
	if _, git, ok := strings.Cut(pins["LIBSMB2_VERSION"], "+git"); ok {
		if _, commit, ok := strings.Cut(git, "."); ok {
			pins["LIBSMB2_VERSION"] = "master " + commit
		}
	}
	return pins
}
