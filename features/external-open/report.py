"""Report OS observations and audit the tour's diagnostic logs and traces."""

import re

PRIVATE = re.compile(
    r"yard-external-open-tour-\d+-\d+|(?:sample|link|missing)\.txt|probe\.(?:bat|sh)"
    r"|example\.com[/#?]|yard-test(?:@|%40)example\.com|user:pass|subject(?:=|%3d)yard"
    r"|(?:file:(?:[/\\]|%2f)+)?etc[/\\]hosts|javascript:alert|external_open_tour[/\\]loop",
    re.IGNORECASE,
)
EXTERNAL_WARNING = re.compile(r"\b(?:WARN|ERROR)\s+\[[^]]*external[_-]open[^]]*\]", re.I)
OBSERVATIONS = (
    "Windows process start:", "Handler command line:", "Handler window:",
    "Explorer window ", "Tour link_created=", "No YARD child,",
)


def rows(report, feature, os_name):
    cases, missing, problems, evidence = [], [], [], []
    mail_blocked = False
    for name in feature["cases"][os_name]:
        if name == "privacy":
            continue
        case = report.read_case(name, os_name)
        cases.append(case)
        directory = report.ROOT / name
        checks = directory / "checks.txt"
        observations = []
        if checks.is_file():
            observations = [
                line for line in checks.read_text(encoding="utf-8-sig").splitlines()
                if line.startswith(OBSERVATIONS)
            ]
        if observations and case["interaction_status"] == "PASS":
            case["detail"] += " " + " ".join(observations)
        if (os_name == "windows" and name == "open-mailto"
                and case["status"] == "BLOCKED" and "No mailto handler is registered" in case["detail"]):
            mail_blocked = True
            continue
        if case["interaction_status"] != "PASS":
            missing.append(name)

        logs = directory / "home/logs"
        for filename in ("yard.log.old", "yard.log", "lifecycle.old.jsonl", "lifecycle.jsonl"):
            path = logs / filename
            relative = path.relative_to(report.ROOT).as_posix()
            if not path.is_file() or (filename == "lifecycle.jsonl" and not path.stat().st_size):
                if filename not in ("yard.log.old", "lifecycle.old.jsonl"):
                    missing.append(relative)
                continue
            evidence.append(relative)
            for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
                if PRIVATE.search(line) or EXTERNAL_WARNING.search(line):
                    problems.append(f"Private tour data or external-open diagnostic at {relative}:{number}.")
            if filename == "lifecycle.jsonl":
                for number, (_, group), event in report.trace_lines(path):
                    if (event and event["level"] in ("ERROR", "WARN")
                            and (group["name"].startswith("external-open")
                                 or re.search(r"external[_-]open", event["target"]))):
                        problems.append(f"External-open {event['level']} at {relative}:{number}.")
        _, failed, _, restarts, _ = report.diagnostic_check(name, os_name, None, (), check_trace_errors=True)
        diagnostic = directory / "diagnostic-check.txt"
        if diagnostic.is_file():
            evidence.append(diagnostic.relative_to(report.ROOT).as_posix())
        if failed:
            problems.append(f"Unexpected ERROR in {name}. See its diagnostic check.")
        if restarts:
            missing.append(f"{name} diagnostic coverage")

    status = "FAIL" if problems else "BLOCKED" if missing else "PASS"
    details = problems.copy()
    if missing:
        details.append("Incomplete interaction or log coverage for " + ", ".join(missing) + ".")
    if status == "PASS":
        details.append("Checked yard.log and lifecycle traces for private tour data, external-open WARN and ERROR entries, and unexpected diagnostics.")
    if mail_blocked:
        details.append("Mailto was blocked before invocation because Windows has no registered handler.")
    detail = "\n".join(details)
    directory = report.ROOT / "privacy"
    directory.mkdir(exist_ok=True)
    (directory / "checks.txt").write_text(detail + "\n", encoding="utf-8")
    cases.append(report.add_result("privacy", status, detail, ["privacy/checks.txt", *evidence]))
    return cases
