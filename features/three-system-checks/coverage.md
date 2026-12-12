# Sample application checks

Builds the unchanged `pocket_tasks` package at the manifest commit. The tests case runs real headless Cargo tests. Desktop cases start the sample, read its Tasks card, inspect native caption nodes (AT-SPI and X11 on Linux, UIA on Windows), open a second window by the production shortcut, close it, then close the original window and require clean process exit.

The two-process case first reads actual application-created saved JSON files, then starts a second process with the same home. Linux and Windows must forward and exit successfully, leave the first process alive, and leave saved JSON bytes unchanged. This checks forwarding preserves saved files; it does not claim concurrent writable processes cannot lose updates.

macOS is intentionally run by the lead, matching stability roadmap S17, rather than a hosted Actions job. See `macos.sh`; do not run it on the worker Mac. It requires Accessibility permission for System Events and reports the missing cross-process writer lock as an open hand-test concern.
