"""Trace and privacy checks for websocket post and limits cases."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from logs import diagnostic_paths, iter_lifecycle_lines

WS_LIMIT_REASON = "WebSocket message or frame exceeds the size limit"
SSE_LIMIT_REASON = "SSE line exceeds the size limit"
POST_MARKERS = ("Events arrive", "one at", "a time.", "Stream ended.")


def load_records(home):
    logs = Path(home) / "logs"
    groups = {}
    records = []
    for raw in iter_lifecycle_lines(logs):
        try:
            row = json.loads(raw)
        except json.JSONDecodeError:
            continue
        if row.get("kind") == "group-start":
            groups[row["id"]] = row
        records.append((raw, row))
    return logs, groups, records


def check_post_trace(home):
    logs, groups, records = load_records(home)
    http_groups = {gid for gid, g in groups.items() if g.get("name") == "http-request"}
    sse_groups = {gid for gid, g in groups.items() if g.get("name") == "sse-stream"}
    connect_groups = [g for g in groups.values() if g.get("name") == "sse-connect"]

    http_200 = []
    sse_ended = []
    for raw, row in records:
        for marker in POST_MARKERS:
            if marker in raw:
                raise SystemExit(f"Answer text leaked in lifecycle trace: {marker!r}")
        if row.get("kind") != "line":
            continue
        gid = row.get("group")
        fields = row.get("fields") or {}
        if gid in http_groups and row.get("level") == "DEBUG" and str(fields.get("status")) == "200":
            http_200.append(gid)
        if gid in sse_groups and row.get("level") == "DEBUG" and fields.get("result") == "ended":
            sse_ended.append(gid)

    for log in diagnostic_paths(logs):
        text = log.read_text(encoding="utf-8-sig", errors="replace")
        for marker in POST_MARKERS:
            if marker in text:
                raise SystemExit(f"Answer text leaked in {log.name}: {marker!r}")

    errors = []
    if len(http_groups) != 1 or len(http_200) != 1:
        errors.append(f"Expected 1 http-request group with status=200, got groups={len(http_groups)} status200={len(http_200)}")
    if len(sse_groups) != 1 or len(sse_ended) != 1:
        errors.append(f"Expected 1 sse-stream group ending with result=ended, got groups={len(sse_groups)} ended={len(sse_ended)}")
    if connect_groups:
        errors.append(f"Expected 0 sse-connect groups for POST response stream, got {len(connect_groups)}")
    if errors:
        raise SystemExit("; ".join(errors))
    print("Verified POST event stream: 1 http-request (200), 1 sse-stream (ended), 0 sse-connect, no leaked answer.")


def check_limits_trace(home):
    _, groups, records = load_records(home)
    ws_groups = {gid for gid, g in groups.items() if g.get("name") == "websocket-connection"}
    sse_groups = {gid for gid, g in groups.items() if g.get("name") == "sse-stream"}

    ws_warns = []
    sse_warns = []
    unexpected_errors = []
    ws_failed = 0
    sse_failed = 0

    for _, row in records:
        if row.get("kind") != "line":
            continue
        gid = row.get("group")
        level = row.get("level")
        msg = row.get("message")
        fields = row.get("fields") or {}
        if gid in ws_groups:
            if level == "ERROR":
                unexpected_errors.append(f"websocket-connection ERROR: {msg!r}")
            elif level == "WARN":
                ws_warns.append(msg)
            elif level == "DEBUG" and fields.get("result") == "failed":
                ws_failed += 1
        if gid in sse_groups:
            if level == "ERROR":
                unexpected_errors.append(f"sse-stream ERROR: {msg!r}")
            elif level == "WARN":
                sse_warns.append(msg)
            elif level == "DEBUG" and fields.get("result") == "failed":
                sse_failed += 1

    errors = list(unexpected_errors)
    if ws_failed != 1:
        errors.append(f"Expected 1 failed websocket-connection, got {ws_failed}")
    if ws_warns != [WS_LIMIT_REASON]:
        errors.append(f"Expected WebSocket WARN [{WS_LIMIT_REASON!r}], got {ws_warns!r}")
    if sse_failed != 1:
        errors.append(f"Expected 1 failed sse-stream, got {sse_failed}")
    if sse_warns != [SSE_LIMIT_REASON]:
        errors.append(f"Expected SSE WARN [{SSE_LIMIT_REASON!r}], got {sse_warns!r}")
    if errors:
        raise SystemExit("; ".join(errors))
    print("Verified stream limits: 1 WebSocket WARN, 1 SSE WARN, 0 ERRORs.")


def main():
    cmd = sys.argv[1]
    if cmd == "post-trace":
        check_post_trace(sys.argv[2])
    elif cmd == "limits-trace":
        check_limits_trace(sys.argv[2])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
