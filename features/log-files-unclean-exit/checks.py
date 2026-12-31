"""Check the running marker, unclean-exit WARN, and clean shutdown trace."""
import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, lifecycle_paths, read_lifecycle_lines

MARKER_NAME = "yard.running"
MARKER_RE = re.compile(r"^version=([A-Za-z0-9.+-]+) started=(\d+)$")
START_RE = re.compile(r"^\S+\s+INFO\s+\[yard_log::diagnostic_log\]\s+yard\b.*\bstarting$")
LOG_LINE_RE = re.compile(r"^\S+\s+(\w+)\s+\[[^]]+\]\s+(.*)$")
UNCLEAN_WARN = "the previous run did not end cleanly"
CLEAN_CHECK_SUBSTR = "did not end cleanly"


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def parse_marker(text):
    line = text.strip()
    match = MARKER_RE.fullmatch(line)
    require(match is not None, f"Invalid running marker contents: {line!r}.")
    return match[1], int(match[2]), line


def check_marker(home):
    marker = Path(home) / "logs" / MARKER_NAME
    require(marker.is_file(), f"Missing running marker: {marker}")
    return parse_marker(marker.read_text(encoding="utf-8-sig"))


def diagnostic_runs(home):
    logs = Path(home) / "logs"
    paths = diagnostic_paths(logs)
    require(bool(paths), f"Missing diagnostic log under {logs}")
    runs = []
    for path in paths:
        for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
            if START_RE.match(line) or not runs:
                runs.append([])
            runs[-1].append(line)
    return runs


def check_trace_ended(home):
    logs = Path(home) / "logs"
    require(bool(lifecycle_paths(logs)), f"Missing lifecycle trace: {logs / 'lifecycle.jsonl'}")
    lines = [line for line in read_lifecycle_lines(logs) if line.strip()]
    require(bool(lines), "Lifecycle trace is empty.")
    try:
        last = json.loads(lines[-1])
    except json.JSONDecodeError as error:
        raise AssertionError(f"Lifecycle trace last line is not valid JSON: {error}") from None
    require(last.get("kind") == "run-end",
            f"Expected lifecycle trace to end with run-end, saw {last.get('kind')!r}.")


def unclean_warnings(run_lines):
    found = []
    for line in run_lines:
        match = LOG_LINE_RE.match(line)
        if match and match[1] == "WARN" and UNCLEAN_WARN in match[2]:
            found.append(match[2])
    return found


def check_launch_b(home, previous_marker=None):
    runs = diagnostic_runs(home)
    require(len(runs) >= 2 and bool(START_RE.match(runs[-1][0])),
            f"Expected launch B diagnostic run after launch A, found {len(runs)} run(s).")
    warnings = unclean_warnings(runs[-1])
    require(len(warnings) == 1,
            f"Expected exactly one WARN {UNCLEAN_WARN!r} in launch B, found {len(warnings)}: {warnings!r}.")
    prev_started = None
    if previous_marker is not None:
        _prev_version, prev_started, normalized = parse_marker(previous_marker)
        expected = f"{UNCLEAN_WARN} ({normalized})"
        require(warnings[0] == expected,
                f"Expected launch B WARN {expected!r}, saw {warnings[0]!r}.")
    _new_version, new_started, new_line = check_marker(home)
    if prev_started is not None:
        require(new_started >= prev_started,
                f"Launch B running marker started={new_started} is earlier than launch A started={prev_started}.")
    return new_line


def check_after_b(home):
    marker = Path(home) / "logs" / MARKER_NAME
    require(not marker.exists(), f"Running marker was not removed on clean exit: {marker}")
    check_trace_ended(home)


def check_launch_c(home):
    runs = diagnostic_runs(home)
    require(len(runs) >= 2 and bool(START_RE.match(runs[-1][0])),
            f"Expected launch C diagnostic run after launch B, found {len(runs)} run(s).")
    bad = []
    for line in runs[-1]:
        match = LOG_LINE_RE.match(line)
        if match and match[1] == "WARN" and CLEAN_CHECK_SUBSTR in match[2]:
            bad.append(match[2])
    require(not bad, f"Unexpected unclean-exit WARN in launch C: {bad!r}.")
    marker = Path(home) / "logs" / MARKER_NAME
    require(not marker.exists(), f"Running marker was not removed after launch C: {marker}")
    check_trace_ended(home)


def main():
    operation, home, *args = sys.argv[1:]
    if operation == "marker":
        _, _, line = check_marker(home)
        print(line)
    elif operation == "launch-b":
        prev = args[0] if args else None
        check_launch_b(home, prev)
        print("Verified launch B unclean-exit WARN and running marker.")
    elif operation == "after-b":
        check_after_b(home)
        print("Verified running marker removed and lifecycle trace ended with run-end after B.")
    elif operation == "launch-c":
        check_launch_c(home)
        print("Verified launch C has no unclean-exit WARN and exited cleanly.")
    else:
        raise SystemExit(f"Unknown operation: {operation}")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as error:
        raise SystemExit(str(error)) from None
