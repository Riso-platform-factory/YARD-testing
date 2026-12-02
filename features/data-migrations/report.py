"""Expose saved files and backups alongside migration verdicts."""

def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        directory = report.ROOT / row["case"] / "home/data"
        for name in ("state.json", "window.json", "state.json.corrupt.bak"):
            path = directory / name
            ref = path.relative_to(report.ROOT).as_posix()
            if path.is_file() and ref not in row["evidence"]:
                row["evidence"].append(ref)
    return cases
