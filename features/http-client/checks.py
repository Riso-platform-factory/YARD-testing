"""Fixtures and evidence checks shared by both desktop drivers."""

from collections import defaultdict
import csv
import io
import json
from pathlib import Path
import re
import socket
import subprocess
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

PUBLIC = "https://example.com/"
REDIRECT = "https://httpbin.org/redirect-to?url=http%3A%2F%2Fexample.com%2F"
PROBE_PATH = "/yard-http-private-path.txt?token=yard-http-private-query"
LOCAL = "http://127.0.0.1:8000" + PROBE_PATH
BODY = "yard-http-private-response-body\n"
INVALID = "invalid network.proxy URL"
REFUSAL = "HTTPS to HTTP redirect refused"
URLS = {"public-https": PUBLIC, "redirect-refused": REDIRECT, "https-proxy-env": PUBLIC}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def probe_redirect():
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(REDIRECT, timeout=12) as response:
            print(f"httpbin.org responded with HTTP {response.status}")
    except HTTPError as error:
        if error.code >= 500:
            print(f"httpbin.org endpoint unavailable from runner (HTTP {error.code})")
            return 77
        print(f"httpbin.org responded with HTTP {error.code}")
    except (URLError, OSError) as error:
        print(f"httpbin.org unreachable from runner: {error}")
        return 77
    return 0


def settings(home, proxy):
    path = Path(home) / "config/settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"network": {"proxy": json.loads(proxy)}}), encoding="utf-8")


def origin():
    directory = Path("origin")
    directory.mkdir()
    (directory / PROBE_PATH.split("?")[0].lstrip("/")).write_bytes(BODY.encode("ascii"))


def listen():
    deadline = time.monotonic() + 10
    for port in (8000, 8080, 8081):
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=1):
                    break
            except OSError as error:
                if time.monotonic() >= deadline:
                    raise SystemExit(f"Fixture on port {port} did not start: {error}")
                time.sleep(0.1)


def network(*expected):
    routes = {"8080": [], "8081": [], "origin": []}
    for step in expected:
        port, method = step.split(":")
        routes[port].append(f"{method} " + (LOCAL if method == "GET" else "example.com:443"))
        if method == "GET":
            routes["origin"].append(f"GET {PROBE_PATH} HTTP/1.1")
    for route, wanted in routes.items():
        path = Path("origin.log" if route == "origin" else f"proxy-{route}.log")
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines() if path.exists() else []
        if route == "origin":
            lines = [match[1] if (match := re.search(r'"([^"]+)"', line)) else line for line in lines]
        if lines != wanted:
            raise SystemExit(f"{path}: expected {wanted!r}, observed {lines!r}")
        print(f"{path}: {lines or 'no requests'}")


def status_matches(output, result):
    separators = r"[\s·.:©•‘’\x27-]*"
    byte_count = str(len(BODY)) if result == "local" else r"[1-9]\d*"
    expected = {
        "public": rf"200\s+OK{separators}{byte_count}\s+bytes{separators}\d+\s*ms",
        "local": rf"200\s+OK{separators}{byte_count}\s+bytes{separators}\d+\s*ms",
        "invalid": rf"invalid network\s*\.\s*proxy URL{separators}\d+\s*ms",
        "redirect": rf"{REFUSAL}{separators}\d+\s*ms",
    }[result]
    return bool(re.fullmatch(expected, ' '.join(output.split()), re.IGNORECASE))


def status_crop(image):
    # Fetch's paired TSV is from the same window at the same 2x scale.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
    from results import crop_png_reader, write_crop_png
    path = Path(image)
    tsv = path.with_name(path.stem + '-button-screen.tsv')
    rows = list(csv.DictReader(io.StringIO(tsv.read_text()), delimiter='\t', quoting=csv.QUOTE_NONE))
    lines = defaultdict(list)
    for row in rows:
        if row['level'] == '5' and row['text'].strip():
            lines[tuple(row[k] for k in ('page_num', 'block_num', 'par_num', 'line_num'))].append(row)
    buttons = [line[0] for line in lines.values()
               if len(line) == 1 and line[0]['text'].strip().casefold() == 'fetch']
    if len(buttons) != 1:
        raise SystemExit('Expected one Fetch anchor for status crop.')
    anchor = buttons[0]
    width, height, channels, pixels = crop_png_reader()(path)
    left = max(0, int(anchor['left']) - 16)
    top = int(anchor['top']) + int(anchor['height']) + 6
    bottom = min(height, top + 100)
    right = min(width - 40, left + 2200)
    if top >= bottom or left >= right:
        raise SystemExit('Invalid HTTP status crop bounds.')
    scaled = []
    for y in range(top, bottom):
        row = bytearray()
        for x in range(left, right):
            pixel = pixels[y][x * channels:(x + 1) * channels]
            rgb = bytes(pixel[:3]) if channels >= 3 else bytes([pixel[0]]) * 3
            shade = 0 if sum(rgb) < 480 else 255
            row.extend(bytes([shade]) * 9)
        scaled.extend([bytes(row)] * 3)
    output = path.with_name(path.stem + '-status.png')
    write_crop_png(output, (right - left) * 3, (bottom - top) * 3, scaled)
    return output


def screen(engine, image, result, native=None):
    if result == "fetch":
        return fetch_button(engine, image)
    if native:
        values = json.loads(Path(native).read_text(encoding='utf-8-sig'))
        if values:
            if not any(status_matches(value, result) for value in values):
                raise SystemExit(f'Native HTTP status did not match {result}: {values!r}')
            print(f'{image}: observed {result} native status')
            return
    crop = status_crop(image)
    output = subprocess.check_output(
        [engine, str(crop), "stdout", "--psm", "6"], encoding="utf-8", timeout=10,
    )
    Path(image).with_suffix(".txt").write_text(output, encoding="utf-8")
    # A zero-duration failure can OCR as Oms. Correct only that final
    # elapsed-time glyph; never alter a status code, byte count or message.
    output = re.sub(r'(?<!\w)[Oo](?=\s*ms\s*$)', '0', output)
    if not status_matches(output, result):
        raise SystemExit(f"{image}: expected {result} card, OCR observed {output.strip()!r}")
    print(f"{image}: observed {result} card")


def fetch_button(engine, image):
    output = subprocess.check_output(
        [engine, image, "stdout", "--psm", "11", "tsv"], encoding="utf-8", timeout=10,
    )
    path = Path(image)
    path.with_name(path.stem + "-screen.tsv").write_text(output, encoding="utf-8")
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(output), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] == "5" and row["text"].strip():
            line = tuple(row[key] for key in ("page_num", "block_num", "par_num", "line_num"))
            lines[line].append(row)
    matches = [line[0] for line in lines.values()
               if len(line) == 1 and line[0]["text"].strip().casefold() == "fetch"]
    if len(matches) != 1:
        raise SystemExit(f"{image}: expected one Fetch button, OCR located {len(matches)}")
    box = matches[0]
    left, top, width, height = (int(box[key]) for key in ("left", "top", "width", "height"))
    # Both desktop drivers capture at double size.
    print((2 * left + width) // 4, (2 * top + height) // 4)


def invalid_count(home):
    count = 0
    for line in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue  # The writer can still be appending the last record.
        if row.get("level") == "WARN" and row.get("message") == INVALID:
            count += 1
    print(count)


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "url":
        print(URLS.get(args[0], LOCAL))
    else:
        sys.exit({
            "probe": probe_redirect, "settings": settings, "origin": origin,
            "listen": listen, "network": network, "screen": screen, "invalid-count": invalid_count,
        }[command](*args))
