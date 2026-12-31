"""Lifecycle trace checks for keyboard-layouts."""

import json
from pathlib import Path
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines


def load_trace(home):
    rows = []
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def main():
    mode, home = sys.argv[1], sys.argv[2]
    rows = load_trace(home)
    groups = [r for r in rows if r.get("kind") == "group-start"]
    events = [r for r in rows if r.get("kind") == "line"]
    changes = [g for g in groups if g.get("name") == "keyboard-layout-change"]
    rebuilds = [e for e in events if e.get("message") == "bindings rebuilt"]

    if mode == "inactive":
        if any(g.get("name") == "keyboard-layout-tour-init" for g in groups):
            raise SystemExit("Inactive keyboard_layout_tour unexpectedly initialized.")
        print("Verified keyboard-layout-tour-init did not run without KEYBOARD_LAYOUT_TOUR.")
        return

    if mode == "linux-no-change":
        if changes:
            raise SystemExit(f"Expected no keyboard-layout-change on pinned Linux GPUI; saw {changes}.")
        print(f"Verified 0 keyboard-layout-change groups on Linux (known GPUI limit; startup rebuilds={len(rebuilds)}).")
        return

    if mode == "change-count":
        expected = int(sys.argv[3])
        if len(changes) != expected:
            raise SystemExit(
                f"Expected exactly {expected} keyboard-layout-change group(s), found {len(changes)}: {changes}"
            )
        print(f"Verified exactly {len(changes)} keyboard-layout-change group(s).")
        return

    raise SystemExit(f"Unknown mode {mode!r}")


if __name__ == "__main__":
    main()
