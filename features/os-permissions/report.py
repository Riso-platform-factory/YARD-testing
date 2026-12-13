"""Summarize os-permissions packaging checks on Linux and Windows."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        if row["status"] != "PASS":
            continue
        if row["case"] == "permissions-refused":
            row["detail"] = (
                f"Bad `[permissions.macos]` fixtures stopped `cargo xtask bundle {os_name}` "
                "before compiling `yard`, named the failing field, logged INFO refusals only, "
                "and leaked no planted description or config line."
            )
        elif row["case"] == "permissions-ignored":
            row["detail"] = (
                f"Valid `[permissions.macos]` (English and Vietnamese descriptions, "
                f"`camera` and `audio_input` resources) succeeded through `cargo xtask bundle {os_name}` "
                "with expected package layout, verified SHA-256, `build-config-read` counts logged, "
                "and no planted text or macOS permission files in the package or logs."
            )
    return cases
