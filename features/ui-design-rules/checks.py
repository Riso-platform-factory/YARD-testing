"""Tour card, dev inspector, and Windows close-hover checks for ui-design-rules (#80)."""

import base64
import json
from pathlib import Path
import struct
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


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


def rgb_at(rows, ch, x, y):
    row = rows[y]
    o = x * ch
    if ch >= 3:
        return row[o], row[o + 1], row[o + 2]
    v = row[o]
    return v, v, v


def max_ch_diff(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


def sum_ch_diff(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def median_rgb(pixels):
    if not pixels:
        return (0, 0, 0)
    rs = sorted(p[0] for p in pixels)
    gs = sorted(p[1] for p in pixels)
    bs = sorted(p[2] for p in pixels)
    m = len(pixels) // 2
    return (rs[m], gs[m], bs[m])


def luminance(rgb):
    return 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]


def clamp_rect(w, h, x0, y0, x1, y1):
    cx0 = max(0, min(w - 1, int(x0)))
    cy0 = max(0, min(h - 1, int(y0)))
    cx1 = max(cx0 + 1, min(w, int(x1)))
    cy1 = max(cy0 + 1, min(h, int(y1)))
    return cx0, cy0, cx1, cy1


def find_text_bands(rows, ch, w, h, x0, y0, x1, y1, bg):
    """Find horizontal lines of text inside a box and measure each band's cap height."""
    x0, y0, x1, y1 = clamp_rect(w, h, x0, y0, x1, y1)
    peak = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            d = max_ch_diff(rgb_at(rows, ch, x, y), bg)
            if d > peak:
                peak = d
    if peak < 18:
        return []
    thresh = max(14, int(round(0.35 * peak)))
    row_counts = []
    for y in range(y0, y1):
        c = 0
        for x in range(x0, x1):
            if max_ch_diff(rgb_at(rows, ch, x, y), bg) >= thresh:
                c += 1
        row_counts.append((y, c))

    # Split into contiguous vertical bands of rows with >= 2 inked pixels.
    bands = []
    cur = []
    for y, c in row_counts:
        if c >= 2:
            cur.append((y, c))
        else:
            if cur:
                bands.append(cur)
                cur = []
    if cur:
        bands.append(cur)

    results = []
    for band in bands:
        if len(band) < 4:
            continue
        # Skip horizontal divider lines (1-2px wide full-width bars already filtered by len >= 4).
        band_max = max(c for _, c in band)
        top_y = band[0][0]
        base_thresh = max(2, int(round(0.45 * band_max)))
        base_y = max(y for y, c in band if c >= base_thresh)
        results.append({
            "top": top_y,
            "baseline": base_y,
            "bottom": band[-1][0],
            "cap_h": base_y - top_y + 1,
            "full_h": band[-1][0] - top_y + 1,
            "peak": peak,
            "thresh": thresh,
            "max_cols": band_max,
        })
    return results


def sample_local_bg(rows, ch, w, h, x0, y0, x1, y1):
    x0, y0, x1, y1 = clamp_rect(w, h, x0, y0, x1, y1)
    edge = []
    for x in range(x0, x1):
        edge.append(rgb_at(rows, ch, x, y0))
        edge.append(rgb_at(rows, ch, x, y1 - 1))
    for y in range(y0, y1):
        edge.append(rgb_at(rows, ch, x0, y))
        edge.append(rgb_at(rows, ch, x1 - 1, y))
    return median_rgb(edge)


def check_heading_divider(rows, ch, w, h, heading, ox, oy, bg, scale):
    hx = int(heading["x"]) - ox
    hy = int(heading["y"]) - oy
    hw = int(heading["w"])
    hh = int(heading["h"])
    x0, _, x1, _ = clamp_rect(w, h, hx + 4, hy, hx + hw - 4, hy + hh)
    if x1 - x0 < 20:
        return None
    y_start = max(2, hy + hh - max(6, int(round(6 * scale))))
    y_end = min(h - 3, hy + hh + max(3, int(round(3 * scale))))
    step = max(2, int(round(2 * scale)))
    best = None
    for y in range(y_start, y_end + 1):
        line_px = [rgb_at(rows, ch, x, y) for x in range(x0, x1)]
        med = median_rgb(line_px)
        uniform = sum(1 for p in line_px if max_ch_diff(p, med) <= 5) / len(line_px)
        if uniform < 0.82:
            continue
        above = median_rgb([rgb_at(rows, ch, x, max(0, y - step)) for x in range(x0, x1, max(1, (x1 - x0) // 20))])
        below = median_rgb([rgb_at(rows, ch, x, min(h - 1, y + step)) for x in range(x0, x1, max(1, (x1 - x0) // 20))])
        d_bg = sum_ch_diff(med, bg)
        d_above = sum_ch_diff(med, above)
        d_below = sum_ch_diff(med, below)
        if d_bg >= 6 and min(d_above, d_below) >= 4 and min(sum_ch_diff(above, bg), sum_ch_diff(below, bg)) <= 18:
            if best is None or d_bg > best["contrast"]:
                best = {"y": y, "rgb": med, "uniform": round(uniform, 3), "contrast": d_bg}
    return best


def check_framed_field(rows, ch, w, h, field, ox, oy, bg, scale):
    fx = int(field["x"]) - ox
    fy = int(field["y"]) - oy
    fw = int(field["w"])
    fh = int(field["h"])
    pad_x = max(14, int(round(16 * scale)))
    pad_y = max(10, int(round(12 * scale)))
    ix0, iy0, ix1, iy1 = clamp_rect(w, h, fx + 2, fy + 1, fx + fw - 2, fy + fh - 1)
    # Sample interior background from top/bottom interior strips (least likely to hit text glyphs).
    inner_samples = []
    for x in range(ix0, ix1, max(1, (ix1 - ix0) // 30)):
        inner_samples.append(rgb_at(rows, ch, x, iy0))
        inner_samples.append(rgb_at(rows, ch, x, iy1 - 1))
    inner_bg = median_rgb(inner_samples)

    def find_h_border(y_lo, y_hi):
        y_lo = max(1, y_lo)
        y_hi = min(h - 2, y_hi)
        best = None
        for y in range(y_lo, y_hi + 1):
            pxs = [rgb_at(rows, ch, x, y) for x in range(ix0, ix1)]
            med = median_rgb(pxs)
            uni = sum(1 for p in pxs if max_ch_diff(p, med) <= 6) / len(pxs)
            if uni < 0.75:
                continue
            d_in = max_ch_diff(med, inner_bg)
            d_out = max_ch_diff(med, bg)
            if d_in >= 8 and d_out >= 6:
                score = d_in + d_out
                if best is None or score > best["score"]:
                    best = {"pos": y, "rgb": med, "uni": round(uni, 3), "score": score}
        return best

    top_b = find_h_border(fy - pad_y, fy + 2)
    bot_b = find_h_border(fy + fh - 2, fy + fh + pad_y)
    if top_b is None or bot_b is None:
        return {
            "ok": False,
            "inner_bg": inner_bg,
            "top": top_b,
            "bottom": bot_b,
            "left": None,
            "right": None,
        }

    vy0 = max(0, top_b["pos"] + 2)
    vy1 = min(h, bot_b["pos"] - 1)
    if vy1 - vy0 < 6:
        vy0, vy1 = max(0, top_b["pos"]), min(h, bot_b["pos"] + 1)

    def find_v_border(x_lo, x_hi):
        x_lo = max(1, x_lo)
        x_hi = min(w - 2, x_hi)
        best = None
        for x in range(x_lo, x_hi + 1):
            pxs = [rgb_at(rows, ch, x, y) for y in range(vy0, vy1)]
            med = median_rgb(pxs)
            uni = sum(1 for p in pxs if max_ch_diff(p, med) <= 8) / len(pxs)
            if uni < 0.72:
                continue
            d_in = max_ch_diff(med, inner_bg)
            d_out = max_ch_diff(med, bg)
            if d_in >= 8 and d_out >= 6:
                score = d_in + d_out
                if best is None or score > best["score"]:
                    best = {"pos": x, "rgb": med, "uni": round(uni, 3), "score": score}
        return best

    left_b = find_v_border(fx - pad_x, fx + 2)
    right_b = find_v_border(fx + fw - 2, fx + fw + pad_x)
    return {
        "ok": all(b is not None for b in (top_b, bot_b, left_b, right_b)),
        "inner_bg": inner_bg,
        "top": top_b,
        "bottom": bot_b,
        "left": left_b,
        "right": right_b,
    }


def card_content(spec, pad16):
    # Headline is the first heading in the card. SectionHeader nodes follow.
    headings = sorted(spec["headings"], key=lambda hd: int(hd["y"]))
    if len(headings) < 2:
        raise SystemExit("Expected a visible card title and at least one section heading.")
    card_top = int(headings[0]["y"]) - pad16
    controls = spec.get("controls", [])
    tb_bottom = int(spec["title_bar_bottom"])
    tab_roles = {"page tab list": "page tab", "ControlType.Tab": "ControlType.TabItem"}
    for strip in controls:
        tab_role = tab_roles.get(strip.get("role"))
        if not tab_role or strip.get("name") != "Cases":
            continue
        top = int(strip["y"])
        bottom = top + int(strip["h"])
        if top < tb_bottom - 2 or bottom > card_top:
            continue
        # TourPage owns this strip and its tabs. Keep checking any other
        # controls even if they happen to be on the same row.
        def is_case_tab(c):
            return (
                c.get("role") == tab_role
                and top <= int(c["y"]) and int(c["y"]) + int(c["h"]) <= bottom
                and int(strip["x"]) <= int(c["x"])
                and int(c["x"]) + int(c["w"]) <= int(strip["x"]) + int(strip["w"])
            )

        return headings, [c for c in controls if c is not strip and not is_case_tab(c)], bottom
    return headings, controls, tb_bottom


def check_tour_card(args):
    # Usage: check-card <png> <spec_json_or_base64>
    img_path = Path(args[0])
    spec = decode_json_arg(args[1])
    w, h, ch, rows = read_png(img_path)
    ox = int(spec["origin"]["x"])
    oy = int(spec["origin"]["y"])
    win = spec["window"]
    scale = float(spec.get("scale", 1.0))
    mode = spec["mode"]
    fields = spec.get("fields", [])
    other_text_boxes = spec.get("other_text_boxes", [])
    tb_bottom = int(spec["title_bar_bottom"])

    errors = []
    notes = []

    # 1. Card bounds & start alignment (Card max_w = 36rem = 576px * scale, padding = 16px * scale).
    pad16 = int(round(16 * scale))
    headings, controls, chrome_bottom = card_content(spec, pad16)
    title, *sections = headings
    body_left = int(spec.get("body_left", win["x"]))
    inner_left = min(int(hd["x"]) for hd in headings)
    inner_right = max(int(hd["x"]) + int(hd["w"]) for hd in headings)
    card_left = inner_left - pad16
    card_right = inner_right + pad16
    card_w = card_right - card_left
    # Allow 2 px for integer rounding of accessibility bounds and padding.
    max_allowed_w = int(round(576 * scale)) + 2
    notes.append(f"card=[{card_left}..{card_right}] body_left={body_left} w={card_w}px (limit={max_allowed_w}px, scale={scale:.2f})")

    if card_w > max_allowed_w:
        errors.append(f"card width {card_w}px exceeds 576*scale ({max_allowed_w}px)")
    if card_w < int(round(200 * scale)):
        errors.append(f"card width {card_w}px unexpectedly small")
    if card_left < body_left - 4 or card_left - body_left > int(round(56 * scale)):
        errors.append(f"card is not start-aligned to body (card_left={card_left}, body_left={body_left}, win.x={win['x']})")
    if (int(win["x"]) + int(win["w"])) - card_right < int(round(120 * scale)):
        errors.append(
            f"wide window expected empty canvas right of card (card_right={card_right}, win_right={win['x'] + win['w']})"
        )

    for ctrl in controls:
        cl = int(ctrl["x"])
        cr = cl + int(ctrl["w"])
        if cl < card_left - 8 or cr > card_right + 8:
            errors.append(
                f"control {ctrl.get('name')!r} [{cl}..{cr}] outside card [{card_left}..{card_right}]"
            )

    # 2. Sample wide-window right canvas background (theme mode + unstretched card proof).
    sample_top = max(tb_bottom + int(round(24 * scale)), chrome_bottom) - oy
    bg_x0, bg_y0, bg_x1, bg_y1 = clamp_rect(
        w, h,
        card_right - ox + int(round(24 * scale)),
        sample_top,
        int(win["x"]) + int(win["w"]) - ox - int(round(20 * scale)),
        min(int(win["y"]) + int(win["h"]) - oy - int(round(20 * scale)), sample_top + int(round(196 * scale))),
    )
    bg_samples = [
        rgb_at(rows, ch, x, y)
        for y in range(bg_y0, bg_y1, max(1, (bg_y1 - bg_y0) // 25))
        for x in range(bg_x0, bg_x1, max(1, (bg_x1 - bg_x0) // 25))
    ]
    bg = median_rgb(bg_samples)
    bg_uniform = sum(1 for p in bg_samples if max_ch_diff(p, bg) <= 10) / max(1, len(bg_samples))
    lum = luminance(bg)
    notes.append(f"bg={bg} lum={lum:.1f} right_uniform={bg_uniform:.3f}")
    if mode == "dark" and lum >= 95:
        errors.append(f"One Dark expected dark background luminance < 95, got {lum:.1f} ({bg})")
    if mode == "light" and lum <= 180:
        errors.append(f"One Light expected light background luminance > 180, got {lum:.1f} ({bg})")
    if bg_uniform < 0.95:
        errors.append(f"content leaked right of card into empty canvas (uniform={bg_uniform:.3f})")

    # 3. Measure the title inside its own accessibility box, then the
    # optional hint between that box and the first section.
    tx = int(title["x"]) - ox
    ty = int(title["y"]) - oy
    title_bottom = ty + int(title["h"])
    title_bands = find_text_bands(
        rows, ch, w, h, tx, ty, tx + int(title["w"]), title_bottom, bg,
    )
    if not title_bands:
        errors.append(f"could not measure card title {title['name']!r}")
    else:
        title_h = title_bands[0]["cap_h"]
        notes.append(f"title_cap_h={title_h}px")
        hints = find_text_bands(
            rows, ch, w, h, inner_left - ox - 4, title_bottom,
            inner_right - ox + 4, int(sections[0]["y"]) - oy - 2, bg,
        )
        for idx, extra in enumerate(hints, 1):
            notes.append(f"subtitle_line{idx}_cap_h={extra['cap_h']}px")
            if extra["cap_h"] >= title_h:
                errors.append(f"subtitle/hint line {idx} cap_h={extra['cap_h']} >= title cap_h={title_h}")

        # Compare each visible section heading text size and check its divider line.
        for hd in sections:
            hx = int(hd["x"]) - ox
            hy = int(hd["y"]) - oy
            hw = int(hd["w"])
            hh = int(hd["h"])
            if hy + hh > int(win["y"]) + int(win["h"]) - oy - 6:
                continue
            hd_bands = find_text_bands(
                rows, ch, w, h,
                hx - 2, hy, hx + hw, hy + hh - max(3, int(round(3 * scale))),
                bg,
            )
            if not hd_bands:
                errors.append(f"could not measure section heading text for {hd['name']!r}")
            else:
                hd_h = hd_bands[0]["cap_h"]
                notes.append(f"heading({hd['name']})_cap_h={hd_h}px")
                if hd_h >= title_h:
                    errors.append(f"section heading {hd['name']!r} cap_h={hd_h} >= title cap_h={title_h}")
            div_info = check_heading_divider(rows, ch, w, h, hd, ox, oy, bg, scale)
            if div_info is None:
                errors.append(f"missing horizontal divider line under section heading {hd['name']!r}")
            else:
                notes.append(f"divider({hd['name']})@y={div_info['y']} rgb={div_info['rgb']}")

        # Compare sampled body/control text boxes against title height.
        for box in other_text_boxes:
            bx = int(box["x"]) - ox
            by = int(box["y"]) - oy
            bw = int(box["w"])
            bh = int(box["h"])
            if by + bh > int(win["y"]) + int(win["h"]) - oy - 6 or bw < 16 or bh < 10:
                continue
            inset = max(2, int(round(2 * scale)))
            left_inset = inset
            role_lc = str(box.get("role", "")).lower()
            if role_lc in ("controltype.radiobutton", "controltype.checkbox", "radio button", "check box"):
                if bw > int(round(36 * scale)):
                    left_inset = max(inset, int(round(20 * scale)))
            lbg = sample_local_bg(rows, ch, w, h, bx + left_inset, by + inset, bx + bw - inset, by + bh - inset)
            obands = find_text_bands(
                rows, ch, w, h,
                bx + left_inset, by + inset, bx + bw - inset, by + bh - inset,
                lbg,
            )
            if obands:
                oh = max(b["cap_h"] for b in obands)
                notes.append(f"other({box.get('name','')})_cap_h={oh}px")
                if oh >= title_h:
                    errors.append(f"control/body text {box.get('name')!r} cap_h={oh} >= title cap_h={title_h}")

    # 4. Framed text fields (all 4 borders visible).
    checked_fields = 0
    for f in fields:
        fy = int(f["y"]) - oy
        fh = int(f["h"])
        if fy + fh > int(win["y"]) + int(win["h"]) - oy - 8:
            continue
        checked_fields += 1
        res = check_framed_field(rows, ch, w, h, f, ox, oy, bg, scale)
        if not res["ok"]:
            errors.append(f"text field {f.get('name')!r} missing 4-sided frame: {res}")
        else:
            notes.append(
                f"frame({f.get('name') or 'field'})=[{res['left']['pos']},{res['top']['pos']}..{res['right']['pos']},{res['bottom']['pos']}]"
            )
    if checked_fields == 0:
        errors.append("no visible text fields within viewport to verify framing")

    if errors:
        raise SystemExit(
            f"Tour card check failed on {img_path.name} ({mode}): "
            + "; ".join(errors)
            + " | "
            + ", ".join(notes)
        )
    print(f"Tour card check passed on {img_path.name} ({mode}): " + ", ".join(notes))


def check_narrow(args):
    # Usage: check-narrow <png> <spec_json_or_base64>
    img_path = Path(args[0])
    spec = decode_json_arg(args[1])
    w, h, ch, rows = read_png(img_path)
    ox = int(spec["origin"]["x"])
    oy = int(spec["origin"]["y"])
    win = spec["window"]
    scale = float(spec.get("scale", 1.0))
    tb_bottom = int(spec["title_bar_bottom"])

    errors = []
    if int(win["w"]) > int(round(405 * scale)):
        errors.append(f"narrow window width {win['w']}px > {int(round(405 * scale))}px")

    pad16 = int(round(16 * scale))
    headings, controls, chrome_bottom = card_content(spec, pad16)
    inner_right = max(int(hd["x"]) + int(hd["w"]) for hd in headings)
    card_right = min(int(win["x"]) + int(win["w"]), inner_right + pad16)

    for ctrl in controls:
        cr = int(ctrl["x"]) + int(ctrl["w"])
        if cr > card_right + 4:
            errors.append(
                f"narrow control {ctrl.get('name')!r} right={cr} passes card right edge={card_right}"
            )
        if cr > int(win["x"]) + int(win["w"]) + 2:
            errors.append(
                f"narrow control {ctrl.get('name')!r} right={cr} passes window right edge={win['x'] + win['w']}"
            )

    # Visually verify right padding strip inside the card right edge has no clipped control/text ink.
    strip_x0, strip_y0, strip_x1, strip_y1 = clamp_rect(
        w, h,
        card_right - ox - max(6, int(round(6 * scale))),
        max(tb_bottom + int(round(12 * scale)), chrome_bottom) - oy,
        card_right - ox - max(2, int(round(2 * scale))),
        int(win["y"]) + int(win["h"]) - oy - int(round(24 * scale)),
    )
    strip_px = [
        rgb_at(rows, ch, x, y)
        for y in range(strip_y0, strip_y1)
        for x in range(strip_x0, strip_x1)
    ]
    strip_med = median_rgb(strip_px)
    outliers = sum(1 for p in strip_px if max_ch_diff(p, strip_med) > 22)
    outlier_frac = outliers / max(1, len(strip_px))
    if outlier_frac > 0.02:
        errors.append(
            f"drawn pixels overflowed into narrow card right padding strip [{strip_x0}..{strip_x1}] "
            f"(outliers={outliers}/{len(strip_px)} = {outlier_frac:.3f}, bg={strip_med})"
        )

    if errors:
        raise SystemExit(
            f"Narrow 360px check failed on {img_path.name}: "
            + "; ".join(errors)
            + f" (win={win}, card_right={card_right})"
        )
    print(
        f"Narrow 360px check passed on {img_path.name}: win={win}, card_right={card_right}, "
        f"checked {len(controls)} control(s), right-margin outliers={outlier_frac:.4f}"
    )


def check_close_hover(args):
    # Usage: close-hover <rest_png> <hover_png> <spec_json_or_base64>
    rest_path, hover_path = Path(args[0]), Path(args[1])
    spec = decode_json_arg(args[2])
    wr, hr, cr, rr = read_png(rest_path)
    wh, hh, ch, rh = read_png(hover_path)
    w, h = min(wr, wh), min(hr, hh)
    ox = int(spec["origin"]["x"])
    oy = int(spec["origin"]["y"])
    btn = spec["button"]
    mode = spec["mode"]

    inset = 3
    x0, y0, x1, y1 = clamp_rect(
        w, h,
        int(btn["x"]) - ox + inset,
        int(btn["y"]) - oy + inset,
        int(btn["x"]) + int(btn["w"]) - ox - inset,
        int(btn["y"]) + int(btn["h"]) - oy - inset,
    )
    rest_px = [rgb_at(rr, cr, x, y) for y in range(y0, y1) for x in range(x0, x1)]
    hover_px = [rgb_at(rh, ch, x, y) for y in range(y0, y1) for x in range(x0, x1)]
    rest_bg = median_rgb(rest_px)
    hover_bg = median_rgb(hover_px)

    # Error glyph pixels have strong red excess (R - G >= 25 and R - B >= 20).
    rest_red = [p for p in rest_px if (p[0] - p[1]) >= 25 and (p[0] - p[2]) >= 20]
    hover_red = [p for p in hover_px if (p[0] - p[1]) >= 25 and (p[0] - p[2]) >= 20]
    best_red = max(hover_px, key=lambda p: (p[0] - p[1]) + (p[0] - p[2]))

    errors = []
    if mode == "light":
        # One Light: error.background = #fbdfd9 (251,223,217), error = #d36151 (211,97,81).
        if max_ch_diff(hover_bg, (251, 223, 217)) > 24:
            errors.append(f"One Light Close hover bg {hover_bg} far from error.background (251,223,217)")
        if (hover_bg[0] - hover_bg[2]) < 18:
            errors.append(f"One Light Close hover bg {hover_bg} does not show reddish error tint")
        if len(hover_red) < 8:
            errors.append(f"One Light Close hover expected error glyph pixels (>=8), found {len(hover_red)} (best={best_red})")
    elif mode == "dark":
        # One Dark: error.background = #d072771a over #3b414d -> ~(74,70,81), error = #d07277 (208,114,119).
        dr = hover_bg[0] - rest_bg[0]
        red_shift = (hover_bg[0] - hover_bg[2]) - (rest_bg[0] - rest_bg[2])
        if dr < 6 or red_shift < 6:
            errors.append(
                f"One Dark Close hover bg {hover_bg} vs rest {rest_bg} did not shift toward error.background (dR={dr}, red_shift={red_shift})"
            )
        if len(hover_red) < 8 or len(hover_red) <= len(rest_red):
            errors.append(
                f"One Dark Close hover expected error glyph pixels (>rest {len(rest_red)}, >=8), found {len(hover_red)} (best={best_red})"
            )
    else:
        raise SystemExit(f"Unknown theme mode {mode!r}")

    if errors:
        raise SystemExit(
            f"Close hover check ({mode}) failed: "
            + "; ".join(errors)
            + f" (rest_bg={rest_bg}, hover_bg={hover_bg}, rest_red={len(rest_red)}, hover_red={len(hover_red)}, best_red={best_red})"
        )
    print(
        f"Close hover check ({mode}) passed: rest_bg={rest_bg} -> hover_bg={hover_bg}, "
        f"error_glyph_px={len(hover_red)} (rest={len(rest_red)}), peak_error_rgb={best_red}"
    )


def check_inspector(case_dir, state):
    from results import trace_lines

    # Each press creates a fresh span with one DEBUG line. The message alone
    # does not distinguish open from closed.
    expected = {"before": 0, "open": 1, "closed": 2}[state]
    spans = []
    toggles = []
    for _, (start, group), event in trace_lines(case_dir / "home/logs/lifecycle.jsonl"):
        if group["name"] != "inspector-toggle":
            continue
        if event is None:
            spans.append(start)
        elif event["level"] == "DEBUG" and event["message"] == "inspector toggled":
            toggles.append(start)
    if len(spans) != expected or spans != toggles:
        raise SystemExit(f"Inspector {state}: expected toggle count {expected}, "
                         f"got spans {spans} and DEBUG lines in {toggles}")

    # Read-Card can retry OCR on an enlarged copy of the same screenshot.
    caption = case_dir / f"inspector-{state}.txt"
    retry = case_dir / f"inspector-{state}-caption.txt"
    text = caption.read_text(encoding="utf-8")
    if retry.exists():
        text += "\n" + retry.read_text(encoding="utf-8")
    text = " ".join(text.casefold().split())
    if state == "open":
        if "element inspector" not in text:
            raise SystemExit("Inspector heading missing from open screenshot")
    elif "element inspector" in text or "pick element" in text:
        raise SystemExit(f"Inspector {state}: panel visible in screenshot")
    print(f"Inspector {state}: verified {expected} toggles")


def write_settings(args):
    home, raw = Path(args[0]), args[1]
    data = decode_json_arg(raw)
    config = home / "config"
    config.mkdir(parents=True, exist_ok=True)
    path = config / "settings.json"
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {path}: {json.dumps(data)}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    cmd = sys.argv[1]
    if cmd == "write-settings":
        write_settings(sys.argv[2:])
    elif cmd == "check-card":
        check_tour_card(sys.argv[2:])
    elif cmd == "check-narrow":
        check_narrow(sys.argv[2:])
    elif cmd == "check-inspector":
        check_inspector(Path(sys.argv[2]), sys.argv[3])
    elif cmd == "close-hover":
        check_close_hover(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
