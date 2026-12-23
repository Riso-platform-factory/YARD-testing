# windows-forced-colors (#52) runner coverage

YARD commit: `c228c4fe5236872093029b5725b2b757853c1fbb`.
Tour: `WINDOWS_FORCED_COLORS_TOUR` (`examples/windows_forced_colors_tour`, built in `yard --features dev`).
Hand tests: Windows [#106](../../issues/106); no Linux issue (the feature changes nothing on Linux, and the runner covers the fixed palettes there).

Every case starts in a fresh `YARD_HOME` with `{"theme":{"mode":"dark"},"accessibility":{"high_contrast":"system"}}`, stops YARD cleanly before running full log/privacy verification, and checks `lifecycle.jsonl`, `yard.log*`, `stdout.log`, and `stderr.log`. ERROR checks route through `scripts/results.py::diagnostic_check` (`check_trace_errors=true`) with the shared `scripts/diagnostics.json` known-issue and runner-environment rules only.

## Automated runner cases

| Case | Systems | Observations required for PASS |
|---|---|---|
| `forced-colors-aquatic` | Linux, Windows | Card opens with title **Windows forced colors** (OCR + accessibility) and status **Active system palette**; moves pointer onto **Resting row** and verifies its background stays `Window` (not `Highlight`) with `WindowText` glyphs, then parks the pointer away; verifies all 8 rendered swatches and `Window` background in a 1x capture against the fixed palette from `src/palettes.rs`; locates and checks glyph pixels are `WindowText` on `Window` (failing if glyphs are missing or near `Window`) for all 8 swatch labels (`Window`..`Hotlight`), headings **System palette** and **Control fixtures** (trimming the bottom divider), status **Active system palette**, checkbox label **Checkbox** (trimming the indicator), and footer **Compare selection, disabled states, and unchanged image pixels.** via UIA bounds (Windows) or AT-SPI window extents (Linux); opens and closes the **File** menu and checks the inset **File** menu bar item keeps `WindowText` glyphs on `Window`; verifies `windows-forced-colors-tour-init{case=aquatic}`, palette read (`available=true, changed=true`), `a11y-apply{forced_colors=true}`, and `color-snapshot{forced_colors=true}`; zero scoped WARNs, zero unexpected ERRORs, and zero color values, contrast theme names (outside the init group's `case` field), or setting/registry/`.theme` paths in any log stream. |
| `forced-colors-desert` | Linux, Windows | Same as above with `case=desert`. |
| `forced-colors-dusk` | Linux, Windows | Same as above with `case=dusk`. |
| `forced-colors-night-sky` | Linux, Windows | Same as above with `case=night-sky`. |
| `forced-colors-custom` | Linux, Windows | Same as above with `case=custom`. |
| `forced-colors-unavailable` | Linux, Windows | Card opens with title **Windows forced colors** and status **No active palette**; `windows-forced-colors-tour-init{case=unavailable}`, palette read (`available=false`), `a11y-apply{forced_colors=false, high_contrast=true}`, and `color-snapshot{forced_colors=false}` on YARD's bundled high-contrast theme; **exactly 1** handled `WARN` (`could not follow system accessibility preferences: palette unavailable`) in trace and `yard.log`; zero unexpected ERRORs and zero privacy leaks. |
| `forced-colors-transition` | Linux, Windows | Starts on Aquatic (`Active system palette`), then invokes **Second**, **Duplicate**, **Off**, and **First** in order via AT-SPI `invoke` (Linux) or UI Automation `InvokePattern` (Windows). Verifies exact `windows-forced-colors-tour-step{case=transition, step=...}` groups and descendant counts: 1 `a11y-apply` + 1 `color-snapshot` for `second` (`forced_colors=true`), **0** for `duplicate` (`changed=false`), 1 for `off` (`forced_colors=false`, card shows **No active palette**), and 1 for `first` (`forced_colors=true`, card returns to **Active system palette**); zero scoped WARNs, zero unexpected ERRORs, and zero privacy leaks. |
| `forced-colors-live` | Windows | Starts with system contrast off (`No active palette`), then switches Windows Server 2025 live — without restarting YARD — through all four built-in contrast themes under `%SystemRoot%\Resources\Ease of Access Themes\` (`hcblack.theme` Aquatic, `hcwhite.theme` Desert, `hc1.theme` Dusk, `hc2.theme` Night sky) and back to none. After each switch, waits for Windows to apply the theme, independently reads all eight system colors via PowerShell P/Invoke to `user32.dll!GetSysColor` (indices `5, 8, 15, 18, 13, 14, 17, 26`), verifies `a11y-preferences{source=windows}` logged `trigger=notification, available=true, changed=true` (and `available=false, changed=true` on return to none), parks the pointer away and samples all eight rendered card swatches + `Window` background in a 1x client PNG against `GetSysColor`, hovers **Resting row** (`live-<slug>-hover-row.png`, checking background stays `Window`, not `Highlight`, with `WindowText` glyphs) then moves the pointer away, verifies `WindowText` glyph colors on `Window` for all 8 swatch labels, headings **System palette** and **Control fixtures**, status **Active system palette**, checkbox label **Checkbox**, and footer using UIA bounds, opens the `File` menu (`live-<slug>-menu.png`, checking `Window`/`WindowText`/`Highlight` pixels), closes it and checks the inset `File` menu bar item (`live-<slug>-file-after-close.png`) keeps `WindowText` glyphs on `Window`, opens Settings (`Ctrl+,`) to capture a keyboard-focused and selected section row (`live-<slug>-row.png`, checking `Highlight` and `WindowText` pixels), verifies zero scoped WARNs, zero unexpected ERRORs, and zero leaks (including all dynamically read `GetSysColor` values), and always restores the original contrast theme in `finally`. |

### Windows Server 2025 theme-switching mechanism (`forced-colors-live`)

The runner switches contrast themes non-interactively using documented Windows interfaces only:

1. **Built-in contrast themes:** shell-opening `%SystemRoot%\Resources\Ease of Access Themes\hcblack.theme` (Aquatic), `hcwhite.theme` (Desert), `hc1.theme` (Dusk), and `hc2.theme` (Night sky) via `Start-Process -FilePath <theme>` (which invokes Windows's registered `themefile\shell\open\command` -> `rundll32.exe themecpl.dll,OpenThemeAction %1`), closing any newly opened `SystemSettings` window and re-foregrounding YARD; if the shell handler does not update `SPI_GETHIGHCONTRAST`/`GetSysColor` within 10s, falls back to `user32.dll!SystemParametersInfoW(SPI_SETHIGHCONTRAST = 0x0043, cbSize, ref HIGHCONTRASTW, SPIF_UPDATEINIFILE | SPIF_SENDCHANGE)` with `HCF_HIGHCONTRASTON` and `lpszDefaultScheme` pointing to the `.theme` path. If the Windows Server 2025 runner image refuses both documented paths (or lacks the `.theme` files), the case throws `DesktopInputUnavailableException` so it reports `BLOCKED` with the exact observation rather than faking results.
2. **Returning to none / restoring original state:** `SystemParametersInfoW(SPI_SETHIGHCONTRAST, ...)` clearing `HCF_HIGHCONTRASTON` (with fallback to the original non-contrast `.theme` or `%SystemRoot%\Resources\Themes\aero.theme`), always executed in `finally` even after a failure.
3. **Independent color read:** `user32.dll!GetSysColor` called from PowerShell via P/Invoke for `COLOR_WINDOW` (5), `COLOR_WINDOWTEXT` (8), `COLOR_BTNFACE` (15), `COLOR_BTNTEXT` (18), `COLOR_HIGHLIGHT` (13), `COLOR_HIGHLIGHTTEXT` (14), `COLOR_GRAYTEXT` (17), and `COLOR_HOTLIGHT` (26).

## Hand tests (cannot be shown by the runner)

The CI runners are `ubuntu-24.04` (Xorg dummy + xfwm4) and `windows-2025` (Windows Server 2025). The following require a person on a real desktop:

- **Windows 10 and Windows 11 desktop:** confirm visual parity against WinUI / Explorer / Chromium across Aquatic, Desert, Dusk, Night sky, and turning contrast themes on/off from **Settings → Accessibility → Contrast themes** (including window frame interaction, DPI scaling, hover outlines, pressed edges, tooltips, two-stroke focus rings on resting and selected rows, disabled controls without opacity fading, callout icon/label contrast, and untouched raster images).
- **Custom contrast theme made in Settings:** create and edit a custom contrast theme in Windows 10/11 **Settings → Accessibility → Contrast themes → Edit** (changing all eight roles, including distinct `ButtonFace`/`Window` and `ButtonText`/`WindowText`), apply it while YARD runs with `live`, verify every role updates live without restart, and confirm neither the custom theme name nor any color value appears in logs.
- **Narrator with forced colors:** run Windows Narrator alongside a contrast theme and verify focus announcements, selected/resting row announcements, link/disabled-button roles, switch/checkbox states, text selection announcements, and high-visibility focus tracking do not conflict with YARD's two-stroke focus ring.
- **Settings precedence & restoration by hand:** verify `accessibility.high_contrast` = `off` ignores an active Windows contrast theme, `on` without a Windows contrast theme keeps YARD's bundled high-contrast theme, and user `theme.color_customizations` return intact as soon as the contrast theme is turned off.
- **macOS and Linux desktop sanity:** verify macOS Increase Contrast and Linux GNOME/KDE High Contrast keep today's bundled high-contrast behavior (`live` reports **No active palette**) while fixed-palette tour cases render cleanly.


S44 selected-row color sampling targets the Appearance page option instead of the removed Theme section; Down/Up still exercises its focus ring.


S45 runner update, YARD `8ed595bbe13d3849089be7886c3e9f70b3969050`:

- Fixed palettes are applied by selecting their Cases tab, not at init.
- Fixed palette fixtures require explicit case selection.
- All feature issue destinations are explicitly zero for this task.


Run 50265084100 follow-up: Linux uses a real pointer click on the selected case to apply its palette. A second init is accepted only with the explicit same-case tour-case span. Windows scrolls to capture the footer separately and checks its pixels in that capture, then restores scroll position. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.
