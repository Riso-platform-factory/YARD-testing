"""Pixel sampling at named points, theme file management, and log checks for vscode-themes."""

import base64
import json
from pathlib import Path
import re
import statistics
import struct
import sys
import zlib

DERIVED_THEME = {'name': 'Round22 family', 'author': 'Runner fixture', 'themes': [{
    'name': 'Round22 Light', 'appearance': 'light', 'style': {
        'border': '#547698', 'panel_background': '#d8e8f080',
        'element_hover': '#31557940', 'text': '#315579', 'background': '#f5f7fa',
        'accents': ['#315579', 'invalid-accent-fixture'],
    },
}]}


def seed_derived(home):
    home = Path(home)
    atomic_write(home / 'config/themes/derived.json', json.dumps(DERIVED_THEME))
    atomic_write(home / 'config/settings.json', json.dumps({'theme': {'mode': 'light', 'light': 'Round22 Light'}}))


def derived_logs(home):
    _scripts = str(Path(__file__).resolve().parents[2] / 'scripts')
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from logs import diagnostic_paths, read_lifecycle_text
    logs = Path(home) / 'logs'
    trace = read_lifecycle_text(logs)
    rows = [json.loads(line) for line in trace.splitlines() if line.strip()]
    assert not any(r.get('name') == 'appearance-change' for r in rows), 'Unchanged appearance logged a change at window open.'
    assert any(r.get('name') == 'theme-apply' and r.get('fields', {}).get('theme') == 'Round22 Light' for r in rows), 'Fixture theme did not apply.'
    diag = '\n'.join(p.read_text(encoding='utf-8-sig', errors='replace') for p in diagnostic_paths(logs))
    warnings = [line for line in diag.splitlines() if re.search(r'\bWARN\b.*\[yard_ui(?:::|\])', line)]
    assert len(warnings) == 1 and 'invalid color for accents key "1"' in warnings[0], 'Expected exactly one invalid-accent warning.'
    for secret in ('#547698', '#d8e8f080', '#31557940', '#315579', '#f5f7fa', 'invalid-accent-fixture'):
        assert secret not in diag + trace, 'Theme colour or invalid value leaked into logs.'
    print('Derived theme applied; one private invalid-accent warning; no appearance change at open.')


