"""Report privacy across all YARD processes and preserve compiler failures."""

import re


SENSITIVE = ("tour-key", "first tour value", "replacement tour value", "secrets_tour/")
QUIT_TIMEOUT = {
    "issue": "YARD#3",
    "phase": "at shutdown",
    "after": {"app-shutdown": {}},
    "patterns": [{
        "target": "gpui::app",
        "message": "timed out waiting on app_will_quit",
        "source": r"^gpui::app$",
    }],
}


def shutdown_rules(report, os_name, home):
    pattern = QUIT_TIMEOUT["patterns"][0]
    for _, (_, group), event in report.trace_lines(home / "logs/lifecycle.jsonl"):
        if (event and event["level"] == "ERROR" and group["name"] != "app-shutdown"
                and report.matches_diagnostic(pattern, event["target"], event["message"])):
            return []
    return [{**QUIT_TIMEOUT, "os": os_name}]


def read_cases(report, os_name, names):
    # Use the shared trace-to-log matching and counts only for this tour.
    rules = report.DIAGNOSTICS["known_issues"]
    cases = []
    try:
        for name in names:
            directory = report.ROOT / name
            report.DIAGNOSTICS["known_issues"] = shutdown_rules(report, os_name, directory / "home")
            case = report.read_case(name, os_name)
            cases.append(case)
            restart = directory / "restart"
            if not restart.is_dir():
                continue
            report.DIAGNOSTICS["known_issues"] = shutdown_rules(report, os_name, restart / "home")
            detail, failed, environment, _, known = report.diagnostic_check(
                name, os_name, None, (), True, home=restart / "home"
            )
            case["detail"] += " Restart diagnostics. " + detail
            case["environment_error_count"] += environment
            for entry in known:
                entries = case.setdefault("known_issues", [])
                if entries:
                    entries[0]["count"] += entry["count"]
                else:
                    entries.append(entry)
            if failed:
                case["status"] = "FAIL"
        return cases
    finally:
        report.DIAGNOSTICS["known_issues"] = rules


def privacy(report, cases):
    evidence, failures, incomplete = [], [], []
    for case in cases:
        name = case["case"]
        directory = report.ROOT / name
        homes = [directory / "home"]
        if (directory / "restart").exists():
            homes.append(directory / "restart/home")
        if case["interaction_status"] == "BLOCKED":
            incomplete.append(name)
        for home in homes:
            logs = home / "logs"
            for filename in ("yard.log.old", "yard.log", "lifecycle.old.jsonl", "lifecycle.jsonl"):
                path = logs / filename
                relative = path.relative_to(report.ROOT).as_posix()
                if not path.is_file():
                    if filename not in ("yard.log.old", "lifecycle.old.jsonl"):
                        incomplete.append(name)
                    continue
                evidence.append(relative)
                content = path.read_text(encoding="utf-8-sig", errors="replace")
                if not content.strip() and filename == "lifecycle.jsonl":
                    incomplete.append(name)
                for number, line in enumerate(content.splitlines(), 1):
                    if any(term in line.casefold() for term in SENSITIVE):
                        failures.append(f"{relative}:{number} contains secret material")
                    if filename != "lifecycle.jsonl" and re.search(
                        r"\bERROR\s+\[[^]]*secrets?(?:::|\])", line
                    ):
                        failures.append(f"{relative}:{number} has a secrets ERROR")
                if filename == "lifecycle.jsonl":
                    for number, (_, group), line in report.trace_lines(path):
                        if group["name"] == "secret" and line and line["level"] == "ERROR":
                            failures.append(f"{relative}:{number} has a secret ERROR")

    if failures:
        status, detail = "FAIL", "\n".join(failures)
    elif incomplete:
        status = "BLOCKED"
        detail = "Incomplete log coverage in " + ", ".join(dict.fromkeys(incomplete)) + "."
    else:
        status, detail = "PASS", "No entry names, test values, or secret errors in the logs or traces."
    return report.add_result("privacy", status, detail, evidence)


def rows(report, feature, os_name):
    names = [name for name in feature["cases"][os_name] if name != "privacy"]
    cases = read_cases(report, os_name, names)
    build_log = report.ROOT / f"build-{feature['build_log']}.log"
    if build_log.is_file() and all(case["interaction_status"] == "BLOCKED" for case in cases):
        raw = build_log.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        output = raw.decode(encoding, errors="replace")
        diagnostics = list(re.finditer(r"(?m)^\s*(?:cargo(?:\.exe)?\s*:\s*)?error(?:\[E\d+\])?:", output))
        if diagnostics:
            # Put the compiler output first in the summary. The artifact keeps the full build.
            detail = output[diagnostics[0].start():].strip()
            cases.insert(0, report.add_result("build", "FAIL", detail, [build_log.name]))
            return cases + [report.add_result(
                "privacy", "BLOCKED", "The build failed before the tour could produce logs."
            )]

    cleanup = next(case for case in cases if case["case"] == "cleanup")
    checks = report.ROOT / "cleanup/checks.txt"
    if cleanup["interaction_status"] == "PASS" and checks.is_file():
        for line in checks.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("Cleanup completed"):
                cleanup["detail"] += " " + line
    return cases + [privacy(report, cases)]
