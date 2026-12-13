"""Summarize windows-msix part A (preview/refusals) and part B (pack/sign) checks."""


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
            platform_case = (
                "sideload without signing secrets"
                if os_name == "windows"
                else "full MSIX without `--manifest-only`"
            )
            row["detail"] = (
                "Refused all 6 invalid MSIX requests (missing table, `--dev`, `--arch arm64`, "
                f"`--msix-profile` without `--format msix`, Store major 0, and {platform_case}) "
                "before compiling, left `--out` untouched, logged INFO refusals with no ERROR, "
                "and leaked no extra paths or planted publisher."
            )
        elif row["case"] == "msix-pack-sideload":
            row["detail"] = (
                "Packed and signed x64 sideload MSIX with throwaway runner certificate: exited 0, "
                "published one `<Name>-<version>-x64.msix` matching printed SHA-256, "
                "`Get-AuthenticodeSignature` is `Valid` with matching thumbprint, ZIP `AppxManifest.xml` "
                "holds identity, `x64`, and an x64 PE `Executable`, trace logged "
                "`bundle-windows{format=msix}` with `build`, `manifest`, `assets`, `pack`, `sign`, "
                "`verify`, `publish` in order, zero secret/PFX/thumbprint/publisher leaks, no "
                "`xtask-signing-*` temp folder left, and throwaway certificate removed from all stores."
            )
        elif row["case"] == "msix-pack-store":
            row["detail"] = (
                "Packed x64 Store MSIX with signing secrets unset: exited 0, published one unsigned "
                "(`NotSigned`) `<Name>-<version>-x64.msix` matching printed SHA-256, ZIP "
                "`AppxManifest.xml` holds identity, `x64`, and an x64 PE `Executable`, trace logged "
                "`bundle-windows{format=msix}` with `build`, `manifest`, `assets`, `pack`, `publish` "
                "(without `sign` or `verify`), and zero path or publisher leaks."
            )
        elif row["case"] == "msix-altered-refused":
            row["detail"] = (
                "Confirmed unaltered signed MSIX passes `signtool verify /pa` and "
                "`Get-AuthenticodeSignature` (`Valid`), then flipped one byte in the packaged "
                "executable: `signtool verify /pa` exited non-zero and `Get-AuthenticodeSignature` "
                "reported it invalid; throwaway certificate removed from all stores."
            )
    return cases
