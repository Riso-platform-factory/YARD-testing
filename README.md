# YARD testing on Linux and Windows

This repository is where people record hand tests of [YARD](https://github.com/Riso-platform-factory/YARD) on Linux and Windows. These tests check what continuous integration cannot: a person sees the system's own dialogs and notifications and clicks them.

YARD is developed and run by hand on macOS. On Linux and Windows, YARD's runner checks (`tooling/runner-checks/`) build and test it, but nobody has looked at the dialogs and notifications. Each feature below has an issue per system with the cases to run.

## Pending

| Feature | What to run | Linux | Windows |
|---|---|---|---|
| #10 `file-dialogs`: open and save dialogs (`ext.choose_paths`, `ext.choose_new_path`) | `file_dialog_tour` | [#1](../../issues/1) | [#2](../../issues/2) |
| #11 `os-notifications`: notification centre (`ext.show_notification`, `dismiss_notification`, `on_notification_response`) | `notification_tour` | [#1](../../issues/1) | [#2](../../issues/2) |
| #14 `extension-toggle`: turning a compiled-in extension off in `settings.json`, keeping the user's layout around it | `toggle_tour` | [#3](../../issues/3) | [#4](../../issues/4) |
| #24 `data-store`: an SQLite database per application, each extension on its own tables (`ext.migrate_data`, `read_data`, `write_data`) | `data_tour` | [#5](../../issues/5) | [#6](../../issues/6) |
| #25 `close-guard`: asking before a window closes or the application quits (`ext.on_close_request`, `set_window_edited`) | `close_tour` | [#7](../../issues/7) | [#8](../../issues/8) |
| #26 `http-client`: one shared HTTP client with the system's certificates and the proxy settings (`ext.http_client`) | `http_tour` | [#9](../../issues/9) | [#10](../../issues/10) |
| #27 `external-open`: opening a link, revealing a file, and opening a file, checked first (`ext.open_url`, `reveal_path`, `open_path`) | `external_open_tour` | [#11](../../issues/11) | [#12](../../issues/12) |
| #28 `extension-test-kit`: the `yard_test` crate for extension tests (`TestApp`, `capture_trace`, `capture_logs`) | none (its test suite) | [#13](../../issues/13) | [#14](../../issues/14) |
| #15 `secrets`: a password or token in the system's credential store (`ext.set_secret`, `get_secret`, `delete_secret`) | `secrets_tour` | [#15](../../issues/15) | [#16](../../issues/16) |
| #17 `tray`: an icon in the menu bar or notification area, with a menu of actions (`ext.set_tray`, `remove_tray`, `on_tray_activate`) | `tray_tour` | [#17](../../issues/17) | [#18](../../issues/18) |
| #18 `autostart`: starting the application at login (`ext.launch_at_login`, `set_launch_at_login`) | `autostart_tour` | [#19](../../issues/19) | [#20](../../issues/20) |
| #19 `accessibility`: roles and names for screen readers on the UI kit, shell, and command palette (GPUI's AccessKit) | `a11y_tour` | [#21](../../issues/21) | [#22](../../issues/22) |
| #20 `settings-ui`: a settings editor built from each extension's schema, writing `settings.json` | `settings_editor_tour` | [#23](../../issues/23) | [#24](../../issues/24) |
| #186 `settings-broken-file` checks warnings and recovery for a broken `settings.json` | `settings_tour` | runner only, hand items in [coverage.md](features/settings-broken-file/coverage.md) | runner only, hand items in [coverage.md](features/settings-broken-file/coverage.md) |
| #186 `settings-renamed-field` checks a field read under its former name and renamed in place when written, and that the trace ends with `run-end` (#232) | `settings_tour` | runner only, hand items in [coverage.md](features/settings-renamed-field/coverage.md) | runner only, hand items in [coverage.md](features/settings-renamed-field/coverage.md) |
| #172 `file-watch` runs `yard_shell`'s file-watch tests: a removed folder watched again, symlink targets, reused check threads | `cargo test -p yard_shell --test file_watch*` | runner only | runner only |
| #173 `log-files-unclean-exit` checks the `<name>.running` marker and one warning after a killed run, and none after a clean quit | `yard` (killed, then quit) | runner only | runner only |
| #173 `system-info` copies Help ▸ Copy System Information and checks the product, `OS:`, `Architecture:` and `GPU:` lines, with no host, user or path | `yard` (command palette) | runner only | runner only |
| #173 `log-hangs` blocks the UI thread for 6 s in the log tour and checks one `hang trigger=threshold` warning with a `log_tour/src/` contributor, the Copy Frame Timing report, and the quit summary | `log_tour` (`LOG_TOUR=hangs`) | runner only | runner only |
| #172, #173 `c3-tests` runs the drafts, frame timing, system information and hang tests headless | `cargo test -p yard_shell`, `-p yard_log`, `-p yard_app` | runner only | runner only |
| #199 `zed-pin-procedure`: a saved window from before the GPUI pin moved, opened after it | `yard` at `6824d32d`, then at `9c1719ff` | runner only (`window-options` restart cases) | [#117](../../issues/117) |
| #226 `feedback`: an announced Callout reads its title once (screen readers) | `feedback_tour` (`messages`) | [#119](../../issues/119) | [#118](../../issues/118) |
| #21 `i18n`: English and Vietnamese strings, chosen in settings or from the system | `i18n_tour` | [#25](../../issues/25) | [#26](../../issues/26) |
| #29 `file-associations`: opening YARD with files, from the command line or the system's file types | `file_open_tour` | [#27](../../issues/27) | [#28](../../issues/28) |
| #30 `app-lifecycle`: what quitting and closing the last window do on each system | `lifecycle_tour` | [#29](../../issues/29) | [#30](../../issues/30) |
| #31 `data-migrations`: moving saved files to a new format, keeping newer and unreadable ones untouched | `migrate_tour` | [#31](../../issues/31) | [#32](../../issues/32) |
| #32 `cache-dir`: a cache folder per extension in the system's cache location | `cache_tour` | [#33](../../issues/33) | [#34](../../issues/34) |
| #33 `keyboard-navigation`: Tab order, focus rings, Space and Enter, modals, and arrows in tab bars, lists, and toolbars | `keyboard_nav_tour` | [#35](../../issues/35) | [#36](../../issues/36) |
| #34 `a11y-preferences`: high contrast from the system, reduced motion, and text size | `a11y_prefs_tour` | [#37](../../issues/37) | [#38](../../issues/38) |
| #35 `keyboard-layouts`: shortcuts mapped to the current keyboard layout | `keyboard_layout_tour` | [#39](../../issues/39) | [#40](../../issues/40) |
| #41 `theme-color-registry`: colors extensions own, and colors users change | `colors_tour` | [#41](../../issues/41) | [#42](../../issues/42) |
| #42 `vscode-themes`: VS Code themes, from extensions and with live reload | `themes_tour` | [#43](../../issues/43) | [#44](../../issues/44) |
| #43 `icon-registry`: icons extensions own, and product icon themes | `icons_tour` | [#45](../../issues/45) | [#46](../../issues/46) |
| #54 `window-bars`: the title, activity, side, and status bars, with typed items, popups, and pages that claim the middle | `window_bars_tour` | [#47](../../issues/47) | [#48](../../issues/48) |
| #55 `text-area`: a multi-line text input, with AccessKit text runs and selection | `text_area_tour` | [#49](../../issues/49) | [#50](../../issues/50) |
| #56 `form-controls`: checkboxes, switches, radio groups, text fields, number fields, and sliders | `form_controls_tour` | [#51](../../issues/51) | [#52](../../issues/52) |
| #57 `context-menu`: right-click menus, menu buttons, popovers, and the text inputs' default menu | `context_menu_tour` | [#53](../../issues/53) | [#54](../../issues/54) |
| #58 `app-menu-bar`: the application's menus drawn in the title bar on Linux and Windows, with the keyboard | `app_menu_bar_tour` | [#55](../../issues/55) | [#56](../../issues/56) |
| #80 `ui-design-rules`: Zed's visual rules for the kit and every tour's card | `context_menu_tour`, `form_controls_tour`, `app_menu_bar_tour`, `text_area_tour` | [#57](../../issues/57) | [#58](../../issues/58) |
| #59 `data-table`: a virtualized table: typed columns, resize, sort indicator, single and multiple row selection, keyboard movement, cell renderers, copy | `data_table_tour` | [#59](../../issues/59) | [#60](../../issues/60) |
| #60 `rich-text`: styled text in `yard_ui`: weight, italic, code spans, links that open through `open_url`, truncation, and selectable text with copy; then Markdown rendered with it, and the code font | `rich_text_tour` | [#61](../../issues/61) | [#62](../../issues/62) |
| #61 `virtual-list`: a virtualized list of variable-height rows (GPUI `list`), with scroll-to-end, keep-at-bottom, and a two-axis `ScrollArea` | `virtual_list_tour` | [#63](../../issues/63) | [#64](../../issues/64) |
| #62 `tree-view`: a tree in `yard_ui`: disclosure, indent guides, lazy children, selection, arrow keys, type-to-find | `tree_view_tour` | [#65](../../issues/65) | [#66](../../issues/66) |
| #63 `images`: `yard_ui::Image` and `Avatar` over GPUI's `img` (bytes, file, URL through `yard_http`, cached in the cache folder), an asset source the application adds to beside `yard_ui::Assets`, and images in tests | `images_tour` | [#67](../../issues/67) | [#68](../../issues/68) |
| #64 `icon-set`: bundles a permissively licensed icon set (for example Lucide, ISC) as built-in `yard.*` icons, in place of 12 | `icon_set_tour` | [#69](../../issues/69) | [#70](../../issues/70) |
| #65 `feedback`: `ProgressBar` (determinate and indeterminate), `Spinner`, `Callout`, `Badge`, an empty-state block, and a toast queue so a second toast does not erase the first | `feedback_tour` | [#71](../../issues/71) | [#72](../../issues/72) |
| #66 `clipboard-dnd`: a clipboard API on the handle (text, image, files), a drop target for files dragged from the OS into a component, and drag between components; logged, with no content in the logs | `clipboard_dnd_tour` | [#73](../../issues/73) | [#74](../../issues/74) |
| #67 `background-jobs`: named jobs on the handle: run off the UI thread inside a lifecycle group, report progress, cancel, show in the status bar, and hold quit until they finish or are cancelled | `background_jobs_tour` | [#75](../../issues/75) | [#76](../../issues/76) |
| #68 `window-options` covers minimum and initial size, fullscreen, always on top, per-window titles and [saved placement across two restarts](features/window-options/coverage.md#saved-placement-across-restarts) | `window_options_tour` | [#77](../../issues/77) | [#78](../../issues/78) |
| #69 `websocket`: a WebSocket and server-sent-events client that uses the shared TLS and proxy settings, logged as `yard_http` is, with a fake for tests | `websocket_tour` | [#79](../../issues/79) | [#80](../../issues/80) |
| #70 `documents`: recent documents (the system list, an Open Recent menu, the Dock menu and jump list), a per-document dirty state tied to the close guard, file watching, file type filters in dialogs when GPUI has them, and a data folder per extension | `documents_tour` | [#81](../../issues/81) | [#82](../../issues/82) |
| #71 `system-events`: sleep and wake, power mode, keep-awake, display changes, and online or offline, through the handle with logging | `system_events_tour` | [#83](../../issues/83) | [#84](../../issues/84) |
| #72 `dock-taskbar`: unread badge on the Dock and taskbar, taskbar progress, and an attention request | `dock_taskbar_tour` | [#85](../../issues/85) | [#86](../../issues/86) |
| #73 `undo-stack`: an undo and redo stack per window or document, wired to the Edit menu and its enabled state | `undo_stack_tour` | [#87](../../issues/87) | [#88](../../issues/88) |
| #74 `locale-formats`: numbers, dates, times, relative times, and lists formatted for the locale with ICU4X, and a language list in the settings editor | `locale_formats_tour` | [#89](../../issues/89) | [#90](../../issues/90) |
| #75 `date-pickers`: date, time, and range pickers in `yard_ui` | `date_pickers_tour` | [#91](../../issues/91) | [#92](../../issues/92) |
| #76 `builder-guides`: a guide page under "Building an Application" for each handle API that has only a contract today (data, secrets, tray, notifications, autostart, i18n, close guard, lifecycle, colors, themes, cache, the test kit), UI kit pages for `Switch`, `Dropdown`, and `Toolbar`, and one worked example application in `examples/` | `pocket_tasks` | [#93](../../issues/93) | [#94](../../issues/94) |
| #77 `global-shortcuts`: system-wide shortcuts registered through the handle | `global_shortcuts_tour` | [#95](../../issues/95) | [#96](../../issues/96) |
| #78 `spellcheck`: the system's spell checker in text inputs, with suggestions in the context menu | `spellcheck_tour` | [#97](../../issues/97) | [#98](../../issues/98) |
| #79 `printing`: print and export to PDF for a view | `printing_tour` | [#99](../../issues/99) | [#100](../../issues/100) |
| #36 `managed-config`: settings an organization locks for everyone (theme, proxy, automatic updates) | `managed_config_tour` | [#101](../../issues/101) | [#102](../../issues/102) |
| #81 `prompt-and-close-guard`: the prompt's default answer, close guards that see changes, and PDF exports at quit | `pocket_tasks`, `printing_tour` (`quit`) | [#103](../../issues/103) | [#104](../../issues/104) |
| #39 `linux-flatpak`: desktop metadata and AppStream, an offline Flatpak build, and `.deb` and `.rpm` packages | `examples/linux_packaging_fixture` | [#105](../../issues/105) | — (Linux only) |
| #52 `windows-forced-colors`: in a Windows contrast theme, YARD draws with the theme's own system colors and follows a switch live | `examples/windows_forced_colors_tour` | — (Windows only) | [#106](../../issues/106) |
| S47 `tours-sidebar`: the dev tour list as a left side bar view (`Tours`), no root page tab, hint root, and live locale switching | `yard dev` (`CACHE_TOUR=1` for variable case) | — | — |
| #82 `tabs-trailing-actions`: bar items at the end of a `yard.tabs` container's bar (`Bar::tabs`), popups, keyboard Tab order, narrow overflow, and tab drops on items and gaps | `layout_tour` (`LAYOUT_TOUR=tab-actions`) | [#107](../../issues/107) | [#108](../../issues/108) |
| #83 `list-row-controls`: focusable controls inside `VirtualList` rows (`Button`, `IconButton`, `Checkbox`, `Switch`, `RadioGroup`), keyboard Tab/Escape/arrow/Shift+Tab flow, pointer/key activation without row activation, delayed row removal focus return, and real AT-SPI / UIA trees | `virtual_list_tour` (`VIRTUAL_LIST_TOUR=controls`) | [#109](../../issues/109) | [#110](../../issues/110) |
| #84 `text-area-grow`: a `TextArea` whose height follows its text (`auto_height(min, max)`), soft-wrapped rows, the six-row limit with inner scrolling, Send and confirm resets, narrow/wide reflow, an unlimited area that scrolls the card, and real AT-SPI / UIA bounds | `text_area_tour` (`TEXT_AREA_TOUR=grow`) | [#111](../../issues/111) | [#112](../../issues/112) |
| #85 `text-completion`: triggered suggestions in `TextInput` and `TextArea` (`CompletionProvider`), filtering, `Down`/`Up`/`Enter`/`Tab`/`Escape` in `TextCompletion`, one-step undo, pending async lookups, dialog overlay z-order, real AT-SPI / UIA `ListBox`/`ListBoxOption` active-descendant trees, and private `text-completion` lifecycle traces | `text_area_tour` (`TEXT_AREA_TOUR=complete`) | [#113](../../issues/113) | [#114](../../issues/114) |
| #86 `markdown`: a read-only Markdown view (headings, lists, quotes, code blocks, tables), the native document tree, plain-text and code copy, a reply streamed with background parses, and a 100 KB report | `markdown_tour` (`MARKDOWN_TOUR=1`, `stream`, `large`) | [#115](../../issues/115) | [#116](../../issues/116) |
| #200 `bundle-symbols`: release line tables in Linux packages and matching Windows symbols outside the packages | [Bundle checks](features/bundle-symbols/coverage.md) | runner only | runner only |

## How a feature gets here

YARD's workflow (`AGENTS.md`, step 6 of "The steps of one piece of work") adds every new feature as soon as it is committed:

1. The lead runs the application on one system, today macOS.
2. For each other system, the lead opens one issue from the template **Hand test of a feature**, titled `<System>: <slug> (#<n>)`. The issue gives the commit where the feature's test extension is under review, and every case of that extension's README, with what that system should show.
3. The lead adds a row to the table above. The feature's row in YARD's platform roadmap links the issues.
4. A failure found here becomes an issue in YARD, which the workers fix like a review finding.
5. YARD's roadmap says a system was run only when its issue here is closed.

A change that a person does not need to see, because YARD's runner checks already build and test it on every system, gets no issue.

## Automated runs on GitHub's runners

Before a person runs a feature by hand, the workflow **YARD desktop tours** (`.github/workflows/runner-tests.yml`) runs its cases on `ubuntu-24.04` and `windows-2025`. It drives the real dialogs and notifications, and judges each case on YARD's lifecycle trace together with what the system shows: D-Bus and dunst, the portal, toast history, screenshots and OCR. A person still confirms on a real desktop. The runner is X11 with dunst and the GTK portal on Linux, and Windows Server rather than Windows 11.

- **Frame** (`scripts/`): the desktop setup, building YARD at a commit, starting and stopping it, clicking its buttons (AT-SPI, UI Automation, mouse), driving dialogs and notifications, the trace and `yard.log` checks, and the report.
  - `scripts/diagnostics.json` lists the `yard.log` errors that are known YARD defects (each with its YARD issue) and the ones that come from the runner's environment.
  - Any other ERROR fails the case.
- **Features** (`features/<slug>/`):
  - `feature.json`: the YARD commit where the test extension is under review, its variable, its cases, and the issue number per system;
  - `linux.sh` and `windows.ps1`: the cases, using the frame;
  - `report.py`: the feature's summary rows.
- **Running:**
  - Actions → **YARD desktop tours** → *Run workflow*, with `features` (comma-separated slugs, default: the newest) and `record`.
  - `record` posts the results as a comment on each system's issue. It works only from `main`. It ticks nothing: a person ticks after looking at the evidence in the run's artifacts.
  - A push to a branch `runner-tests/**` runs the features listed in `features.txt`.
- **A result row** is `PASS`, `FAIL`, or `BLOCKED`, the last with the reason the runner could not check it.
  - A case whose behaviour passed and whose only `yard.log` errors are **known YARD defects** is `PASS`, and its detail starts with `Behaviour passed. Known: YARD#n …`.
  - The summary counts these rows as `PASS (known defects)`, and the run page shows one notice per known defect with its total count.
  - The known defects are the ones YARD itself lists in `crates/yard_log/src/lifecycle_trace/known_errors.rs`, while it waits for an upstream fix.
  - Failed behaviour, or any ERROR not in `scripts/diagnostics.json`, is `FAIL`.

### Adding a feature

Wave 7's newest selection is in `features.txt`. Its new cases are explicitly named smoke cases: a pass covers only the observations in each feature's `coverage.md`, with the full tour cases retained for hand testing. The small `three-system-checks` suite builds and tests `pocket_tasks` and `yard_shell`, probes native caption controls, opens and closes windows, and checks a second launch preserves saved files. Its macOS entry point is `features/three-system-checks/macos.sh`, run by the lead on a Mac as stability roadmap S17 specifies. The Linux wave 6 failure was YARD#27 (a disabled item keeps Enabled and Sensitive in AT-SPI); it is now reported as a known YARD issue on that row.

`three-system-checks-profile-lock` covers S10 `data-folder-lock` through Cargo tests, with output saved as `checks.txt`. Linux runs the `yard_paths` lock, logging and FIFO tests plus the `yard` process tests including the ignored desktop case using the runner's X server. Windows runs the lock and logging tests; the process test is Unix-only. This no-app case is selected on Linux and Windows. See [coverage](features/three-system-checks/coverage.md) for commands and limits.

1. Copy `features/_template/` to `features/<slug>/`. Fill in `feature.json` (commit, variable, cases, issue numbers), and write each case in `linux.sh` and `windows.ps1` with the frame's helpers. See `features/os-notifications/` and `features/file-dialogs/`.
2. Open the system issues from the template **Hand test of a feature**, as above.
3. Put the slug in `features.txt` on a `runner-tests/<slug>` branch and push it. Fix the cases until the results are true, not until they pass, then merge into `main`.
4. Run the workflow on `main` with `features=<slug>` and `record` to post the results to the issues.
5. A new known defect gets a YARD issue and an entry in `scripts/diagnostics.json`.

## How to run a feature's cases

All executable feature manifests are pinned to YARD `f1634e30f8105c97959d2188b8b17f71fc608090`. This includes window-session bounds safety, theme derivation, a file-watch test timing fix, the layout fixes for tab drags, zoom reset, and lost focus, the data store's per-extension queue, one save queue for the session, window bounds, state file and extension stores (a failed write is written again later), `unbind` in keymap.json (all checked by `three-system-checks-shell-tests`), the form controls' disabled dropdown and accessibility Click on number field step buttons and tabs, and the same focus, field accessibility and tooltip hooks on every form control with the date pickers' test recording left out of release builds, and `yard_ui` tests that no longer depend on a Windows checkout's line endings or path separators, and Shift+Down in rendered Markdown that enters the next block once from a block separator (`three-system-checks-shell-tests` runs `yard_ui`'s tests), a desktop start test that no longer fails when a profile file is renamed during its snapshot, YARD moving the window from blank title bar space on macOS, date and time pickers that commit a valid draft when focus leaves, a broken keymap.json that keeps the last shortcuts with one keyed warning toast, form control setters with a slider drag that ends when its release was lost, the status bar showing the keys of a shortcut that waits for its next key, buttons that truncate, fill their column, and show a loading state, buttons whose callback gets the click event and that show their action's live shortcut, a toggle-button group that also draws the time picker's AM/PM, labels cut at their start or middle, a control the application writes that joins toolbars and list rows, the focus moving to the neighbour after Hide, a zoomed node drawn as a card with Zoom Out, shortcuts listed and changed in keymap.json by the app and on a Shortcuts page in Settings, Zed's patched calloop and khronos-egl, test loggers installed before `main` in every test binary (`three-system-checks-shell-tests` runs `yard_shell` and `yard_ui`'s converted tests), a markdown stress test with the default 30 s deadline (`three-system-checks-shell-tests` runs `yard_keymap` and `yard_ui`'s tests), and the move to the GPUI that Zed uses (`zed-industries/gpui` `ae352876`) with windows that open asynchronously (`three-system-checks-shell-tests` runs `yard_shell` and `yard_ui`'s tests), and the Linux and Windows builds fixed after that move: the window icon, list and tab positions for screen readers counted from 1, and the cursor kept visible while typing on Windows (`three-system-checks-shell-tests` runs `yard_shell` and `yard_ui`'s tests), one warning per run when `data.sqlite` cannot be opened, and quitting, closing the last window or restarting after an update that first waits up to 3 seconds for pending saves and offers Retry or Quit Anyway (`three-system-checks-shell-tests` runs `yard_shell` and `yard_data`'s tests), and layout files saved in the background once per burst of changes, with pending changes written at quit (`three-system-checks-shell-tests` runs `yard_shell`'s tests), `settings.json` read with comments and edited in place so comments and other bytes stay, a file watch that keeps checking and registers again when its native watcher cannot start, and an uncaught panic that logs, flushes and aborts on every thread (`three-system-checks-shell-tests` runs `yard_shell`, `yard_settings` and `yard_log`'s tests, the panic tests in child processes), settings sections that keep their valid fields when one field is wrong, and no GPUI deprecation allowances (owned menus are GPUI's `Menu` and `MenuItem`), settings.json and keymap.json read off the UI thread, and `<PREFIX>_LOG` alone setting the diagnostic log level (the `CI` variable no longer forces INFO). settings written off the UI thread with one write result, forced colours that survive a change in Zed's element roots, images that load in parallel, cache a named `Vary` and decode phone photos, text selection that keeps its word or line while dragging and deletions that undo in one step, workspace lints with a check for blocking calls, release builds that keep line tables, and bundles that keep debug info and publish the symbols beside each package (checked by `bundle-symbols` and `windows-msix`). It also adds the warning and repair controls for a broken `settings.json`, resetting a settings field that removes its whole line (YARD#221), the images tour's loopback server answering connections in parallel (YARD#222), Path methods that touch the disk listed in `clippy.toml` (YARD#224), the file-watch retry test stepping its clock (YARD#225), an announced Callout reading its title once (YARD#226, hand tests #118 and #119), and the content colour keys `content_background` and `content_foreground` with the old names as aliases. It also adds saved window bounds that leave out the client-side decoration insets on Linux (YARD#228, checked by `window-options`' `window-restart-*` cases) and the feedback tour test following YARD#226. It also adds a maximized window that opens maximized again on Windows, maximized once it is first shown (YARD#229), checked by `window-options`' `window-restart-maximized`; `window-restart-*` comparing the X11 frame, not the client rectangle, with `window.json`; a lifecycle trace file that is complete when the app quits (YARD#232); and settings fields read under a former name and renamed in place when written (YARD#186, checked by `settings-renamed-field`). This pin adds: file watches on reused check threads with a 30-second safety check, watched again after their folder is removed and made again, and following symlink targets (YARD#172, checked by the new `file-watch`, which runs `yard_shell`'s file-watch tests on both systems); a `<name>.running` marker and one warning after a run that did not end cleanly (YARD#173, checked by the new `log-files-unclean-exit`); and the Linux `window-restart-maximized` drift of the saved windowed bounds reported as known (YARD#234: xfwm4 reports the maximized frame before the maximized state, which GPUI must fix). The job limits are 300 minutes on Linux and 330 on Windows: a list of cargo tests now runs to its end after a failure or a timeout, and every failed command is named (in runs 52913536456 and 52930130308 a failure in `yard_shell` ended the Linux list before `yard_ui`'s tests). It also adds: drafts of unsaved documents kept across a crash (YARD#172, checked by `documents`' new `documents-drafts` case and `c3-tests`), the documents tour's watch folder removed and made again (`documents-watch-folder`), Help ▸ Copy System Information (YARD#173, `system-info`), and hangs and frame timing in the local log (YARD#173, `log-hangs` and `c3-tests`). Readers of `lifecycle.jsonl` and `yard.log` now read the rotated `.old` file first (`scripts/logs.py`), since YARD caps the trace at 64 MiB, and the Windows cargo-test logs are read as UTF-16. It also adds: one reveal rule for lists (YARD#107, #134 to #137), checked by the new `data-table-wide-new-rows`, `tree-view-large-reveal`, and `virtual-list-large-keys-reveal` cases; the app menu bar cases expecting the Help menu (YARD's Help ▸ Copy System Information); the draft sentinel typed into a cleared note; the Linux system-info case waiting for startup and the command palette; and the scripts that import `logs` from any folder. It also adds: one path for every selection change in TextInput and TextArea (YARD#114), checked by the new `text-area-select-all-keeps-view` and `text-area-grow-drag-keeps-parent` cases (the `text-area` feature now runs on push); VirtualList following through one state and a DataTable row opened by Enter or a double click (YARD#108, #138), checked by the new `virtual-list-chat-follow` and `data-table-selection-open` cases. It also adds: small tree edits in one call (YARD#183), checked by the new tree edit case; one caret blink for TextInput and TextArea (YARD#114, #191), checked by the new caret case; and the whole workspace passing on Linux and Windows (YARD#240). It also includes the text fields' word and line deletion, the cleaning of text that enters a field, the row menus of tables and trees, reading a list row taller than the view, `network.no_proxy`, and the idle limit of HTTP bodies. It also includes one row selection for tables and trees (YARD#109), event streams that go on after a temporary failure (YARD#181), and one record per layout node with one layout rule (YARD#90 to #92). It also includes modals that may refuse to close and always fit their window (YARD#139, #164), file dialogs that tell a failure from a cancel, checked by the Linux case without a portal (YARD#176), a login entry of another program noticed and repaired by enabling (YARD#175, checked by `autostart`), and one image cache with retry (YARD#157). It also includes toasts that show errors first and keep them 30 seconds, toasts, callouts and Linux prompts whose long text keeps the buttons in the window (YARD#161, #162), one record per closing window (YARD#96), a job that says what it does and why it failed (YARD#162), an SVG drawn at the size it is shown (YARD#157), and tabs that go back to the one used before, can be split out of their own pane, and leave no empty pane (YARD#143 to #145). It also includes menus that close when another application is used (YARD#111), a layout tab that focuses the control used last there (YARD#147), readable controls and opaque backgrounds for VS Code themes (YARD#152, #166), status colours for extensions (YARD#166), a window that keeps its size when its display is gone (YARD#196), a Linux tray that never blocks and whose icon comes with the panel (YARD#174), and drafts that survive a busy database (YARD#246). It also includes one function for the controls' colours (YARD#103), bar items that keep their popup open and cut long text, and views shown, toggled and focused by an extension (YARD#159), menus with type-ahead by prefix, no second-level submenu, no selected row when the pointer opened them, and popovers that follow their trigger (YARD#163, #248), layout tabs that ask before they close, close with one key and can be opened again (YARD#146, #198, checked by the new `tab-close`), and theme files read again only when they change (YARD#166). It also includes one proxy read on Linux for requests that come together (YARD#180), HTTP errors with a kind (YARD#116), limits per stream and events read from the response of a `POST` (YARD#181, checked by `websocket-post-smoke` and `websocket-limits-smoke`), a warning for a theme that is hard to read (YARD#166), the window chrome of Linux and Windows (YARD#160, checked by `window-frame-resize`, `wb-inactive-title-bar`, `wb-windows-caption-font` and `ui-windows-close-hover`), a new window with the size of the active one (YARD#160, #196, checked by `window-new-inherits-active`), and the `tray` cases again. The pin also brings the caret timer that stops with the window, a disabled button that leaves the focus where it is, one shell for the form controls, and one way to save a window's place. Since the last pin: the macOS control keys in every text field, an open menu as an entity whose drawn rows act by their own id, one function that resolves the theme with Zed theme files read by a typed schema, a layout change that draws only its own window, and a closed window that leaves nothing in memory. This pin adds a menu that stays open while its checks are chosen, pages, side bars, bar items and popups owned by their window, random tests of the layout, text, trees and lists, and a Settings page whose drawing only reads. It also includes a new window that is maximized like the active one without configured sizes, a drawn menu bar owned by its window, and tests that read the drawn accessibility tree. It also includes the Settings page's pages, groups and controls from each section's schema (#119), one surface for a bar item's popup and a popover, with menus that open above a bar popup (#112, #255), one test capture for the log and the trace (#124, in part), and dropped results that are logged (#123, in part). It also includes the interface size on the usual keys and in the View menu, a command that switches between light and dark, the Settings page previewing the highlighted theme (#166, in part), no dropped result in the shell, the Settings page and the application (#123), stream hooks for tests that are not released (#113, in part), and pickers, drag and drop and messages tested as they are drawn (#106, in part). It also includes the search field of the Settings page beside its list (#257), the shell drawing the frame of a bar item's popup (#259), and the Settings page, text and markdown tested as they are drawn (#106, in part). It also includes a popup's frame drawn over its scrolled content (#262), and the pointer in list boxes, the ranking and the field of the command palette, and the keyboard in the tour's popups (#84, #258, #260, #263). It also includes the shell, the application and the tours tested on the accessibility tree that is drawn, without YARD's own record of it (#49, #82, #106), and the last log captures of their own gone from the tests (#124). It also has the work since the last pin: panes split, moved and sized from the keyboard, a right-click menu of a tab and the line of a dropped tab, Settings over an open dialog, one call that brings the application forward from the tray, a close that says for whom it waits and a view that guards its own unsaved work, a bar item that draws a view, a menu that hides items of the status bar, the mark of unsaved work on a tab, fonts checked in the background with a code font and fallback fonts, the choice of who draws the window's frame on Linux, and one searchable list with marked matches for the command palette and Open Recent, Markdown parsed one way in the background, one element tree for messages and progress in every build, and controls that write their own accessibility node, a shell whose every question and command names its window, one rule for the names of actions in the palette, the Shortcuts page and the menus, a dropdown that is searched and lists the fonts of the system, and a palette that remembers the commands that were run. Runner evidence must be collected again at this pin.

| Feature | Commit | Variable |
|---|---|---|
| `file-dialogs` | `f1634e30` | `FILE_DIALOG_TOUR` |
| `os-notifications` | `f1634e30` | `NOTIFICATION_TOUR` |
| `extension-toggle` | `f1634e30` | `TOGGLE_TOUR` (`on`; the cases are settings, not values) |
| `data-store` | `f1634e30` | `DATA_TOUR` (`on`, `old`, `peek`) |
| `close-guard` | `f1634e30` | `CLOSE_TOUR` (`on`, `cancel`) |
| `http-client` | `f1634e30` | `HTTP_TOUR` (a URL) |
| `external-open` | `f1634e30` | `EXTERNAL_OPEN_TOUR` (`1`) |
| `extension-test-kit` | `f1634e30` | none: runs `cargo test -p yard_test -p command_palette` |
| `secrets` | `f1634e30` | `SECRETS_TOUR` (`1`) |
| `tray` | `f1634e30` | `TRAY_TOUR` (`1`) |
| `settings-ui` | `f1634e30` | `SETTINGS_EDITOR_TOUR` (`1`) |
| `settings-broken-file` | `f1634e30` | `SETTINGS_TOUR` (`broken`) |
| `settings-renamed-field` | `f1634e30` | `SETTINGS_TOUR` (`write`) |
| `file-watch` | `f1634e30` | none: runs `cargo test -p yard_shell` with the file-watch tests |
| `log-files-unclean-exit` | `f1634e30` | none: kills `yard`, then quits it |
| `system-info` | `f1634e30` | none: the command palette and the clipboard |
| `log-hangs` | `f1634e30` | none: blocks the UI thread for 6 s |
| `c3-tests` | `f1634e30` | none: runs `cargo test` for the C3 tests |
| `i18n` | `f1634e30` | `I18N_TOUR` (`1`) |
| `file-associations` | `f1634e30` | `FILE_OPEN_TOUR` (`on`), with file paths after `dev` |
| `app-lifecycle` | `f1634e30` | `LIFECYCLE_TOUR` (`keep-alive`, `quit`) |
| `data-migrations` | `f1634e30` | `MIGRATE_TOUR` (`newer`, `corrupt`, `old`, `clean`) |
| `cache-dir` | `f1634e30` | `CACHE_TOUR` (`1`) |
| `keyboard-navigation` | `f1634e30` | `KEYBOARD_NAV_TOUR` (`controls`, `modal`, `composites`) |
| `a11y-preferences` | `f1634e30` | `A11Y_PREFS_TOUR` (`on`) |
| `keyboard-layouts` | `f1634e30` | `KEYBOARD_LAYOUT_TOUR` (`1`) |
| `theme-color-registry` | `f1634e30` | `COLORS_TOUR` (`on`) |
| `vscode-themes` | `f1634e30` | `THEMES_TOUR` (`on`) |
| `icon-registry` | `f1634e30` | `ICONS_TOUR` (`on`) |
| `tab-close` | `f1634e30` | `LAYOUT_TOUR` (`titles`) |
| `window-bars` | `f1634e30` | `WINDOW_BARS_TOUR` (`plain`, `joined`) |
| `text-area` | `f1634e30` | `TEXT_AREA_TOUR` (`1`) |
| `form-controls` | `f1634e30` | `FORM_CONTROLS_TOUR` (`1`) |
| `context-menu` | `f1634e30` | `CONTEXT_MENU_TOUR` (`1`) |
| `app-menu-bar` | `f1634e30` | `APP_MENU_BAR_TOUR` (`1`) |
| `ui-design-rules` | `f1634e30` | `CONTEXT_MENU_TOUR`, `FORM_CONTROLS_TOUR`, `APP_MENU_BAR_TOUR`, `TEXT_AREA_TOUR` (`1`) |
| `bundle-symbols` | `f1634e30` | none (runner only) |

Linux (bash):

```sh
git clone https://github.com/Riso-platform-factory/YARD.git && cd YARD
git checkout f1634e30f8105c97959d2188b8b17f71fc608090
NOTIFICATION_TOUR=simple cargo run dev
```

Windows (PowerShell):

```powershell
git clone https://github.com/Riso-platform-factory/YARD.git; cd YARD
git checkout f1634e30f8105c97959d2188b8b17f71fc608090
$env:NOTIFICATION_TOUR = "simple"; cargo run dev
```

- The system's prerequisites are in the wiki, on [Prerequisites](https://github.com/Riso-platform-factory/YARD/wiki/Prerequisites).
- `cargo run dev` prints the lifecycle trace in the terminal. The diagnostic log is `yard.log`, in the logs folder that the wiki page [Files and Directories](https://github.com/Riso-platform-factory/YARD/wiki/Files-and-Directories) gives.
- Go back with `git checkout main` when you are done.

## How to record a run

In the system's issue:

1. Tick each case that behaved as written.
2. Add a comment with:
   - the system and its version (for example `Ubuntu 24.04, GNOME 46, Wayland` or `Windows 11 24H2`);
   - the commit you ran;
   - for each case: `pass`, or `fail` with what you saw instead.
3. For a failure, attach a screenshot and the trace lines of its group, for example `notification{…}` or `file-dialog{…}`.

A failure becomes an issue in the YARD repository, linked from here. A system's issue is closed when every case is ticked.

Settings page smoke coverage is in `features/settings-page/coverage.md`. Its Linux and Windows cases open with Ctrl+comma, check native search focus and filtering, and return with Escape. The accessibility feature adds Linux `text-editable` under Xvfb with an AT-SPI bus. These cases are included in the default plan.
