"""Pixel, focus-ring, OCR, privacy, and trace checks for form-controls (#56)."""

import json
from pathlib import Path
import re
import struct
import subprocess
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from logs import iter_lifecycle_lines, lifecycle_paths
import zlib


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


def parse_hex(color):
    text = color.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def check_ring(args):
    # Usage: ring <png> <label> <present|absent> [hex] [tolerance=22]
    path = Path(args[0])
    label = args[1]
    expect = args[2]
    width, height, channels, rows = read_png(path)
    if len(args) > 3:
        expected_hex = args[3]
    else:
        corners = [
            pixel_rgb(rows, channels, 0, 0),
            pixel_rgb(rows, channels, width - 1, 0),
            pixel_rgb(rows, channels, 0, height - 1),
            pixel_rgb(rows, channels, width - 1, height - 1),
        ]
        avg_luma = sum(r + g + b for r, g, b in corners) / (3 * len(corners))
        expected_hex = "#7d82e8" if avg_luma > 128 else "#47679e"
    tolerance = int(args[4]) if len(args) > 4 else 22
    target = parse_hex(expected_hex)
    matched = []
    min_dist = 999
    for y in range(height):
        for x in range(width):
            rgb = pixel_rgb(rows, channels, x, y)
            dist = max(abs(a - e) for a, e in zip(rgb, target))
            if dist < min_dist:
                min_dist = dist
            if dist <= tolerance:
                matched.append((x, y, rgb))
    if expect == "present":
        if len(matched) < 16:
            raise SystemExit(
                f"{path.name} [{label}]: expected focus ring ({expected_hex} +/-{tolerance}), "
                f"found {len(matched)} px (min_dist={min_dist})."
            )
        print(f"{path.name} [{label}]: focus ring present ({len(matched)} px near {expected_hex}).")
    elif expect == "absent":
        if len(matched) >= 12:
            raise SystemExit(
                f"{path.name} [{label}]: expected no focus ring ({expected_hex} +/-{tolerance}), "
                f"found {len(matched)} px."
            )
        print(f"{path.name} [{label}]: focus ring absent ({len(matched)} px near {expected_hex}).")
    else:
        raise SystemExit(f"Unknown ring expectation {expect!r}")


def check_diff_images(args):
    # Usage: diff-images <png_a> <png_b> <min_changed_pixels> <label>
    a_path, b_path = Path(args[0]), Path(args[1])
    min_changed = int(args[2])
    label = args[3] if len(args) > 3 else f"{a_path.name} vs {b_path.name}"
    wa, ha, ca, ra = read_png(a_path)
    wb, hb, cb, rb = read_png(b_path)
    w, h = min(wa, wb), min(ha, hb)
    changed = 0
    for y in range(h):
        for x in range(w):
            da = pixel_rgb(ra, ca, x, y)
            db = pixel_rgb(rb, cb, x, y)
            if max(abs(u - v) for u, v in zip(da, db)) > 15:
                changed += 1
    if changed < min_changed:
        raise SystemExit(f"[{label}]: expected >= {min_changed} changed pixels, found {changed}.")
    print(f"[{label}]: visual change verified ({changed} pixels changed).")


