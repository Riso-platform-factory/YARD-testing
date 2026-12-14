"""Summarize linux-flatpak parts A–D (desktop metadata, AppStream, Flatpak, portals, fixture, .deb, .rpm) checks."""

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
                "Bundled Linux tarballs from both the escaping/determinism config and "
                "`examples/linux_packaging_fixture/product.toml` (with `.yardnote` MIME data): "
                "unpacked desktop entries have `Comment`, `Categories`, `StartupWMClass`, and "
                "`MimeType` and pass `desktop-file-validate`; "
                "`share/metainfo/vn.risotech.yard.metainfo.xml` fills product id, name, version, "
                "and launchable while preserving template content and passes "
                "`appstreamcli validate --no-net`; `bundle-linux` traces had zero leaks and two "
                "escaping runs were byte-identical."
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
                "Verified `examples/linux_packaging_fixture/product.toml` `--manifest-only` preview "
                "and full Flatpak bundle (`vendor.tar` SHA-256 + `cargo-config.toml`) at the clean "
                "pinned YARD checkout: verified `id`, Freedesktop 26.08 runtime/SDK and "
                "`rust-stable` extension, `command`, exact minimal `finish-args` (no network without "
                "`network = true`, adding only `--share=network` with it; never home, host, session "
                "or system bus), `.yardnote` MIME data, `archive`/`file` sources (including "
                "`flatpak-license.txt` matching the real licence file when `license_file` is set), "
                "`PRODUCT_CONFIG`, `share/icons/hicolor/512x512/apps/<id>.png` with no larger icon, "
                "`desktop-file-validate`, `appstreamcli validate --no-net`, and "
                "`flatpak-builder-lint manifest`."
            )
            if original_detail and original_detail.lower() != "ok":
                row["detail"] = f"{summary} ({original_detail})"
            else:
                row["detail"] = summary
        elif case_name == "flatpak-build-run":
            summary = (
                "Built the fixture Flatpak offline from `vendor.tar` and `cargo-config.toml` with "
                "`flatpak-builder` (with host `elfutils`/`eu-strip`), installed it for `--user`, "
                "verified `flatpak info --show-permissions` matches the manifest's minimal "
                "permissions (accepting Flatpak <=1.16 backcompat `x11` only alongside `fallback-x11`), "
                "verified `share/icons/hicolor/512x512/apps/<id>.png` with no larger "
                "icon in both staged output and the installed app, ran the sandboxed app headless "
                "under X11 until a visible window and "
                "`~/.var/app/<id>/data/yard/logs/lifecycle.jsonl` appeared, and confirmed no update "
                "check or HTTP request was made."
            )
            if original_detail and original_detail.lower() != "ok":
                row["detail"] = f"{summary} ({original_detail})"
            else:
                row["detail"] = summary
        elif case_name == "flatpak-portals":
            summary = (
                "Verified sandboxed Flatpak portals on X11 with the GTK portal: minimal permissions "
                "(`flatpak info --show-permissions`), exported desktop entry `MimeType` including "
                "`application/x-yard-fixture-note` with `--file-forwarding`, `.yardnote` file "
                "association delivered via `org.freedesktop.portal.Documents` into the running app "
                "(`instance-request` + `files-open`, host path absent from YARD logs), and in-app "
                "`Show folder` driven by `xdotool` reaching `org.freedesktop.portal.OpenURI.OpenDirectory` "
                "(not a host command); in-app `FileChooser` and web-link `OpenURI` remain hand tests."
            )
            if original_detail and original_detail.lower() != "ok":
                row["detail"] = f"{summary} ({original_detail})"
            else:
                row["detail"] = summary
        elif case_name == "linux-package-deb":
            summary = (
                "Bundled fixture `.deb` (`0.1.0` from `examples/linux_packaging_fixture/product.toml` "
                "and `0.1.1` upgrade copy) via `cargo-deb --no-build`, inspected with `dpkg-deb -I/-c/-x` "
                "(files under `/usr/bin` and `/usr/share` including desktop entry, icons, `.yardnote` "
                "MIME, metainfo, `/usr/share/doc/<name>/copyright`, all third-party notices, no "
                "`install.sh`, and binary-linked `Depends`), and verified install (after removing "
                "`debian:stable-slim`'s `/usr/share/doc` dpkg `path-exclude`), headless `xvfb-run` "
                "execution, upgrade, and `apt-get remove` in a disposable `debian:stable-slim` container."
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
                "Bundled fixture `.rpm` (`0.1.0` from `examples/linux_packaging_fixture/product.toml` "
                "and `0.1.1` upgrade copy) via `cargo-generate-rpm`, inspected with `rpm -qip/-qlp/-qRp` "
                "and `bsdtar`/`rpm2archive` payload extraction (files under `/usr/bin` and `/usr/share` "
                "including desktop entry, icons, `.yardnote` MIME, metainfo, `/usr/share/licenses/<name>/LICENSE`, "
                "all third-party notices, no `install.sh`, and binary-linked `Requires`), and verified "
                "install (after clearing `fedora:latest`'s `tsflags=nodocs` when present), headless "
                "`xvfb-run` execution, upgrade, and `dnf remove` in a disposable `fedora:latest` container."
            )
            finding = _case_finding(report, case_name)
            parts = [summary]
            if original_detail and original_detail.lower() != "ok":
                parts.append(original_detail)
            elif finding:
                parts.append(finding)
            row["detail"] = " ".join(parts)
    return cases
