# linux-flatpak (#39) runner coverage

YARD `2aa97f4ebf7fd0232fbcf255cdc10b0ec3228023`; `cargo xtask bundle linux` (`no_app_cases`, no desktop tour).
No Linux or Windows hand-test issues are opened (`issues: {"linux": 0, "windows": 0}`).

Part A covers Linux desktop entry metadata (`Comment`, `Categories`, `StartupWMClass`) and AppStream metainfo (`share/metainfo/<identifier>.metainfo.xml`) generated from `[release.linux]` in `product.toml`. On Linux, `features/linux-flatpak/checks.py` builds `xtask` once and runs all three cases in one shared `CARGO_TARGET_DIR` (so Cargo compiles release dependencies once and reuses them across cases, reuses the exact `yard` build across the two determinism runs of `linux-metadata-bundle`, and compiles nothing for `linux-metadata-refused`). The workflow provisions `desktop-file-utils` and `appstream` on Ubuntu when `linux-flatpak` is selected.

| Linux case | Required observations |
|---|---|
| `linux-metadata-bundle` | Copies `app/yard/product.toml` into a temporary folder with a copied relative icon, appends `[release.linux]` with a comment requiring Desktop Entry Specification escaping (leading/trailing spaces, backslash, tab, semicolon, and a planted marker), categories `["Utility", "Office"]`, and a case-authored AppStream metainfo template (summary, description, metadata and project licences, developer, screenshot, OARS 1.1 content rating, dated release, placeholder name/launchable, and `<id>vn.risotech.yard</id>`). Runs `cargo xtask bundle linux --config <file> --out <tmp>` twice against the same config with `XTASK_LIFECYCLE=info,xtask=debug,yard_build_config=debug`. Unpacks each tarball and verifies `Comment`, `Categories`, `StartupWMClass`, `install.sh` lines, and `desktop-file-validate` exit 0; verifies `share/metainfo/vn.risotech.yard.metainfo.xml` fills product `id`, `name`, `version`, and `launchable` while preserving all other template content and passes `appstreamcli validate --no-net` with exit 0; verifies `bundle-linux` logs `DEBUG` `metadata` (`categories=2, comment=true, metainfo=true`), zero `WARN`/`ERROR` lines, no path other than the config's own in any span/event, and no planted comment or template tokens in any log or output stream; verifies both runs produce byte-identical desktop entry, metainfo XML, and `install.sh`. |
| `linux-metadata-refused` | Runs five invalid `[release.linux]` fixtures: `categories = ["Audio"]` (missing `AudioVideo`), unregistered category `["Utility", "NotACategory"]`, additional category with no main category `["TextEditor"]`, a metainfo template whose `<id>` contradicts `vn.risotech.yard`, and a missing metainfo template path. Each must exit non-zero before any compile (no `Compiling` line, no post-config step lines), leave `--out` untouched, name the exact field in backticks on `stderr`, log an `INFO` refusal with zero `ERROR` lines in `lifecycle.jsonl` and `xtask.log`, and leak no extra path, planted comment, or template XML in any log or output stream. |
| `linux-metadata-absent` | Runs `cargo xtask bundle linux --out <tmp>` against the unchanged `app/yard/product.toml`. Unpacks the tarball and verifies the desktop entry gains only `StartupWMClass=vn.risotech.yard` (exact expected key set, no `Comment`, no `Categories`) and passes `desktop-file-validate`, no `share/metainfo` directory or `.metainfo.xml` file exists in `yard.app` or the tarball, and the trace logs `metadata` (`categories=0, comment=false, metainfo=false`) with zero `WARN`/`ERROR` and no path other than `app/yard/product.toml`. |

## Linux-only feature handling in the runner frame

`feature.json` sets `"cases": {"linux": [...], "windows": []}` and `"tour": null`. The shared runner frame handles this without changes to shared scripts:

- `scripts/features.py` accepts an empty `cases.windows` list, emits all three Linux cases for `linux`, emits the feature entry with empty `cases.windows` for `windows`, and skips issue recording because both issue numbers are `0`.
- `scripts/windows.ps1` runs `git checkout --detach <commit>` (no app build because `tour` is `null`) and invokes `features/linux-flatpak/checks.py`, which detects a non-Linux host and returns `0` cleanly without creating case folders.
- `scripts/results.py render windows` calls `features/linux-flatpak/report.py::rows`, which iterates `feature["cases"]["windows"]` (`[]`) and returns `[]`; `results.py verify` exits `0` both in a multi-feature wave 7 run and when `linux-flatpak` is selected alone.

## Later parts (B–D)

Flatpak manifest generation and offline Flatpak builds, `.deb` and `.rpm` packaging, install/upgrade/remove checks in disposable Debian-family and Fedora environments, and the sandboxed Flatpak run (file chooser, open URI, file association) are parts B–D.
