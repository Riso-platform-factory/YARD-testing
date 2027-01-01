"""Shared Windows close-button hover check for window-bars and ui-design-rules."""

CLOSE_HOVER_RED = (232, 17, 32)  # #E81120


def _median_rgb(pixels):
    if not pixels:
        return (0, 0, 0)
    rs = sorted(p[0] for p in pixels)
    gs = sorted(p[1] for p in pixels)
    bs = sorted(p[2] for p in pixels)
    mid = len(pixels) // 2
    return (rs[mid], gs[mid], bs[mid])


def _max_channel_diff(a, b):
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]))


def check_windows_close_hover(rest_pixels, hover_pixels, *, red_tolerance=16, min_change=40, min_white_pixels=6):
    """Return (errors, summary) checking #E81120 fill and a white glyph under the pointer."""
    rest_bg = _median_rgb(rest_pixels)
    hover_bg = _median_rgb(hover_pixels)
    white_pixels = [p for p in hover_pixels if p[0] >= 220 and p[1] >= 180 and p[2] >= 180]
    errors = []
    if _max_channel_diff(hover_bg, CLOSE_HOVER_RED) > red_tolerance:
        errors.append(
            f"Close button hover median rgb {hover_bg} far from #E81120 {CLOSE_HOVER_RED} (tol {red_tolerance})"
        )
    if _max_channel_diff(rest_bg, hover_bg) < min_change:
        errors.append(
            f"Close button hover median rgb {hover_bg} barely changed from rest {rest_bg}"
        )
    if len(white_pixels) < min_white_pixels:
        errors.append(
            f"Close button hover expected white glyph pixels (>={min_white_pixels}), found {len(white_pixels)}"
        )
    summary = {
        "rest_bg": rest_bg,
        "hover_bg": hover_bg,
        "white_glyph_px": len(white_pixels),
    }
    return errors, summary
