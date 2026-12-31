"""Summarize completed HTTP runs and audit the logs across cases."""

import re


PRIVATE = re.compile(
    r"token(?:=|%3d)|yard-http-private-|redirect-to|https?://(?:example\.com|httpbin\.org)"
    r"|127\.0\.0\.1:8000[/?:]|\b(?:user-agent|content-length|content-type|x-tour-probe)\s*[:=]",
    re.IGNORECASE,
)
HTTP_TARGET = re.compile(r"\[(?:yard_http|reqwest|zed_reqwest|hyper|hyper_util|hyper_rustls|h2|rustls)(?:::|\])")
HTTP_DETAILS = re.compile(
    r"https?://|\b(?:url|uri|path|query|headers?|body)\s*[:=]", re.IGNORECASE,
)
GROUP_FIELDS = {
    "http-request": {"caller", "method", "host"},
    "http-configure": {"proxy"},
    "http-read-limited": {"max"},
    "http-tour-fetch": set(),
    "http-tour-init": set(),
}
PROXY_LABELS = {"automatic", "invalid", "http://127.0.0.1:8080", "http://127.0.0.1:8081"}
LOGS = ("home/logs/yard.log.old", "home/logs/yard.log", "home/logs/lifecycle.old.jsonl", "home/logs/lifecycle.jsonl", "stderr.log")


def private_trace(group, event):
    name, fields = group["name"], group["fields"]
    if name in GROUP_FIELDS and fields.keys() != GROUP_FIELDS[name]:
        return True
    if name == "http-configure" and fields["proxy"] not in PROXY_LABELS:
        return True
    if name == "http-request" and not re.fullmatch(r"[a-zA-Z0-9.:-]*", fields["host"]):
        return True
    if name == "http-read-limited" and (type(fields["max"]) is not int or fields["max"] < 0):
        return True
    if event is None or name not in GROUP_FIELDS:
        return False
    message, fields = event["message"], event["fields"]
    allowed = {
        ("http-request", "request finished"): {"status", "elapsed_ms"},
        ("http-tour-fetch", "fetch finished"): {"ok"},
    }.get((name, message), set())
    return fields.keys() != allowed or bool(HTTP_DETAILS.search(message))


def rows(report, feature, os_name):
    names = feature["cases"][os_name]
    cases = []
    missing = []
    problems = []
    evidence = []
    for name in names:
        if name == "privacy":
            continue
        if name == "http-desktop-proxy-tests":
            case = report.read_case(name, os_name)
            log = report.ROOT / "http-desktop-proxy-tests.log"
            if log.is_file():
                case["evidence"].append(log.name)
            cases.append(case)
            continue
        case = report.read_case(name, os_name)
        cases.append(case)
        directory = report.ROOT / name
        for filename in ("origin.log", "proxy-8080.log", "proxy-8081.log", "proxy-stderr.log"):
            if (directory / filename).is_file():
                case["evidence"].append(f"{name}/{filename}")
        for filename in LOGS:
            path = directory / filename
            if not path.is_file() or (filename.endswith(("lifecycle.jsonl", "stderr.log"))
                                      and not path.stat().st_size):
                if not filename.endswith((".old", ".old.jsonl")):
                    missing.append(f"{name}/{filename}")
                continue
            relative = f"{name}/{filename}"
            evidence.append(relative)
            for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
                diagnostic_details = ("yard.log" in filename and HTTP_TARGET.search(line)
                                      and HTTP_DETAILS.search(line))
                if PRIVATE.search(line) or diagnostic_details:
                    problems.append(f"HTTP data at {relative}:{number}")
            if path.name == "lifecycle.jsonl":
                for number, (_, group), event in report.trace_lines(path):
                    if private_trace(group, event):
                        problems.append(f"Unexpected HTTP fields or details at {relative}:{number}")
        _, diagnostic_failed, _, _, _ = report.diagnostic_check(
            name, os_name, None, (), check_trace_errors=True,
        )
        if diagnostic_failed:
            problems.append(f"Unexpected ERROR in {name}. See its diagnostic check.")

    details = list(dict.fromkeys(problems))
    if missing:
        details.append("Logs unavailable for " + ", ".join(missing))
    status = "FAIL" if problems else "BLOCKED" if missing else "PASS"
    detail = "\n".join(details) or "Checked diagnostics and lifecycle traces for HTTP data and unexpected ERRORs."
    directory = report.ROOT / "privacy"
    directory.mkdir(exist_ok=True)
    (directory / "checks.txt").write_text(detail + "\n", encoding="utf-8")
    cases.append(report.add_result("privacy", status, detail, ["privacy/checks.txt", *evidence]))
    return cases
