# os-permissions (#37) runner coverage

YARD `d557a018f3a086ea3be270db006a3db0add28057`. `cargo xtask bundle <linux|windows>` (`no_app_cases`, no desktop tour).
No Linux or Windows hand-test issues are opened (`issues: {"linux": 0, "windows": 0}`).

`[permissions.macos]` is read and validated by the shared `yard_build_config` reader on every host, while only the macOS bundler writes `Info.plist` usage descriptions, `<lang>.lproj/InfoPlist.strings`, and generated Hardened Runtime entitlements. On Linux and Windows, `features/os-permissions/checks.py` builds `xtask` once and runs both cases against real copies of `app/yard/product.toml` (with a copied relative `icon.png`) in temporary folders — never modifying YARD sources and requiring only one release bundle build per system (none for the refusal case).

| Both systems | Required observations |
|---|---|
| `permissions-refused` | Copies `app/yard/product.toml` + `icon.png` into a temp folder and appends two bad `[permissions.macos]` fixtures (`NSCameraUsageDescription = ""` with a planted microphone description, and `resource_access = ["audio_input"]` without a microphone description plus a planted camera description). Runs `cargo xtask bundle <linux\|windows> --package yard --config <file> --out <out>`. Requires non-zero exit before any compile (no `Compiling` line, no post-config step lines, no `--out` folder created), `stderr` naming the exact field in backticks, `INFO`-only refusal lines in `build-config-read` and `bundle-<system>` with zero `ERROR` lines in `lifecycle.jsonl` or `xtask.log`, no path/filename in `build-config-read` event lines, and zero leaks of planted description text, planted comments, config lines, or the icon path in stdout, stderr, or logs. |
| `permissions-ignored` | Uses the same temp copy with a valid `[permissions.macos]` section (`development_region = "en"`, `resource_access = ["camera", "audio_input"]`, English camera and microphone usage descriptions, and Vietnamese `vi` translations). Runs `cargo xtask bundle <linux\|windows> --package yard --config <file> --out <out>`. Requires exit 0, expected step order, `build-config-read` `DEBUG` `permissions` counts (`descriptions=2, localizations=1, resources=2`), zero `ERROR` lines, matching SHA-256 digests, exact expected Linux (`yard.app` + `.tar.gz`) or Windows (`-setup.exe` + `.zip` + `-symbols/yard.pdb`) layout with no `.plist`/`.lproj`/`InfoPlist.strings`/entitlements files or leftover staging directories, and zero planted text or macOS permission keys (UTF-8 or UTF-16LE) in any produced package/archive file, output stream, or log. |

## Hand tests and macOS coverage

Nothing here requires a person on a Linux or Windows desktop: privacy usage descriptions and Hardened Runtime entitlements only apply to macOS bundles, so no Linux or Windows hand-test issue is opened.

macOS bundle layout (`Info.plist`, UTF-8 `<lang>.lproj/InfoPlist.strings`, external generated entitlements plist), `plutil -lint`, `NSBundle` localization lookup and fallback, signing paths, and refusal/count logging are verified by YARD's own test suites (`crates/yard_build_config/tests/permissions*.rs`, `tooling/xtask/tests/bundle_permissions*.rs`) and the lead's macOS run.
