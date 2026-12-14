"""Summarize linux-flatpak parts A–B (desktop metadata, AppStream, Flatpak) checks."""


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
        elif row["case"] == "flatpak-manifest":
            row["detail"] = (
                "Generated Flatpak manifest and `cargo-sources.json` from the clean pinned YARD "
                "checkout with `[release.linux]` metadata: verified `id`, Freedesktop 26.08 "
                "runtime/SDK and `rust-stable` extension, `command`, exact minimal `finish-args` "
                "(no network without `network = true`, adding only `--share=network` with it; "
                "never home, host, session or system bus), `file` sources and `PRODUCT_CONFIG`; "
                "`desktop-file-validate` and `appstreamcli validate --no-net` passed on staged "
                "files; `flatpak-builder-lint manifest` reported no unexpected errors or warnings."
            )
        elif row["case"] == "flatpak-build-run":
            row["detail"] = (
                "Built the Flatpak offline from `cargo-sources.json` with `flatpak-builder`, "
                "installed it for the user, verified `flatpak info --show-permissions` matches "
                "the manifest's exact minimal permissions, ran the sandboxed app headless under "
                "X11 until a visible window and `~/.var/app/<id>/data/yard/logs/lifecycle.jsonl` "
                "appeared, confirmed the updater stopped on `/.flatpak-info` with no update check, "
                "and removed the installed app and user Flatpak data."
            )
    return cases
