"""Summarize linux-flatpak parts A–C (desktop metadata, AppStream, Flatpak, .deb, .rpm) checks."""

import json


def _case_finding(report, case_name):
    root = getattr(report, "ROOT", None)
    if root is None:
        return None
    analysis_path = root / case_name / "dependency-analysis.json"
    if not analysis_path.is_file():
        return None
    try:
        data = json.loads(analysis_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("yard_finding") or None


def rows(report, feature, os_name):
    cases = [report.read_case(name, os_name) for name in feature["cases"][os_name]]
    for row in cases:
        if row["status"] != "PASS":
            continue
        case_name = row["case"]
        original_detail = (row.get("detail") or "").strip()
        if case_name == "linux-metadata-bundle":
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
        elif case_name == "linux-metadata-refused":
            row["detail"] = (
                "Refused all 5 invalid `[release.linux]` fixtures (`[\"Audio\"]` without "
                "`AudioVideo`, unregistered category, additional category with no main category, "
                "metainfo template with contradicting `<id>`, and missing metainfo template path) "
                "before compiling, naming the failing field, leaving `--out` untouched, logging "
                "`INFO` refusals with no `ERROR`, and leaking no extra paths or planted content."
            )
        elif case_name == "linux-metadata-absent":
            row["detail"] = (
                "Bundled unchanged `app/yard/product.toml` on Linux: desktop entry gained only "
                "`StartupWMClass` (no `Comment` or `Categories`) and passed `desktop-file-validate`, "
                "no `share/metainfo` file was written, and trace logged `metadata` with zero "
                "categories and `comment=false`, `metainfo=false` with no extra paths."
            )
        elif case_name == "flatpak-manifest":
            summary = (
                "Generated Flatpak manifest, `vendor.tar` (uncompressed deterministic ustar archive "
                "with verified SHA-256), and `cargo-config.toml` from `cargo vendor --locked "
                "--versioned-dirs` at the clean pinned YARD checkout: verified `id`, Freedesktop "
                "26.08 runtime/SDK and `rust-stable` extension, `command`, exact minimal "
                "`finish-args` (no network without `network = true`, adding only `--share=network` "
                "with it; never home, host, session or system bus), `archive`/`file` sources and "
                "`PRODUCT_CONFIG`; `desktop-file-validate` and `appstreamcli validate --no-net` "
                "passed on staged files; `flatpak-builder-lint manifest` reported no unexpected "
                "errors or warnings."
            )
            if original_detail and original_detail.lower() != "ok":
                row["detail"] = f"{summary} ({original_detail})"
            else:
                row["detail"] = summary
        elif case_name == "flatpak-build-run":
            summary = (
                "Built the Flatpak offline from `vendor.tar` and `cargo-config.toml` with "
                "`flatpak-builder`, installed it for the user, verified `flatpak info "
                "--show-permissions` matches the manifest's exact minimal permissions, ran the "
                "sandboxed app headless under X11 until a visible window and "
                "`~/.var/app/<id>/data/yard/logs/lifecycle.jsonl` appeared, confirmed the updater "
                "stopped on `/.flatpak-info` with no update check, and removed the installed app "
                "and user Flatpak data."
            )
            if original_detail and original_detail.lower() != "ok":
                row["detail"] = f"{summary} ({original_detail})"
            else:
                row["detail"] = summary
        elif case_name == "linux-package-deb":
            summary = (
                "Bundled `.deb` packages (`0.1.0` and `0.1.1`) via `cargo-deb --no-build`, "
                "inspected with `dpkg-deb -I/-c/-x` (files under `/usr/bin` and `/usr/share` "
                "including desktop entry, icons, MIME, metainfo, and `/usr/share/doc/<name>/copyright`, "
                "no `install.sh`, version, maintainer, description, and binary-linked `Depends`), "
                "and verified install, headless `xvfb-run` execution, upgrade, and `apt-get remove` "
                "in a disposable `debian:stable-slim` container."
            )
            finding = _case_finding(report, case_name)
            parts = [summary]
            if original_detail and original_detail.lower() != "ok":
                parts.append(original_detail)
            elif finding:
                parts.append(finding)
            row["detail"] = " ".join(parts)
        elif case_name == "linux-package-rpm":
            summary = (
                "Bundled `.rpm` packages (`0.1.0` and `0.1.1`) via `cargo-generate-rpm`, "
                "inspected with `rpm -qip/-qlp/-qRp` (files under `/usr/bin` and `/usr/share` "
                "including desktop entry, icons, MIME, metainfo, and `/usr/share/licenses/<name>/LICENSE`, "
                "no `install.sh`, version, licence, description, and binary-linked `Requires`), "
                "and verified install, headless `xvfb-run` execution, upgrade, and `dnf remove` "
                "in a disposable `fedora:latest` container."
            )
            finding = _case_finding(report, case_name)
            parts = [summary]
            if original_detail and original_detail.lower() != "ok":
                parts.append(original_detail)
            elif finding:
                parts.append(finding)
            row["detail"] = " ".join(parts)
    return cases
