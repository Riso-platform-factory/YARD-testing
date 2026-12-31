import argparse
import csv
from collections import Counter, defaultdict
from datetime import datetime
from functools import lru_cache
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import struct
import sys
import time
import zlib

SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from features import REPO, selected_features
from logs import diagnostic_paths, iter_lifecycle_lines, lifecycle_paths
from case_errors import CASE as JOB_FAILURE_CASE, JobFailureTrace, simulated_job_error, linux_client_shutdown

ROOT = Path(os.environ["RESULTS"])
DIAGNOSTICS = json.loads((REPO / "scripts/diagnostics.json").read_text(encoding="utf-8"))


def trace_lines(path):
    """Yield line number, group start, and event for complete JSONL records."""
    paths = lifecycle_paths(path)
    if not paths:
        return
    groups = {}
    number = 0
    for trace_path in paths:
        with trace_path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            for raw in stream:
                number += 1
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
    home = args.home or Path(args.directory) / "home"
    path = home / "logs/lifecycle.jsonl"
    deadline = time.monotonic() + args.timeout
    wanted_group = pairs(args.field)
    wanted_line = pairs(args.event_field)
    expected_paths = {os.path.normcase(p) for p in args.path}
    after_line = getattr(args, "after_line", 0)
    while True:
        matches = []
        nearby = []
        for number, (start, group), line in trace_lines(path):
            if number <= after_line:
                continue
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


OCR_TIMEOUT_EXIT = 75


def run_ocr(command):
    for attempt in range(2):
        try:
            return subprocess.check_output(command, encoding="utf-8",
                                           stderr=subprocess.DEVNULL, timeout=30)
        except subprocess.TimeoutExpired:
            if attempt == 1:
                print("OCR timed out after two 30-second attempts (runner infrastructure).",
                      file=sys.stderr)
                raise SystemExit(OCR_TIMEOUT_EXIT)


def crop_png_reader():
    # Reuse the runner's existing PNG decoder; no imaging package is needed on Windows.
    spec = importlib.util.spec_from_file_location('crop_pixels', REPO / 'features/text-area/checks.py')
    decoder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(decoder)
    return decoder.read_png


def write_crop_png(path, width, height, rows):
    def chunk(kind, payload):
        return (struct.pack('>I', len(payload)) + kind + payload
                + struct.pack('>I', zlib.crc32(kind + payload)))
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    raw = b''.join(b'\0' + bytes(row) for row in rows)
    Path(path).write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header)
                          + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


