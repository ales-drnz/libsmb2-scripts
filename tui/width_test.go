// Copyright © 2026 & onwards, Alessandro Di Ronza <ales.drnz@gmail.com>.
// All rights reserved.
// Use of this source code is governed by BSD 3-Clause license that can be found in the LICENSE file.

package main

import (
	"strings"
	"testing"

	"github.com/charmbracelet/lipgloss"
)

// TestTruncateCountsColumns: a styled line is cut by the columns it takes, not
// by its bytes, and never inside an escape.
func TestTruncateCountsColumns(t *testing.T) {
	bold := "\x1b[1;96m"
	reset := "\x1b[0m"
	row := ""
	for i := 0; i < 10; i++ {
		row += bold + "✗ x86" + reset + "  "
	}
	if got := truncate(row, 120); got != row {
		t.Errorf("a row %d columns wide is cut at 120: %q", lipgloss.Width(row), got)
	}
	got := truncate(row, 30)
	if w := lipgloss.Width(got); w != 30 {
		t.Errorf("cut at 30 columns, the row is %d wide: %q", w, got)
	}
	if strings.HasSuffix(got, "\x1b") || strings.HasSuffix(got, "\x1b[") {
		t.Errorf("the cut leaves half an escape: %q", got)
	}
	if got := truncate("plain", 3); got != "pl…" {
		t.Errorf("a plain string cut at 3: %q", got)
	}
}
