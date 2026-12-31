def rows(report, feature, os_name):
    names = feature["cases"][os_name]
    cases = [report.read_case(name, os_name) for name in names if name != "no-sql-in-logs"]
    name = "no-sql-in-logs"
    directory = report.ROOT / name
    try:
        status, detail = (directory / "result.txt").read_text(encoding="utf-8-sig").split("\n", 1)
    except (OSError, ValueError):
        status, detail = "BLOCKED", "No log scan result was written. See setup and build logs."
    evidence = sorted({
        path for case in cases for path in case["evidence"]
        if path.endswith(("/yard.log", "/yard.log.old", "/lifecycle.jsonl", "/lifecycle.old.jsonl", "/stderr.log", "/second-stderr.log"))
    })
    if (directory / "checks.txt").is_file():
        evidence.insert(0, f"{name}/checks.txt")
    cases.append(report.add_result(name, status.strip(), detail.strip(), evidence))
    return cases
