# settings-broken-file runner coverage

YARD `f7fc45eacecebc2f06cd9907e2df1d6f37e3d5d6`. Both runners start `SETTINGS_TOUR=broken` with a fresh home and open Settings with Ctrl+comma. Each saves screenshots and native accessibility snapshots. The Linux reader uses the process's AT-SPI names, descriptions and Text interface. Windows reads the YARD window's raw UI Automation tree, including FullDescription for the callout and Text or Value patterns for static labels.

| Case | Runner evidence |
|---|---|
| `broken-startup` | Start with exactly `not json`. Check the warning toast and Open file, the read WARN in `settings-load`, and the Settings warning at line 1, column 1 with Open file and Reset file. |
| `broken-runtime` | Start without a file and press Break settings.json. Check the tour write, the read WARN in `settings-reload`, the toast and callout at line 2, column 8, and the resulting bytes. |
| `broken-refused-change` | Toggle Automatic updates on General. Require the refusal for `updates.automatic`, “Could not read settings.json.” and unchanged bytes. |
| `broken-reset` | Require the backup explanation, Confirm reset and Cancel. Cancel closes the confirmation and leaves the file alone. Confirm writes exactly `{}`, removes the callout and names the backup in the message. Close Settings with Ctrl+W, break the file again and repeat. Check the original and numbered backups byte for byte, mode 0600 on Linux, and separate `settings-repair` groups with `kind=file`, `backup written` then `written` and no ERROR. |
| `broken-reset-unchanged` | Replace the file with valid JSON immediately before confirmation. Check the unchanged message and trace result, exact replacement bytes and no backup. |
| `broken-reset-refused` (Linux) | After schema creation, set the config directory to mode 0555. Require the refusal message, exactly one reset WARN in the repair group and in the diagnostic log, unchanged bytes and no backup. Restore the original directory mode on exit. |

The write tests append a private marker to the malformed seed. The case trace records settings, tour, window, page and toast operations and all warnings and errors. This avoids unrelated startup spans that log layout, keymap and theme paths. The report scans every trace record and current and rotated diagnostic logs after shutdown. Only the `path` field on a `settings-load` or `settings-reload` group may contain the settings path. Backup names and fixture content must stay out of both logs.

A person still checks that Open file launches the system's JSON app, what a screen reader announces, the layout and contrast in both themes, and the Vietnamese texts. Windows permission refusal remains a hand check until a runner verifies that a temporary directory ACL blocks backup creation and can be removed safely. Desktop results are pending a runner execution.
