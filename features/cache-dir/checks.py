"""Check the exact cache file and expected handled failure."""

import json
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import diagnostic_paths, iter_lifecycle_lines

case, home, directory = sys.argv[1:]
logs = Path(home) / "logs"
cache = Path(directory)
trace = [json.loads(line) for line in iter_lifecycle_lines(logs) if line.strip()]
if case == "cache-inactive":
    if any(row.get("name") in {"cache-tour-init", "cache-dir"} for row in trace):
        raise SystemExit("The inactive cache tour ran.")
    if cache.exists():
        raise SystemExit("The inactive cache tour created its directory.")
elif case == "cache-obstructed":
    if cache.read_bytes() != b"cache obstruction\n":
        raise SystemExit("YARD changed the cache obstruction.")
    diagnostics = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in diagnostic_paths(logs))
    warnings = re.findall(r"(?m)^\S+\s+WARN\s+\[yard_shell::cache\] the cache folder .*? of cache_tour was not created:", diagnostics)
    if len(warnings) != 1:
        raise SystemExit("Expected one cache directory diagnostic warning.")
    groups = {r["id"] for r in trace if r.get("name") == "cache-dir"}
    warnings = [r for r in trace if r.get("group") in groups and r.get("level") == "WARN"]
    if len(warnings) != 1:
        raise SystemExit("Expected one WARN inside the cache-dir lifecycle group.")
else:
    if (cache / "hello.txt").read_bytes() != b"Hello from the cache tour.\n":
        raise SystemExit("Cache file content differs from the tour's fixture.")
print("Cache fixture and expected diagnostics verified.")
