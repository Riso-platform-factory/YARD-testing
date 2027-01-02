# websocket runner coverage

YARD `d66cf582d9210cf635a066b46185df1f99f4cab5`; `WEBSOCKET_TOUR`; target `websocket_tour`.

Each named smoke case checks the rendered title by OCR and its init lifecycle group; captures a screenshot; checks operation fields for private data; the frame checks diagnostic ERRORs. No application evidence is staged.

## linux

- `websocket-echo-smoke` (`echo`): [{"click": "Connect"}, {"screen": "Connected"}, {"click": "Send text"}, {"click": "Send binary"}, {"click": "Close"}, {"trace": {"group": "websocket-connection", "fields": {"result": "closed", "close_code": 1000}}}, {"screen": "Closed"}]
- `websocket-events-smoke` (`events`): [{"click": "Subscribe"}, {"trace": {"group": "sse-stream", "fields": {"result": "ended"}}}, {"screen": "Ended"}]
- `websocket-limits-smoke` (`limits`): [{"click": "Send an oversized frame"}, {"trace": {"group": "websocket-connection", "fields": {"result": "failed"}}}, {"click": "Send an oversized line"}, {"trace": {"group": "sse-stream", "fields": {"result": "failed"}}}]
- `websocket-disconnect-smoke` (`disconnect`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

## windows

- `websocket-echo-smoke` (`echo`): [{"click": "Connect"}, {"screen": "Connected"}, {"click": "Send text"}, {"click": "Send binary"}, {"click": "Close"}, {"trace": {"group": "websocket-connection", "fields": {"result": "closed", "close_code": 1000}}}, {"screen": "Closed"}]
- `websocket-events-smoke` (`events`): [{"click": "Subscribe"}, {"trace": {"group": "sse-stream", "fields": {"result": "ended"}}}, {"screen": "Ended"}]
- `websocket-limits-smoke` (`limits`): [{"click": "Send an oversized frame"}, {"trace": {"group": "websocket-connection", "fields": {"result": "failed"}}}, {"click": "Send an oversized line"}, {"trace": {"group": "sse-stream", "fields": {"result": "failed"}}}]
- `websocket-disconnect-smoke` (`disconnect`): startup observation only; no interaction is certified.

All remaining actions, visual judgement, timing, assistive technology announcements, system integration and restarts in the following source cases remain for a person.

| Case | What to do | What to look for | Runner coverage |
|---|---|---| --- |
| `echo` | Press "Connect", then "Send text" and "Send binary", then "Close". | The card shows Connected, then each reply (the text, and the binary length), then Closed with code 1000. The trace has one `websocket-connection` group ending with `result = closed` and `close_code = 1000`; messages and frames at `trace` with direction and kind only; no message text anywhere. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `events` | Press "Subscribe". | Two events arrive (one with two lines of data; a comment is skipped). The server ends the first response; the stream reconnects and resumes from the last id; then the server answers 204 and the card shows Ended. The trace has one `sse-stream` group with two `sse-connect` attempts and `result = ended`; no id, event name, or data in any line. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `limits` | Press "Send an oversized frame" and "Send an oversized line". | The WebSocket ends with a typed reason (message too large) and the SSE stream ends with a typed reason (line too long); each is exactly one `WARN` with a fixed reason, no `ERROR`. | Partial: startup and only the configured actions above; all other expectations remain hand checks |
| `disconnect` | Press "Connect both", then "Stop the server". Then press "Close the card" while SSE is waiting to retry. | The WebSocket ends with a typed error (`result = failed`). SSE retries a bounded number of times with growing delays, shown on the card; closing the card cancels the wait at once (`result = cancelled`). | Partial: startup and only the configured actions above; all other expectations remain hand checks |

## Run 2 harness correction

`websocket-echo-smoke`: [{"click": "Connect"}, {"screen": "Connected"}, {"click": "Send text"}, {"screen": "A hello from the tour"}, {"click": "Send binary"}, {"screen": "Binary reply: 4 bytes"}, {"content_click": "Close"}, {"trace": {"group": "button-click", "completed": true, "group_fields": {"id": "websocket-tour-close"}}}, {"trace": {"group": "websocket-connection", "fields": {"result": "closed", "close_code": 1000}}}, {"screen": "Closed with code 1000"}]

## Events of a POST, and limits

- `websocket-post-smoke` (`post`): "Ask" sends one `POST`, answered with 200; its events arrive until the stream ends. Nothing connects again, and the answer is not in the log.
- `websocket-limits-smoke` also counts the lines: one `WARN` for the WebSocket, one for the event stream, and no `ERROR`.
