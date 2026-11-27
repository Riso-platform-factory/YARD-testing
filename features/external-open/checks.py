"""Read the rendered button/result pair and verify trace and Linux OS evidence."""

import csv
from collections import defaultdict
import ctypes
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from results import trace_lines

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))


def screen(engine, image, label, result=None):
    tsv = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "11", "tsv"],
        encoding="utf-8", stderr=subprocess.DEVNULL, timeout=10,
    )
    rows = defaultdict(list)
    for word in csv.DictReader(io.StringIO(tsv), delimiter="\t"):
        if word["text"]:
            rows[tuple(word[key] for key in ("block_num", "par_num", "line_num"))].append(word)

    def normalize(value):
        return " ".join(re.findall(r"[a-z0-9]+", value.casefold()))

    lines = []
    for words in rows.values():
        left, top = (min(int(word[key]) for word in words) for key in ("left", "top"))
        right = max(int(word["left"]) + int(word["width"]) for word in words)
        bottom = max(int(word["top"]) + int(word["height"]) for word in words)
        lines.append((top, left, right, bottom, " ".join(word["text"] for word in words)))
    lines.sort()
    image.with_suffix(".txt").write_text(
        "\n".join(line[-1] for line in lines) + "\n", encoding="utf-8",
    )
    matches = [line for line in lines if normalize(line[-1]) == normalize(label)]
    if len(matches) != 1:
        raise SystemExit(f"{image.name}: expected one visible {label!r}, found {len(matches)}")
    top, left, right, bottom, _ = matches[0]
    if result is None:
        print((left + right) // 4, (top + bottom) // 4)  # Screenshots are at 200%.
        return
    following = [line for line in lines if top < line[0] <= bottom + 55 and abs(line[1] - left) <= 55]
    # OCR can drop spaces within the result. The trace verifies the exact reason.
    observed = following[0][-1] if following else ""
    if "".join(observed.casefold().split()) != "".join(result.casefold().split()):
        raise SystemExit(f"{image.name}: expected {result!r} under {label!r}, observed {following[:1]}")
    print(f"{image.name}: {label}: {result}")


def expected_trace(row, link_created):
    group = {"extension": "external_open_tour", "kind": row["kind"]}
    if row["scheme"]:
        group["scheme"] = row["scheme"]
    if row["result"] == "opened":
        fields = {"host": "example.com"} if row["scheme"] == "https" else {}
        return group, "DEBUG", "handed off", fields
    reason = row["result"]
    if row["label"] == "Open link.txt" and not link_created:
        reason = "path not found"
    return group, "INFO", "refused", {"reason": reason}


def check_trace(home, case, count, link_created):
    expected = [expected_trace(row, link_created) for row in CASES[case][:count]]
    path = home / "logs/lifecycle.jsonl"
    deadline = time.monotonic() + 8
    while True:
        starts, events = [], []
        for number, (start, group), event in trace_lines(path):
            if group["name"] != "external-open":
                continue
            if event is None:
                starts.append(start)
            else:
                events.append((start, number, group["fields"], event))
        if len(events) >= count or time.monotonic() >= deadline:
            break
        time.sleep(0.1)
    observed = [(fields, event["level"], event["message"], event["fields"])
                for _, _, fields, event in events]
    if observed != expected or starts != [start for start, *_ in events]:
        raise SystemExit(f"Unexpected {case} trace through button {count}: {observed!r}")
    start, number, _, _ = events[-1]
    print(f"lifecycle.jsonl lines {start}/{number}: {expected[-1]}")


def link_status(home):
    for _, (_, group), event in trace_lines(home / "logs/lifecycle.jsonl"):
        if (group["name"] == "external-open-tour-init" and event
                and event["message"] == "created tour samples"):
            value = event["fields"].get("link_created")
            if type(value) is bool:
                print(str(value).lower())
                return
    raise SystemExit("No Boolean link_created in the tour initialization trace")


def linux_evidence(case, samples, opens, bus):
    arguments = opens.read_bytes()
    traffic = bus.read_text(encoding="utf-8")
    portal_calls = re.findall(
        r"^method call .*?interface=org\.freedesktop\.portal\.OpenURI; member=(\w+)\n"
        r"((?:^[ \t]+.*\n)*)", traffic, re.MULTILINE,
    )
    file_manager_calls = re.findall(
        r"^method call .*?interface=org\.freedesktop\.FileManager1; member=(\w+)\n"
        r"((?:^[ \t]+.*\n)*)", traffic, re.MULTILINE,
    )
    if case.startswith("refused-"):
        if not arguments and not portal_calls and not file_manager_calls:
            print("No xdg-open arguments, portal open calls or file-manager requests after the refusals.")
            return
        raise SystemExit("A refused action reached xdg-open, the OpenURI portal or the file manager")

    row = CASES[case][0]
    target = row["target"]
    if row["kind"] != "reveal":
        if row["kind"] == "open":
            target = str((samples / target).resolve(strict=True))
        if arguments == os.fsencode(target) + b"\0" and not portal_calls and not file_manager_calls:
            print(f"xdg-open received exactly {target!r}")
            return
        raise SystemExit(f"Expected only xdg-open {target!r}; observed {arguments!r} and {portal_calls!r}")

    item = samples / target
    directory = item if item.is_dir() else item.parent
    fallback = arguments == os.fsencode(directory) + b"\0"
    # dbus-monitor fstats the descriptor received in the method call. Its inode
    # is printed as a signed C int, even on a filesystem with 64-bit inodes.
    inode = ctypes.c_int(item.stat().st_ino).value
    portal = len(portal_calls) == 1 and portal_calls[0][0] == "OpenDirectory"
    matches_fd = portal and bool(re.search(rf"^\s+inode: {inode}$", portal_calls[0][1], re.MULTILINE))
    uri = item.resolve().as_uri()
    matches_uri = portal and any(member == "ShowItems" and f'string "{uri}"' in body
                                 for member, body in file_manager_calls)
    if fallback and (not portal_calls or portal):
        print(f"xdg-open fallback received exactly {str(directory)!r}.")
    elif (matches_fd or matches_uri) and not arguments:
        print(f"XDG OpenDirectory portal received {str(item)!r}.")
    else:
        raise SystemExit(f"Could not verify reveal of {str(item)!r}: xdg-open {arguments!r}; portal {portal_calls!r}")
    if matches_fd:
        print(f"dbus.log: OpenDirectory received a descriptor for {str(item)!r} (inode {inode}).")
    if matches_uri:
        print(f"dbus.log: FileManager1 ShowItems received {uri!r}.")


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "screen":
        screen(args[0], Path(args[1]), *args[2:])
    elif command == "case":
        for row in CASES[args[0]]:
            print(f"{row['label']}|{row['result']}")
    elif command == "trace":
        check_trace(Path(args[0]), args[1], int(args[2]), args[3] == "true")
    elif command == "link":
        link_status(Path(args[0]))
    elif command == "linux":
        linux_evidence(args[0], *map(Path, args[1:]))
    else:
        raise SystemExit(f"Unknown check {command!r}")
