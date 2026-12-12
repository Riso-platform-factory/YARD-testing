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

1. Copy `features/_template/` to `features/<slug>/`. Fill in `feature.json` (commit, variable, cases, issue numbers), and write each case in `linux.sh` and `windows.ps1` with the frame's helpers. See `features/os-notifications/` and `features/file-dialogs/`.
2. Open the system issues from the template **Hand test of a feature**, as above.
3. Put the slug in `features.txt` on a `runner-tests/<slug>` branch and push it. Fix the cases until the results are true, not until they pass, then merge into `main`.
4. Run the workflow on `main` with `features=<slug>` and `record` to post the results to the issues.
5. A new known defect gets a YARD issue and an entry in `scripts/diagnostics.json`.

## How to run a feature's cases

A feature's test extension is part of the application only while its part is under review. So run each tour from the commit where it was under review. The part's code at that commit is byte for byte the code now in production.

| Feature | Commit | Variable |
|---|---|---|
| `file-dialogs` | `88c04e5` | `FILE_DIALOG_TOUR` |
| `os-notifications` | `28800b3` | `NOTIFICATION_TOUR` |
| `extension-toggle` | `23fa1d7` | `TOGGLE_TOUR` (`on`; the cases are settings, not values) |
| `data-store` | `9451f27` | `DATA_TOUR` (`on`, `old`, `peek`) |
| `close-guard` | `b791242` | `CLOSE_TOUR` (`on`, `cancel`) |
| `http-client` | `d3a2a10` | `HTTP_TOUR` (a URL) |
| `external-open` | `1c073ac` | `EXTERNAL_OPEN_TOUR` (`1`) |
| `extension-test-kit` | `856a7ac` | none: runs `cargo test -p yard_test -p command_palette` |
| `secrets` | `d17d7af` | `SECRETS_TOUR` (`1`) |
| `tray` | `2177511` | `TRAY_TOUR` (`1`) |
| `settings-ui` | `0796fb6` | `SETTINGS_EDITOR_TOUR` (`1`) |
| `i18n` | `02a2f58` | `I18N_TOUR` (`1`) |
| `file-associations` | `db92f63` | `FILE_OPEN_TOUR` (`on`), with file paths after `dev` |
| `app-lifecycle` | `75a5dac` | `LIFECYCLE_TOUR` (`keep-alive`, `quit`) |
| `data-migrations` | `f4561de` | `MIGRATE_TOUR` (`newer`, `corrupt`, `old`, `clean`) |
| `cache-dir` | `a2d18cb` | `CACHE_TOUR` (`1`) |
| `keyboard-navigation` | `a0cb1d3` | `KEYBOARD_NAV_TOUR` (`controls`, `modal`, `composites`) |
| `a11y-preferences` | `2b2319c` | `A11Y_PREFS_TOUR` (`on`) |
| `keyboard-layouts` | `7746d82` | `KEYBOARD_LAYOUT_TOUR` (`1`) |
| `theme-color-registry` | `c335274` | `COLORS_TOUR` (`on`) |
| `vscode-themes` | `510c9f9` | `THEMES_TOUR` (`on`) |
| `icon-registry` | `8bd8ba2` | `ICONS_TOUR` (`on`) |
| `window-bars` | `09a8a6c` | `WINDOW_BARS_TOUR` (`plain`, `joined`) |
| `text-area` | `e785a89` | `TEXT_AREA_TOUR` (`1`) |
| `form-controls` | `8d701df` | `FORM_CONTROLS_TOUR` (`1`) |
| `context-menu` | `b9830bb` | `CONTEXT_MENU_TOUR` (`1`) |
| `app-menu-bar` | `c40524b` | `APP_MENU_BAR_TOUR` (`1`) |
| `ui-design-rules` | `c40524b` | `CONTEXT_MENU_TOUR`, `FORM_CONTROLS_TOUR`, `APP_MENU_BAR_TOUR`, `TEXT_AREA_TOUR` (`1`) |

Linux (bash):

```sh
git clone https://github.com/Riso-platform-factory/YARD.git && cd YARD
git checkout 28800b3
NOTIFICATION_TOUR=simple cargo run dev
```

Windows (PowerShell):

```powershell
git clone https://github.com/Riso-platform-factory/YARD.git; cd YARD
git checkout 28800b3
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
