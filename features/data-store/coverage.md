# Data store runner coverage

The manifests pin YARD to `eaea8858f23f86751303f54a3ab6ca3eeca516e2`.
Both runners exercise add, update, restart persistence, refusing another
extension's table, refusing newer migrations without changing the file,
extension toggles, corrupt-file preservation and second-launch handoff.
The native AT-SPI/UIA checks use the card's **Database actions** label,
status labels. Buttons are invoked through their native action
interfaces in the intended process/window. Screenshots remain evidence;
small muted labels and adjacent button captions are not identified by OCR.

Note lines are checked by OCR after request completion, polling until the
expected drawn state appears; their native names are also required. While
[YARD#210](https://github.com/Riso-platform-factory/YARD/issues/210) leaves
those names missing, the driver records that gap and continues all remaining
checks, including the existing database audit and clean shutdown. Only then
does it report the case as known BLOCKED. Missing drawn notes or any other
failure still fail. A fixed native note passes without a known-issue notice.
Action screenshots are copied from the verified drawn-state screenshot,
never captured immediately after invocation. Same-home prerequisites accept
PASS, or only a YARD#210 BLOCKED result with its completed-audit record.
Each detected note line is cropped from the original screenshot, enlarged
three times and read again with Tesseract's single-line mode. Only that exact
second reading is compared; `1`, `2`, `3` and `11` are never treated as equal.
The path-free fixtures retain the observed Windows `Note 11` OCR rows and
the corresponding pixels showing `Note 1` (coordinates shifted to the crop).
Both runners use this same check, including for notes expected to be absent.
The shared PNG decoder normalizes 16-bit samples after reversing PNG filters,
alongside the 8-bit RGBA Windows capture and indexed/grayscale variants.

`old-newer` compares a canonical logical snapshot: schema definitions, every
table's rows (including the migration ledger), and `user_version`. All reads
open only a disposable copy of the database and its WAL/SHM. Committed WAL
pages folded into the main file do not change this comparison; row, ledger,
schema or version edits do. `corrupt-file` keeps its byte-for-byte hash check.

`corrupt-file` repeats Add note after the one-second transient retry interval.
It requires unavailable results, unchanged database and sidecar hashes, one
writer open attempt and one first-failure ERROR in each log. These requests
stay on the writer because its migrations never finish; the case does not
assert a process-wide one-error limit for independent reader connections.

Linux also runs `unreadable-recovery`: create a valid database without tour
tables, save its hashes, deny file access, and verify the runner really cannot
read it. The tour must show unavailable and finish its failed load. Restore
access, verify the failed request changed no bytes or sidecars, wait out the
retry interval, then Add note in the same process. The case requires the
successful reopen, pending tour migrations, write and subsequent list read,
the on-screen note and its persisted row. A trap restores permissions and
closes the app even on failure. A runner that bypasses file permissions is
blocked, never counted as a recovery pass.

Each run checks all application logs for SQL and note text. Home-folder path
checks apply to `yard_data` events, database groups (`data-open`, `data-migrate`,
`data-request`) and their descendants, including the console equivalents.
Shell groups such as `instance-check` and `settings-load` may expose paths;
they are outside the database privacy rule.
SQL/note sentinels match horizontal whitespace only, in raw text and decoded
JSON string values; a line ending in `note` cannot join the next timestamp.
`data-open` must name only `data.sqlite`. Expected database failures match the
exact target and basename-only message. Other ERRORs and unexpected WARNs
fail, using the shared runner-environment policy. The earlier newer-version
and cross-extension cases retain their explicitly expected WARN checks.
The final log-scan case checks only the cases selected for its operating
system, including per-process stderr traces and rotated diagnostic logs.

The Windows scripts currently have no ACL fixture support; permission recovery
needs that support before it can run there. The tour's fixed SQL migrations
do not expose parent-table rebuilding, orphan rollback, edited/token-equivalent
steps, or corruption first detected by an already-open connection. Those need
additional tour fixtures to be tested through the desktop runner. The saved-file
format cases in `data-migrations` exercise JSON files and are separate from
these SQL migration changes.
