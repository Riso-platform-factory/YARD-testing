"""Summarize linux-flatpak part A (desktop metadata and AppStream metainfo) checks."""


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        if row["status"] != "PASS":
            continue
        if row["case"] == "linux-metadata-bundle":
            row["detail"] = (
                "Bundled Linux tarball with `[release.linux]` comment (requiring escaping), "
                "`Utility;Office;` categories, and an AppStream metainfo template: unpacked "
                "desktop entry has escaped `Comment`, `Categories`, and `StartupWMClass` and "
                "passes `desktop-file-validate`; `share/metainfo/vn.risotech.yard.metainfo.xml` "
                "fills product id, name, version, and launchable while preserving template content "
                "and passes `appstreamcli validate --no-net`; `bundle-linux` trace logged `metadata` "
                "counts with no extra paths and no planted comment text; two runs produced "
                "byte-identical desktop entry and metainfo."
            )
        elif row["case"] == "linux-metadata-refused":
            row["detail"] = (
                "Refused all 5 invalid `[release.linux]` fixtures (`[\"Audio\"]` without "
                "`AudioVideo`, unregistered category, additional category with no main category, "
                "metainfo template with contradicting `<id>`, and missing metainfo template path) "
                "before compiling, naming the failing field, leaving `--out` untouched, logging "
                "`INFO` refusals with no `ERROR`, and leaking no extra paths or planted content."
            )
        elif row["case"] == "linux-metadata-absent":
            row["detail"] = (
                "Bundled unchanged `app/yard/product.toml` on Linux: desktop entry gained only "
                "`StartupWMClass` (no `Comment` or `Categories`) and passed `desktop-file-validate`, "
                "no `share/metainfo` file was written, and trace logged `metadata` with zero "
                "categories and `comment=false`, `metainfo=false` with no extra paths."
            )
    return cases
