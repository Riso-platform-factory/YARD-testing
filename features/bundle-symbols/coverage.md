# bundle-symbols (#200) runner coverage

YARD `239282a78112d994d8621320d17e078914319792`. Select `bundle-symbols,windows-msix` in **YARD desktop tours** for all five package formats. These checks are runner only. They open no tour and need no hand-test issues.

| Case | Command and required observations |
|---|---|
| `symbols-tarball` | Run `cargo xtask bundle linux --package yard --format tarball` with the Linux fixture. Extract the tarball and inspect `yard.app/bin/yard`. |
| `symbols-deb` | Run the same command with `--format deb`. Extract the package with `dpkg-deb -x` and inspect `usr/bin/yard`. |
| `symbols-rpm` | Use `--format rpm`. Extract with `bsdtar -xf` and inspect `usr/bin/yard`. The shared `linux-flatpak` extractor avoids Ubuntu 24.04’s `rpm2cpio` failure. It falls back to `rpm2archive -n` followed by `tar -xf`, then to extraction inside `fedora:latest` with Docker. |
| `symbols-inno` | Run `cargo xtask bundle windows --package yard` using a temporary product named `SymbolProbe` with its own identifier and URL scheme. Require the final CLI line to name `SymbolProbe-0.1.0-windows-x86_64-symbols`. Its only file must be identical to Cargo's `release/yard.pdb`. Read the portable executable's PE debug directory and compare the CodeView name, GUID and age with the published file and its MSF 7 info stream. Install silently into a temporary directory, compare the installed executable with the portable copy and uninstall even if inspection fails. Reject PDBs anywhere in the zip or installed payload. |
| [`msix-pack-store` and `msix-pack-sideload`](../windows-msix/coverage.md) | The existing Windows SDK pack cases check the separate x86_64 symbols folder, its single PDB, its printed path and the absence of PDBs in either MSIX. |

All three Linux cases use `--config examples/linux_packaging_fixture/product.toml` and a fresh `--out`. The extracted executable must have a nonempty `.debug_line` section (`readelf -SW`) and the same build ID as Cargo's `release/yard` (`readelf -n`). Full `.debug_info` is optional.

Ubuntu provides tar and dpkg. The workflow installs binutils, rpm and `libarchive-tools` (for `bsdtar`) through apt, and shares the cached `cargo install --locked` builds of cargo-deb 3.8.0 and cargo-generate-rpm 0.21.1 with `linux-flatpak`. Windows uses the runner's Inno Setup compiler or installs it with Chocolatey if missing. PE and PDB inspection uses only Python's standard library.

Each new case records its verdict in `result.txt` and the command, lifecycle and diagnostic checks, and observed identifiers in `checks.txt`. The runner checks the fresh bundle trace and new diagnostic lines for errors. For Linux extraction failures, `checks.txt` includes a bounded stderr excerpt with paths and credential assignments redacted, even when an RPM fallback succeeds. The RPM case also records which extractor succeeded. Raw tool output, binaries and PDBs stay out of the report.
