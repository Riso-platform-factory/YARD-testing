# Windows tour UIA discovery

Compared runs 49749168806 (attempt 2, runner 5e990fc, YARD 9f266e4),
49784814706 (YARD d912093), and 49815309921 (YARD 052e33f).

- The passing run's `tree-view-empty-smoke/checks.txt` records the UIA
  invocation of `Remove active` and OCR observation of `0 nodes`.
  `icon-set-gallery-smoke/checks.txt` records `No matching icons`.
  Both diagnostic logs record `[gpui::window] Accessibility activated`.
- Run 49784814706 times out on the same exact names as the latest run.
  Its tree tour has no accessibility activation log; its icon tour does
  have activation, but still times out on the named focusable control.
- Run 49815309921 times out on `tree item The only node` and
  `named focusable control Search by icon ID`. Neither diagnostic log
  records accessibility activation. Rendered screenshots alone cannot
  establish that the UIA provider was discovered.
- None of these case artifacts includes a UIA snapshot. Consequently an
  exact runtime name/role comparison is unavailable, and a cached host
  proxy is a suspected mechanism, not a reproduced diagnosis.

The runner's `scripts/windows.ps1` and `scripts/tour-case.ps1` are identical
between the passing runner revision and 7ff0c2a. The 20-second focus wait
in 65079de predates the passing run; the pointer wait remained 12 seconds.
Increasing that focus timeout cannot resolve an undiscovered provider.

`git diff 9f266e4 d912093` in YARD contains no changes to the tree or icon
tours, TreeView accessibility, TextField, GPUI revision, or AccessKit
dependencies. The same remains true through 052e33f for those components.
The tree node label remains `The only node` and its role remains TreeItem;
the gallery field label remains `Search by icon ID`. There is no source
evidence of an accessibility name/role regression in that interval.

The runner now probes the HWND with a fresh native UIA client before
reacquiring its managed element, walks RawView with all original predicates,
and captures `tour-control-uia.csv` on success or
`tour-control-failure-uia.csv` on failure, including focusability. Pointer
lookup gets the same 20-second deadline as focus lookup. Exact names and
roles are preserved. This addresses provider discovery as a runner hypothesis;
a Windows rerun must confirm the fix and compare the new snapshots if it
still fails. The evidence establishes an activation/discovery failure in
the latest run, but does not prove the cause of every earlier timeout.
