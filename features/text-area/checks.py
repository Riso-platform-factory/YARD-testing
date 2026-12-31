"""OCR crop, trace, privacy, and pixel-diff checks for text-area (#55)."""

import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from logs import checked_running_lines, iter_lifecycle_lines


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
            elif bit_depth not in (8, 16) and not (color_type == 0 and bit_depth in (1, 2, 4)):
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
        elif bit_depth == 16:
            # PNG samples are big-endian. Normalize to eight-bit samples for
            # OCR, retaining every channel after reversing the byte filters.
            rows.append(row[::2])
        elif bit_depth < 8:
            mask = (1 << bit_depth) - 1
            ppb = 8 // bit_depth
            rows.append(bytearray(((row[x // ppb] >> (8 - bit_depth * (1 + x % ppb))) & mask)
                                  * 255 // mask for x in range(width)))
        else:
            rows.append(row)
    out_channels = 3 if color_type == 3 else samples_per_pixel
    return width, height, out_channels, rows


def selection_checkpoint(stage, output, saved, records, copied=None):
    lines = checked_running_lines(records)
    match = re.search(r'\bLine\s*(\d+)\b', output, re.I)
    if not match:
        raise ValueError('Missing numbered lines in Notes')
    first = int(match[1])
    if stage in ('loaded', 'top'):
        if first != 1:
            raise ValueError(f'Expected Line 1 at the top, saw Line {first}')
    elif stage == 'scrolled':
        if not 1 < first < 1000:
            raise ValueError(f'Wheel did not move into the sample: Line {first}')
    elif stage == 'selected':
        if first != saved['scrolled']['first']:
            raise ValueError(f'Select all moved the first line to {first}')
        loads = {r['id'] for r in records if r.get('kind') == 'group-start'
                 and r.get('name') == 'text-area-tour-load' and r['fields'].get('sample') == 'lines'}
        lengths = [r['fields']['text_len'] for r in records if r.get('kind') == 'line'
                   and r.get('group') in loads and r.get('message') == 'loading']
        if copied is None or lengths != [copied] or copied < 100 * 1024:
            raise ValueError(f'Copied {copied} bytes, expected the entire lines sample {lengths}')
    elif stage == 'right':
        # The pinned sample ends with Line 1849 and a newline. Allow for wrapping.
        if not 1840 <= first <= 1849 or first <= saved['selected']['first'] + 1000:
            raise ValueError(f'Right did not reveal the end of Notes: Line {first}')
    elif stage == 'dragged':
        offsets = [r['fields']['scroll_y'] for r in lines if r.get('level') == 'TRACE'
                   and r.get('target') == 'yard_ui::text_area' and r.get('message') == 'text area drag scroll']
        if first <= saved['top']['first'] or not offsets or offsets[-1] <= offsets[0]:
            raise ValueError(f'Drag did not keep scrolling Notes: Line {first}, offsets {offsets}')
    else:
        raise ValueError(f'Unknown selection checkpoint {stage}')
    return dict(first=first, copied=copied)


def check_ocr(args):
    # Usage: ocr <tesseract> <png> [--absent <pattern>]... [--present <pattern>]...
    engine = args[0]
    image = Path(args[1])
    present = []
    absent = []
    stage = None
    i = 2
    while i < len(args):
        if args[i] == "--absent":
            absent.append(args[i + 1])
            i += 2
        elif args[i] == "--present":
            present.append(args[i + 1])
            i += 2
        elif args[i] == "--checkpoint":
            stage = args[i + 1]
            i += 2
        else:
            present.append(args[i])
            i += 1
    output = subprocess.check_output(
        [engine, str(image), "stdout", "--psm", "6"],
        encoding="utf-8",
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    image.with_suffix(".txt").write_text(output, encoding="utf-8")
    if stage:
        directory = image.parent
        path = directory / 'selection-checkpoints.json'
        saved = json.loads(path.read_text()) if path.exists() else {}
        copied = int((directory / 'selection-length.txt').read_text()) if stage == 'selected' else None
        records = load_trace(directory / 'home')
        try:
            saved[stage] = selection_checkpoint(stage, output, saved, records, copied)
        except (KeyError, ValueError) as error:
            raise SystemExit(str(error)) from error
        path.write_text(json.dumps(saved, indent=2))
        print(f'Observed {stage}: {saved[stage]}')
        return
    normalized = " ".join(output.split())
    missing = [pat for pat in present if not re.search(pat, normalized, re.IGNORECASE)]
    unwanted = [pat for pat in absent if re.search(pat, normalized, re.IGNORECASE)]
    if missing or unwanted:
        raise SystemExit(
            f"{image.name} OCR mismatch: missing={missing}, unwanted={unwanted}; observed={normalized!r}"
        )
    print(f"{image.name} OCR matched present={present} absent={absent}: {normalized[:160]!r}")


def check_diff_images(args):
    # Usage: diff-images <png_a> <png_b> <min_changed_pixels>
    a_path, b_path = Path(args[0]), Path(args[1])
    min_changed = int(args[2])
    wa, ha, ca, ra = read_png(a_path)
    wb, hb, cb, rb = read_png(b_path)
    w, h = min(wa, wb), min(ha, hb)
    changed = 0
    for y in range(h):
        row_a, row_b = ra[y], rb[y]
        for x in range(w):
            oa, ob = x * ca, x * cb
            da = (row_a[oa], row_a[oa + 1], row_a[oa + 2]) if ca >= 3 else (row_a[oa],) * 3
            db = (row_b[ob], row_b[ob + 1], row_b[ob + 2]) if cb >= 3 else (row_b[ob],) * 3
            if max(abs(u - v) for u, v in zip(da, db)) > 12:
                changed += 1
    if changed < min_changed:
        raise SystemExit(
            f"Expected >= {min_changed} changed pixels between {a_path.name} and {b_path.name}, found {changed}."
        )
    print(f"Verified visual scroll/change between {a_path.name} and {b_path.name}: {changed} pixels changed.")


def load_trace(home):
    rows = []
    for raw in iter_lifecycle_lines(Path(home) / "logs"):
        try:
            rows.append(json.loads(raw))
        except json.JSONDecodeError:
            continue
    return rows


def caret_blink_events(rows, after=0):
    return [
        r for idx, r in enumerate(rows, 1)
        if idx > after
        and r.get("kind") == "line"
        and r.get("level") == "TRACE"
        and r.get("target") == "yard_ui::text_input::blink"
        and r.get("message") == "caret blink"
    ]


def check_caret_blink(rows, after, phase):
    blinks = caret_blink_events(rows, after)
    states = [r.get("fields", {}).get("on") for r in blinks]
    if phase == "none":
        if blinks:
            raise ValueError(f"Expected no caret blink lines after record {after}, found {len(blinks)}: {states}")
        return f"Verified no caret blink lines after record {after}."
    if phase == "alternating":
        if len(blinks) < 3:
            raise ValueError(f"Expected at least 3 caret blink lines after record {after}, found {len(blinks)}: {states}")
        if not all(isinstance(state, bool) for state in states):
            raise ValueError(f"Expected boolean 'on' field on every caret blink line, found {states}")
        if not all(a != b for a, b in zip(states, states[1:])):
            raise ValueError(f"Expected alternating 'on' values on caret blink lines, found {states}")
        return f"Verified {len(blinks)} alternating caret blink lines after record {after}: {states}"
    raise ValueError(f"Unknown caret-blink phase {phase!r}")


def check_trace(args):
    mode, home = args[0], args[1]
    rows = load_trace(home)
    groups = [r for r in rows if r.get("kind") == "group-start"]
    events = [r for r in rows if r.get("kind") == "line"]
    group_by_id = {g["id"]: g for g in groups}

    if mode == "caret-blink":
        after, phase = int(args[2]), args[3]
        try:
            print(check_caret_blink(rows, after, phase))
        except ValueError as error:
            raise SystemExit(str(error)) from error
        return

    if mode == "inactive":
        if any(g.get("name") == "text-area-tour-init" for g in groups):
            raise SystemExit("TEXT_AREA_TOUR unset still logged text-area-tour-init.")
        print("Verified text-area-tour-init did not run without TEXT_AREA_TOUR.")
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
        print(f"Verified none of {len(secrets)} typed text sentinel(s) appeared in yard.log or lifecycle.jsonl.")
        return

    if mode == "no-edit-count":
        expected_max = int(args[2])
        actual = sum(1 for g in groups if g.get("name") == "text-area-edit")
        if actual > expected_max:
            raise SystemExit(f"Expected at most {expected_max} text-area-edit groups (read-only refused edits), found {actual}.")
        print(f"Verified read-only area triggered no edits (text-area-edit count={actual} <= {expected_max}).")
        return

    if mode == "multibyte-type":
        # Verify at least one text-area-edit{kind=type} event recorded inserted_len >= min_bytes.
        min_bytes = int(args[2])
        lengths = []
        for e in events:
            g = group_by_id.get(e.get("group"), {})
            if g.get("name") == "text-area-edit" and g.get("fields", {}).get("kind") == "type":
                ins = e.get("fields", {}).get("inserted_len")
                if isinstance(ins, int):
                    lengths.append(ins)
        if not any(n >= min_bytes for n in lengths):
            raise SystemExit(
                f"Expected a text-area-edit{{kind=type}} with inserted_len >= {min_bytes} (Unicode/emoji input); "
                f"observed inserted_len values {lengths}."
            )
        print(f"Verified multi-byte Unicode/emoji keyboard input in trace (max inserted_len={max(lengths)} >= {min_bytes}).")
        return

    raise SystemExit(f"Unknown trace check mode {mode!r}")


def main():
    cmd = sys.argv[1]
    if cmd == "ocr":
        check_ocr(sys.argv[2:])
    elif cmd == "diff-images":
        check_diff_images(sys.argv[2:])
    elif cmd == "trace-count":
        print(len(load_trace(sys.argv[2])))
    elif cmd == "trace":
        check_trace(sys.argv[2:])
    else:
        raise SystemExit(f"Unknown command {cmd!r}")


if __name__ == "__main__":
    main()
