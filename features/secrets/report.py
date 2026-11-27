"""Report privacy across all YARD processes and preserve compiler failures."""

import re


SENSITIVE = ("tour-key", "first tour value", "replacement tour value", "secrets_tour/")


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
            for filename in ("yard.log.old", "yard.log", "lifecycle.jsonl"):
                path = logs / filename
                relative = path.relative_to(report.ROOT).as_posix()
                if not path.is_file():
                    if filename != "yard.log.old":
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
    cases = [report.read_case(name, os_name) for name in names]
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
