# Sample application checks

Builds the unchanged `pocket_tasks` package at the manifest commit. The tests case runs real headless Cargo tests. Desktop cases start the sample, read its Tasks card, inspect native caption nodes (AT-SPI and X11 on Linux, UIA on Windows), open a second window by the production shortcut, close it, then close the original native window. If the real tray keeps the process resident, require the keep-alive lifecycle outcome and no visible windows, forward a new activation to reopen the same process, and invoke the production Quit shortcut. The case always requires clean process exit; a hang or nonzero exit still fails.

## S10 data-folder-lock

`three-system-checks-profile-lock` is a no-app case on Linux and Windows: the frame does not start a tour or require a tour lifecycle trace. It records Cargo output in the case's `checks.txt` and passes only when every command succeeds.

- Linux runs `cargo test --locked -p yard_paths --test profile_lock --test profile_lock_logging --test profile_lock_fifo`, then `cargo test --locked -p yard --test profile_lock_process -- --include-ignored`. The runner's existing X server supports the ignored desktop test; the no-display tests remove or override DISPLAY themselves. These check refusal before profile writes, exit code 1 without a display, and release after the owner exits. The desktop test terminates the prompt rather than checking its OK button or natural exit code.
- Windows runs `cargo test --locked -p yard_paths --test profile_lock --test profile_lock_logging`. The process test is Unix-only, and FIFO coverage is Linux-only here. This covers lock ownership, release, unavailable locks, and logging without profile paths; it does not claim Windows process-refusal or prompt coverage.

The profile-lock case is not selected on macOS.

The two-process case first reads actual application-created saved JSON files, then starts a second process with the same home. Linux and Windows must forward and exit successfully, leave the first process alive, and leave saved JSON bytes unchanged. This checks forwarding preserves saved files; it does not claim concurrent writable processes cannot lose updates.

macOS is intentionally run by the lead, matching stability roadmap S17, rather than a hosted Actions job. See `macos.sh`; do not run it on the worker Mac. It requires Accessibility permission for System Events and reports the missing cross-process writer lock as an open hand-test concern.

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

Pocket Tasks uses POCKET_TASKS_HOME, POCKET_TASKS_LIFECYCLE and Pocket Tasks.log; native caption assertions follow the desktop layout read from gsettings. No desktop setting is changed.

## Run 2 native-window synchronization

After the second window-open lifecycle group, wait for an actual distinct visible X11 window before activating and closing it. A lifecycle group begins before the native window is mapped; saved-file and clean-close assertions remain required.

## Native observation and forwarding

On Windows, wait for all three native caption buttons after accessibility activation, preserve the forwarded process handle, and require exit code zero and an instance-request trace in the first process. Cargo progress on stderr is recorded; a nonzero test exit still fails the case. On Linux, desktop cases use a short temporary product home so the real Unix socket fits its native path limit, and archive that home into the case evidence after stopping the processes. The saved-file comparison still checks every observed JSON file byte for byte.

## Wave 2 batch 4b: portal shortcuts and Windows printing

`three-system-checks-shell-tests` runs `cargo test --locked -p yard_shell`, then `cargo test --locked --no-fail-fast -p yard_data -p yard_keymap -p yard_ui`, on Linux and Windows.

- On Linux it sets `YARD_REQUIRE_DBUS=1`, so the D-Bus suites must run against a private `dbus-daemon` and can never skip. These are the `GlobalShortcuts` portal suites (YARD#62) and the system-events suites.
- On Windows it also runs the ignored native print test, `printing_print_windows -- --ignored`. That test prints to a file through "Microsoft Print to PDF" and checks the page count and size. It says "not run" when the runner has no such printer.

A real desktop's consent dialog and a printed page stay hand tests.
