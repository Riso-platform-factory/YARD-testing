"""Assertions and artifact handling shared by the Linux and Windows tours."""

import argparse
from collections import defaultdict
import csv
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from results import trace_lines

MOVE = {"op": "move", "node": "toggle-note", "parent": "toggle-card", "slot": "body", "index": 0}
HIDE = {"op": "hide", "node": "toggle-aside"}
URL = "yard://toggle_tour/hello"


def require(condition, detail):
    if not condition:
        raise SystemExit(detail)
    print(detail, file=sys.stderr)


def saved(home, expected):
    data = home / "data"
    layout = json.loads((data / "layout.json").read_text(encoding="utf-8"))
    session = json.loads((data / "session.json").read_text(encoding="utf-8"))
    layer = session["windows"][0]["layers"]["yard.default"]
    for file, operations in (("layout.json", layout["operations"]), ("session.json", layer)):
        actual = operations
        require(actual == expected, f"{file} operations: {actual!r}, expected {expected!r}")


def verify(home, case):
    path = home / "logs/lifecycle.jsonl"
    records = list(trace_lines(path))

    def matches(name, group_fields, message, level, **fields):
        return [
            number
            for number, (_, group), line in records
            if group["name"] == name
            and all(group["fields"].get(k) == v for k, v in (group_fields or {}).items())
            and (
                line is None if message is None else
                line is not None and line["message"] == message and line["level"] == level
                and all(line["fields"].get(k) == v for k, v in fields.items())
            )
        ]

    def expect(name, group_fields=None, message=None, level=None, *, occurrences=1, **fields):
        found = matches(name, group_fields, message, level, **fields)
        require(len(found) == occurrences, f"{name} {group_fields or {}} {message or 'group start'} "
                f"{fields}: expected {occurrences}, found {len(found)} at trace lines {found}")

    raw_records = path.read_text(encoding="utf-8").splitlines()
    closed = bool(raw_records) and json.loads(raw_records[-1])["kind"] == "run-end"
    require(closed, "Lifecycle trace ended with a run-end record")
    expect("app-quit")
    disabled = {"layout-run2-off": "toggle_tour", "palette-off": "command_palette",
                "url-off": "toggle_tour"}.get(case)
    expect("extensions-load", {"off": int(disabled is not None)})
    if disabled:
        expect("extension-init", {"extension": disabled}, "turned off", "INFO")
    expect("toggle-tour-init", occurrences=int(disabled != "toggle_tour"))

    if case == "layout-run1":
        expect("toggle-tour-count", message="counted", level="DEBUG", count=1)
        expect("layout-op", {"op": "move", "node": "toggle-note"})
        saved(home, [MOVE])
    elif case == "layout-run2-off":
        expect("layout-restore", message="skipped", level="INFO", op="move", node="toggle-note")
        expect("layout-restore", message="restored", level="DEBUG", applied=0, skipped=1, kept=1)
        expect("toggle-tour-count", occurrences=0)
        expect("layout-op", {"op": "hide", "node": "toggle-aside"})
        saved(home, [MOVE, HIDE])
    elif case == "layout-run3-on":
        expect("layout-restore", message="restored", level="DEBUG", applied=2, skipped=0, kept=0)
        saved(home, [MOVE, HIDE])
    elif case in ("unknown-name", "invalid-value"):
        warning = {
            "unknown-name": 'unknown extension "toggle_toru" in the extensions setting',
            "invalid-value": 'extension "toggle_tour" in the extensions setting is not true or false',
        }[case]
        log = (home / "logs/yard.log").read_text(encoding="utf-8")
        found = re.findall(r"^\S+\s+WARN\s+\[[^]]+\]\s+" + re.escape(warning) + r"$", log, re.M)
        require(len(found) == 1, f"Expected one yard.log WARN {warning!r}, observed {len(found)}")
    elif case == "change-while-running":
        expect("extensions-setting-changed", {"names": '["toggle_tour"]'},
               "applies at the next start", "INFO")
        expect("extensions-setting-changed")
        expect("settings-reload", occurrences=2)
        expect("toggle-tour-count", message="counted", level="DEBUG", count=1)
    elif case == "palette-off":
        expect("modal-show", occurrences=0)
    elif case.startswith("url-"):
        expect("instance-request")
        if case == "url-on":
            expect("toggle-tour-url", message="updated the card URL", level="DEBUG")
            expect("url-open", {"scheme": "yard", "host": "toggle_tour"}, "handled", "DEBUG")
        else:
            expect("toggle-tour-url", occurrences=0)
            expect("url-open", {"scheme": "yard"}, "refused", "INFO", reason="no such extension")


