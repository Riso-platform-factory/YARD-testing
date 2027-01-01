"""Pixel, geometry, session, and lifecycle checks for window-bars (#54)."""

import base64
import csv
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from window_chrome import check_windows_close_hover


def decode_json_arg(raw):
    if raw.startswith("base64:"):
        raw = base64.b64decode(raw[7:]).decode("utf-8")
    return json.loads(raw)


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
            elif bit_depth != 8:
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
            rows.append(row)
    out_channels = 3 if color_type == 3 else samples_per_pixel
    return width, height, out_channels, rows


def pixel_rgb(rows, channels, x, y):
    row = rows[y]
    off = x * channels
    if channels in (3, 4):
        return row[off], row[off + 1], row[off + 2]
    v = row[off]
    return v, v, v


def dominant_rgb(rows, channels, width, height, x0, y0, x1, y1):
    """Return the most common RGB color inside a clamped rectangle."""
    ax = max(0, min(width - 1, int(x0)))
    bx = max(ax + 1, min(width, int(x1)))
    ay = max(0, min(height - 1, int(y0)))
    by = max(ay + 1, min(height, int(y1)))
    counts = {}
    for y in range(ay, by):
        for x in range(ax, bx):
            rgb = pixel_rgb(rows, channels, x, y)
            counts[rgb] = counts.get(rgb, 0) + 1
    if not counts:
        raise SystemExit(f"Empty sample box ({ax},{ay})..({bx},{by})")
    color, hits = max(counts.items(), key=lambda kv: kv[1])
    return color, hits, (bx - ax) * (by - ay)