def check_ocr(args):
    # Usage: ocr <tesseract> <png> [--psm <mode>] [--whitelist <chars>] [--absent <pattern>]... [--present <pattern>]...
    engine = args[0]
    image = Path(args[1])
    psm = "6"
    whitelist = None
    present = []
    absent = []
    i = 2
    while i < len(args):
        if args[i] == "--psm":
            psm = args[i + 1]
            i += 2
        elif args[i] == "--whitelist":
            whitelist = args[i + 1]
            i += 2
        elif args[i] == "--absent":
            absent.append(args[i + 1])
            i += 2
        elif args[i] == "--present":
            present.append(args[i + 1])
            i += 2
        else:
            present.append(args[i])
            i += 1
    cmd = [engine, str(image), "stdout", "--psm", psm]
    if whitelist is not None:
        cmd += ["-c", f"tessedit_char_whitelist={whitelist}"]
    output = subprocess.check_output(
        cmd,
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    image.with_suffix(".txt").write_text(output, encoding="utf-8")
    normalized = " ".join(output.split())
    missing = [pat for pat in present if not re.search(pat, normalized, re.IGNORECASE)]
    unwanted = [pat for pat in absent if re.search(pat, normalized, re.IGNORECASE)]
    if missing or unwanted:
        raise SystemExit(
            f"{image.name} OCR mismatch: missing={missing}, unwanted={unwanted}; observed={normalized!r}"
        )
    print(f"{image.name} OCR matched present={present} absent={absent}: {normalized[:160]!r}")


def load_trace(home):
    rows = []
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def target_visible(bounds, viewport):
    return (bounds["w"] > 0 and bounds["h"] > 0
            and bounds["x"] >= viewport["x"] and bounds["x"] + bounds["w"] <= viewport["x"] + viewport["w"]
            and bounds["y"] >= viewport["y"] + 45
            and bounds["y"] + bounds["h"] <= viewport["y"] + viewport["h"] - 45)


def invoke_increment_button(button):
    action = button.get_action_iface()
    return bool(action is not None and action.get_n_actions() > 0 and action.do_action(0))


def increment_action_index(names):
    return next((i for i, name in enumerate(names) if (name or "").casefold() in ("increment", "increase")), None)


def check_trace(args):
    mode, home = args[0], args[1]
    rows = load_trace(home)
    groups = [r for r in rows if r.get("kind") == "group-start"]
    events = [r for r in rows if r.get("kind") == "line"]
    group_by_id = {g["id"]: g for g in groups}

    if mode == "typed-step":
        start, expected = int(args[2]), int(args[3])
        if not lifecycle_paths(Path(home) / "logs") or start < 0 or start > len(rows):
            raise SystemExit("Typed-step trace or starting boundary missing")
        segment = rows[start:]
        scoped = [r for r in segment if r.get("kind") == "group-start"]
        changes = [r for r in scoped if r.get("name") == "form-control-change"
                   and r.get("fields", {}).get("control") == "number_field"]
        if len(changes) != expected or any(r.get("name") == "number-field-commit" for r in scoped):
            raise SystemExit("Typed step must emit exactly the expected Changed count and no commit group")
        print("Typed-step Changed count and absence of commit group verified")
        return

    if mode == "inactive":
        if any(g.get("name") == "form-controls-tour-init" for g in groups):
            raise SystemExit("FORM_CONTROLS_TOUR unset still logged form-controls-tour-init.")
        print("Verified form-controls-tour-init did not run without FORM_CONTROLS_TOUR.")
        return

    if mode == "no-leaks":
        secrets = args[2:]
        logs_dir = Path(home) / "logs"
        leaks = []
        for filename in ("yard.log.old", "yard.log", "lifecycle.old.jsonl", "lifecycle.jsonl"):
            path = logs_dir / filename
            if not path.is_file():
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for secret in secrets:
                if secret in text:
                    leaks.append(f"{filename} leaked {secret!r}")
        if leaks:
            raise SystemExit("Privacy check failed: " + "; ".join(leaks))
        print(f"Verified none of {len(secrets)} typed sentinel(s) appeared in yard.log or lifecycle.jsonl.")
        return

    if mode == "no-disabled-change":
        bad = [
            g for g in groups
            if g.get("name") == "form-control-change"
            and "disabled" in str(g.get("fields", {}).get("id", "")).lower()
        ]
        if bad:
            raise SystemExit(f"Disabled control unexpectedly emitted form-control-change: {bad}")
        print("Verified disabled controls emitted no form-control-change group.")
        return

    if mode == "number-commits":
        # Verify valid=True/clamped=False, valid=False/clamped=False, and valid=True/clamped=True commits.
        seen = set()
        for e in events:
            g = group_by_id.get(e.get("group"), {})
            if g.get("name") == "number-field-commit":
                f = e.get("fields", {})
                if "valid" in f and "clamped" in f:
                    seen.add((bool(f["valid"]), bool(f["clamped"])))
        required = {(True, False), (False, False), (True, True)}
        if not required.issubset(seen):
            raise SystemExit(f"Expected number-field-commit (valid, clamped) pairs {sorted(required)}, saw {sorted(seen)}.")
        print(f"Verified number-field-commit (valid, clamped) states: {sorted(seen)}.")
        return

    raise SystemExit(f"Unknown trace check mode {mode!r}")


def check_thumb_drag(before, released, moved):
    # At 50 the thumb is centred even with the track's symmetric padding.
    if before != 50 or not before + 10 < released <= 100:
        raise SystemExit(f"Rightward Volume thumb drag failed: {before} -> {released}")
    if moved != released:
        raise SystemExit(f"Volume followed the pointer after release: {released} -> {moved}")
    print(f"Volume thumb drag: {before} -> {released}, after unpressed move: {moved}")


def main():
    cmd = sys.argv[1]
    if cmd == "thumb-drag":
        check_thumb_drag(*map(float, sys.argv[2:]))
    elif cmd == "ring":
        check_ring(sys.argv[2:])
    elif cmd == "diff-images":
        check_diff_images(sys.argv[2:])
    elif cmd == "ocr":
        check_ocr(sys.argv[2:])
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
