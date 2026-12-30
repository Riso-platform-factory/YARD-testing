"""Include native status snapshots and verify the completed run."""
import importlib.util
from pathlib import Path


spec = importlib.util.spec_from_file_location("renamed_checks", Path(__file__).with_name("checks.py"))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        directory = report.ROOT / row["case"]
        for name in ("seed.jsonc", "before-native.json", "after-native.json", "exit-code.txt"):
            if (directory / name).is_file():
                row["evidence"].append(f"{row['case']}/{name}")
        if row["status"] == "PASS":
            try:
                checks.finish(directory / "home", os_name)
            except (AssertionError, KeyError, ValueError, OSError) as error:
                row["status"] = "FAIL"
                row["detail"] += f" Renamed field check failed. {error}"
    return cases
