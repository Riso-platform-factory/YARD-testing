# Sample application checks

Builds the unchanged `pocket_tasks` package at the manifest commit. The tests case runs real headless Cargo tests. Desktop cases start the sample, read its Tasks card, inspect native caption nodes (AT-SPI and X11 on Linux, UIA on Windows), open a second window by the production shortcut, close it, then close the original native window. If the real tray keeps the process resident, require the keep-alive lifecycle outcome and no visible windows, forward a new activation to reopen the same process, and invoke the production Quit shortcut. The case always requires clean process exit; a hang or nonzero exit still fails.

The two-process case first reads actual application-created saved JSON files, then starts a second process with the same home. Linux and Windows must forward and exit successfully, leave the first process alive, and leave saved JSON bytes unchanged. This checks forwarding preserves saved files; it does not claim concurrent writable processes cannot lose updates.

macOS is intentionally run by the lead, matching stability roadmap S17, rather than a hosted Actions job. See `macos.sh`; do not run it on the worker Mac. It requires Accessibility permission for System Events and reports the missing cross-process writer lock as an open hand-test concern.

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

Pocket Tasks uses POCKET_TASKS_HOME, POCKET_TASKS_LIFECYCLE and Pocket Tasks.log; native caption assertions follow the desktop layout read from gsettings. No desktop setting is changed.

## Run 2 native-window synchronization

After the second window-open lifecycle group, wait for an actual distinct visible X11 window before activating and closing it. A lifecycle group begins before the native window is mapped; saved-file and clean-close assertions remain required.

## Native observation and forwarding

On Windows, wait for all three native caption buttons after accessibility activation, preserve the forwarded process handle, and require exit code zero and an instance-request trace in the first process. Cargo progress on stderr is recorded; a nonzero test exit still fails the case. On Linux, desktop cases use a short temporary product home so the real Unix socket fits its native path limit, and archive that home into the case evidence after stopping the processes. The saved-file comparison still checks every observed JSON file byte for byte.
