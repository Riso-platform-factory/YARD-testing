"""Read the rendered secrets card and verify OS credential-store evidence."""

import argparse
import csv
import io
from pathlib import Path
import re
import subprocess

BUTTONS = ("Start clean", "Set", "Get", "Overwrite", "Delete", "Set 2561 bytes", "Set invalid key")
APPLICATION = "vn.risotech.yard"
ENTRY = "secrets_tour/tour-key"


def tokens(text):
    return re.findall(r"[a-z0-9]+", text.casefold())


def screen(engine, image, mode, expected=None):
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

    def text(words):
        return " ".join(word["text"] for word in words)

    if mode == "status":
        # Sparse OCR can split one status across multiple lines or blocks.
        wanted = "".join(tokens(expected))
        lines = ["".join(tokens(text(row))) for row in rows.values()]
        for start in range(len(lines)):
            observed = ""
            for line in lines[start:]:
                observed += line
                if observed == wanted:
                    return
                if not wanted.startswith(observed):
                    break
        raise SystemExit(f"{image.name}: expected result {expected!r}")
    if any(tokens(text(row)) == tokens("Deleting any existing tour entry")
           for row in rows.values()):
        raise SystemExit(f"{image.name}: startup cleanup is still pending")

    positions = {}
    for label in BUTTONS:
        matches = [row for row in rows.values() if tokens(text(row)) == tokens(label)]
        if len(matches) != 1:
            raise SystemExit(f"{image.name}: expected one visible {label!r} button")
        words = matches[0]
        left = int(words[0]["left"])
        right = int(words[-1]["left"]) + int(words[-1]["width"])
        top = int(words[0]["top"])
        height = int(words[0]["height"])
        # Both desktop drivers capture at 200%.
        positions[label] = ((left + right) // 4, (2 * top + height) // 4)
    heights = [y for _, y in positions.values()]
    if heights != sorted(set(heights)):
        raise SystemExit(f"{image.name}: unexpected button order")
    if mode == "button":
        print(*positions[expected])


def store(platform, allowed):
    if platform == "linux":
        command = ["secret-tool", "search", "--all", "application", APPLICATION]
    else:
        command = ["cmdkey", "/list"]
    result = subprocess.run(command, capture_output=True, timeout=8)
    if result.returncode or (platform == "linux" and b"secret-tool:" in result.stderr):
        raise SystemExit(f"{command[0]} store query failed (exit {result.returncode})")
    # Keep values and unrelated system credentials out of the evidence.
    output = result.stdout.decode("utf-8", errors="replace")
    if platform == "linux":
        entries = re.findall(r"(?m)^label = (.*)$", output)
        identified = sum(label.endswith(": " + ENTRY) for label in entries)
    else:
        entries = re.findall(
            rf"(?im){re.escape(APPLICATION)}/secrets_tour/[^\r\n]+", output
        )
        identified = sum(label.rstrip().casefold() == f"{APPLICATION}/{ENTRY}" for label in entries)
    count = len(entries)
    if count not in allowed or count != identified:
        raise SystemExit(f"{command[0]}: expected entry count {allowed}, found {count} "
                         f"with {identified} matching the tour target")
    print(f"{' '.join(command)}: {ENTRY} count = {identified}")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("screen")
    capture.add_argument("engine")
    capture.add_argument("image", type=Path)
    capture.add_argument("mode", choices=["card", "status", "button"])
    capture.add_argument("expected", nargs="?")
    query = commands.add_parser("store")
    query.add_argument("platform", choices=["linux", "windows"])
    query.add_argument("allowed", type=int, nargs="+")
    args = parser.parse_args()
    if args.command == "screen":
        screen(args.engine, args.image, args.mode, args.expected)
    else:
        store(args.platform, args.allowed)


if __name__ == "__main__":
    main()
