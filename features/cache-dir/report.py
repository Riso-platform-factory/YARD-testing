"""Attach cache artifacts from both explicit and platform directories."""

def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        directory = report.ROOT / row["case"]
        fixtures = sorted(directory.rglob("hello.txt"))
        obstruction = directory / "home/cache/cache_tour"
        if obstruction.is_file():
            fixtures.append(obstruction)
        row["evidence"].extend(p.relative_to(report.ROOT).as_posix() for p in fixtures)
    return cases
