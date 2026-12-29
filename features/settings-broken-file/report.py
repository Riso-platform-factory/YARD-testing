"""Check completed logs, including output written after the last UI action."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("broken_file_checks", Path(__file__).with_name("checks.py"))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        directory = report.ROOT / row["case"]
        home = directory / "home"
        row["evidence"].extend(p.relative_to(report.ROOT).as_posix()
                               for p in sorted(directory.glob("*-*.json")))
        row["evidence"].extend(p.relative_to(report.ROOT).as_posix()
                               for p in sorted((home / "config").glob("settings.json.bak*")))
        if row["status"] == "BLOCKED" and not (home / "logs").exists():
            continue
        try:
            checks.audit(home, row["case"], feature["private_markers"])
        except (AssertionError, ValueError, KeyError, OSError) as error:
            row["status"] = "FAIL"
            row["detail"] += f" Settings log check failed. {error}"
    return cases
