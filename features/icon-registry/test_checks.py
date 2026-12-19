"""Unit tests for icon-registry S47 Activity Bar border detection."""

from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks


def _write_png(path, width, height, fill_rgb, rects=()):
    rows = [bytearray(fill_rgb) * width for _ in range(height)]
    for x0, y0, x1, y1, rgb in rects:
        for y in range(max(0, y0), min(height, y1)):
            row = rows[y]
            for x in range(max(0, x0), min(width, x1)):
                row[x * 3:x * 3 + 3] = bytes(rgb)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    Path(path).write_bytes(png)


class IconGridTests(unittest.TestCase):
    def test_finds_4x4_grid_past_activity_bar_vertical_border(self):
        bg = (220, 220, 221)
        border = (201, 201, 202)
        rects = [(47, 36, 48, 300, border)]
        for row_idx, (_, hex_color) in enumerate(checks.ROW_TINTS["light"]):
            rgb = checks.parse_hex(hex_color)
            y0 = 120 + row_idx * 24
            for col_idx in range(4):
                x0 = 66 + col_idx * 24
                rects.append((x0, y0, x0 + 12, y0 + 12, rgb))
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "icons.png"
            _write_png(png, 400, 320, bg, rects)
            checks.verify_tints(str(png), True, 1.0, "light")

    def test_rejects_wrong_icon_tint(self):
        bg = (220, 220, 221)
        border = (201, 201, 202)
        rects = [(47, 36, 48, 300, border)]
        for row_idx in range(4):
            y0 = 120 + row_idx * 24
            for col_idx in range(4):
                x0 = 66 + col_idx * 24
                rects.append((x0, y0, x0 + 12, y0 + 12, (255, 0, 0)))
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "bad.png"
            _write_png(png, 400, 320, bg, rects)
            with self.assertRaises(SystemExit) as ctx:
                checks.verify_tints(str(png), True, 1.0, "light")
            self.assertIn("icon tint failure", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
