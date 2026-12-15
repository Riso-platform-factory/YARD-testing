# feedback runner coverage

YARD `82152af5ca440f6afd2811fb50bdbf0e5997521c`; `FEEDBACK_TOUR`; target `feedback_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `feedback-progress-smoke` (`progress`): [{"click": "Advance"}, {"screen": "25"}]
- `feedback-messages-smoke` (`messages`): startup observation only; no interaction is certified.
- `feedback-queue-smoke` (`queue`): [{"click": "Send three"}, {"trace": {"group": "toast-show", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `feedback-progress-smoke` (`progress`): [{"click": "Advance"}, {"screen": "25"}]
- `feedback-messages-smoke` (`messages`): startup observation only; no interaction is certified.
- `feedback-queue-smoke` (`queue`): [{"click": "Send three"}, {"trace": {"group": "toast-show", "fields": {}}}]

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `progress` | Press "Advance" a few times; watch the indeterminate bar and the spinners; then run again with reduced motion on, and switch it while the card is shown. | The bar fills from empty to complete with its percentage; the indeterminate bar's segment crosses the track every two seconds and the spinners turn. With reduced motion on, nothing moves: the segment rests in the middle and the spinners stand still, each with its label. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `messages` | Look at the callouts in One Dark and One Light; press a callout's action and dismiss one; narrow the window. | Four callouts (information, success, warning, error) with their icons and theme colors; the action works; dismiss removes its callout. Badges read 0, 1, 99, and 99+. An empty state for a first use (with a button) and one for no results. Text wraps in a narrow window. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `queue` | Press "Send three"; hover the visible toast; press "Send with follow-up" and use its action; press "Send 25"; open the command palette and run Focus Toast, then `tab` and `escape`. | Toasts appear one at a time in order, each for ten seconds from when it appears; hovering pauses the visible one. The follow-up toast waits at the end of the queue. Of 25, at most 20 wait, and the oldest waiting ones are dropped (`info`). Focus Toast moves focus to the toast's button; `escape` closes it and focus returns. The status line shows how many wait. `toast-enqueue{kind, waiting}`; no message text in the log. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| Accessibility (with `progress` and `messages`) | Read the tree with VoiceOver (macOS), Accessibility Insights (Windows), or Accerciser (Linux). | Progress indicators with their labels, values for determinate ones; callouts as groups, the announced ones with their whole text; badges with the full count; each toast announced once when it appears. | Hand: roles, properties and announcements remain |

## Run 1 harness corrections

The run 1 failure audit is recorded outside this public repository. These are the final configured observations; expected content and diagnostic failures remain required.

- `feedback-progress-smoke`: [{"click": "Advance"}, {"screen": "25%"}]
- `feedback-queue-smoke`: [{"click": "Send three"}, {"trace": {"group": "toast-show", "fields": {}}}]
