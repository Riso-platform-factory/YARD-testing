"""Audit routing counts, ordering and privacy after the application exits."""

import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, read_lifecycle_text

case, home = sys.argv[1:]
home = Path(home)
logs = home / "logs"
trace = read_lifecycle_text(logs)
records = [json.loads(line) for line in trace.splitlines() if line.strip()]
groups = [(i, row) for i, row in enumerate(records) if row["kind"] == "group-start"]
counts = {"files-single": 1, "files-mixed": 2, "files-flag": 1, "files-forward": 1}
expected = counts.get(case)
deliveries = [(i, row) for i, row in groups if row["name"] == "files-deliver"]
if [row["fields"].get("count") for _, row in deliveries] != ([] if expected is None else [expected]):
    raise SystemExit("Unexpected file delivery batches.")
batches = [(i, row) for i, row in groups if row["name"] == "file-open-tour-batch"]
if expected is not None:
    if len(batches) != 1 or batches[0][1].get("parent") != deliveries[0][1]["id"]:
        raise SystemExit("The tour batch did not run inside its file delivery.")
    before = [i for i, row in groups if row["name"] == "window-open"]
    if not before or before[0] >= deliveries[0][0]:
        raise SystemExit("The file batch was delivered before the initial window opened.")
elif any(row["name"] in {"file-open-tour-init", "file-handler-register", "file-open-tour-batch"}
         for _, row in groups):
    raise SystemExit("The inactive tour registered or received files.")
log_paths = [*diagnostic_paths(logs), *home.parent.glob("*stdout.log"), *home.parent.glob("*stderr.log")]
for log in [trace, *(p.read_text(encoding="utf-8", errors="replace") for p in log_paths)]:
    if re.search(r"(?i)route-fixture-(?:one\.yardnote|two\.yardnote|other\.txt|folder)", log):
        raise SystemExit("A file association path or name leaked into a log.")
print("File delivery ordering, batch count, and fixture privacy verified.")
