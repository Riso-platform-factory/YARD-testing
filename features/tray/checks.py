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

    positions = []
    for label in BUTTONS if mode == "card" else (expected,):
        matches = [row for line, row in zip(lines, rows.values()) if line == tokens(label)]
        if len(matches) != 1:
            raise SystemExit(f"{image.name}: expected one {label!r} button; OCR read {lines!r}")
        left = min(int(word["left"]) for word in matches[0])
        right = max(int(word["left"]) + int(word["width"]) for word in matches[0])
        top = min(int(word["top"]) for word in matches[0])
        bottom = max(int(word["top"]) + int(word["height"]) for word in matches[0])
        # Both drivers capture the card at 200%.
        positions.append(((left + right) // 4, (top + bottom) // 4))
    if mode == "button":
        print(*positions[0])
    elif [y for _, y in positions] != sorted({y for _, y in positions}):
        raise SystemExit(f"{image.name}: unexpected tray button order")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine")
    parser.add_argument("image", type=Path)
    parser.add_argument("mode", choices=["card", "status", "button"])
    parser.add_argument("expected", nargs="?")
    args = parser.parse_args()
    screen(args.engine, args.image, args.mode, args.expected)
