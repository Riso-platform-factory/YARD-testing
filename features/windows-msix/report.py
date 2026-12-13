"""Summarize windows-msix part A manifest preview checks on Linux and Windows."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        if row["status"] != "PASS":
            continue
        if row["case"] == "msix-manifest-preview":
            validator = (
                "validated with Windows SDK `MakeAppx.exe` when available, "
                if os_name == "windows"
                else ""
            )
            row["detail"] = (
                "MSIX manifest preview (`store` and `sideload`) exited 0 without compiling, "
                "produced well-formed `AppxManifest.xml` with identity, publisher, version, "
                "`x64`, `Windows.Desktop` 10.0.19041.0, `runFullTrust`, `packagedClassicApp`, "
                "`mediumIL`, URL scheme and file type with `\"%1\"`, decoded 50/150/44 px PNG "
                f"logos, {validator}logged `bundle-windows{{format=msix}}` with `manifest`, "
                "`assets`, `publish` steps, and leaked no extra paths or planted publisher."
            )
        elif row["case"] == "msix-refused":
            row["detail"] = (
                "Refused all 6 invalid MSIX requests (missing table, `--dev`, `--arch arm64`, "
                "`--msix-profile` without `--format msix`, Store major 0, and full MSIX without "
                "`--manifest-only`) before compiling, left `--out` untouched, logged INFO "
                "refusals with no ERROR, and leaked no extra paths or planted publisher."
            )
    return cases
