"""Summarize windows-forced-colors runner cases on Linux and Windows."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        case_dir = report.ROOT / row["case"]
        for extra in sorted(case_dir.glob("live-*-syscolors.json")):
            rel = extra.relative_to(report.ROOT).as_posix()
            if rel not in row["evidence"]:
                row["evidence"].append(rel)
        if row["status"] != "PASS":
            continue
        case = row["case"]
        if case == "forced-colors-live":
            note = (
                "Switched Windows contrast themes live (Aquatic, Desert, Dusk, Night sky, and off) "
                "without restarting YARD, verified 8 swatch pixels, card text/swatch labels, hovered "
                "Resting row, open menu, post-close File item, and focused/selected Settings row against "
                "independent GetSysColor reads, verified notification palette reads and log privacy, "
                "and restored the original theme. See coverage.md for hand tests."
            )
        elif case == "forced-colors-transition":
            note = (
                "Pressed Second, Duplicate, Off, and First through accessibility; verified 1 a11y-apply and "
                "1 color-snapshot per real change, 0 for Duplicate, and log privacy. See coverage.md for hand tests."
            )
        elif case == "forced-colors-unavailable":
            note = (
                "Opened card with bundled high-contrast fallback (forced_colors=false), expected single handled "
                "palette-unavailable WARN, and verified log privacy. See coverage.md for hand tests."
            )
        else:
            note = (
                "Fixed-palette smoke verified card title/status, 8 swatches, card text/swatch labels, "
                "hovered Resting row, post-close File item, init/a11y-apply/color-snapshot groups, "
                "and log privacy. See coverage.md for hand tests."
            )
        row["detail"] = f"{row['detail']} {note}"
    return cases