def prepare_placeholder_crop(image, padding=16, scale=2):
    """Add field-background margins, then scale pixels without changing text."""
    if image is None or padding < 1 or scale < 2 or not isinstance(scale, int):
        raise ValueError('Placeholder crop requires an image, positive padding and integer scale >= 2')
    image = Path(image)
    width, height, channels, rows = crop_png_reader()(image)
    if width < 1 or height < 1:
        raise ValueError('Placeholder crop has no usable pixels')
    pixels = []
    for row in rows:
        output = []
        for x in range(width):
            pixel = row[x * channels:(x + 1) * channels]
            rgb = tuple(pixel[:3]) if channels >= 3 else (pixel[0],) * 3
            alpha = pixel[-1] if channels in (2, 4) else 255
            output.append(tuple((value * alpha + 255 * (255 - alpha)) // 255 for value in rgb))
        pixels.append(output)
    edges = pixels[0] + pixels[-1] + [row[0] for row in pixels] + [row[-1] for row in pixels]
    background = Counter(edges).most_common(1)[0][0]
    full_width = width + 2 * padding
    border = bytes(background) * (full_width * scale)
    scaled = [border] * (padding * scale)
    for row in pixels:
        padded = [background] * padding + row + [background] * padding
        expanded = b''.join(bytes(pixel) * scale for pixel in padded)
        scaled.extend([expanded] * scale)
    scaled.extend([border] * (padding * scale))
    target = image.with_name(image.stem + '-ocr.png')
    write_crop_png(target, full_width * scale, (height + 2 * padding) * scale, scaled)
    return target


def ocr(args):
    # GPUI tour labels use anonymous text elements. Read the rendered card.
    focused_placeholder = getattr(args, 'focused_placeholder', False)
    image = Path(args.image)
    prepared = prepare_placeholder_crop(image) if focused_placeholder else image
    output = run_ocr([args.engine, str(prepared), "stdout", "--psm", "7" if focused_placeholder else "11"])
    if focused_placeholder:
        prepared.with_suffix('.txt').write_text(output, encoding='utf-8')
    image.with_suffix(".txt").write_text(output, encoding="utf-8")
    lines = [" ".join(line.casefold().split()) for line in output.splitlines()]
    if args.wrapped_phrase:
        lines = [" ".join(line for line in lines if line)]

    def normalize_path(text):
        # OCR can insert spaces within a path or confuse slash direction.
        return "".join(text.casefold().split()).replace("\\", "/")

    missing = []
    for expected in args.text:
        if focused_placeholder:
            # Used only on an empty focused field crop. Its caret can hide or
            # alter the first glyph; every remaining glyph must still be read.
            caption = ' '.join(expected.casefold().split())
            if len(caption) < 5:
                raise SystemExit('Focused placeholder needs at least five characters.')
            pattern = r'\S?' + re.escape(caption[1:])
            match = next((n for n, line in enumerate(lines) if re.fullmatch(pattern, line)), None)
        elif Path(expected).is_absolute():
            match = next((n for n, line in enumerate(lines)
                          if normalize_path(expected) == normalize_path(line)), None)
        elif args.phrase or args.wrapped_phrase:
            target = expected.casefold().rstrip(".")
            if "›" in target:
                target = re.sub(r"[›»>]+", ">", target)
                needle = r"(?<!\w)" + re.escape(target) + r"(?!\w)"
                match = next((n for n, line in enumerate(lines)
                              if re.search(needle, re.sub(r"[›»>]+", ">", line))), None)
            else:
                needle = r"(?<!\w)" + re.escape(target) + r"(?!\w)"
                match = next((n for n, line in enumerate(lines) if re.search(needle, line)), None)
        else:
            match = next((n for n, line in enumerate(lines) if expected.casefold() == line), None)
        if match is None:
            missing.append(expected)
        else:
            lines.pop(match)
    # Count captions have a numeric first token. Tesseract otherwise reads the
    # zero glyph as capital O. Re-read the pixels using a fixed count alphabet,
    # never replace characters in recognized text or relax the expected number.
    counts = [text for text in missing if re.fullmatch(r'\d+ nodes', text)]
    if counts and args.phrase:
        count_output = run_ocr(
            [args.engine, args.image, 'stdout', '--psm', '11', '-c',
             'tessedit_char_whitelist=0123456789abcdefghijklmnopqrstuvwxyz '],
        )
        image.with_name(image.stem + '-count.txt').write_text(count_output, encoding='utf-8')
        count_lines = [' '.join(line.split()) for line in count_output.splitlines()]
        for expected in counts:
            if expected in count_lines:
                missing.remove(expected)
                count_lines.remove(expected)
    if missing:
        raise SystemExit(f"{image.name} OCR: missing {missing}; observed {output.strip()!r}")
    print(f"{image.name} / {image.with_suffix('.txt').name}: OCR found {args.text}")


def word_tokens(text):
    return re.findall(r"\w+", text.casefold())


def ocr_lines(source):
    groups = defaultdict(list)
    for row in csv.DictReader(source, delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            key = tuple(row[field] for field in ("page_num", "block_num", "par_num", "line_num"))
            groups[key].append(row)
    return list(groups.values())


def word_box(words):
    left = min(int(word["left"]) for word in words)
    top = min(int(word["top"]) for word in words)
    right = max(int(word["left"]) + int(word["width"]) for word in words)
    bottom = max(int(word["top"]) + int(word["height"]) for word in words)
    return left, top, right, bottom


def phrase_boxes(lines, text):
    expected = word_tokens(text)
    for line in lines:
        normalized = [(token, word) for word in line for token in word_tokens(word["text"])]
        for start in range(len(normalized) - len(expected) + 1):
            window = normalized[start:start + len(expected)]
            if [token for token, _ in window] == expected:
                yield word_box([word for _, word in window])


def ocr_point(args):
    output = run_ocr(
        [args.engine, args.image, "stdout", "--psm", "11", "tsv"],
    )
    image = Path(args.image)
    image.with_name(image.stem + "-screen.tsv").write_text(output, encoding="utf-8")
    boxes = list(phrase_boxes(ocr_lines(output.splitlines()), args.label))
    if len(boxes) != 1:
        raise SystemExit(f"{image.name}: expected one visible {args.label!r}, found {len(boxes)}.")
    left, top, right, bottom = boxes[0]
    print(json.dumps({"x": (left + right) // 4, "y": (top + bottom) // 4}))


def notification_box(args):
    with open(args.tsv, encoding="utf-8-sig", newline="") as source:
        lines = ocr_lines(source)
    observed = [" ".join(word["text"] for word in line) for line in lines]

    def matches(text):
        return phrase_boxes(lines, text)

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
                        left, top, right, bottom = word_box(line[:len(timestamp[0].split())])
                        if 0 < title[1] - top <= 60 and abs(left - title[0]) <= 30:
                            chevron = next((word for word in line if re.fullmatch(r"[vV⌄∨]+", word["text"])), None)
                            if chevron:
                                x1, y1, x2, y2 = word_box([chevron])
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


def matches_diagnostic(rule, target, message):
    return rule["target"] == target and (
        rule.get("message") == message
        or ("message_regex" in rule and re.fullmatch(rule["message_regex"], message) is not None)
    )


def rule_matches_os(rule, os_name):
    target_os = rule["os"]
    return os_name in target_os if isinstance(target_os, list) else target_os == os_name


def window_id_from_message(message):
    match = re.search(r"\bWindowId\((\d+)v(\d+)\)", message)
    if not match:
        return None
    return (int(match.group(2)) << 32) | int(match.group(1))


def parse_iso_timestamp(token):
    try:
        return datetime.fromisoformat(token[:-1] + "+00:00" if token.endswith("Z") else token)
    except ValueError:
        return None


def lifecycle_summary(path):
    paths = lifecycle_paths(path)
    if not paths:
        return False, None
    ended = False
    last_t = None
    for raw in iter_lifecycle_lines(path):
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if row.get("kind") == "run-end":
            ended = True
        t = row.get("t")
        if isinstance(t, (int, float)):
            t_sec = t / 1_000_000.0
            if last_t is None or t_sec > last_t:
                last_t = t_sec
    return ended, last_t


def stderr_close_info(path):
    window_close_t = {}
    any_close_t = None
    pre_close_errors = set()
    if not path.is_file():
        return window_close_t, any_close_t, pre_close_errors
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        start = re.match(r"^\s*(\d+(?:\.\d+)?)s\s+▶\s+\[(.*)\]\s*$", raw)
        if start:
            t_sec = float(start.group(1))
            leaf = start.group(2).split(" > ")[-1].strip()
            close_match = re.fullmatch(r"window-close(?:\{(.*)\})?", leaf)
            if close_match:
                fields = close_match.group(1) or ""
                wid_match = re.search(r"\bwindow=(\d+)\b", fields)
                if wid_match:
                    window_close_t.setdefault(int(wid_match.group(1)), t_sec)
                elif any_close_t is None or t_sec < any_close_t:
                    any_close_t = t_sec
            elif re.fullmatch(r"app-shutdown(?:\{.*\})?", leaf):
                if any_close_t is None or t_sec < any_close_t:
                    any_close_t = t_sec
            continue
        error = re.match(r"^\s*(\d+(?:\.\d+)?)s\s+ERROR\s+\[[^]]*\]\s+(.*)$", raw)
        if error:
            msg = re.sub(r" \[known: [^\]]+\]$", "", error.group(2))
            wid = window_id_from_message(msg)
            if wid is not None:
                if any_close_t is None and wid not in window_close_t:
                    pre_close_errors.add(msg)
            elif any_close_t is None and not window_close_t:
                pre_close_errors.add(msg)
    return window_close_t, any_close_t, pre_close_errors


def diagnostic_check(name, os_name, preflight, expected_errors, check_trace_errors=False, *,
                     home=None, check_warnings=False, expected_trace_errors=(), allowed_messages=None,
                     diagnostic_log='yard.log'):
    directory = ROOT / name
    case_home = home if home is not None else directory / "home"
    logs = case_home / "logs"
    levels = {"WARN", "ERROR"} if check_warnings else {"ERROR"}
    trace_allowed = Counter()
    log_allowed = Counter()
    paths = diagnostic_paths(logs, diagnostic_log)
    rules = []
    seen_issues = set()
    for rule in DIAGNOSTICS["known_issues"]:
        if rule_matches_os(rule, os_name) and rule["issue"] not in seen_issues:
            seen_issues.add(rule["issue"])
            rules.append(rule)
    environment_rules = [rule for rule in DIAGNOSTICS["environment"] if rule_matches_os(rule, os_name)]
    if os_name == 'linux':
        # Like the X11 clipboard disconnect entries below, this is specific to
        # the headless runner: it has no clipboard manager for GPUI's exit offer.
        environment_rules.append({
            "level": "WARN",
            "target": r"^gpui_platform_linux::linux::x11::clipboard$",
            "message": re.escape(
                "Could not hand the clipboard contents over to the clipboard manager. "
                "The request timed out."
            ),
        })
    unexpected = []
    known = Counter()
    environment = 0
    platform_restarts = 0
    platform_reason = ""
    checks = directory / "checks.txt"
    events = checks.read_text(encoding="utf-8-sig", errors="replace") if checks.is_file() else ""
    # Also recognize per-case toggles from older runner artifacts.
    toggled_dnd = ("Do not disturb toggle applied in this case." in events
                   or ("Do not disturb toggle click at " in events and "Do not disturb verified off" in events))
    probe_toggled = False
    if preflight:
        probe_checks = ROOT / preflight / "checks.txt"
        if probe_checks.is_file():
            probe_events = probe_checks.read_text(encoding="utf-8-sig", errors="replace")
            probe_toggled = "Do not disturb toggle applied in preflight." in probe_events

    def environment_rule(target, message, level="ERROR"):
        return next((rule for rule in environment_rules
                     if rule.get("level", "ERROR") == level
                     and re.search(rule["target"], target)
                     and re.fullmatch(rule["message"], message)
                     and (not rule.get("requires_dnd_toggle") or toggled_dnd or probe_toggled)), None)

    unexpected_trace = []
    unmatched_trace_errors = set()
    job_trace = JobFailureTrace(name)
    expected_job_log_count = 0
    started = set()
    closed_windows = set()
    closed_window_any = False
    close_start_sec = None
    messages = defaultdict(Counter)
    lifecycle_path = logs / "lifecycle.jsonl"
    lifecycle_ended, last_trace_t_sec = lifecycle_summary(lifecycle_path)
    linux_client_lines, linux_last_close_t = set(), None
    if os_name == 'linux' and lifecycle_paths(lifecycle_path):
        records = []
        for raw in iter_lifecycle_lines(lifecycle_path):
            try: records.append(json.loads(raw))
            except json.JSONDecodeError: records.append({})
        linux_client_lines, linux_last_close_t = linux_client_shutdown(records)
    terminal_linux_errors = {}
    if os_name == 'linux' and lifecycle_paths(lifecycle_path):
        pending = []
        for number, raw in enumerate(iter_lifecycle_lines(lifecycle_path), 1):
            try: record = json.loads(raw)
            except json.JSONDecodeError: continue
            if record.get('kind')=='line' and record.get('level')=='ERROR':
                exact = (
                    ('gpui_platform_linux::linux::platform','other error during loop operation: Unknown connection error'),
                    ('gpui_platform_linux::linux::x11::clipboard','Worker thread errored with: Unknown error while interacting with the clipboard: The X11 server closed the connection'),
                    ('gpui_platform_linux::linux::x11::window','X11 DestroyWindow failure.: X11 connection: IOError: Unknown connection error'),
                )
                for index,(target,message) in enumerate(exact):
                    if record.get('target')==target and record.get('message')==message:
                        pending.append((number,record.get('t',0),index))
            elif record.get('kind')=='group-start':
                if record.get('name')=='app-shutdown':
                    for line_number,stamp,index in pending:
                        if 0 <= record.get('t',0)-stamp <= 1_000_000: terminal_linux_errors[line_number]=index
                pending = []
            elif record.get('kind')=='line': pending = []
    for number, (_, group), line in trace_lines(lifecycle_path):
        expected_job_trace = job_trace.observe(group, line)
        if group["name"] == "window-close":
            close_start_sec = group.get('t', 0) / 1_000_000.0 if close_start_sec is None else close_start_sec
            wid = group["fields"].get("window")
            if isinstance(wid, int):
                closed_windows.add(wid)
            else:
                closed_window_any = True
        elif group["name"] == "app-shutdown":
            close_start_sec = group.get('t', 0) / 1_000_000.0 if close_start_sec is None else close_start_sec
            closed_window_any = True
        known_trace = number in terminal_linux_errors or number in linux_client_lines
        if known_trace:
            pattern_index = terminal_linux_errors[number] if number in terminal_linux_errors else 3
            messages['YARD#2'][pattern_index, line['level'], line['message']] += 1
        for rule in (() if known_trace else rules):
            issue = rule["issue"]
            if "in" in rule:
                conditions = rule["in"].get(group["name"])
                active = conditions is not None and all(group["fields"].get(k) == v for k, v in conditions.items())
            else:
                conditions = rule["after"].get(group["name"])
                if conditions is not None and all(group["fields"].get(k) == v for k, v in conditions.items()):
                    started.add(issue)
                active = issue in started
            if not active or not line or line["level"] != rule.get("level", "ERROR") or line["level"] not in levels:
                continue
            for index, pattern in enumerate(rule["patterns"]):
                if pattern.get('after_last_window_closed') and number not in linux_client_lines:
                    continue
                if line["target"] == pattern["target"] and re.fullmatch(pattern["message"], line["message"]):
                    if pattern.get("match_closed_window"):
                        wid = window_id_from_message(line["message"])
                        if wid is None or (not closed_window_any and wid not in closed_windows):
                            continue
                    messages[issue][index, line["level"], line["message"]] += 1
                    known_trace = True
                    break
            if known_trace:
                break
        if not line or line["level"] not in levels:
            continue
        level, target, message = line["level"], line["target"], line["message"]
        if expected_job_trace:
            continue
        if known_trace or environment_rule(target, message, level):
            if allowed_messages is not None:
                # Console events append structured fields after the message.
                fields = []
                for key, value in line["fields"].items():
                    if not isinstance(value, str):
                        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
                    fields.append(f"{key}={value}")
                console_message = f"{message} {{{', '.join(fields)}}}" if fields else message
                trace_allowed[level, console_message] += 1
        elif not any(
            level == "ERROR" and matches_diagnostic(rule, target, message)
            and all(line["fields"].get(k) == v for k, v in rule.get("fields", {}).items())
            for rule in expected_trace_errors
        ):
            if level == "ERROR":
                unmatched_trace_errors.add(message)
            if check_trace_errors:
                unexpected_trace.append(f"line {number} {level} [{target}] {message}")

    stderr_window_close_t, stderr_any_close_t, stderr_pre_close_errors = (
        ({}, None, set()) if lifecycle_ended else stderr_close_info(case_home.parent / "stderr.log")
    )

    product_name = re.escape(Path(diagnostic_log).stem)
    start_pattern = r"^\S+\s+INFO\s+\[yard_log::diagnostic_log\]\s+" + product_name + r"\b.*\bstarting$"
    runs = []
    for path in paths:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if re.match(start_pattern, line) or not runs:
                runs.append([])
            runs[-1].append((path.name, line))

    last_run_idx = len(runs) - 1
    for run_idx, run_lines in enumerate(runs):
        prior_trailing_known = {}
        unflushed_trailing_known = {}
        if os_name == 'linux' and lifecycle_ended and close_start_sec is not None and run_idx == last_run_idx:
            # Only the exact terminal X11 disconnect lines after confirmed shutdown.
            start_ts = parse_iso_timestamp(run_lines[0][1].split(None, 1)[0]) if run_lines else None
            patterns = (
                (r'(?:crates/)?gpui_platform_linux/src/linux/platform\.rs:\d+', 'other error during loop operation: Unknown connection error'),
                (r'gpui_platform_linux::linux::x11::clipboard', 'Worker thread errored with: Unknown error while interacting with the clipboard: The X11 server closed the connection'),
                (r'(?:crates/)?gpui_platform_linux/src/linux/x11/window\.rs:\d+', 'X11 DestroyWindow failure.: X11 connection: IOError: Unknown connection error'),
            )
            if linux_last_close_t is not None:
                patterns += ((r'(?:crates/)?gpui_platform_linux/src/linux/x11/client\.rs:(?:672|2114)', 'Unknown connection error'),)
            for index in range(len(run_lines)-1, -1, -1):
                match = re.fullmatch(r'(\S+)\s+ERROR\s+\[([^]]+)\]\s+(.*)', run_lines[index][1])
                if not match: break
                stamp, target, message = match.groups()
                timestamp = parse_iso_timestamp(stamp)
                if not start_ts or not timestamp or (timestamp-start_ts).total_seconds()+1 < close_start_sec: break
                if message == 'Unknown connection error' and (linux_last_close_t is None or
                        (timestamp-start_ts).total_seconds() < linux_last_close_t / 1_000_000.0): break
                if message in unmatched_trace_errors or not any(re.fullmatch(t,target) and message==m for t,m in patterns): break
                unflushed_trailing_known[index] = 'YARD#2'
        if run_idx < last_run_idx:
            # Earlier runs in the same YARD_HOME share yard.log (append), while
            # lifecycle.jsonl is overwritten by the latest run. Allow opted-in
            # close-phase known issues only as trailing lines right before the
            # next run starts.
            for idx in range(len(run_lines) - 1, -1, -1):
                _, raw_line = run_lines[idx]
                match = re.match(r"^\S+\s+(WARN|ERROR)\s+\[([^]]+)\]\s+(.*)$", raw_line)
                if not match or match[1] not in levels:
                    break
                level, target, message = match.groups()
                issue = match_prior_run_close(rules, level, target, message)
                if not issue:
                    break
                prior_trailing_known[idx] = issue
        elif not lifecycle_ended and (stderr_window_close_t or stderr_any_close_t is not None):
            # When the harness closes the window and stops the process before
            # lifecycle.jsonl flushes its window-close/app-shutdown groups,
            # allow opted-in close-phase known issues only as trailing lines
            # after the last lifecycle record and after stderr confirms close.
            run_start_ts = None
            if run_lines and re.match(start_pattern, run_lines[0][1]):
                run_start_ts = parse_iso_timestamp(run_lines[0][1].split(None, 1)[0])
            for idx in range(len(run_lines) - 1, -1, -1):
                _, raw_line = run_lines[idx]
                match = re.match(r"^(\S+)\s+(WARN|ERROR)\s+\[([^]]+)\]\s+(.*)$", raw_line)
                if not match or match[2] not in levels:
                    break
                raw_ts, level, target, message = match.groups()
                if message in unmatched_trace_errors or message in stderr_pre_close_errors:
                    break
                elapsed_s = None
                if run_start_ts is not None:
                    line_ts = parse_iso_timestamp(raw_ts)
                    if line_ts is not None and (line_ts.tzinfo is None) == (run_start_ts.tzinfo is None):
                        elapsed_s = (line_ts - run_start_ts).total_seconds()
                if last_trace_t_sec is not None and elapsed_s is not None and elapsed_s + 1.0 < last_trace_t_sec:
                    break
                issue = match_unflushed_close(
                    rules, level, target, message,
                    closed_windows=closed_windows,
                    closed_window_any=closed_window_any,
                    stderr_window_close_t=stderr_window_close_t,
                    stderr_any_close_t=stderr_any_close_t,
                    last_trace_t_sec=last_trace_t_sec,
                    elapsed_s=elapsed_s,
                )
                if not issue:
                    break
                unflushed_trailing_known[idx] = issue

        for idx, (path_name, line) in enumerate(run_lines):
            match = re.match(r"^\S+\s+(WARN|ERROR)\s+\[([^]]+)\]\s+(.*)$", line)
            if not match or match[1] not in levels:
                continue
            level, target, message = match.groups()
            if level == 'ERROR' and simulated_job_error(name, target, message):
                expected_job_log_count += 1
                if expected_job_log_count == 1:
                    continue
                unexpected.append(f'{path_name}: duplicate simulated-job ERROR')
                continue
            if level == "ERROR" and any(matches_diagnostic(rule, target, message) for rule in expected_errors):
                continue
            rule = environment_rule(target, message, level)
            if rule:
                log_allowed[level, message] += 1
                if rule.get("requires_dnd_toggle"):
                    platform_restarts += 1
                    platform_reason = rule["blocked_detail"]
                elif level == "ERROR":
                    environment += 1
                continue
            if run_idx < last_run_idx:
                issue = prior_trailing_known.get(idx)
            else:
                issue = match_known(rules, messages, level, target, message) or unflushed_trailing_known.get(idx)
            if issue:
                known[issue] += 1
                log_allowed[level, message] += 1
            else:
                unexpected.append(f"{path_name}: {line}")
    if allowed_messages is not None:
        # The same event can appear in both files and once in the console.
        allowed_messages.update(trace_allowed | log_allowed)
    levels_label = "WARN or ERROR" if check_warnings else "ERROR"
    if name == JOB_FAILURE_CASE:
        unexpected_trace.extend(job_trace.problems())
        if expected_job_log_count != 1:
            unexpected.append(f'Expected exactly one sanitized simulated-job diagnostic ERROR; found {expected_job_log_count}')
    parts = []
    if platform_restarts:
        toggle_context = "in this case" if toggled_dnd else "in preflight"
        parts.append(f"BLOCKED: {platform_reason} {toggle_context} ({platform_restarts} ERROR line(s)).")
    known_issues = [
        {"issue": rule["issue"], "count": known[rule["issue"]], "phase": rule["phase"]}
        for rule in rules if known[rule["issue"]]
    ]
    if known_issues:
        descriptions = [f"{entry['issue']} ({line_count(entry['count'])} {entry['phase']})"
                        for entry in known_issues]
        parts.append("Known: " + ", ".join(descriptions) + ".")
    if unexpected:
        parts.append(f"FAIL: {len(unexpected)} unexpected {diagnostic_log} {levels_label} line(s). First entries:\n"
                     + "\n".join(unexpected[:3]))
    if unexpected_trace:
        parts.append(f"FAIL: {len(unexpected_trace)} unexpected lifecycle {levels_label} lines. First entries:\n"
                     + "\n".join(unexpected_trace[:3]))
    if not paths:
        parts.append("No YARD diagnostic log available.")
    elif not known_issues and not unexpected and not platform_restarts:
        parts.append(f"No failing {diagnostic_log} {levels_label} lines.")
    if paths:
        parts.extend(f"{rule['issue']}: {known[rule['issue']]} {rule['summary']}"
                     for rule in rules if "summary" in rule)
    return " ".join(parts), bool(unexpected or unexpected_trace), environment, platform_restarts, known_issues


def line_count(count):
    return f"{count} {'line' if count == 1 else 'lines'}"


def match_known(rules, messages, level, target, message):
    for rule in rules:
        issue = rule["issue"]
        for index, pattern in enumerate(rule["patterns"]):
            key = (index, level, message)
            if messages[issue][key] and re.search(pattern["source"], target):
                messages[issue][key] -= 1
                return issue
    return None


def match_prior_run_close(rules, level, target, message):
    if level != "ERROR":
        return None
    for rule in rules:
        if not rule.get("prior_run_close"):
            continue
        for pattern in rule["patterns"]:
            if re.search(pattern["source"], target) and re.fullmatch(pattern["message"], message):
                return rule["issue"]
    return None


def match_unflushed_close(rules, level, target, message, *, closed_windows, closed_window_any,
                          stderr_window_close_t, stderr_any_close_t, last_trace_t_sec, elapsed_s):
    if level != "ERROR":
        return None
    for rule in rules:
        if not rule.get("unflushed_close"):
            continue
        for pattern in rule["patterns"]:
            if not (re.search(pattern["source"], target) and re.fullmatch(pattern["message"], message)):
                continue
            if pattern.get("match_closed_window"):
                wid = window_id_from_message(message)
                if wid is None or wid in closed_windows:
                    continue
                candidates = [t for t in (
                    stderr_window_close_t.get(wid),
                    stderr_any_close_t if not closed_window_any else None,
                ) if t is not None]
            else:
                candidates = [t for wid, t in stderr_window_close_t.items() if wid not in closed_windows]
                if stderr_any_close_t is not None and not closed_window_any:
                    candidates.append(stderr_any_close_t)
            if not candidates:
                continue
            close_t = min(candidates)
            if last_trace_t_sec is not None and close_t + 0.001 < last_trace_t_sec:
                continue
            if elapsed_s is not None and elapsed_s + 1.0 < close_t:
                continue
            return rule["issue"]
    return None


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
    known_issues = []
    feature = next(f for f in report_features()
                   if name in f["cases"][os_name] or name == f.get("preflight", {}).get(os_name))
    diagnostic_log = feature.get('diagnostic_logs', {}).get(name, feature.get('diagnostic_log', 'yard.log'))
    has_log = (directory / 'home/logs' / diagnostic_log).is_file()
    preflight = feature.get("preflight", {}).get(os_name)
    expected_errors = feature.get("expected_errors", {}).get(os_name, {}).get(name, [])
    if (feature.get("tour") and name != preflight and name not in feature.get("no_app_cases", ())
            and ((directory / "result.txt").is_file() or has_log)):
        diagnostic, diagnostic_failed, environment, platform_restarts, known_issues = diagnostic_check(
            name, os_name, preflight, expected_errors, feature.get("check_trace_errors", False),
            diagnostic_log=diagnostic_log
        )
        (directory / "diagnostic-check.txt").write_text(diagnostic + "\n", encoding="utf-8")
        diagnostic_override = platform_restarts or diagnostic_failed or (interaction_status == "PASS" and not has_log)
        if diagnostic_override:
            status = "BLOCKED" if platform_restarts else "FAIL"
        if diagnostic_override or known_issues:
            verdict = {"PASS": "passed", "FAIL": "failed", "BLOCKED": "blocked"}[interaction_status]
            detail = f"Behaviour {verdict}. {diagnostic}\nCase observation: {detail.strip()}"
        elif os_name == "windows":
            detail = detail.strip() + " " + diagnostic
    evidence = sorted(
        f.relative_to(ROOT).as_posix() for f in directory.rglob("*")
        if f.is_file() and (f.name in {"checks.txt", "yard.log", "yard.log.old", diagnostic_log, diagnostic_log + '.old', "dbus.log",
                                     "lifecycle.jsonl", "lifecycle.old.jsonl", "stdout.log", "stderr.log", "portal.log",
                                     "second-stdout.log", "second-stderr.log",
                                     "portal-interfaces.txt", "diagnostic-check.txt",
                                     "layout.json", "session.json", "settings.json"}
                            or f.suffix in {".png", ".xml"} or f.name.endswith("-uia.csv")
                            or f.name.endswith(("-panel.tsv", "-screen.tsv"))
                            or (f.suffix == ".txt" and f.with_suffix(".png").is_file()))
    )
    if platform_restarts and preflight and (ROOT / preflight / "checks.txt").is_file():
        evidence.append(f"{preflight}/checks.txt")
    result = add_result(name, status.strip(), detail.strip(), evidence)
    result["interaction_status"] = interaction_status
    result["environment_error_count"] = environment
    result["platform_restart_count"] = platform_restarts
    if known_issues:
        result["known_issues"] = known_issues
    return result


def trace_check(names, label, feature, os_name, spec, group_fields=None):
    extension = feature["lifecycle"]
    preflight = feature.get("preflight", {}).get(os_name)
    group_fields = group_fields or {}
    evidence, missing, blocked = [], [], []
    for name in names:
        path = ROOT / name / "home/logs/lifecycle.jsonl"
        fields, expected = spec(name)
        found = {key: [] for key in expected}
        for number, (start, group), line in trace_lines(path):
            data = group["fields"]
            if data.get("extension") != extension or any(data.get(k) != v for k, v in fields.items()):
                continue
            if line is None:
                continue
            if any(data.get(k) != v for k, v in group_fields.get(group["name"], {}).items()):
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
                                    if preflight and ref.startswith(f"{preflight}/") and ref not in evidence)
                    if case["status"] == "BLOCKED" and case["detail"] not in blocked:
                        blocked.append(case["detail"])
                    blocked.append(detail)
                else:
                    missing.append(detail)
    if not missing and not blocked:
        return add_result(label, "PASS", "All expected lifecycle groups and levels observed.", evidence)
    return add_result(label, "FAIL" if missing else "BLOCKED",
                      "Missing trace evidence: " + "; ".join(missing + blocked), evidence)


@lru_cache(maxsize=1)
def report_features():
    return selected_features()


def rows(feature, os_name):
    path = REPO / "features" / feature["slug"] / "report.py"
    if not path.is_file():
        return [read_case(name, os_name) for name in feature["cases"][os_name]]
    spec = importlib.util.spec_from_file_location(feature["slug"], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.rows(sys.modules[__name__], feature, os_name)


def render(os_name):
    ROOT.mkdir(parents=True, exist_ok=True)
    plan = report_features()
    feature_rows = [(feature, rows(feature, os_name)) for feature in plan]
    results = [result for _, group in feature_rows for result in group]
    image = "ubuntu-24.04" if os_name == "linux" else "windows-2025"
    commits = {feature["build_log"]: feature["commit"] for feature in plan}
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
    known_totals = Counter()
    for result in results:
        for entry in result.get("known_issues", []):
            known_totals[entry["issue"]] += entry["count"]
    for issue, count in sorted(known_totals.items()):
        print(f"::notice::Known YARD defect {issue} ({line_count(count)})")
    (ROOT / "results.json").write_text(json.dumps({
        "os": os_name, "runner_image": image, "image_version": os.getenv("ImageVersion"),
        "system": system, "commits": commits, "run_url": run_url, "results": results,
        "setup_evidence": setup_evidence,
        "harness_ref": harness_ref, "harness_sha": harness_sha, "blocked_count": blocked_count,
        "environment_error_count": environment_count,
        "platform_restart_count": platform_restart_count,
    }, indent=2) + "\n", encoding="utf-8")
    markdown = render_markdown(os_name, image, system, run_url, harness_ref, harness_sha, plan, results, warn=True)
    (ROOT / "results.md").write_text(markdown, encoding="utf-8")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(markdown)
    if os.getenv("RECORD_RESULTS") == "true":
        issue_dir = ROOT / "issues"
        issue_dir.mkdir(exist_ok=True)
        for issue in dict.fromkeys(f["issues"][os_name] for f in plan):
            if issue <= 0:
                continue  # Issue drafts have not been published yet.
            groups = [(feature, group) for feature, group in feature_rows if feature["issues"][os_name] == issue]
            issue_markdown = render_markdown(
                os_name, image, system, run_url, harness_ref, harness_sha,
                [feature for feature, _ in groups], [result for _, group in groups for result in group],
            )
            (issue_dir / f"{issue}.md").write_text(issue_markdown, encoding="utf-8")


def render_markdown(os_name, image, system, run_url, harness_ref, harness_sha, plan, results, warn=False):
    environment_count = sum(result.get("environment_error_count", 0) for result in results)
    platform_restart_count = sum(result.get("platform_restart_count", 0) for result in results)
    blocked_count = sum(result["status"] == "BLOCKED" for result in results)
    known_pass_count = sum(result["status"] == "PASS" and bool(result.get("known_issues"))
                           for result in results)
    commit_labels = [f"{feature['label']} commit `{feature['commit']}`" for feature in plan]
    commit_labels[0] = commit_labels[0][0].upper() + commit_labels[0][1:]
    commit_text = ", ".join(commit_labels[:-1]) + " and " + commit_labels[-1] if len(plan) > 1 else commit_labels[0]
    version = os.getenv("ImageVersion") or "unavailable"
    lines = [
        f"## YARD desktop tours on {image}", "",
        f"Runner image version {version}. {system}", "",
        f"{commit_text}.",
        f"Harness `{harness_ref}` at `{harness_sha}`.",
        f"**{blocked_count} BLOCKED** of {len(results)} checks.",
        *([f"PASS (known defects): {known_pass_count}"] if known_pass_count else []),
        *(feature["report_note"] for feature in plan if feature.get("report_note")),
        "", f"[Workflow run and results-{os_name} artifact]({run_url})", "",
    ]
    for rule in DIAGNOSTICS["environment"]:
        if rule["os"] != os_name or "summary" not in rule:
            continue
        count = platform_restart_count if rule.get("requires_dnd_toggle") else environment_count
        if count:
            lines.extend([f"**Environment** — {count} {rule['summary']}", ""])
    lines.extend(["| Case | Result | Observation and evidence |", "| --- | --- | --- |"])
    for result in results:
        details = " ".join(result["detail"].split())
        if len(details) > 800:
            details = details[:800] + "… See results.json for the full observation."
        details = details.replace("|", r"\|").replace("<", "&lt;")
        if warn and result["status"] == "BLOCKED":
            message = f"{result['case']}: {result['detail']}".replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(f"::warning::{message}")
        references = result["evidence"]
        # Detailed evidence stays in results.json and the artifact. Keep issue comments small.
        evidence = ", ".join(f"`{p}`" for p in references[:4]) or "Evidence: none"
        if len(references) > 4:
            evidence += f" and {len(references) - 4} more in results.json"
        lines.append(f"| {result['case']} | {result['status']} | {details} {evidence} |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    trace = commands.add_parser("trace")
    trace.add_argument("directory")
    trace.add_argument("group")
    trace.add_argument("--home", type=Path)
    trace.add_argument("--message")
    trace.add_argument("--level", default="DEBUG")
    trace.add_argument("--minimum", type=int, default=1)
    trace.add_argument("--after-line", type=int, default=0)
    trace.add_argument("--timeout", type=int, default=15)
    trace.add_argument("--field", action="append", default=[])
    trace.add_argument("--event-field", action="append", default=[])
    trace.add_argument("--path", action="append", default=[])
    recognize = commands.add_parser("ocr")
    recognize.add_argument("engine")
    recognize.add_argument("image")
    recognize.add_argument("text", nargs="+")
    recognize.add_argument("--phrase", action="store_true")
    recognize.add_argument("--wrapped-phrase", action="store_true")
    recognize.add_argument("--focused-placeholder", action="store_true")
    point = commands.add_parser("ocr-point")
    point.add_argument("engine")
    point.add_argument("image")
    point.add_argument("label")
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
    elif arguments.command == "ocr-point":
        ocr_point(arguments)
    elif arguments.command == "notification-box":
        notification_box(arguments)
    elif arguments.command == "render":
        render(arguments.os)
    else:
        data = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
        raise SystemExit(any(case["status"] == "FAIL" for case in data["results"]))


if __name__ == "__main__":
    import sys

    sys.modules["results"] = sys.modules[__name__]
    main()
