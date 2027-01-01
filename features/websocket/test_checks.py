"""Unit tests for websocket post and limits trace checks."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks


def _write_logs(home, records, diag=""):
    logs = Path(home) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "lifecycle.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in records),
        encoding="utf-8",
    )
    (logs / "yard.log").write_text(diag, encoding="utf-8")


class WebSocketTraceChecksTests(unittest.TestCase):
    def test_post_trace_requires_http_200_sse_ended_no_connect_and_no_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok = [
                {"kind": "group-start", "id": 1, "name": "http-request", "fields": {"caller": "websocket_tour", "method": "POST"}},
                {"kind": "line", "group": 1, "level": "DEBUG", "message": "request finished", "fields": {"status": 200}},
                {"kind": "group-start", "id": 2, "name": "sse-stream", "fields": {"caller": "websocket_tour"}},
                {"kind": "line", "group": 2, "level": "DEBUG", "message": "SSE stream ended", "fields": {"result": "ended"}},
            ]
            _write_logs(tmp, ok)
            checks.check_post_trace(tmp)

            with_connect = ok + [{"kind": "group-start", "id": 3, "name": "sse-connect", "fields": {"attempt": 1}}]
            _write_logs(tmp, with_connect)
            with self.assertRaises(SystemExit) as ctx:
                checks.check_post_trace(tmp)
            self.assertIn("sse-connect", str(ctx.exception))

            wrong_status = list(ok)
            wrong_status[1] = {"kind": "line", "group": 1, "level": "DEBUG", "message": "request finished", "fields": {"status": 500}}
            _write_logs(tmp, wrong_status)
            with self.assertRaises(SystemExit):
                checks.check_post_trace(tmp)

            _write_logs(tmp, ok, diag="2027-01-01T00:00:00Z INFO [x] Events arrive\n")
            with self.assertRaises(SystemExit) as ctx:
                checks.check_post_trace(tmp)
            self.assertIn("leaked", str(ctx.exception))

    def test_limits_trace_requires_exact_warns_and_no_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok = [
                {"kind": "group-start", "id": 1, "name": "websocket-connection", "fields": {}},
                {"kind": "line", "group": 1, "level": "WARN", "message": checks.WS_LIMIT_REASON, "fields": {}},
                {"kind": "line", "group": 1, "level": "DEBUG", "message": "WebSocket connection ended", "fields": {"result": "failed"}},
                {"kind": "group-start", "id": 2, "name": "sse-stream", "fields": {}},
                {"kind": "line", "group": 2, "level": "WARN", "message": checks.SSE_LIMIT_REASON, "fields": {}},
                {"kind": "line", "group": 2, "level": "DEBUG", "message": "SSE stream ended", "fields": {"result": "failed"}},
            ]
            _write_logs(tmp, ok)
            checks.check_limits_trace(tmp)

            missing_warn = [r for r in ok if r.get("level") != "WARN" or r.get("group") != 2]
            _write_logs(tmp, missing_warn)
            with self.assertRaises(SystemExit) as ctx:
                checks.check_limits_trace(tmp)
            self.assertIn("SSE WARN", str(ctx.exception))

            with_error = ok + [{"kind": "line", "group": 1, "level": "ERROR", "message": "boom", "fields": {}}]
            _write_logs(tmp, with_error)
            with self.assertRaises(SystemExit) as ctx:
                checks.check_limits_trace(tmp)
            self.assertIn("ERROR", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
