"""Summarize diagnostic coverage across the close-guard interactions."""


def rows(report, feature, os_name):
    names = [name for name in feature["cases"][os_name] if name != "no-errors"]
    cases = [report.read_case(name, os_name) for name in names]
    errors, incomplete, evidence = [], [], []
    for name, case in zip(names, cases):
        directory = report.ROOT / name
        logs = directory / "home/logs"
        _, failed, _, restarts, _ = report.diagnostic_check(name, os_name, None, [], True)
        if failed:
            errors.append(name)
        if (case["interaction_status"] != "PASS" or restarts or
                not (logs / "yard.log").is_file() or
                not any((logs / file).is_file() for file in ("lifecycle.old.jsonl", "lifecycle.jsonl"))):
            incomplete.append(name)
        check = directory / "diagnostic-check.txt"
        if check.is_file():
            evidence.append(check.relative_to(report.ROOT).as_posix())
    if errors:
        status, detail = "FAIL", "Unexpected ERROR entries in " + ", ".join(errors) + "."
    elif incomplete:
        status, detail = "BLOCKED", "Incomplete interaction or log coverage in " + ", ".join(incomplete) + "."
    else:
        status, detail = "PASS", "No unexpected ERROR entries in yard.log or lifecycle traces."
    return cases + [report.add_result("no-errors", status, detail, evidence)]
