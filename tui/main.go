// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

// Command libsmb2-tui builds and checks the libsmb2 libraries of dart_smb2:
// an interactive dashboard (Bubble Tea) without arguments, or the targets it
// is given, straight to the terminal. Every action runs one of the scripts;
// the build logic stays there.
package main

import (
	"fmt"
	"os"

	tea "github.com/charmbracelet/bubbletea"
)

func main() {
	ctx, err := newBuildCtx()
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}

	args := os.Args[1:]
	if len(args) > 0 {
		switch args[0] {
		case "help", "-h", "--help":
			printUsage()
			return
		case "list":
			printList()
			return
		case "patches":
			printPatches(ctx)
			return
		case "_preview": // hidden: a screen on stdout, without a terminal
			if err := preview(ctx, args[1:]); err != nil {
				fmt.Fprintln(os.Stderr, "error:", err)
				os.Exit(1)
			}
			return
		case "_docker-start": // hidden: the docker-start target
			if err := ensureDockerRunning(func(l string) { fmt.Println(l) }); err != nil {
				fmt.Fprintln(os.Stderr, "error:", err)
				os.Exit(1)
			}
			return
		default:
			os.Exit(runCLI(args, ctx))
		}
	}

	p := tea.NewProgram(initialModel(ctx), tea.WithAltScreen())
	if _, err := p.Run(); err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}
