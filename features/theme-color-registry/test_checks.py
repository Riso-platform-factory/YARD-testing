"""Unit tests for theme-color-registry S47 right-aligned swatch detection."""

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


class SwatchDetectionTests(unittest.TestCase):
    def test_finds_three_right_aligned_swatches_with_activity_bar(self):
        bg = (220, 220, 221)
        border = (201, 201, 202)
        rects = [
            (47, 36, 48, 300, border),
            (576, 121, 608, 145, checks.parse_hex("#2563eb")),
            (576, 153, 608, 177, checks.parse_hex("#dbeafe")),
            (576, 185, 608, 209, checks.parse_hex("#7d82e8")),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "colors.png"
            _write_png(png, 960, 320, bg, rects)
            checks.check_swatches([str(png), "linux", "1.0", "#2563eb", "#dbeafe", "#7d82e8"])

    def test_rejects_mismatched_swatch_color(self):
        bg = (40, 44, 52)
        border = (60, 65, 76)
        rects = [
            (47, 36, 48, 300, border),
            (576, 121, 608, 145, checks.parse_hex("#47679e")),
            (576, 153, 608, 177, checks.parse_hex("#1e3a8a")),
            (576, 185, 608, 209, checks.parse_hex("#ff0000")),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            png = Path(tmp) / "bad.png"
            _write_png(png, 960, 320, bg, rects)
            with self.assertRaises(SystemExit) as ctx:
                checks.check_swatches([str(png), "linux", "1.0", "#47679e", "#1e3a8a", "#47679e"])
            self.assertIn("color mismatch", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
