"""Include native observations and audit the finished YARD processes."""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import re

# The frame loads feature reports by path without adding their folder to sys.path.
spec = spec_from_file_location("accessibility_checks", Path(__file__).with_name("checks.py"))
checks = module_from_spec(spec)
spec.loader.exec_module(checks)

MISSING_FOCUS_NODE = re.compile(r"focused element .*?has no accessibility node", re.I)
PANIC = re.compile(r"panicked at|fatal runtime error:|segmentation fault \(core dumped\)", re.I)


def read_text(path):
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    return data.decode(encoding, errors="replace")


def fail(row, details):
    if details:
        row["status"] = "FAIL"
        row["detail"] += " " + " ".join(details)


def rows(report, feature, os_name):
    cases = {name: report.read_case(name, os_name) for name in feature["cases"][os_name]}
    dump = cases["dump-and-errors"]
    audit_failures = []
    scanned_logs = 0
    for name, row in cases.items():
        directory = report.ROOT / name
        checks_path = directory / "checks.txt"
        if checks_path.is_file():
            for line in read_text(checks_path).splitlines():
                if line.startswith(("OS observation ", "Known issue YARD#83:")) and line not in row["detail"]:
                    row["detail"] += " " + line
        evidence = sorted(path.relative_to(report.ROOT).as_posix() for path in directory.rglob("*.json")
                          if path.name.endswith(("-atspi.json", "-uia.json")) or path.name == "a11y-tree.json")
        row["evidence"].extend(evidence)
        if os_name == 'linux' and name in ('set-value', 'text-editable'):
            result = directory / f'{name}-result.json'
            if result.is_file():
                row['evidence'].append(result.relative_to(report.ROOT).as_posix())

        logs = directory / "home/logs"
        log_paths = [logs / "yard.log", logs / "yard.log.old"]
        process_paths = [directory / "stdout.log", directory / "stderr.log"]
        for path in log_paths + process_paths:
            if not path.is_file():
                continue
            if path == log_paths[0]:
                scanned_logs += 1
            for number, line in enumerate(read_text(path).splitlines(), 1):
                location = path.relative_to(report.ROOT).as_posix()
                if PANIC.search(line) or (path in log_paths and MISSING_FOCUS_NODE.search(line)):
                    audit_failures.append(f"{location}:{number} {line}")
                    if location not in dump["evidence"]:
                        dump["evidence"].append(location)
                    break
        if (directory / "diagnostic-check.txt").is_file() and "FAIL:" in read_text(directory / "diagnostic-check.txt"):
            audit_failures.append(f"{name} has an ERROR outside the frame's diagnostics rules.")
            location = f"{name}/diagnostic-check.txt"
            if location not in dump["evidence"]:
                dump["evidence"].append(location)
        if name == "set-value":
            for path in log_paths + [logs / "lifecycle.old.jsonl", logs / "lifecycle.jsonl"]:
                if path.is_file() and checks.SAMPLE in read_text(path):
                    fail(row, [f"The set-value fixture leaked into {path.name}."])
            if row["status"] == "PASS":
                row["detail"] += " The fixture value was absent from the lifecycle trace and yard.log."
        if name == 'text-editable':
            for path in log_paths + process_paths + [logs / 'lifecycle.old.jsonl', logs / 'lifecycle.jsonl']:
                if path.is_file() and 'yarXd' in read_text(path):
                    fail(row, ['The insertion fixture leaked into application logs.'])

    fail(dump, audit_failures)
    if dump["status"] == "PASS":
        if scanned_logs < len(cases):
            dump["status"] = "BLOCKED"
            dump["detail"] += f" Only {scanned_logs} of {len(cases)} cases provided yard.log for the audit."
        else:
            dump["detail"] += " Tour diagnostics contained no unexpected ERROR, missing focus node, or panic."
    return list(cases.values())
