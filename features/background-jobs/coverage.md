# background-jobs runner coverage

YARD `64d87b517ae9eb72975832ca443880561c050f07`; `BACKGROUND_JOBS_TOUR`; target `background_jobs_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

Only `background-jobs-failure-smoke` permits the contract's ERROR of a job that fails (`read-report`, a file that is not there): exactly one diagnostic line naming the job number and fixed extension/operation and reason; in the lifecycle trace, exactly its mirrored line with empty fields plus one event `background job failed` with only `reason=failed`. Both lifecycle records must belong to the same expected `job-run` group, which must also log `result=failed`. Extra records, other ERRORs, other fields or reasons, and the job's title, its failure message, the file's name, and its folder still fail. The existing exact Linux xinput environment rule is unchanged.

## linux

- `background-jobs-progress-smoke` (`progress`): [{"click": "Start known progress"}, {"trace": {"group": "job-run", "fields": {"result": "succeeded"}}}]
- `background-jobs-many-smoke` (`many`): startup observation only; no interaction is certified.
- `background-jobs-failure-smoke` (`failure`): [{"click": "Start a failing job"}, {"trace": {"group": "job-run", "fields": {"result": "failed"}}}]
- `background-jobs-quit-smoke` (`quit`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `background-jobs-progress-smoke` (`progress`): [{"click": "Start known progress"}, {"trace": {"group": "job-run", "fields": {"result": "succeeded"}}}]
- `background-jobs-many-smoke` (`many`): startup observation only; no interaction is certified.
- `background-jobs-failure-smoke` (`failure`): [{"click": "Start a failing job"}, {"trace": {"group": "job-run", "fields": {"result": "failed"}}}]
- `background-jobs-quit-smoke` (`quit`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `progress` | Press "Start known progress" and "Start unknown progress". Open the list from the status bar item, and with **Show Background Jobs** in the command palette. | The item shows the title and a percentage, then "2 jobs" with a spinner. The list shows a progress bar for the first and a spinner with its state for the second; both end as succeeded. With reduced motion, nothing moves. Screen readers hear each end once while the list is open. `job-submit`, `job-run` with a `debug` result. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `many` | Press "Start ten jobs". Cancel one waiting job and one running job from the list. | Four run (two per extension: the tour uses two), the rest wait. The cancelled waiting job never runs: its Cancel button goes away and it moves to the finished rows as cancelled. The running one shows "Cancelling" for a moment, then cancelled. Focus moves to the next row's button. "Clear finished" empties the finished rows. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `failure` | With the list closed and the window active, double-click "Start a failing job" (both failures must land within the same 150 ms to be one burst). | Both rows end as failed; one toast says jobs failed, with **Show Jobs** (with the list open, the list announces them instead and no toast shows). No title or error text in the log. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `quit` | Start "a short job" (8 s) and "a slow-to-cancel job" (5 s) one right after the other, then quit while both run: `cmd-q` on macOS or `ctrl-q` on Windows and Linux, or Quit in the application's menu (the menu named after the product). Try each answer on separate runs. Then, in the separate "Timeout" group, start "a job that never stops", quit, and choose Wait and Quit. | The prompt warns how many jobs are running, with Keep Open, Cancel Jobs and Quit, Wait and Quit. Keep Open (or `escape`) keeps the app open. Wait and Quit quits when both jobs have finished; Cancel Jobs and Quit quits once the slow job has stopped (a moment after the answer). With the never-ending job, after 10 seconds the app stays open and a toast says so. Closing one of two windows never asks. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
