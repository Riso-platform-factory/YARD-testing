# Data store runner coverage

The manifests pin YARD to `eaea8858f23f86751303f54a3ab6ca3eeca516e2`.
Both runners exercise add, update, restart persistence, refusing another
extension's table, refusing newer migrations without changing the file,
extension toggles, corrupt-file preservation and second-launch handoff.
The screen checks use the current card's unique **Database actions** heading.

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

Each run checks both application logs for SQL, note text and home-folder paths;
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