def derived_pixels(image):
    width, height, channels, rows = read_png(image)
    actual = median_patch(rows, channels, width * 3 // 4, height * 3 // 4)
    assert max(abs(a-b) for a,b in zip(actual, parse_hex('#f5f7fa'))) <= 5, f'Fixture background mismatch: {actual}'
    detail = ('The tour exposes its override swatch and explicit background, but no surface '
              'identified as pane_group_border, panel_overlay_background or panel_overlay_hover; '
              'the visible border cannot distinguish border from its derived key.')
    Path(image).with_name('derived-pixel-subcheck.json').write_text(json.dumps({
        'background': {'status': 'PASS', 'rgb': actual},
        'derived-key-pixels': {'status': 'BLOCKED', 'reason': detail},
    }, indent=2))
    print('Fixture background verified; derived-key pixel sub-check BLOCKED: ' + detail)


def read_png(path):
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path}: not a PNG image")
    pos = 8
    width = height = bit_depth = color_type = None
    plte = None
    idat = bytearray()
    while pos < len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(">IIBBBBB", chunk)
            if interlace != 0:
                raise SystemExit(f"{path}: unsupported PNG interlace={interlace}")
            if color_type == 3:
                if bit_depth not in (1, 2, 4, 8):
                    raise SystemExit(f"{path}: unsupported indexed PNG bit_depth={bit_depth}")
            elif bit_depth not in (8, 16):
                raise SystemExit(f"{path}: unsupported PNG bit_depth={bit_depth}")
        elif kind == b"PLTE":
            plte = [chunk[i:i + 3] for i in range(0, len(chunk), 3)]
        elif kind == b"IDAT":
            idat.extend(chunk)
        elif kind == b"IEND":
            break
    samples_per_pixel = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if samples_per_pixel is None:
        raise SystemExit(f"{path}: unsupported PNG color_type={color_type}")
    if color_type == 3 and not plte:
        raise SystemExit(f"{path}: indexed PNG missing PLTE chunk")
    raw = zlib.decompress(bytes(idat))
    stride = (width * samples_per_pixel * bit_depth + 7) // 8
    bpp = max(1, (samples_per_pixel * bit_depth + 7) // 8)
    rows = []
    prev = bytearray(stride)
    idx = 0
    for _ in range(height):
        filt = raw[idx]
        idx += 1
        row = bytearray(raw[idx:idx + stride])
        idx += stride
        if filt == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                b = prev[i]
                c = prev[i - bpp] if i >= bpp else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                row[i] = (row[i] + pr) & 0xFF
        elif filt != 0:
            raise SystemExit(f"{path}: unsupported PNG filter {filt}")
        prev = row
        if color_type == 3:
            rgb = bytearray(width * 3)
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            for x in range(width):
                ci = (row[x // ppb] >> (8 - bit_depth * (1 + (x % ppb)))) & mask
                rgb[x * 3:x * 3 + 3] = plte[ci]
            rows.append(rgb)
        else:
            rows.append(row[::2] if bit_depth == 16 else row)
    out_channels = 3 if color_type == 3 else samples_per_pixel
    return width, height, out_channels, rows


def pixel_rgb(rows, channels, x, y):
    row = rows[y]
    off = x * channels
    if channels in (3, 4):
        return row[off], row[off + 1], row[off + 2]
    v = row[off]
    return v, v, v


def parse_hex(color):
    text = color.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def detect_origin(width, height, channels, rows, is_linux):
    if not is_linux:
        return 0, 0
    bg = pixel_rgb(rows, channels, width * 3 // 4, height * 3 // 4)
    mid_x = width * 3 // 4
    mid_y = height * 3 // 4
    oy = 0
    for y in range(min(120, height)):
        rgb = pixel_rgb(rows, channels, mid_x, y)
        if all(abs(a - b) <= 6 for a, b in zip(rgb, bg)):
            oy = y
            break
    ox = 0
    for x in range(min(60, width)):
        rgb = pixel_rgb(rows, channels, x, mid_y)
        if all(abs(a - b) <= 6 for a, b in zip(rgb, bg)):
            ox = x
            break
    return ox, oy


def median_patch(rows, channels, cx, cy, radius=2):
    rs, gs, bs = [], [], []
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            r, g, b = pixel_rgb(rows, channels, cx + dx, cy + dy)
            rs.append(r)
            gs.append(g)
            bs.append(b)
    return int(statistics.median(rs)), int(statistics.median(gs)), int(statistics.median(bs))


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def load_json_arg(arg):
    if arg == "-":
        text = sys.stdin.read()
    elif arg.startswith("base64:"):
        text = base64.b64decode(arg[7:]).decode("utf-8-sig")
    elif arg.startswith("@"):
        text = Path(arg[1:]).read_text(encoding="utf-8-sig")
    else:
        text = arg
    return json.loads(text.lstrip("\ufeff"))


def find_swatches(width, height, channels, rows, ox, oy, scale):
    # FormRow right-aligns its control. Find a 32 x 24 logical-pixel
    # rectangle by geometry, independently of its expected color or x offset.
    min_w, max_w = round(26 * scale), round(34 * scale)
    min_h, max_h = round(16 * scale), round(26 * scale)
    runs = {}
    rectangles = []
    for y in range(max(oy, round(36 * scale)), height):
        current = {}
        x = max(ox, 0)
        while x < width:
            start = x
            color = pixel_rgb(rows, channels, x, y)
            x += 1
            while x < width and max(abs(a-b) for a,b in zip(pixel_rgb(rows, channels, x, y), color)) <= 2:
                x += 1
            if min_w <= x-start <= max_w:
                key = (start+x)//2
                first = runs.get(key, y)
                current[key] = first
                if min_h <= y-first+1 <= max_h:
                    rectangles.append((start, x, first, y))
        runs = current
    # Rounded corners shorten the first/last rows. Sample the central interior.
    unique = []
    for x0, x1, y0, y1 in reversed(rectangles):
        point = ((x0+x1)//2, (y0+y1)//2)
        if not any(abs(point[0]-p[0]) < max_w and abs(point[1]-p[1]) < max_h for p in unique):
            unique.append(point)
    return sorted(unique, key=lambda p: p[1])


def check_pixels(args):
    # Usage: pixels <png> <os> <scale> <swatch_hex> <bg_hex> [tolerance=10]
    path = Path(args[0])
    is_linux = args[1] == "linux"
    scale = float(args[2])
    swatch_hex, bg_hex = args[3], args[4]
    tol = int(args[5]) if len(args) > 5 else 10
    width, height, channels, rows = read_png(path)
    ox, oy = detect_origin(width, height, channels, rows, is_linux)
    located = find_swatches(width, height, channels, rows, ox, oy, scale)
    if not located:
        raise SystemExit(
            f"{path.name}: could not locate themes_tour.swatch rectangle below titlebar "
            f"(origin=({ox},{oy}), scale={scale})."
        )
    swatch_x, swatch_y = located[0]
    points = {
        "themes_tour.swatch": (swatch_x, swatch_y, swatch_hex),
        "window_background": (
            width * 3 // 4,
            height * 3 // 4,
            bg_hex,
        ),
    }
    failures = []
    evidence = []
    for name, (px_x, px_y, expected_hex) in points.items():
        actual = median_patch(rows, channels, px_x, px_y)
        target = parse_hex(expected_hex)
        diff = max(abs(a - e) for a, e in zip(actual, target))
        actual_hex = f"#{actual[0]:02x}{actual[1]:02x}{actual[2]:02x}"
        entry = f"{name}@({px_x},{px_y})={actual_hex} (expected {expected_hex}, diff={diff})"
        evidence.append(entry)
        if diff > tol:
            failures.append(entry)
    print(f"{path.name} (origin=({ox},{oy}), scale={scale}, tol=+/-{tol}): " + "; ".join(evidence))
    if failures:
        raise SystemExit(f"{path.name}: color mismatch at " + "; ".join(failures))


def check_logs(args):
    _scripts = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from logs import diagnostic_paths, iter_lifecycle_lines
    mode, home = args[0], Path(args[1])
    logs = home / "logs"
    trace_lines = list(iter_lifecycle_lines(logs))
    trace_text = "\n".join(trace_lines)
    rows = []
    for raw in trace_lines:
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    groups = [r for r in rows if r.get("kind") == "group-start"]
    diag = "\n".join(p.read_text(encoding="utf-8-sig", errors="replace") for p in diagnostic_paths(logs))

    if mode == "inactive":
        if any(g.get("name") == "themes-tour-init" for g in groups):
            raise SystemExit("Inactive themes_tour unexpectedly initialized.")
        print("Verified themes-tour-init did not run without THEMES_TOUR.")
        return

    if mode == "no-missing-dark-modern":
        if re.search(r"(?m)^\S+\s+WARN\s+\[[^\]]+\]\s+theme Dark Modern is not registered", diag):
            raise SystemExit("Unexpected 'theme Dark Modern is not registered' WARN at startup.")
        for forbidden in ("#3ba4cb", "#182d3b", "#c06c4a", "#f4ebe7"):
            if forbidden in diag or forbidden in trace_text:
                raise SystemExit(f"Color value {forbidden!r} leaked into logs.")
        print("Verified no missing-theme warning for Dark Modern and no color values in logs.")
        return

    if mode == "missing-mine":
        matches = re.findall(r"(?m)^\S+\s+WARN\s+\[[^\]]+\]\s+theme Mine is not registered", diag)
        if len(matches) != 1:
            raise SystemExit(f"Expected 1 WARN for unregistered theme Mine after deletion, found {len(matches)}.")
        settings = json.loads((home / "config/settings.json").read_text(encoding="utf-8"))
        if settings.get("theme", {}).get("dark") != "Mine":
            raise SystemExit(f"settings.json lost theme.dark='Mine': {settings}")
        for forbidden in ("#221133", "#113322", "#e11d48"):
            if forbidden in diag or forbidden in trace_text:
                raise SystemExit(f"Color value {forbidden!r} leaked into logs.")
        print("Verified 1 WARN for removed theme 'Mine', settings.json preserved 'Mine', and no color values leaked.")
        return

    raise SystemExit(f"Unknown mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == 'seed-derived':
        seed_derived(sys.argv[2])
    elif cmd == 'derived-logs':
        derived_logs(sys.argv[2])
    elif cmd == 'derived-pixels':
        derived_pixels(sys.argv[2])
    elif cmd == "write-settings":
        home, payload = Path(sys.argv[2]), load_json_arg(sys.argv[3])
        atomic_write(home / "config/settings.json", json.dumps(payload, indent=2) + "\n")
        print(f"Wrote settings.json: {json.dumps(payload, separators=(',', ':'))}")
    elif cmd == "write-theme":
        home, name, payload = Path(sys.argv[2]), sys.argv[3], load_json_arg(sys.argv[4])
        atomic_write(home / "config/themes" / name, json.dumps(payload, indent=2) + "\n")
        print(f"Wrote config/themes/{name}")
    elif cmd == "remove-theme":
        path = Path(sys.argv[2]) / "config/themes" / sys.argv[3]
        path.unlink()
        print(f"Removed config/themes/{sys.argv[3]}")
    elif cmd == "pixels":
        check_pixels(sys.argv[2:])
    elif cmd == "logs":
        check_logs(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
