# printing runner coverage

YARD `c228c4fe5236872093029b5725b2b757853c1fbb`; `PRINTING_TOUR`; target `printing_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `printing-export-smoke` (`export`): [{"click": "Export A4"}, {"trace": {"group": "pdf-export", "fields": {"result": "saved"}}}, {"screen": "Saved"}, {"click": "Export Letter"}, {"trace": {"group": "pdf-export", "fields": {"result": "saved"}}}]
- `printing-print-smoke` (`print`): startup observation only; no interaction is certified.
- `printing-refused-smoke` (`refused`): [{"click": "Export A4"}, {"trace": {"group": "pdf-export", "fields": {"result": "refused"}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `printing-export-smoke` (`export`): [{"click": "Export A4"}, {"trace": {"group": "pdf-export", "fields": {"result": "saved"}}}, {"screen": "Saved"}, {"click": "Export Letter"}, {"trace": {"group": "pdf-export", "fields": {"result": "saved"}}}]
- `printing-print-smoke-windows` (`print`): presses **Print**, waits through UI Automation for the system Print dialog owned by the tour window, invokes only its **Cancel** button, waits for it to close, and observes **Cancelled** plus a completed `print{backend=windows}` group with `result=cancelled` and `pages`. It never chooses a printer or submits a print job.
- `printing-refused-smoke` (`refused`): [{"click": "Export A4"}, {"trace": {"group": "pdf-export", "fields": {"result": "refused"}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `export` | Press **Export A4**, then **Export Letter**. Open the two PDFs from the folder the card names, select and copy some text. | The card shows a fixed sample (English and Vietnamese, bold, italic, code, a link, a long paragraph) and, after each export, "Saved, N pages" and the file's name in the run's folder. Each PDF has white pages with dark text, 36 pt margins, page numbers, the right paper size; copied text (Vietnamese included) matches the sample. Exporting again does not replace the earlier file. `pdf-export{destination=given}` ending with `result=saved` and `pages`; no text, file name, or path in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `print` | Press **Print**. Cancel the system dialog. Press **Print** again and print or save to PDF from the system dialog if you have a printer or a PDF option. | macOS: the system print panel opens as a sheet on the window; cancelling shows "Cancelled"; printing shows "Handed off". Linux with a print portal: the portal's dialog opens. Windows: the system print dialog opens over the window; cancelling shows "Cancelled". Linux without a portal: "Unavailable" and no dialog. Pressing **Print** while a dialog is open does nothing new. `print{backend}` ending with `result` and `pages`; no text or printer name in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `refused` | Press **Export A4** and **Print**. | The sample contains an emoji; both are refused with the reason shown on the card, no file is written, and no dialog opens. The refusal is an `info`; no text in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |


Run 50265084100 follow-up: Runtime and report text reads explicitly use UTF-8 (including BOM handling) on Windows. Native desktop reruns remain required; local unit and artifact checks do not establish later interaction outcomes.
