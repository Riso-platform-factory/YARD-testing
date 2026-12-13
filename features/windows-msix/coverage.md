# windows-msix (#38, part A) runner coverage

YARD `b17bca40bf48f46cf7611acd5986c0d94a84f24d`; `cargo xtask bundle windows --format msix --manifest-only` (`no_app_cases`, no desktop tour).
No Linux or Windows hand-test issues are opened yet (`issues: {"linux": 0, "windows": 0}`).

Part A adds `[release.windows.msix]` to `product.toml` and manifest-only preview output (`AppxManifest.xml` and the 50, 150, and 44 px PNG logos) on any host without compiling the application. On Linux and Windows, `features/windows-msix/checks.py` builds `xtask` once and runs both cases against temporary copies of `app/yard/product.toml` (with a copied relative icon) — never modifying YARD sources and never running `cargo build` of `yard`.

| Both systems | Required observations |
|---|---|
| `msix-manifest-preview` | Copies `app/yard/product.toml` + icon into a temp folder, adds `[release.windows.msix]` (test identity, planted `CN=` publisher, display name, non-zero major version override `1.2.3.0`) and one `[[file_types]]`, and runs `cargo xtask bundle windows --format msix --msix-profile <store\|sideload> --manifest-only --arch x64 --config <file> --out <folder>` for both profiles. Requires exit 0, no `Compiling` line, well-formed XML holding identity, publisher, version, `x64`, `Windows.Desktop` `10.0.19041.0`, `runFullTrust`, `packagedClassicApp`, `mediumIL`, the `yard` URL scheme and the file type each passing `"%1"`; three logos decoding cleanly as PNGs at 50, 150, and 44 px; on Windows, validates the manifest and logos with the Windows SDK's `MakeAppx.exe pack` (without `/nv`, using a staged x64 PE binary) when present on the runner image (and on Linux with `xmllint` against YARD's pinned MSIX schemas when present); `lifecycle.jsonl` (`XTASK_LIFECYCLE=info,xtask=debug,yard_build_config=debug`) has `bundle-windows{format=msix}` with `DEBUG` steps `manifest`, `assets`, `publish` in order, zero `WARN`/`ERROR` lines, no path other than the config's own in logs, and no planted publisher or manifest XML content in any output or log line. |
| `msix-refused` | Runs six invalid MSIX requests against temporary configs: `--format msix` without `[release.windows.msix]`, `--dev`, `--arch arm64`, `--msix-profile` without `--format msix`, a `store` version with major 0 (`0.1.0.0`), and a full MSIX build without `--manifest-only`. Requires non-zero exit before any compile (no `Compiling` line, no bundle/preview step printed), `--out` untouched (never created), `bundle-windows` logged with an `INFO` `refused: ...` line and zero `ERROR` lines in `lifecycle.jsonl` or `xtask.log`, no disallowed path in logs, and no planted publisher or manifest content leaked into stdout, stderr, or logs. |

## Deferred to parts B–D

Only part A (configuration parsing and manifest/logo preview) is checked here:

- **Part B:** packing into `.msix` with `MakeAppx.exe`, signing with `SignTool.exe` using a throwaway test certificate, and verifying unsigned or altered copies are refused.
- **Part C:** packaged run-time behavior (updater disabled, no explicit AppUserModelID override, autostart Run key skipped, redirected data paths).
- **Part D:** Windows runner install (`Add-AppxPackage`), installed manifest check, packaged launch with a real window, cold/warm URL scheme and file-association opens, uninstall (`Remove-AppxPackage`) leaving nothing registered, and the `examples/windows_msix_fixture/` fixture.
