"""Common trace assertions and report format for the desktop tour runners."""

import argparse
import csv
from collections import Counter, defaultdict
from functools import lru_cache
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


def notification_box(args):
    def tokens(text):
        return re.findall(r"[\w]+", text.casefold())

    def box(words):
        left = min(int(word["left"]) for word in words)
        top = min(int(word["top"]) for word in words)
        right = max(int(word["left"]) + int(word["width"]) for word in words)
        bottom = max(int(word["top"]) + int(word["height"]) for word in words)
        return left, top, right, bottom

    with open(args.tsv, encoding="utf-8-sig", newline="") as source:
        groups = defaultdict(list)
        # Tesseract writes literal quotes in OCR text, including stray opening quotes.
        for row in csv.DictReader(source, delimiter="\t", quoting=csv.QUOTE_NONE):
            if row["level"] == "5" and row["text"].strip():
                key = tuple(row[field] for field in ("page_num", "block_num", "par_num", "line_num"))
                groups[key].append(row)
    lines = list(groups.values())
    observed = [" ".join(word["text"] for word in line) for line in lines]

    def matches(text):
        expected = tokens(text)
        for line in lines:
            normalized = [(token, word) for word in line for token in tokens(word["text"])]
            for start in range(len(normalized) - len(expected) + 1):
                window = normalized[start:start + len(expected)]
                if [token for token, _ in window] == expected:
                    yield box([word for _, word in window])

    point = None
    if args.target == "header":
        headings = list(matches("Notifications"))
        if headings:
            left, top, right, bottom = min(headings, key=lambda heading: heading[1])
            point = ((left + right) // 2, (top + bottom) // 2)
        print(json.dumps({"point": point, "observed": observed}))
        return
    if list(matches("Notifications")):
        for title in matches(args.title):
            for body in matches(args.body):
                if not (0 < body[1] - title[1] <= 65 and abs(body[0] - title[0]) <= 45):
                    continue
                if args.target == "expand":
                    # The collapsed card's chevron is just past its timestamp.
                    for line in lines:
                        stamp = " ".join(word["text"] for word in line)
                        # OCR sometimes reads “11:24 AM” as “124M”.
                        timestamp = re.match(r"^[\d :]{2,8}[AP]?M\b", stamp, re.I)
                        if not timestamp:
                            continue
                        left, top, right, bottom = box(line[:len(timestamp[0].split())])
                        if 0 < title[1] - top <= 60 and abs(left - title[0]) <= 30:
                            chevron = next((word for word in line if re.fullmatch(r"[vV⌄∨]+", word["text"])), None)
                            if chevron:
                                x1, y1, x2, y2 = box([chevron])
                                point = ((x1 + x2) // 2, (y1 + y2) // 2)
                            else:
                                point = (right + max(12, bottom - top + 4), (top + bottom) // 2)
                            break
                else:
                    target = body if args.target == "body" else next(
                        (candidate for candidate in matches(args.target)
                         if 0 < candidate[1] - body[1] <= 140), None)
                    if target:
                        point = ((target[0] + target[2]) // 2, (target[1] + target[3]) // 2)
                if point:
                    break
            if point:
                break
    print(json.dumps({"point": point, "observed": observed}))


def add_result(name, status, detail, evidence=None):
    return {"case": name, "status": status, "detail": detail, "evidence": evidence or []}


def diagnostic_check(name, os_name):
    directory = ROOT / name
    logs = directory / "home/logs"
    paths = [logs / filename for filename in ("yard.log.old", "yard.log")
             if (logs / filename).is_file()]
    unexpected = []
    known = {"YARD#1": 0, "YARD#2": 0}
    environment = 0
    platform_restarts = 0
    checks = directory / "checks.txt"
    events = checks.read_text(encoding="utf-8-sig", errors="replace") if checks.is_file() else ""
    # Also recognize per-case toggles from older runner artifacts.
    toggled_dnd = ("Do not disturb toggle applied in this case." in events
                   or ("Do not disturb toggle click at " in events and "Do not disturb verified off" in events))
    probe_toggled = False
    if os_name == "windows" and name in (*NOTIFICATIONS, *ACTIVATIONS):
        probe_checks = ROOT / "toast-probe/checks.txt"
        if probe_checks.is_file():
            probe_events = probe_checks.read_text(encoding="utf-8-sig", errors="replace")
            probe_toggled = "Do not disturb toggle applied in preflight." in probe_events
    post_seen = False
    closing = False
    post_messages = Counter()
    close_messages = Counter()
    for _, (_, group), line in trace_lines(logs / "lifecycle.jsonl"):
        if group["name"] == "notification" and group["fields"].get("kind") == "show":
            post_seen = True
        if group["name"] in {"window-close", "app-shutdown"}:
            closing = True
        if line and line["level"] == "ERROR":
            message = line["message"]
            target = line["target"]
            if (post_seen and target == "gpui::window"
                    and "RefCell already borrowed" in message and "mutable App borrow" in message):
                post_messages[message] += 1
            if closing and (
                (target == "gpui::window"
                 and re.fullmatch(r"handling active status change for window .+: window not found", message))
                or (target == "gpui_windows::platform" and message == "Invalid window handle. (0x80070578)")
            ):
                close_messages[message] += 1

    for path in paths:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            match = re.match(r"^\S+\s+ERROR\s+\[([^]]+)\]\s+(.*)$", line)
            if not match:
                continue
            target, message = match.groups()
            if (os_name == "linux" and name == "no-portal"
                    and target == "yard_shell::dev::file_dialog"
                    and message == "could not show file dialog: Couldn't open file picker due to missing xdg-desktop-portal implementation."):
                continue
            if (os_name == "linux" and target == "gpui_linux::linux::x11::client"
                    and message == "Found no xinput mouse pointers."):
                environment += 1
                continue
            if os_name == "windows":
                if ("gpui_windows/src/platform.rs:" in target and (toggled_dnd or probe_toggled)
                        and message == "The notification platform is unavailable. (0x803E0105)"):
                    platform_restarts += 1
                    continue
                if "gpui/src/window.rs:" in target and post_messages[message]:
                    post_messages[message] -= 1
                    known["YARD#1"] += 1
                    continue
                close_source = (target.endswith("gpui_windows/src/platform.rs:480")
                                if message == "Invalid window handle. (0x80070578)"
                                else "gpui/src/window.rs:" in target)
                if close_source and close_messages[message]:
                    close_messages[message] -= 1
                    known["YARD#2"] += 1
                    continue
            unexpected.append(f"{path.name}: {line}")
    parts = []
    if platform_restarts:
        toggle_context = "in this case" if toggled_dnd else "in preflight"
        parts.append(f"BLOCKED: runner notification platform unavailable (0x803E0105) after a Do not disturb toggle "
                     f"{toggle_context} ({platform_restarts} ERROR line(s)).")
    for issue, context in (("YARD#1", "during posting"), ("YARD#2", "at close")):
        if known[issue]:
            count = known[issue]
            prefix = "Also observed known" if platform_restarts else "FAIL: known"
            parts.append(f"{prefix} {issue} ({count} {'line' if count == 1 else 'lines'} {context}).")
    if unexpected:
        parts.append(f"FAIL: {len(unexpected)} unexpected yard.log ERROR line(s). First entries:\n"
                     + "\n".join(unexpected[:3]))
    if not paths:
        parts.append("No YARD diagnostic log available.")
    elif not any(known.values()) and not unexpected and not platform_restarts:
        parts.append("No failing yard.log ERROR lines.")
    if paths and os_name == "windows":
        parts.append(f"YARD#1: {known['YARD#1']} matching GPUI RefCell ERROR line(s).")
    return " ".join(parts), bool(any(known.values()) or unexpected), environment, platform_restarts


@lru_cache(maxsize=None)
def read_case(name, os_name):
    directory = ROOT / name
    try:
        status, detail = (directory / "result.txt").read_text(encoding="utf-8-sig").split("\n", 1)
    except (OSError, ValueError):
        status, detail = "BLOCKED", "No case result was written. See setup and build logs."
    interaction_status = status.strip()
    environment = 0
    platform_restarts = 0
    has_log = (directory / "home/logs/yard.log").is_file()
    if name != "toast-probe" and ((directory / "result.txt").is_file() or has_log):
        diagnostic, diagnostic_failed, environment, platform_restarts = diagnostic_check(name, os_name)
        (directory / "diagnostic-check.txt").write_text(diagnostic + "\n", encoding="utf-8")
        if platform_restarts or diagnostic_failed or (status.strip() == "PASS" and not has_log):
            status = "BLOCKED" if platform_restarts else "FAIL"
            verdict = {"PASS": "passed", "FAIL": "failed", "BLOCKED": "blocked"}[interaction_status]
            detail = f"Behaviour {verdict}. {diagnostic}\nCase observation: {detail.strip()}"
        elif os_name == "windows":
            detail = detail.strip() + " " + diagnostic
    evidence = sorted(
        f.relative_to(ROOT).as_posix() for f in directory.rglob("*")
        if f.is_file() and (f.name in {"checks.txt", "yard.log", "yard.log.old", "dbus.log",
                                     "lifecycle.jsonl", "stdout.log", "stderr.log", "portal.log",
                                     "portal-interfaces.txt", "diagnostic-check.txt"}
                            or f.suffix in {".png", ".xml"} or f.name.endswith("-uia.csv")
                            or f.name.endswith("-panel.tsv")
                            or (f.suffix == ".txt" and f.with_suffix(".png").is_file()))
    )
    if platform_restarts and (ROOT / "toast-probe/checks.txt").is_file():
        evidence.append("toast-probe/checks.txt")
    result = add_result(name, status.strip(), detail.strip(), evidence)
    result["interaction_status"] = interaction_status
    result["environment_error_count"] = environment
    result["platform_restart_count"] = platform_restarts
    return result


def notification_expectation(name):
    tour = name.removesuffix("-activation").removesuffix("-post")
    tag, count, *_ = POSTS[tour]
    return tag, 1 if name == "actions-post" else count


def trace_check(names, feature, os_name):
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
        case = read_case(name, os_name)
        for key, lines in found.items():
            if lines:
                evidence.append(f"{path.relative_to(ROOT).as_posix()} lines {', '.join(lines)}")
            if len(lines) != expected[key]:
                detail = f"{name} {key[2]} {key[3]}: {len(lines)}/{expected[key]}"
                if not path.is_file() or case["interaction_status"] == "BLOCKED" or case["platform_restart_count"]:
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


def privacy(os_name):
    logs, missing, leaks, covered, activation_coverage = [], [], [], [], []
    forbidden = {text for _, _, *messages in POSTS.values() for text in messages}
    for name in (*NOTIFICATIONS, *ACTIVATIONS):
        activation = name in ACTIVATIONS
        directory = ROOT / name / "home/logs"
        diagnostic = directory / "yard.log"
        if not diagnostic.is_file():
            if not activation or read_case(name, os_name)["interaction_status"] != "BLOCKED":
                missing.append(f"{name} yard.log")
            continue
        for path in sorted(directory.glob("yard.log*")):
            rel = path.relative_to(ROOT).as_posix()
            logs.append(rel)
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if any(text in line for text in forbidden):
                    leaks.append(f"{rel} line {number}")
        if name == "in-front":
            if read_case(name, os_name)["interaction_status"] == "PASS":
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
        if posts >= count and (not activation or read_case(name, os_name)["interaction_status"] == "PASS"):
            covered.append(name)
            if activation:
                activation_coverage.append(name)
        elif not activation or read_case(name, os_name)["interaction_status"] == "PASS":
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
    probe = [read_case("toast-probe", os_name)] if os_name == "windows" else []
    results = [read_case(n, os_name) for n in files]
    results.append(trace_check(FILES, "file-dialog", os_name))
    results.extend(probe)
    results.extend(read_case(n, os_name) for n in NOTIFICATIONS)
    results.append(trace_check(NOTIFICATIONS[:-1], "notification", os_name))
    results.extend(read_case(n, os_name) for n in ACTIVATIONS)
    results.append(trace_check(ACTIVATIONS, "notification-activation", os_name))
    results.append(privacy(os_name))
    image = "ubuntu-24.04" if os_name == "linux" else "windows-2025"
    commits = {key: os.environ[f"{key.upper()}_COMMIT"] for key in ("file", "notification")}
    run_url = "/".join((os.environ["GITHUB_SERVER_URL"], os.environ["GITHUB_REPOSITORY"],
                        "actions/runs", os.environ["GITHUB_RUN_ID"]))
    system_file = ROOT / "system.txt"
    system = system_file.read_text(encoding="utf-8-sig").strip() if system_file.is_file() else "Desktop setup unavailable"
    setup_evidence = sorted(f.name for f in ROOT.glob("*.log"))
    harness_ref = os.getenv("GITHUB_REF", "unavailable")
    harness_sha = os.getenv("GITHUB_SHA", "unavailable")
    environment_count = sum(result.get("environment_error_count", 0) for result in results)
    platform_restart_count = sum(result.get("platform_restart_count", 0) for result in results)
    blocked_count = sum(result["status"] == "BLOCKED" for result in results)
    (ROOT / "results.json").write_text(json.dumps({
        "os": os_name, "runner_image": image, "image_version": os.getenv("ImageVersion"),
        "system": system, "commits": commits, "run_url": run_url, "results": results,
        "setup_evidence": setup_evidence,
        "harness_ref": harness_ref, "harness_sha": harness_sha, "blocked_count": blocked_count,
        "environment_error_count": environment_count,
        "platform_restart_count": platform_restart_count,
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
    ]
    if environment_count:
        lines.extend([
            f"**Environment** — {environment_count} `Found no xinput mouse pointers` line(s). "
            "The dummy X server has no pointer device.", "",
        ])
    if platform_restart_count:
        lines.extend([
            f"**Environment** — {platform_restart_count} notification-platform 0x803E0105 ERROR line(s) "
            "after a Do not disturb toggle.", "",
        ])
    lines.extend(["| Case | Result | Observation and evidence |", "| --- | --- | --- |"])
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
locate = commands.add_parser("notification-box")
locate.add_argument("tsv")
locate.add_argument("title")
locate.add_argument("body")
locate.add_argument("target")
report = commands.add_parser("render")
report.add_argument("os", choices=["linux", "windows"])
commands.add_parser("verify")
arguments = parser.parse_args()
if arguments.command == "trace":
    check_trace(arguments)
elif arguments.command == "ocr":
    ocr(arguments)
elif arguments.command == "notification-box":
    notification_box(arguments)
elif arguments.command == "render":
    render(arguments.os)
else:
    data = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
    raise SystemExit(any(case["status"] == "FAIL" for case in data["results"]))
