"""Common trace assertions and report format for the desktop tour runners."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(os.environ["RESULTS"])
FILES = ("open", "open-many", "folders", "mixed", "save", "overwrite", "cancel")
NOTIFICATIONS = ("simple-post", "actions-post", "replace", "dismiss", "away", "in-front")
ACTIVATIONS = ("simple-activation", "actions-activation")
POSTS = {
    "simple": ("hello", 1, "Hello", "From the notification tour"),
    "actions": ("message", 3, "New message", "Reply, or mark it read"),
    "replace": ("counter", 3, "Counter", "Count 1", "Count 2", "Count 3"),
    "dismiss": ("dismissable", 1, "Dismissable", "Dismiss me from the tour"),
    "away": ("away", 1, "While you were away", "Posted from the tour"),
}
OPEN_FLAGS = {
    "open": (True, False, False),
    "open-many": (True, False, True),
    "folders": (False, True, True),
    "mixed": (True, True, True),
    "cancel": (True, False, False),
}


def trace_lines(path):
    """Yield line number, group start, and event for complete JSONL records."""
    if not path.is_file():
        return
    groups = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue  # The writer can still be appending the last record.
        if row["kind"] == "group-start":
            groups[row["id"]] = (number, row)
            yield number, (number, row), None
        elif row["kind"] == "line" and row["group"] in groups:
            yield number, groups[row["group"]], row


def pairs(items):
    return dict(item.split("=", 1) for item in items)


def check_trace(args):
    path = Path(args.directory) / "home/logs/lifecycle.jsonl"
    deadline = time.monotonic() + args.timeout
    wanted_group = pairs(args.field)
    wanted_line = pairs(args.event_field)
    expected_paths = {os.path.normcase(p) for p in args.path}
    while True:
        matches = []
        nearby = []
        for number, (start, group), line in trace_lines(path):
            if group["name"] != args.group:
                continue
            if any(str(group["fields"].get(k)) != v for k, v in wanted_group.items()):
                continue
            if args.message is None:
                if line is None:
                    matches.append((start, number))
                continue
            if line is None:
                continue
            nearby.append((number, line["level"], line["message"], line["fields"]))
            if args.message not in line["message"] or line["level"] != args.level:
                continue
            fields = line["fields"]
            if any(str(fields.get(k)) != v for k, v in wanted_line.items()):
                continue
            if expected_paths:
                actual = {os.path.normcase(p) for p in json.loads(fields["paths"])}
                if actual != expected_paths or fields["count"] != len(expected_paths):
                    continue
            matches.append((start, number))
        if len(matches) >= args.minimum:
            locations = ", ".join(f"{start}/{line}" for start, line in matches)
            print(f"home/logs/lifecycle.jsonl lines {locations}: {args.group} "
                  f"{wanted_group} {args.level} {args.message or 'group start'}")
            return
        if time.monotonic() >= deadline:
            raise SystemExit(f"Expected {args.minimum} {args.group} {wanted_group} "
                             f"{args.level} {args.message}; found {len(matches)}. "
                             f"Observed trace events: {nearby[-8:]}")
        time.sleep(0.2)


def ocr(args):
    # GPUI tour labels use anonymous text elements. Read the rendered card.
    output = subprocess.check_output(
        [args.engine, args.image, "stdout", "--psm", "11"], encoding="utf-8",
        stderr=subprocess.DEVNULL, timeout=10,
    )
    image = Path(args.image)
    image.with_suffix(".txt").write_text(output, encoding="utf-8")
    lines = [" ".join(line.casefold().split()) for line in output.splitlines()]

    def normalize_path(text):
        # OCR can insert spaces within a path or confuse slash direction.
        return "".join(text.casefold().split()).replace("\\", "/")

    missing = []
    for expected in args.text:
        if Path(expected).is_absolute():
            match = next((n for n, line in enumerate(lines)
                          if normalize_path(expected) == normalize_path(line)), None)
        else:
            match = next((n for n, line in enumerate(lines) if expected.casefold() == line), None)
        if match is None:
            missing.append(expected)
        else:
            lines.pop(match)
    if missing:
        raise SystemExit(f"{image.name} OCR: missing {missing}; observed {output.strip()!r}")
    print(f"{image.name} / {image.with_suffix('.txt').name}: OCR found {args.text}")


def add_result(name, status, detail, evidence=None):
    return {"case": name, "status": status, "detail": detail, "evidence": evidence or []}


def read_case(name):
    directory = ROOT / name
    try:
        status, detail = (directory / "result.txt").read_text(encoding="utf-8-sig").split("\n", 1)
    except (OSError, ValueError):
        status, detail = "BLOCKED", "No case result was written. See setup and build logs."
    evidence = sorted(
        f.relative_to(ROOT).as_posix() for f in directory.rglob("*")
        if f.is_file() and (f.name in {"checks.txt", "yard.log", "yard.log.old", "dbus.log",
                                     "lifecycle.jsonl", "stdout.log", "stderr.log", "portal.log",
                                     "portal-interfaces.txt"}
                            or f.suffix in {".png", ".xml"} or f.name.endswith("-uia.csv")
                            or (f.suffix == ".txt" and f.with_suffix(".png").is_file()))
    )
    if status.strip() == "BLOCKED" and detail.startswith("Toast preflight:"):
        evidence.append("toast-probe/checks.txt")
        if (ROOT / "toast-probe/probe-banner-center.png").is_file():
            evidence.append("toast-probe/probe-banner-center.png")
    return add_result(name, status.strip(), detail.strip(), evidence)


def notification_expectation(name):
    tour = name.removesuffix("-activation").removesuffix("-post")
    tag, count, *_ = POSTS[tour]
    return tag, 1 if name == "actions-post" else count


def trace_check(names, feature):
    evidence, missing, blocked = [], [], []
    for name in names:
        path = ROOT / name / "home/logs/lifecycle.jsonl"
        if feature == "file-dialog":
            extension = "file_dialog_tour"
            fields = {"kind": "save" if name in {"save", "overwrite"} else "open"}
            if name in OPEN_FLAGS:
                fields.update(zip(("files", "directories", "multiple"), OPEN_FLAGS[name]))
            expected = {("file-dialog", "DEBUG", "shown", ""): 1}
            if name == "cancel":
                expected[("file-dialog", "INFO", "cancelled", "")] = 1
            else:
                expected[("file-dialog", "DEBUG", "chosen", "")] = 1
        else:
            extension = "notification_tour"
            tag, count = notification_expectation(name)
            fields = {"tag": tag}
            expected = {("notification", "DEBUG", "posted", ""): count}
            if name == "simple-activation":
                expected[("notification-response", "DEBUG", "handled", "")] = 1
            if name == "actions-activation":
                for action in ("reply", "read", ""):
                    expected[("notification-response", "DEBUG", "handled", action)] = 1
        found = {key: [] for key in expected}
        for number, (start, group), line in trace_lines(path):
            data = group["fields"]
            if data.get("extension") != extension or any(data.get(k) != v for k, v in fields.items()):
                continue
            if line is None:
                continue
            if group["name"] == "notification" and data.get("kind") != "show":
                continue
            key = (group["name"], line["level"], line["message"], data.get("action", ""))
            if key in found:
                found[key].append(f"{start}/{number}")
        case = read_case(name)
        for key, lines in found.items():
            if lines:
                evidence.append(f"{path.relative_to(ROOT).as_posix()} lines {', '.join(lines)}")
            if len(lines) != expected[key]:
                detail = f"{name} {key[2]} {key[3]}: {len(lines)}/{expected[key]}"
                if not path.is_file() or case["status"] == "BLOCKED":
                    evidence.extend(ref for ref in case["evidence"]
                                    if ref.startswith("toast-probe/") and ref not in evidence)
                    if case["status"] == "BLOCKED" and case["detail"] not in blocked:
                        blocked.append(case["detail"])
                    blocked.append(detail)
                else:
                    missing.append(detail)
    if not missing and not blocked:
        return add_result(f"{feature}-trace", "PASS", "All expected lifecycle groups and levels observed.", evidence)
    return add_result(f"{feature}-trace", "FAIL" if missing else "BLOCKED",
                      "Missing trace evidence: " + "; ".join(missing + blocked), evidence)


def privacy():
    logs, missing, leaks, covered, activation_coverage = [], [], [], [], []
    forbidden = {text for _, _, *messages in POSTS.values() for text in messages}
    for name in (*NOTIFICATIONS, *ACTIVATIONS):
        activation = name in ACTIVATIONS
        directory = ROOT / name / "home/logs"
        diagnostic = directory / "yard.log"
        if not diagnostic.is_file():
            if not activation or read_case(name)["status"] != "BLOCKED":
                missing.append(f"{name} yard.log")
            continue
        for path in sorted(directory.glob("yard.log*")):
            rel = path.relative_to(ROOT).as_posix()
            logs.append(rel)
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if any(text in line for text in forbidden):
                    leaks.append(f"{rel} line {number}")
        if name == "in-front":
            if read_case(name)["status"] == "PASS":
                covered.append(name)
            else:
                missing.append(f"{name} suppression")
            continue
        tag, count = notification_expectation(name)
        posts = sum(
            group["name"] == "notification" and group["fields"].get("tag") == tag
            and line is not None and line["message"] == "posted"
            for _, (_, group), line in trace_lines(directory / "lifecycle.jsonl")
        )
        if posts >= count and (not activation or read_case(name)["status"] == "PASS"):
            covered.append(name)
            if activation:
                activation_coverage.append(name)
        elif not activation or read_case(name)["status"] == "PASS":
            missing.append(f"{name} posted {posts}/{count}")
    coverage = "YARD_LOG=trace coverage: " + (", ".join(covered) or "none") + "."
    omitted = [name for name in ACTIVATIONS if name not in activation_coverage]
    if omitted:
        coverage += " Activation coverage unavailable for " + ", ".join(omitted) + "."
    if leaks:
        return add_result("yard.log-privacy", "FAIL", "Notification text found in " + ", ".join(leaks) + ". " + coverage, logs)
    if missing:
        return add_result("yard.log-privacy", "BLOCKED", "Missing coverage: " + ", ".join(missing) + ". " + coverage, logs)
    return add_result("yard.log-privacy", "PASS", "Posted titles and bodies absent from diagnostic logs. " + coverage, logs)


def render(os_name):
    ROOT.mkdir(parents=True, exist_ok=True)
    files = (*FILES, "no-portal") if os_name == "linux" else FILES
    probe = [read_case("toast-probe")] if os_name == "windows" else []
    results = [read_case(n) for n in files]
    results.append(trace_check(FILES, "file-dialog"))
    results.extend(probe)
    results.extend(read_case(n) for n in NOTIFICATIONS)
    results.append(trace_check(NOTIFICATIONS[:-1], "notification"))
    results.extend(read_case(n) for n in ACTIVATIONS)
    results.append(trace_check(ACTIVATIONS, "notification-activation"))
    results.append(privacy())
    image = "ubuntu-24.04" if os_name == "linux" else "windows-2025"
    commits = {key: os.environ[f"{key.upper()}_COMMIT"] for key in ("file", "notification")}
    run_url = "/".join((os.environ["GITHUB_SERVER_URL"], os.environ["GITHUB_REPOSITORY"],
                        "actions/runs", os.environ["GITHUB_RUN_ID"]))
    system_file = ROOT / "system.txt"
    system = system_file.read_text(encoding="utf-8-sig").strip() if system_file.is_file() else "Desktop setup unavailable"
    setup_evidence = sorted(f.name for f in ROOT.glob("*.log"))
    harness_ref = os.getenv("GITHUB_REF", "unavailable")
    harness_sha = os.getenv("GITHUB_SHA", "unavailable")
    blocked_count = sum(result["status"] == "BLOCKED" for result in results)
    (ROOT / "results.json").write_text(json.dumps({
        "os": os_name, "runner_image": image, "image_version": os.getenv("ImageVersion"),
        "system": system, "commits": commits, "run_url": run_url, "results": results,
        "setup_evidence": setup_evidence,
        "harness_ref": harness_ref, "harness_sha": harness_sha, "blocked_count": blocked_count,
    }, indent=2) + "\n", encoding="utf-8")
    version = os.getenv("ImageVersion") or "unavailable"
    lines = [
        f"## YARD desktop tours on {image}", "",
        f"Runner image version {version}. {system}", "",
        f"File dialogs commit `{commits['file']}` and notifications commit `{commits['notification']}`.",
        f"Harness `{harness_ref}` at `{harness_sha}`.",
        f"**{blocked_count} BLOCKED** of {len(results)} checks.",
        "Issue cases simple and actions each have a post row and an activation row.",
        "", f"[Workflow run and results-{os_name} artifact]({run_url})", "",
        "| Case | Result | Observation and evidence |", "| --- | --- | --- |",
    ]
    for result in results:
        details = " ".join(result["detail"].split())
        if len(details) > 800:
            details = details[:800] + "… See results.json for the full observation."
        details = details.replace("|", r"\|").replace("<", "&lt;")
        if result["status"] == "BLOCKED":
            message = f"{result['case']}: {result['detail']}".replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(f"::warning::{message}")
        references = result["evidence"]
        # Detailed evidence stays in results.json and the artifact. Keep issue comments small.
        evidence = ", ".join(f"`{p}`" for p in references[:4]) or "Evidence: none"
        if len(references) > 4:
            evidence += f" and {len(references) - 4} more in results.json"
        lines.append(f"| {result['case']} | {result['status']} | {details} {evidence} |")
    markdown = "\n".join(lines) + "\n"
    (ROOT / "results.md").write_text(markdown, encoding="utf-8")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(markdown)


parser = argparse.ArgumentParser()
commands = parser.add_subparsers(dest="command", required=True)
trace = commands.add_parser("trace")
trace.add_argument("directory")
trace.add_argument("group")
trace.add_argument("--message")
trace.add_argument("--level", default="DEBUG")
trace.add_argument("--minimum", type=int, default=1)
trace.add_argument("--timeout", type=int, default=15)
trace.add_argument("--field", action="append", default=[])
trace.add_argument("--event-field", action="append", default=[])
trace.add_argument("--path", action="append", default=[])
recognize = commands.add_parser("ocr")
recognize.add_argument("engine")
recognize.add_argument("image")
recognize.add_argument("text", nargs="+")
report = commands.add_parser("render")
report.add_argument("os", choices=["linux", "windows"])
commands.add_parser("verify")
arguments = parser.parse_args()
if arguments.command == "trace":
    check_trace(arguments)
elif arguments.command == "ocr":
    ocr(arguments)
elif arguments.command == "render":
    render(arguments.os)
else:
    data = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
    raise SystemExit(any(case["status"] == "FAIL" for case in data["results"]))
