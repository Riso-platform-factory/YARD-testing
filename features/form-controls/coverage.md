# Form controls

Pin: `86ccc195b866f5d751b8ef8f689065503adbe0fd`.

## Slider input on Linux and Windows

| Case | What the runner checks | Outside coverage |
|---|---|---|
| `fc-sliders` | After keyboard stepping returns Volume to 50, drag its centred thumb right to 80% with xdotool or Win32 SendInput and SetCursorPos. AT-SPI Value or UIA RangeValue must increase by more than 10 and stay unchanged after an unpressed move back to 20%. Also check keyboard limits, endpoint crops, track dragging, clamping and the disabled slider. | Exact pixel-to-value mapping, intermediate events, touch input and commit counts. |

## NumberField typed stepping

`fc-number-typed-stepping` runs on Linux and Windows with fresh tour state.
It types without Enter and verifies these transitions in Font size (6–72):

| Typed text | Step | Expected value/text | Changed count |
|---|---|---|---|
| 13 over committed 14 | Up | 14 | 0 |
| 20.4 | Native increment | 21 | 1 |
| 70 | Up | 71 | 1 |
| 99 | Up | 72 | 1 |
| Keep 72 | Up | 72 | 0 |
| 20 over committed 72 | Native increment | 21 | 1 |

Linux tries the SpinButton Increment action, falling back to its native
Increment button action if the adapter exposes only Value on the spin button.
Windows invokes the enabled Increment button's InvokePattern; UIA RangeValue
SetValue would bypass stepping and is deliberately not used. The last step
also checks that typing below the maximum re-enables the step button.
Numeric values are checked through AT-SPI Value/UIA RangeValue. Shown text is
checked with a field crop and OCR on Linux and UIA ValuePattern on Windows;
screenshots are retained on both. Each step's trace slice requires the exact
Changed count and no number-field-commit group. Focus loss during final window
closure is outside those slices. Existing number, text, toggle and slider
cases remain intact.

The tour has no button calling NumberField::commit. Its Volume committed
status belongs to Slider, so this runner does not claim button-driven commit
coverage. A tour fixture is needed for that API.

Pointer targets and crops must be inside YARD's viewport, not merely marked
visible by the adapter. Both drivers scroll the card and re-read bounds before
using them; Linux retains node identity and refreshes the stepper's row position.
Windows rejects empty screen intersections before constructing a bitmap.
Native increment waits for a newly enabled action after typed text replaces a
maximum value; a persistent missing action still fails. Read-only paste waits
for native text before its final assertion/crop. Existing YARD#27 disabled-state
failures remain failures; the input fixes do not waive those assertions.
