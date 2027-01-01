# settings-renamed-field runner coverage

YARD `6b7fe32115dbd5d973d05d6733476232f8341d2e`. `settings_tour`'s section lists `("text_size", "size")` as a renamed field (YARD#186). Both runners seed `config/settings.json` in a fresh home with the JSONC from `examples/settings_tour/README.md`, "Feature 7: renamed-field" (a comment, `"text_size": 20`, `"greeting": "hi"`), and start `SETTINGS_TOUR=write`.

| Case | Runner evidence |
|---|---|
| `renamed-field` | The card shows `size: 20` (native status text); `settings.json` is byte for byte the seed; the diagnostic log has exactly one WARN `section settings_tour field text_size was renamed to size`, and the trace a WARN `deprecated settings field` inside `settings-register` with `section=settings_tour`. Click `size +1`: the card shows `size: 21`, the `settings-write` group writes `size`, and the file is the seed with `"text_size": 20` replaced by `"size": 21` on the same line, the comment and `greeting` kept. Quit normally (Ctrl+Q on Linux; Windows records `yard.exe`'s exit code, which must be 0): the lifecycle trace file ends with `run-end` (YARD#232). No log record, trace record or console line shows the value `20` beside `text_size`. |

A person still checks what a screen reader announces for the card, and the third step of the README (adding `"text_size": 5` back by hand keeps `size: 21`, with no second diagnostic WARN), which the runner does not edit. Desktop results are pending a runner execution.
