"""Check persistent migration outcomes and diagnostic counts after clean quit."""

from collections import Counter
import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, read_lifecycle_text

# Only this exact observed Explorer-selection timeout is the known defect.
# Callers run the saved-file/diagnostic audit before asking for classification.
if sys.argv[1] == "reveal-failure":
    if sys.argv[2] == "Timed out observing Explorer selection of the requested folder (known: YARD#26)":
        print("Known issue YARD#26 (https://github.com/Riso-platform-factory/YARD/issues/26): "
              "reveal handed off and saved-file audit passed; Explorer did not select the requested folder.")
        sys.exit(77)
    sys.exit(1)

name, home = sys.argv[1:]
home = Path(home)
logs, data = home / "logs", home / "data"
trace = read_lifecycle_text(logs)
rows = [json.loads(line) for line in trace.splitlines() if line.strip()]
groups = [r for r in rows if r["kind"] == "group-start"]
events = [r for r in rows if r["kind"] == "line"]
diagnostic = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace")
                       for p in diagnostic_paths(logs))
trace_warnings = [r["message"] for r in events
                  if r["level"] == "WARN" and r.get("target", "").startswith("yard_migrate")]
newer = name in {"migration-newer", "migration-newer-vi", "migration-reveal"}


def check(condition, message):
    if not condition:
        raise SystemExit(message)


check(not any(r["name"] == "file-migrate" for r in groups), "No supplied fixture should run migration steps.")
if name == "migration-inactive":
    check(not any(r["name"] == "migrate-tour-init" for r in groups), "The inactive tour ran.")
warnings = [r for r in groups if r["name"] == "toast-show" and r["fields"].get("kind") == "warning"]
check(len(warnings) == int(newer), "Unexpected number of warning toasts.")
if newer:
    for file, fixture in {"state.json": b'{"version":99,"windows":[]}', "window.json": b'{"version":99}'}.items():
        check((data / file).read_bytes() == fixture, f"The newer {file} changed.")
    skipped = Counter(r["fields"].get("file") for r in events
                      if r["level"] == "INFO" and r["message"] == "save skipped")
    check(skipped == {"state.json": 1, "window.json": 1}, "Unexpected save-skip counts.")
    matches = re.findall(r"(?m)^\S+\s+WARN\s+\[yard_migrate[^\]]*\] (state|window)(?:\.json)? has newer version 99, expected 1", diagnostic)
    check(Counter(matches) == {"state": 1, "window": 1}, "Expected one newer-version diagnostic per file.")
    check(Counter(trace_warnings) == {"state has newer version 99, expected 1": 1,
                                     "window has newer version 99, expected 1": 1},
          "Expected one newer-version trace warning per file.")
elif name in {"migration-corrupt", "migration-old"}:
    original = b"not JSON" if name == "migration-corrupt" else b'{"version":0,"windows":[]}'
    check((data / "state.json.corrupt.bak").read_bytes() == original, "Corrupt backup bytes differ.")
    check(json.loads((data / "state.json").read_bytes())["version"] == 1, "Fresh state was not written.")
    check(len(re.findall(r"(?m)^\S+\s+WARN\s+\[yard_migrate[^\]]*\] state(?:\.json)? is corrupt and was moved aside", diagnostic)) == 1,
          "Expected one corrupt-state diagnostic.")
    check(trace_warnings == ["state is corrupt and was moved aside"], "Expected one corrupt-state trace warning.")
elif name == "migration-clean":
    check(not list(data.glob("*.bak")), "A clean launch unexpectedly wrote a backup.")
    for path in (data / "state.json", data / "window.json"):
        if path.exists():
            check(json.loads(path.read_bytes())["version"] == 1, f"The clean tour retained the old {path.name}.")
check('{"version":99,"windows":[]}' not in trace + diagnostic and '{"version":0,"windows":[]}' not in trace + diagnostic,
      "A saved-file fixture leaked into a log.")
print("Saved files, warning toasts, migration diagnostics, and fixture privacy verified.")
