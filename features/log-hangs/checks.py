"""Verify hang warnings, contributor paths, frame timing clipboard, and hang summary."""
import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, iter_lifecycle_lines, lifecycle_paths

LOG_LINE_RE = re.compile(r"^\S+\s+(\w+)\s+\[[^]]+\]\s+(.*)$")
HANG_WARN_RE = re.compile(
    r"^hang trigger=threshold phase=(?:startup|steady) stall_ms=(\d+) contributors=\[(.*)\]$"
)
HANG_SUMMARY_RE = re.compile(
    r"^hang summary threshold=(\d+) late_frame=(\d+) blocking_work=(\d+) suppressed=(\d+)$"
)
ABS_PATH_RE = re.compile(
    r"(?:^|[\s=\"'(\[])(?:/(?:home|Users|tmp|var|opt|root|etc|usr|mnt|proc)/|[A-Za-z]:\\)"
)


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def read_diagnostic_lines(home):
    logs = Path(home) / "logs"
    paths = diagnostic_paths(logs)
    require(bool(paths), f"Missing diagnostic log under {logs}")
    lines = []
    for path in paths:
        lines.extend(path.read_text(encoding="utf-8-sig", errors="replace").splitlines())
    return lines


def check_no_absolute_paths(lines, home=None, source_dir=None):
    for line in lines:
        require(ABS_PATH_RE.search(line) is None, f"Absolute path in diagnostic log: {line!r}")
        if home is not None:
            require(str(home) not in line, f"YARD_HOME path leaked in diagnostic log: {line!r}")
        if source_dir is not None:
            require(str(source_dir) not in line, f"Source path leaked in diagnostic log: {line!r}")


def check_hang_warn(home, source_dir=None):
    lines = read_diagnostic_lines(home)
    check_no_absolute_paths(lines, home=home, source_dir=source_dir)
    matches = []
    for line in lines:
        parsed = LOG_LINE_RE.match(line)
        if parsed and parsed[1] == "WARN":
            hang = HANG_WARN_RE.fullmatch(parsed[2])
            if hang:
                matches.append((int(hang[1]), hang[2]))
    require(len(matches) == 1, f"Expected exactly 1 hang WARN, saw {matches!r}.")
    stall_ms, contributors = matches[0]
    require(stall_ms >= 5000, f"Expected stall_ms >= 5000, saw {stall_ms}.")
    require("log_tour/src/" in contributors,
            f"Expected a log_tour/src/ contributor, saw [{contributors}].")
    return f"Verified hang WARN (stall_ms={stall_ms}) with log_tour/src/ contributor and no absolute paths."


def check_frame_timing_clipboard(text):
    normalized = text.replace("\r\n", "\n")
    require(normalized.startswith("Frame timing"),
            f"Expected Frame timing report on clipboard, saw {normalized[:80]!r}.")
    return "Verified Copy Frame Timing clipboard text starts with 'Frame timing'."


def check_hang_summary(home, source_dir=None):
    lines = read_diagnostic_lines(home)
    check_no_absolute_paths(lines, home=home, source_dir=source_dir)
    summaries = []
    for line in lines:
        parsed = LOG_LINE_RE.match(line)
        if parsed and parsed[1] == "INFO":
            summary = HANG_SUMMARY_RE.fullmatch(parsed[2])
            if summary:
                summaries.append(tuple(int(summary[i]) for i in range(1, 5)))
    require(len(summaries) == 1, f"Expected exactly 1 hang summary INFO line, saw {summaries!r}.")
    threshold, _late, _blocking, _suppressed = summaries[0]
    require(threshold >= 1, f"Expected hang summary threshold >= 1, saw {summaries[0]!r}.")
    return f"Verified hang summary line (threshold={threshold}) and no absolute paths."


def check_trace(home):
    logs = Path(home) / "logs"
    require(bool(lifecycle_paths(logs)), f"Missing lifecycle trace under {logs}")
    seen = set()
    for raw in iter_lifecycle_lines(logs):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            break
        if row.get("kind") == "group-start":
            seen.add(row.get("name"))
    for needed in ("hang-monitor", "log-tour-hang", "copy-frame-timing"):
        require(needed in seen, f"Missing lifecycle group {needed!r}; observed groups include {sorted(seen)[:20]!r}")
    return "Verified hang-monitor, log-tour-hang, and copy-frame-timing lifecycle groups."


def main():
    op, *args = sys.argv[1:]
    if op == "warn":
        print(check_hang_warn(args[0], args[1] if len(args) > 1 else None))
    elif op == "clipboard":
        text = Path(args[0]).read_text(encoding="utf-8-sig")
        print(check_frame_timing_clipboard(text))
    elif op == "summary":
        print(check_hang_summary(args[0], args[1] if len(args) > 1 else None))
    elif op == "trace":
        print(check_trace(args[0]))
    else:
        raise SystemExit(f"Unknown operation: {op}")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(str(error)) from None