def screen(engine, path, expected):
    output = subprocess.check_output([engine, str(path), "stdout", "--psm", "11", "tsv"],
                                     encoding="utf-8", stderr=subprocess.DEVNULL, timeout=10)
    path.with_name(path.stem + "-screen.tsv").write_text(output, encoding="utf-8")
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            key = tuple(row[field] for field in ("page_num", "block_num", "par_num", "line_num"))
            lines[key].append(row)

    points = []
    for label in expected:
        absent = label.startswith("!")
        label = label.removeprefix("!")
        # Ignore punctuation and inserted spaces inside the rendered URL.
        wanted = re.findall(r"\w+", label.casefold())
        boxes = []
        for line in lines.values():
            words = [(token, row) for row in line for token in re.findall(r"\w+", row["text"].casefold())]
            if label == URL:
                if re.sub(r"[^a-z0-9]", "", URL) in re.sub(r"[^a-z0-9]", "", "".join(w for w, _ in words)):
                    boxes.append(line)
                continue
            for start in range(len(words) - len(wanted) + 1):
                window = words[start:start + len(wanted)]
                if [token for token, _ in window] == wanted:
                    boxes.append([row for _, row in window])
        require(not boxes if absent else len(boxes) == 1,
                f"{path.name}: {label!r} {'absent' if absent else 'unique'}, matches {len(boxes)}")
        if not absent:
            left = min(int(row["left"]) for row in boxes[0])
            top = min(int(row["top"]) for row in boxes[0])
            right = max(int(row["left"]) + int(row["width"]) for row in boxes[0])
            bottom = max(int(row["top"]) + int(row["height"]) for row in boxes[0])
            # Both frame captures enlarge the window by 2.
            points.extend(((left + right) // 4, (top + bottom) // 4))
    print(*points)


def archive(home, destination):
    logs = home / "logs"
    if logs.is_dir():
        destination.mkdir(parents=True, exist_ok=True)
        logs.rename(destination / "logs")
    for relative in ("config/settings.json", "data/layout.json", "data/session.json"):
        source = home / relative
        if source.is_file():
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for command, args in {
        "settings": ("home", "content"),
        "verify": ("home", "case"),
        "archive": ("home", "destination"),
        "screen": ("engine", "image"),
    }.items():
        sub = commands.add_parser(command)
        for arg in args:
            sub.add_argument(arg, type=Path if arg in ("home", "destination", "image") else str)
        if command == "screen":
            sub.add_argument("expected", nargs="+")
    args = parser.parse_args()
    if args.command == "settings":
        path = args.home / "config/settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        pending = path.with_suffix(".tmp")
        settings = {
            "on": {},
            "off": {"extensions": {"toggle_tour": False}},
            "explicit-on": {"extensions": {"toggle_tour": True}},
            "unknown-name": {"extensions": {"toggle_toru": False}},
            "invalid-value": {"extensions": {"toggle_tour": "no"}},
            "palette-off": {"extensions": {"command_palette": False}},
        }
        pending.write_text(json.dumps(settings[args.content]) + "\n", encoding="utf-8")
        os.replace(pending, path)
    elif args.command == "verify":
        verify(args.home, args.case)
    elif args.command == "archive":
        archive(args.home, args.destination)
    else:
        screen(args.engine, args.image, args.expected)


if __name__ == "__main__":
    main()
