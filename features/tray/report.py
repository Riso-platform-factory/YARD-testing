"""Report build output, crashes, and diagnostics for the tray tour."""

import re

AUDIT = "privacy-and-errors"
BUILD_BLOCK = "Checkout or build failed."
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
CRASH = re.compile(r"panicked at|fatal runtime error|segmentation fault|core dumped|access violation", re.I)


def log_text(path):
    raw = path.read_bytes()
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    return raw.decode(encoding, errors="replace")


def case_with_diagnostics(report, os_name, name):
    logs = report.ROOT / name / "home/logs"
    pattern = QUIT_TIMEOUT["patterns"][0]
    rules = report.DIAGNOSTICS["known_issues"]
    shutdown_only = not any(
        event and event["level"] == "ERROR" and group["name"] != "app-shutdown"
        and report.matches_diagnostic(pattern, event["target"], event["message"])
        for _, (_, group), event in report.trace_lines(logs / "lifecycle.jsonl")
    )
    if shutdown_only:
        report.DIAGNOSTICS["known_issues"] = rules + [{**QUIT_TIMEOUT, "os": os_name}]
    try:
        case = report.read_case(name, os_name)
        detail, failed, _, _, _ = report.diagnostic_check(name, os_name, None, (), True)
    finally:
        report.DIAGNOSTICS["known_issues"] = rules

    directory = report.ROOT / name
    for filename in ("stderr.log", "stdout.log", "checks.txt"):
        path = directory / filename
        if path.is_file():
            lines = log_text(path).splitlines()
            for index, line in enumerate(lines):
                if CRASH.search(line):
                    excerpt = "\n".join(lines[index:index + 10])
                    case["status"] = "FAIL"
                    case["detail"] += f" Crash output from {filename}:\n{excerpt}"
                    break
    return case, detail if failed else ""


def rows(report, feature, os_name):
    names = [name for name in feature["cases"][os_name] if name != AUDIT]
    build_log = report.ROOT / f"build-{feature['build_log']}.log"
    output = log_text(build_log) if build_log.is_file() else ""
    wiring_note = next((line for line in output.splitlines()
                        if line.startswith("The runner wired tray_tour ")), "")
    cases, errors, missing, evidence = [], [], [], []
    watcher_blocked = False
    for name in names:
        case, diagnostic = case_with_diagnostics(report, os_name, name)
        if wiring_note:
            case["detail"] += f" {wiring_note}"
            case["evidence"].append(build_log.name)
        cases.append(case)
        if diagnostic:
            errors.append(f"{name}: {diagnostic}")
        if name in ("watcher", "late-watcher") and case["interaction_status"] == "BLOCKED" and "fixture" in case["detail"]:
            watcher_blocked = True
            continue
        for filename in ("yard.log.old", "yard.log", "lifecycle.old.jsonl", "lifecycle.jsonl"):
            path = report.ROOT / name / "home/logs" / filename
            if path.is_file() and path.stat().st_size:
                evidence.append(path.relative_to(report.ROOT).as_posix())
            elif filename not in ("yard.log.old", "lifecycle.old.jsonl") and name not in missing:
                missing.append(name)

    if all(case["interaction_status"] == "BLOCKED" and BUILD_BLOCK in case["detail"] for case in cases):
        lines = output.splitlines()
        first_error = next((i for i, line in enumerate(lines)
                            if re.match(r"\s*(?:[\w.]+\s*:\s*)?(?:error(?:\[E\d+\])?|fatal):", line)), None)
        detail = "\n".join(lines[first_error:] if first_error is not None else lines[-30:]).strip()
        build = report.add_result("build", "FAIL", detail or "Checkout or build failed with no output.",
                                  [build_log.name] if build_log.is_file() else [])
        audit = report.add_result(AUDIT, "BLOCKED", "The build failed before the tour could produce logs.")
        return [build, *cases, audit]

    if errors:
        status, detail = "FAIL", "\n".join(errors)
    elif missing:
        status, detail = "BLOCKED", "Incomplete YARD log or trace coverage in " + ", ".join(missing) + "."
    else:
        status, detail = "PASS", "No unexpected ERROR events in the available YARD logs or lifecycle traces."
        if watcher_blocked:
            detail += " The optional watcher fixture did not start."
    return [*cases, report.add_result(AUDIT, status, detail, evidence)]
