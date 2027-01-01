"""Locate tray card buttons and verify rendered status and counter text."""

import argparse
import csv
import io
import json
from pathlib import Path
import re
import subprocess

BUTTONS = ("Show tray", "Change menu", "Remove tray", "Invalid icon")
BUTTON_ROLES = ("push button", "toggle button", "ControlType.Button")
STATUS_ROLES = ("status bar", "status", "ControlType.StatusBar")


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.casefold())


def button_order_ok(rects):
    """Verify buttons follow reading order (row by row, left to right).

    Each rect is (left, top, right, bottom). Buttons whose vertical centers fall
    within half the smallest button height share a row and must run left to
    right; a wrapped row on a narrow window starts strictly below the row above.
    """
    if not rects:
        return True
    heights = [bottom - top for _, top, _, bottom in rects]
    tolerance_x2 = max(2, min(heights))
    row_y2 = rects[0][1] + rects[0][3]
    prev_cx2 = None
    for left, top, right, bottom in rects:
        cx2 = left + right
        cy2 = top + bottom
        if prev_cx2 is None:
            prev_cx2 = cx2
            continue
        if abs(cy2 - row_y2) <= tolerance_x2:
            if cx2 <= prev_cx2:
                return False
        else:
            if cy2 <= row_y2:
                return False
            row_y2 = cy2
        prev_cx2 = cx2
    return True


def screen(engine, image, mode, expected):
    output = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "11", "tsv"],
        encoding="utf-8", stderr=subprocess.DEVNULL, timeout=8,
    )
    image.with_name(image.stem + "-screen.tsv").write_text(output, encoding="utf-8")
    rows = {}
    for word in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word["level"] == "5" and tokens(word["text"]):
            key = tuple(word[field] for field in ("block_num", "par_num", "line_num"))
            rows.setdefault(key, []).append(word)
    lines = [tokens(" ".join(word["text"] for word in row)) for row in rows.values()]

    if mode == "status":
        # Punctuation such as the middle dot can be recognized inconsistently.
        wanted = "".join(tokens(expected))
        for start in range(len(lines)):
            observed = ""
            for line in lines[start:]:
                observed += "".join(line)
                if observed == wanted:
                    return
                if not wanted.startswith(observed):
                    break
        raise SystemExit(f"{image.name}: expected {expected!r}; OCR read {lines!r}")

    rects = []
    for label in BUTTONS if mode == "card" else (expected,):
        matches = [row for line, row in zip(lines, rows.values()) if line == tokens(label)]
        if len(matches) != 1:
            raise SystemExit(f"{image.name}: expected one {label!r} button; OCR read {lines!r}")
        left = min(int(word["left"]) for word in matches[0])
        right = max(int(word["left"]) + int(word["width"]) for word in matches[0])
        top = min(int(word["top"]) for word in matches[0])
        bottom = max(int(word["top"]) + int(word["height"]) for word in matches[0])
        rects.append((left, top, right, bottom))
    if mode == "button":
        left, top, right, bottom = rects[0]
        # Both drivers capture the card at 200%.
        print((left + right) // 4, (top + bottom) // 4)
    elif not button_order_ok(rects):
        raise SystemExit(f"{image.name}: unexpected tray button order")


def _node_label(node):
    name = (node.get("name") or "").strip()
    if name:
        return name
    return (node.get("text") or "").strip()


def _node_visible_rect(node):
    if node.get("showing") is False or node.get("offscreen") is True:
        return None
    bounds = node.get("bounds")
    if not isinstance(bounds, dict):
        return None
    x = int(bounds.get("x", 0))
    y = int(bounds.get("y", 0))
    w = int(bounds.get("w", 0))
    h = int(bounds.get("h", 0))
    if w <= 0 or h <= 0:
        return None
    return (x, y, x + w, y + h)


def _normalize_status(text):
    return " ".join((text or "").split())


def check_tree(nodes, mode, expected=None, source="accessibility tree"):
    """Verify tray card buttons, button centers, or status lines from AT-SPI/UIA nodes."""
    if mode == "status":
        wanted = _normalize_status(expected)
        seen = []
        for node in nodes:
            if node.get("role") not in STATUS_ROLES:
                continue
            if node.get("showing") is False or node.get("offscreen") is True:
                continue
            label = _normalize_status(_node_label(node))
            if label:
                seen.append(label)
            if label == wanted:
                return None
        raise SystemExit(f"{source}: expected status {expected!r}; observed {seen!r}")

    if mode not in ("card", "button"):
        raise SystemExit(f"Unknown tray tree mode {mode!r}")

    labels = BUTTONS if mode == "card" else (expected,)
    rects = []
    seen_buttons = [
        _node_label(node)
        for node in nodes
        if node.get("role") in BUTTON_ROLES and _node_label(node)
    ]
    for label in labels:
        matches = [
            rect
            for node in nodes
            if node.get("role") in BUTTON_ROLES and _node_label(node) == label
            for rect in (_node_visible_rect(node),)
            if rect is not None
        ]
        if len(matches) != 1:
            raise SystemExit(
                f"{source}: expected one visible {label!r} button; "
                f"found {len(matches)}; buttons={seen_buttons!r}"
            )
        rects.append(matches[0])

    if mode == "button":
        left, top, right, bottom = rects[0]
        return ((left + right) // 2, (top + bottom) // 2)
    if not button_order_ok(rects):
        raise SystemExit(f"{source}: unexpected tray button order {rects!r}")
    return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd")
    tree = sub.add_parser("tree")
    tree.add_argument("nodes", type=Path)
    tree.add_argument("mode", choices=["card", "status", "button"])
    tree.add_argument("expected", nargs="?")
    if len(__import__("sys").argv) > 1 and __import__("sys").argv[1] == "tree":
        args = parser.parse_args()
        data = json.loads(args.nodes.read_text(encoding="utf-8-sig"))
        result = check_tree(data, args.mode, args.expected, source=args.nodes.name)
        if result is not None:
            print(result[0], result[1])
    else:
        legacy = argparse.ArgumentParser(description=__doc__)
        legacy.add_argument("engine")
        legacy.add_argument("image", type=Path)
        legacy.add_argument("mode", choices=["card", "status", "button"])
        legacy.add_argument("expected", nargs="?")
        args = legacy.parse_args()
        screen(args.engine, args.image, args.mode, args.expected)
