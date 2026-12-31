"""Audit the autostart trace and diagnostics from every tour process."""

import re

from logs import diagnostic_paths, lifecycle_paths, read_log_text


AUDIT = "privacy-and-errors"
LOG_LINE = re.compile(r"^\S+\s+(TRACE|DEBUG|INFO|WARN|ERROR)\s+\[([^]]+)\]\s+(.*)$")


def audit_process(report, directory, wanted, coverage, evidence, failures):
    label = directory.relative_to(report.ROOT).as_posix()
    paths_file = directory / "privacy-paths.txt"
    private = (paths_file.read_text(encoding="utf-8-sig").splitlines()
               if paths_file.is_file() else [])
    if len(private) < 2:
        coverage.append(f"{label}: executable or home path was not observed")

    def normalized(text):
        return re.sub(r"/+", "/", text.casefold().replace("\\", "/"))

    sensitive = [normalized(path) for path in private if path.strip()]

    def inspect(number, path, *parts):
        if any(value in normalized(str(part)) for part in parts for value in sensitive):
            failures.append(f"{path.relative_to(report.ROOT).as_posix()}:{number} contains a private path")

    logs = directory / "home/logs"
    if label == "path-mismatch":
        # The drivers record the running executable first and append the stale
        # program last. Other groups legitimately record files under YARD_HOME.
        if len(sensitive) < 4:
            coverage.append(f"{label}: missing executable or fixture path")
        else:
            programs = (sensitive[0], sensitive[-1])
            paths = [*diagnostic_paths(logs), *lifecycle_paths(logs),
                     directory / "stdout.log", directory / "stderr.log"]
            for path in paths:
                if not path.is_file():
                    continue
                for number, line in enumerate(read_log_text(path).splitlines(), 1):
                    if any(program in normalized(line) for program in programs):
                        failures.append(f"{path.relative_to(report.ROOT).as_posix()}:{number} contains an executable path")
                        break

    trace = logs / "lifecycle.jsonl"
    found = False
    for number, (_, group), event in report.trace_lines(trace):
        found = True
        autostart = group["name"].startswith("autostart-")
        if autostart:
            inspect(number, trace, group["fields"])
        if event and (autostart or event["level"] == "ERROR"):
            inspect(number, trace, event["message"], event["fields"], event["target"])
        if autostart and event and group["fields"].get("extension") == "autostart_tour":
            key = (group["name"], event["level"], event["message"])
            if key in wanted and wanted[key] is None:
                wanted[key] = f"{trace.relative_to(report.ROOT).as_posix()}:{number}"
    if found:
        evidence.append(trace.relative_to(report.ROOT).as_posix())
    else:
        coverage.append(f"{label}: lifecycle trace is missing")

    for name in ("yard.log", "yard.log.old"):
        path = logs / name
        if not path.is_file():
            if name == "yard.log":
                coverage.append(f"{label}: yard.log is missing")
            continue
        evidence.append(path.relative_to(report.ROOT).as_posix())
        for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
            record = LOG_LINE.match(line)
            if record:
                level, target, message = record.groups()
                if level == "ERROR" or "autostart" in target.casefold():
                    # The source location in the log prefix is not the error text.
                    inspect(number, path, message)


def rows(report, feature, os_name):
    wanted = {
        ("autostart-status", "DEBUG", "checked"): None,
        ("autostart-set", "DEBUG", "updated"): None,
    }
    if os_name == "windows":
        wanted["autostart-set", "INFO", "refused"] = None
    evidence, failures, coverage = [], [], []
    cases = []
    for name in feature["cases"][os_name]:
        if name == AUDIT:
            continue
        case = report.read_case(name, os_name)
        cases.append(case)
        directory = report.ROOT / name
        audit_process(report, directory, wanted, coverage, evidence, failures)
        diagnostic, failed, _, _, _ = report.diagnostic_check(name, os_name, None, (), True)
        if failed:
            failures.append(f"{name}: {diagnostic}")

        restart = directory / "restart"
        if restart.is_dir():
            audit_process(report, restart, wanted, coverage, evidence, failures)
            diagnostic, failed, environment, _, known = report.diagnostic_check(
                name, os_name, None, (), True, home=restart / "home",
            )
            case["environment_error_count"] += environment
            case.setdefault("known_issues", []).extend(known)
            if failed:
                failures.append(f"{name} restart: {diagnostic}")
                case["status"] = "FAIL"
                case["detail"] += f" Restart diagnostics: {diagnostic}"
        if case["interaction_status"] == "BLOCKED":
            coverage.append(f"{name}: {case['detail']}")

    missing = [f"{group} {event}" for (group, _, event), location in wanted.items() if location is None]
    evidence = [*(location for location in wanted.values() if location), *evidence]
    if missing:
        message = "Missing trace events: " + ", ".join(missing) + "."
        (coverage if coverage else failures).append(message)
    if failures:
        status, detail = "FAIL", "\n".join(failures + coverage)
    elif coverage:
        status, detail = "BLOCKED", "\n".join(coverage)
    else:
        status = "PASS"
        detail = "Observed checked and updated in the trace."
        if os_name == "windows":
            detail = "Observed checked, updated, and refused in the trace."
        detail += " No private paths in autostart events or error text and no unlisted ERROR."
        detail += " Neither executable path appeared in the path-mismatch logs."

    build_log = report.ROOT / f"build-{feature['build_log']}.log"
    if all("Checkout or build failed." in case["detail"] for case in cases) and build_log.is_file():
        evidence.append(build_log.name)
        raw = build_log.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        output = raw.decode(encoding, errors="replace")
        error = re.search(r"(?m)^\s*(?:cargo(?:\.exe)?\s*:\s*)?error(?:\[E\d+\])?:", output)
        if error:
            cases.insert(0, report.add_result("build", "FAIL", output[error.start():].strip(), [build_log.name]))
    return [*cases, report.add_result(AUDIT, status, detail, evidence)]
