# #82 `tabs-trailing-actions` runner coverage

YARD pin: `886ce863633fc4daa5c9f6d2945a80f69744fd21`.

## Cases (Linux and Windows)

The six tab bar cases use `LAYOUT_TOUR=tab-actions` and the zoom case uses `LAYOUT_TOUR=zoom`. All launch `yard dev` against an isolated English `YARD_HOME`, capture native AT-SPI (Linux) or UIA (Windows) tree snapshots and 1x screenshots, close the window cleanly with `Ctrl+Shift+W`, and run shared diagnostic and trace checks (`scripts/results.py::diagnostic_check` with `check_trace_errors=True` and `check_warnings=True`).

| Case | Action | What the runner verifies |
|---|---|---|
| `tab-actions-layout` | Start `LAYOUT_TOUR=tab-actions` | Single `yard.tabs` tab bar with tabs `Tabs bar actions: a`, `Tabs bar actions: b`, `Tabs bar actions: c` (`a` selected) followed by button **Count** (icon-only) then wider button **Options** (icon + text) inside the tab bar's height at its right end; **Nowhere** is absent from the accessibility tree; card `a` status line reads `Count: 0`; trace records `layout-tour{case=tab-actions}` and three `item-register` groups with `bar=tabs` (`tab-actions-count`, `tab-actions-options` on `side=tabs`, and `tab-actions-nowhere` on `side=nowhere`) with zero errors. |
| `tab-actions-count` | Click **Count** twice with the pointer | Card `a` status line transitions `Count: 0` → `Count: 1` → `Count: 2`; trace records two `item-click{extension=layout_tour, id=tab-actions-count}` groups dispatching `layout_tour::CountTabAction` and `counted` debug events `1` and `2`. |
| `tab-actions-popup` | Click **Options**, click **Hide Count**, press `Escape` | Clicking **Options** opens the popup directly under **Options** with its right edge aligned within a few pixels of **Options**'s right edge (verified both by native card-padding symmetry and by 1x screenshot edge detection comparing pre- and post-popup captures); clicking **Hide Count** removes the **Count** button from the bar while the popup button changes to **Show Count**; pressing `Escape` closes the popup and returns keyboard focus to **Options**. Trace records `item-popup{open=true}`, `item-update{id=tab-actions-count}` with `hidden=true`, and `item-popup{open=false}` with `reason=escape`. |
| `tab-actions-keys` | Reach tab `a` with `Tab`, press `Tab`, `Enter`, `Tab`, `Space` | From focused tab `a`, `Tab` moves directly to **Count**; `Enter` increments card `a` to `Count: 1` while keeping focus on **Count**; `Tab` moves directly to **Options**; `Space` opens the **Options** popup with **Hide Count**. Trace records one `item-click` for **Count** and one `item-popup{open=true}` for **Options**. |
| `tab-actions-narrow` | Narrow the window until the three tabs no longer fit | The narrowed tab bar cannot fit the wide combined tab width left of **Count** (and tab `c` overflows past **Count** or clips), while **Count** and **Options** preserve their sizes, order, gap, bar-height placement, and trailing right-end offset as they move left with the window edge. |
| `tab-actions-drop` | Drag tab `a` onto the centre of **Count**, then drag tab `b` onto the gap between **Count** and **Options** | First drop reorders tabs to `b`, `c`, `a` (verified by accessibility tree order, horizontal x-order, and `layout-op{op=move, node=a, extension=yard}` with `node moved {parent=tabs, slot=children, index=2}`); second drop on the positive gap midpoint between **Count** and **Options** reorders tabs to `c`, `a`, `b` (`layout-op{op=move, node=b, extension=yard}` with `index=2`). Dropping onto **Count** triggers zero `item-click` groups; on Windows this directly exercises non-occluded body bar items receiving drops. |
| `tab-actions-zoom` | Select tab `c` in the right split, focus its card, press Shift+Escape, then activate **Zoom Out** by AT-SPI Action or UIA InvokePattern. | Require the named button with bounds and no tabs, capture `zoom-card.png`, then require tabs `b` and `c` back with `c` selected and the button gone. The trace must show leaf `c` zoomed and restored in order. The screenshot leaves the title strip, margin, border and shadow for visual review. This case excludes zoomed tab containers and Vietnamese labels. |

## What only a person can see

- Hovering **Count** to confirm the `"Count"` tooltip appears legibly and disappears cleanly.
- Visual clarity and vertical alignment of the `+` icon on **Count**, the `…` icon and `"Options"` label on **Options**, and matching scale with other tab bar controls.
- The `drop_target` background highlight painted across the items, their gap, and the trailing padding while dragging a tab over them.
- Keyboard focus ring appearance and contrast around **Count**, **Options**, and the popup button, plus subtle popup border and drop-shadow rendering.
- Behaviour on a real desktop (GNOME/Wayland or X11 and Windows 11 with HiDPI scaling) beyond the headless Xorg/xfwm4 and Windows Server runner environments.