def fmt_hex(rgb):
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def max_diff(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def check_joined_colors(args):
    """Compare bar segment backgrounds against open side bar and bar middle."""
    # Usage: joined <png> <mode:open|closed-left> <spec-json-or-base64>
    png_path = Path(args[0])
    mode = args[1]
    spec = decode_json_arg(args[2])
    width, height, channels, rows = read_png(png_path)
    ox = spec["origin"]["x"]
    oy = spec["origin"]["y"]

    def rel(box):
        return (
            box["x"] - ox,
            box["y"] - oy,
            box["x"] - ox + box["w"],
            box["y"] - oy + box["h"],
        )

    tb = rel(spec["title_bar"])
    sb = rel(spec["status_bar"])
    mid_x = (tb[0] + tb[2]) // 2
    # S47: root has no page tab or Pages tab list; sample empty title-bar middle
    # space between Title Bar · Middle and the open right side bar.
    mid_item = rel(spec["title_middle_item"])
    right_box = rel(spec["right_side_bar"])
    empty_left, empty_right = mid_item[2] + 8, right_box[0] - 8
    if empty_right - empty_left < 8:
        raise SystemExit(
            "No empty title-bar middle space available for color sample "
            f"(title_middle_item right={mid_item[2]}, right_side_bar left={right_box[0]})"
        )
    tb_mid_rgb, _, _ = dominant_rgb(rows, channels, width, height,
                                   empty_left, tb[1] + 2, empty_right, tb[3] - 2)
    sb_mid_rgb, _, _ = dominant_rgb(rows, channels, width, height, mid_x - 30, sb[1] + 2, mid_x + 30, sb[3] - 2)

    if mode == "open":
        left_box = rel(spec["left_side_bar"])
        # Sample interior of left and right side bars (away from label at top).
        left_bg, _, _ = dominant_rgb(
            rows, channels, width, height,
            left_box[0] + 12, left_box[1] + max(40, (left_box[3] - left_box[1]) // 2),
            left_box[2] - 12, left_box[3] - 12,
        )
        right_bg, _, _ = dominant_rgb(
            rows, channels, width, height,
            right_box[0] + 12, right_box[1] + max(40, (right_box[3] - right_box[1]) // 2),
            right_box[2] - 12, right_box[3] - 12,
        )
        # Sample title bar & status bar directly above/below the open left and right side bars.
        tb_left, _, _ = dominant_rgb(
            rows, channels, width, height,
            left_box[0] + 8, tb[1] + 2, left_box[2] - 8, tb[3] - 2,
        )
        sb_left, _, _ = dominant_rgb(
            rows, channels, width, height,
            left_box[0] + 8, sb[1] + 2, left_box[2] - 8, sb[3] - 2,
        )
        tb_right, _, _ = dominant_rgb(
            rows, channels, width, height,
            right_box[0] + 8, tb[1] + 2, right_box[2] - 8, tb[3] - 2,
        )
        sb_right, _, _ = dominant_rgb(
            rows, channels, width, height,
            right_box[0] + 8, sb[1] + 2, right_box[2] - 8, sb[3] - 2,
        )

        tol = 8
        if max_diff(left_bg, tb_mid_rgb) < 6:
            raise SystemExit(
                f"{png_path.name}: side bar bg {fmt_hex(left_bg)} is too close to title bar middle {fmt_hex(tb_mid_rgb)} to distinguish Joined."
            )
        checks = [
            ("title bar over left side bar", tb_left, left_bg),
            ("status bar under left side bar", sb_left, left_bg),
            ("title bar over right side bar", tb_right, right_bg),
            ("status bar under right side bar", sb_right, right_bg),
        ]
        for label, actual, expected in checks:
            if max_diff(actual, expected) > tol:
                raise SystemExit(
                    f"{png_path.name}: {label} dominant {fmt_hex(actual)} != side bar {fmt_hex(expected)} "
                    f"(title middle {fmt_hex(tb_mid_rgb)}, status middle {fmt_hex(sb_mid_rgb)})."
                )
        print(
            f"{png_path.name} [joined open]: side bar={fmt_hex(left_bg)}/{fmt_hex(right_bg)}, "
            f"title left/mid/right={fmt_hex(tb_left)}/{fmt_hex(tb_mid_rgb)}/{fmt_hex(tb_right)}, "
            f"status left/mid/right={fmt_hex(sb_left)}/{fmt_hex(sb_mid_rgb)}/{fmt_hex(sb_right)}."
        )
    elif mode == "closed-left":
        # With left side bar closed, the title bar over the former left side bar area returns to title_bar middle color.
        x0 = max(tb[0] + 4, spec["sample_left_x"] - ox)
        x1 = min(tb[2] - 4, x0 + 80)
        tb_left, _, _ = dominant_rgb(rows, channels, width, height, x0, tb[1] + 2, x1, tb[3] - 2)
        if max_diff(tb_left, tb_mid_rgb) > 8:
            raise SystemExit(
                f"{png_path.name} [joined closed-left]: title bar left {fmt_hex(tb_left)} != middle {fmt_hex(tb_mid_rgb)}."
            )
        print(
            f"{png_path.name} [joined closed-left]: title bar left {fmt_hex(tb_left)} matches middle {fmt_hex(tb_mid_rgb)}."
        )
    else:
        raise SystemExit(f"Unknown joined check mode {mode!r}")


def load_trace(home):
    _scripts = str(Path(__file__).resolve().parents[2] / "scripts")
    if _scripts not in sys.path:
        sys.path.insert(0, _scripts)
    from logs import iter_lifecycle_lines
    rows = []
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def check_trace(args):
    mode, home = args[0], args[1]
    rows = load_trace(home)
    groups = [r for r in rows if r.get("kind") == "group-start"]
    events = [r for r in rows if r.get("kind") == "line"]
    group_by_id = {g["id"]: g for g in groups}

    if mode == "off":
        if any(g.get("name") == "window-bars-tour-register" for g in groups):
            raise SystemExit("WINDOW_BARS_TOUR unset still logged window-bars-tour-register.")
        print("Verified window-bars-tour-register did not run without WINDOW_BARS_TOUR.")
        return

    if mode == "count-side-bar-show":
        expected = int(args[2])
        actual = sum(1 for g in groups if g.get("name") == "side-bar-show")
        if actual != expected:
            raise SystemExit(f"Expected {expected} side-bar-show groups (resizing must log none); found {actual}.")
        print(f"Verified side-bar-show group count remained {actual} across resize/reset.")
        return

    if mode == "zoom-refused":
        refused = [
            e for e in events
            if e.get("level") == "INFO"
            and e.get("message") == "refused"
            and group_by_id.get(e.get("group"), {}).get("name") == "layout-action"
            and group_by_id.get(e.get("group"), {}).get("fields", {}).get("action") == "ToggleZoom"
            and e.get("fields", {}).get("page") == "workspace"
        ]
        if not refused:
            raise SystemExit("Expected INFO 'refused' under layout-action{action=ToggleZoom} with page=workspace.")
        print(f"Verified ToggleZoom refused under workspace page ({len(refused)} INFO event(s)).")
        return

    if mode == "session":
        session_path = Path(home) / "data/session.json"
        if not session_path.is_file():
            raise SystemExit(f"Missing {session_path}")
        data = json.loads(session_path.read_text(encoding="utf-8"))
        windows = data.get("windows", [])
        if not windows:
            raise SystemExit(f"session.json has no windows: {data}")
        win = windows[0]
        side_bars = win.get("side_bars", [])
        pages = win.get("pages", [])
        if len(side_bars) != 2 or not side_bars[0] or not side_bars[1]:
            raise SystemExit(f"Expected both side_bars saved in session.json, got {side_bars}")
        if not side_bars[0].get("open") or not side_bars[1].get("open"):
            raise SystemExit(f"Expected both side_bars open in session.json, got {side_bars}")
        if "workspace" not in pages:
            raise SystemExit(f"Expected 'workspace' in session.json windows[0].pages, got {pages}")
        print(f"Verified session.json: side_bars={side_bars}, pages={pages}.")
        return

    if mode == "search-session":
        session_path = Path(home) / "data/session.json"
        if not session_path.is_file():
            raise SystemExit(f"Missing {session_path}")
        data = json.loads(session_path.read_text(encoding="utf-8"))
        windows = data.get("windows", [])
        if not windows:
            raise SystemExit(f"session.json has no windows: {data}")
        side_bars = windows[0].get("side_bars", [])
        left = side_bars[0] if side_bars else None
        if not left or not left.get("open") or left.get("view") != "search":
            raise SystemExit(f"Expected left side bar open on 'search' in session.json, got {side_bars}")
        print(f"Verified session.json left side bar: {left}.")
        return

    raise SystemExit(f"Unknown trace check mode {mode!r}")


def check_popup_geometry(args):
    spec = decode_json_arg(args[0])
    item = spec["item"]
    popup_row = spec["popup_row"]
    win = spec["window"]
    # Popup opens above Status Bar · Left, left edge near item's left edge, >= 0.5rem (~6px+) from window left.
    if popup_row["y"] + popup_row["h"] > item["y"] + 4:
        raise SystemExit(f"Popup row {popup_row} is not above status item {item}.")
    margin_left = popup_row["x"] - win["x"]
    if margin_left < 4:
        raise SystemExit(f"Popup row {popup_row} is too close to window left edge {win['x']} (margin={margin_left}px).")
    if abs(popup_row["x"] - item["x"]) > 80:
        raise SystemExit(f"Popup left x={popup_row['x']} is not aligned near item left x={item['x']}.")
    print(
        f"Verified popup placement above item: row=({popup_row['x']},{popup_row['y']} {popup_row['w']}x{popup_row['h']}), "
        f"item=({item['x']},{item['y']}), left_margin={margin_left}px."
    )


def check_popup_ocr(args):
    # Usage: popup-ocr <tesseract> <png> <origin_x> <origin_y> <scale> <find|absent> <label>
    engine = args[0]
    image = Path(args[1])
    origin_x = int(args[2])
    origin_y = int(args[3])
    scale = int(args[4])
    mode = args[5]
    label = args[6]
    output = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "11", "tsv"],
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    image.with_suffix(".tsv").write_text(output, encoding="utf-8")

    def clean(text):
        return re.sub(r"[^a-z0-9._-]+", "", text.casefold())

    target_tokens = [clean(tok) for tok in label.split() if clean(tok)]
    lines = {}
    for row in csv.DictReader(output.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") == "5" and (row.get("text") or "").strip():
            key = tuple(row[f] for f in ("page_num", "block_num", "par_num", "line_num"))
            lines.setdefault(key, []).append(row)

    matches = []
    observed = []
    for words in lines.values():
        observed.append(" ".join(w["text"].strip() for w in words))
        cleaned = [(clean(w["text"]), w) for w in words if clean(w["text"])]
        for start in range(len(cleaned) - len(target_tokens) + 1):
            window = cleaned[start:start + len(target_tokens)]
            if [tok for tok, _ in window] == target_tokens:
                ws = [w for _, w in window]
                left = min(int(w["left"]) for w in ws)
                top = min(int(w["top"]) for w in ws)
                right = max(int(w["left"]) + int(w["width"]) for w in ws)
                bottom = max(int(w["top"]) + int(w["height"]) for w in ws)
                matches.append({
                    "x": origin_x + left // scale,
                    "y": origin_y + top // scale,
                    "w": max(1, (right - left) // scale),
                    "h": max(1, (bottom - top) // scale),
                })

    if mode == "find":
        if not matches:
            raise SystemExit(f"{image.name}: popup row {label!r} not found in OCR; observed={observed[:30]}")
        print(json.dumps(matches[0]))
    elif mode == "absent":
        if matches:
            raise SystemExit(f"{image.name}: popup row {label!r} still visible in OCR at {matches[0]}; observed={observed[:30]}")
        print(f"{image.name}: verified popup row {label!r} absent via OCR.")
    else:
        raise SystemExit(f"Unknown popup-ocr mode {mode!r}")


def check_inactive_title_bar(args):
    # Usage: inactive-title-bar <active_png> <inactive_png> <spec_json_or_base64>
    active_path, inactive_path = Path(args[0]), Path(args[1])
    spec = decode_json_arg(args[2])
    aw, ah, ac, arows = read_png(active_path)
    iw, ih, ic, irows = read_png(inactive_path)
    rect = spec["sample_rect"]
    x0, y0, x1, y1 = rect["x"], rect["y"], rect["x"] + rect["w"], rect["y"] + rect["h"]
    active_rgb, _, _ = dominant_rgb(arows, ac, aw, ah, x0, y0, x1, y1)
    inactive_rgb, _, _ = dominant_rgb(irows, ic, iw, ih, x0, y0, x1, y1)
    exp_active = tuple(spec.get("expected_active", [24, 24, 24]))
    exp_inactive = tuple(spec.get("expected_inactive", [31, 31, 31]))
    tol = int(spec.get("tolerance", 4))

    errors = []
    if max_diff(active_rgb, exp_active) > tol:
        errors.append(f"Active title bar rgb {active_rgb} differs from expected {exp_active} (tol {tol})")
    if max_diff(inactive_rgb, exp_inactive) > tol:
        errors.append(f"Inactive title bar rgb {inactive_rgb} differs from expected {exp_inactive} (tol {tol})")
    if max_diff(active_rgb, inactive_rgb) < 4:
        errors.append(f"Inactive title bar rgb {inactive_rgb} did not differ from active {active_rgb}")
    if errors:
        raise SystemExit(f"{active_path.name}/{inactive_path.name}: " + "; ".join(errors))
    print(f"Title bar colors matched: active={active_rgb}, inactive={inactive_rgb}.")


def check_caption_font(args):
    # Usage: caption-font <rest_png> <hover_png> <spec_json_or_base64>
    rest_path, hover_path = Path(args[0]), Path(args[1])
    spec = decode_json_arg(args[2])
    scale = float(spec.get("scale", 1.0))
    title_bar_h = int(spec["title_bar_h"])
    buttons = spec["buttons"]
    min_h = int(round(float(spec.get("min_logical_height", 38)) * scale))
    h_tol = max(2, int(round(2 * scale)))

    errors = []
    if title_bar_h < min_h:
        errors.append(f"Title bar height {title_bar_h}px did not scale above {min_h}px at large UI font")
    for btn in buttons:
        bh = int(btn["h"])
        if bh < min_h:
            errors.append(f"Caption button {btn['name']!r} height {bh}px is below scaled minimum {min_h}px")
        if abs(bh - title_bar_h) > h_tol:
            errors.append(f"Caption button {btn['name']!r} height {bh}px != title bar height {title_bar_h}px (tol {h_tol}px)")

    wr, hr, cr, rrows = read_png(rest_path)
    wh, hh, ch, hrows = read_png(hover_path)
    ox, oy = int(spec["origin"]["x"]), int(spec["origin"]["y"])
    cb = spec["close_button"]
    inset = 4
    w, h = min(wr, wh), min(hr, hh)
    x0 = max(0, min(w - 1, int(cb["x"]) - ox + inset))
    y0 = max(0, min(h - 1, int(cb["y"]) - oy + inset))
    x1 = max(x0 + 1, min(w, int(cb["x"]) + int(cb["w"]) - ox - inset))
    y1 = max(y0 + 1, min(h, int(cb["y"]) + int(cb["h"]) - oy - inset))
    rest_px = [pixel_rgb(rrows, cr, x, y) for y in range(y0, y1) for x in range(x0, x1)]
    hover_px = [pixel_rgb(hrows, ch, x, y) for y in range(y0, y1) for x in range(x0, x1)]
    hover_errors, summary = check_windows_close_hover(
        rest_px, hover_px, red_tolerance=int(spec.get("red_tolerance", 16))
    )
    errors.extend(hover_errors)
    if errors:
        raise SystemExit(f"{hover_path.name}: " + "; ".join(errors))
    print(
        f"Caption buttons matched title bar {title_bar_h}px (scale={scale}); "
        f"close hover={summary['hover_bg']} (rest={summary['rest_bg']}, white_glyph_px={summary['white_glyph_px']})."
    )


def write_settings(args):
    home, raw = Path(args[0]), args[1]
    data = decode_json_arg(raw)
    config = home / "config"
    config.mkdir(parents=True, exist_ok=True)
    path = config / "settings.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {path}: {json.dumps(data)}")


def main():
    cmd = sys.argv[1]
    if cmd == "joined":
        check_joined_colors(sys.argv[2:])
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    elif cmd == "popup-geometry":
        check_popup_geometry(sys.argv[2:])
    elif cmd == "popup-ocr":
        check_popup_ocr(sys.argv[2:])
    elif cmd == "inactive-title-bar":
        check_inactive_title_bar(sys.argv[2:])
    elif cmd == "caption-font":
        check_caption_font(sys.argv[2:])
    elif cmd == "write-settings":
        write_settings(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
