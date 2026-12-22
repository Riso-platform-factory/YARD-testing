# HTTP client runner coverage

When `http-client` is selected, the Linux workflow builds the pinned YARD,
then runs `yard_http`'s `gsettings_subprocess`, `desktop_proxy`,
`desktop_source`, `desktop_source_logging` and `desktop_direct_logging`
targets with `test-support`, before starting the desktop session. This uses
the job's existing Cargo target cache and needs no desktop. A failure fails
the job; output is saved as `http-desktop-proxy-tests.log`.

The desktop cases continue to check HTTPS, refusal of insecure redirects,
explicit and environment proxies, live settings changes, invalid proxies,
and log privacy. Real desktop proxy settings and corporate certificate
deployment still need testing on an installed system.

Fetch results use the native StatusLine text (AT-SPI Status/UIA StatusBar).
If no native text is exposed, the runner crops below the observed Fetch
button, enlarges those pixels three times and reads the caption with OCR.
Middle-dot and colon separators are equivalent; status 200, the local
response's exact byte count, the refusal message and elapsed time remain
required. Native text that is present but wrong never falls back to OCR.
OCR alone may correct `O` to `0` immediately before the final `ms`; status
codes, byte counts and refusal messages receive no character substitutions.
