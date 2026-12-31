"""Read the rendered autostart card and check the Linux desktop entry."""

import argparse
import csv
import io
import json
import os
from pathlib import Path
import re
import subprocess

BUTTONS = ("Enable", "Disable", "Refresh")


def words(text):
    return re.findall(r"[a-z0-9]+", text.casefold())


def screen(engine, image, mode, expected):
    output = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "11", "tsv"],
        encoding="utf-8", stderr=subprocess.DEVNULL, timeout=8,
    )
    image.with_name(image.stem + "-screen.tsv").write_text(output, encoding="utf-8")
    rows = {}
    for word in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        if word["level"] == "5" and words(word["text"]):
            key = tuple(word[field] for field in ("block_num", "par_num", "line_num"))
            rows.setdefault(key, []).append(word)
    lines = [words(" ".join(word["text"] for word in row)) for row in rows.values()]
    if mode == "status":
        if expected == "PathMismatch":
            text = " ".join(word for line in lines for word in line)
            if re.search(r"\bpath\s*mismatch click enable to use this copy at login\b", text):
                return
            raise SystemExit(f"{image.name}: expected PathMismatch and repair instruction; OCR read {lines!r}")
        status = r"needs\s*approval" if expected == "NeedsApproval" else re.escape(expected.casefold())
        pattern = re.compile(r"^launch at login " + status + r"\b")
        # The refusal card can show an explanation after the status. OCR
        # can put the prefix and status on separate lines.
        for index, line in enumerate(lines):
            next_line = lines[index + 1] if index + 1 < len(lines) else []
            if pattern.match(" ".join(line + next_line)):
                return
        raise SystemExit(f"{image.name}: expected {expected}; OCR read {lines!r}")
    for label in BUTTONS if mode == "card" else (expected,):
        matches = [row for line, row in zip(lines, rows.values()) if line == words(label)]
        if len(matches) != 1:
            raise SystemExit(f"{image.name}: expected one {label} button; OCR read {lines!r}")
        if mode == "button":
            row = matches[0]
            left = min(int(word["left"]) for word in row)
            top = min(int(word["top"]) for word in row)
            right = max(int(word["left"]) + int(word["width"]) for word in row)
            bottom = max(int(word["top"]) + int(word["height"]) for word in row)
            # Both drivers capture at 200%.
            print((left + right) // 4, (top + bottom) // 4)


def desktop_value(value):
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")


def desktop(mode, path, executable):
    metadata = Path(os.environ["RESULTS"]) / "autostart-product.json"
    name = json.loads(metadata.read_text(encoding="utf-8"))["name"]
    name = (r"\s" * (len(name) - len(name.lstrip(" "))) + desktop_value(name.strip(" "))
            + r"\s" * (len(name) - len(name.rstrip(" "))))
    command = executable.replace("%", "%%")
    command = re.sub(r'[\\\x22\x60$]', lambda match: "\\" + match[0], command)
    expected = ["[Desktop Entry]", "Type=Application", f"Name={name}",
                f'Exec="{desktop_value(command)}"', "X-GNOME-Autostart-enabled=true"]
    if mode == "fixture":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join([*expected, "Hidden=true", ""]), encoding="utf-8")
    subprocess.run(["desktop-file-validate", str(path)], check=True)
    actual = path.read_text(encoding="utf-8").splitlines()
    for line in expected:
        if line not in actual:
            raise SystemExit(f"Desktop entry mismatch: missing {line!r}; observed {actual!r}")
    print("desktop-file-validate accepted the entry and its quoted executable path matches.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    capture = commands.add_parser("screen")
    capture.add_argument("engine")
    capture.add_argument("image", type=Path)
    capture.add_argument("mode", choices=["card", "status", "button"])
    capture.add_argument("expected", nargs="?")
    entry = commands.add_parser("desktop")
    entry.add_argument("mode", choices=["check", "fixture"])
    entry.add_argument("path", type=Path)
    entry.add_argument("executable")
    args = parser.parse_args()
    if args.command == "screen":
        screen(args.engine, args.image, args.mode, args.expected)
    else:
        desktop(args.mode, args.path, args.executable)


if __name__ == "__main__":
    main()
