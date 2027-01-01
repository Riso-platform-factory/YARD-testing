"""Locate tray card buttons and verify rendered status and counter text."""

import argparse
import csv
import io
from pathlib import Path
import re
import subprocess

BUTTONS = ("Show tray", "Change menu", "Remove tray", "Invalid icon")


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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine")
    parser.add_argument("image", type=Path)
    parser.add_argument("mode", choices=["card", "status", "button"])
    parser.add_argument("expected", nargs="?")
    args = parser.parse_args()
    screen(args.engine, args.image, args.mode, args.expected)
