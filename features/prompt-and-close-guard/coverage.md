# prompt-and-close-guard (#81)

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`; `PRINTING_TOUR` (`quit`) and `pocket_tasks`.
Hand tests: [#103](../../issues/103) (Linux), [#104](../../issues/104) (Windows).

The custom build script builds `pocket_tasks` and the dev `yard` binary in the
runner checkout. Each case uses a fresh home and temporary directory. It never
seeds a database, manufactures trace evidence, or edits application sources.

| Both systems | Required observations |
|---|---|
| `prompt-draft-return-discard` | Type a real draft; close; see Keep Draft and Discard; Return without moving focus dismisses the prompt while retaining the same window and draft. Close again and choose Discard: window closes. Read the real database after stopping any tray resident: no saved task. Two prompt groups, default=0, answer indices 0 then 1. |
| `prompt-export-cancel` | PRINTING_TOUR=quit, export long document, Ctrl+Q while running, see jobs prompt, Cancel Jobs and Quit, clean process exit, result=cancelled, no PDF and no .yard-pdf- staging directory. |
| `prompt-export-wait` | Same setup, Wait and Quit, clean process exit after result=saved with 9 pages, one PDF with PDF signature, no staging directory. |
| `prompt-export-keep` | Same setup, Keep Open, window remains; card shows Saved, 9 pages. Quit after completion; one PDF and no staging directory. |

Linux uses AT-SPI for the drawn prompt and draft text, keyboard Return, and
screenshots. Windows requires a real native #32770 TaskDialog with the expected
button, records its UIA tree and screenshot, sends Return without changing
button focus, and reads the retained draft through UIA. Missing controls or
wrong results fail, rather than becoming a pass based on a trace alone.

The output folder is the tour-created `yard-pdf-*` child of the isolated temp
directory, retained by the quit case after exit. Its absence or ambiguity fails;
checking an arbitrary empty folder would not establish cancellation. A path-free
inventory is saved with the artifacts. PDF signature and reported page count
are checked; PDF page geometry, text selection and rendering remain manual.

All cases require product diagnostic logs and pass through
`scripts/results.py::diagnostic_check` with lifecycle ERROR checks enabled.
The frame's per-case `diagnostic_logs` setting selects Pocket Tasks.log for
Pocket Tasks and yard.log otherwise; default behavior for older features is
unchanged. No allowance or diagnostic rule is added. Shared known defect and
environment classification still applies; unexpected ERRORs fail and platform
restarts block. Prompt lines must contain numeric answer indices with no answer
text, message or detail. The lifecycle and product logs must contain no planted
draft, export path or PDF filename. Export/job fields must contain no path or
content fields. Submission and execution of pdf-export, a quit check during the
job lifetime, completion, and cancellation when requested are required.
The pinned trace layer does not serialize Span::record updates; jobs answers
are checked through prompt answer events, not an invented job-quit-check field.

## Hand tests

The runner does not reliably identify and activate two independent owner windows
while another has a modal prompt (Windows TaskDialog modality adds a constraint).
Keep the two-window late draft and already-discarded draft revision cases manual,
including unchanged Discard not prompting twice. If the native desktop prevents
typing into another window, record that limitation rather than claiming a pass;
the headless revision tests exercise the interleaving deterministically.
Own-window changes during a modal prompt, the eight-round bound, invalid default
rejection, reordered roles/indices, publication races, save-dialog exclusion,
new export refusal during quit, failed export logging and forced shutdown are
not proven by these runner cases. See the root issue drafts for steps and scope.
No local Linux/Windows execution is available in this worker and no workflow was run.


Run 50265084100 follow-up: Runtime and report text reads explicitly use UTF-8 (including BOM handling) on Windows. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.
