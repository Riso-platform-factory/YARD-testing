"""Ask xfwm4 to maximize via EWMH and observe the X11 window in root coordinates."""
import ctypes as c
import hashlib
import json
import re
import struct
import subprocess
import sys
import time


MAXIMIZED = ('_NET_WM_STATE_MAXIMIZED_HORZ', '_NET_WM_STATE_MAXIMIZED_VERT')
CURSOR_THEME_NAMES = (
    'ns-resize', 'n-resize', 's-resize', 'sb_v_double_arrow', 'row-resize',
    'top_side', 'bottom_side', 'v_double_arrow', 'size_ver',
    'ew-resize', 'w-resize', 'e-resize', 'sb_h_double_arrow', 'col-resize',
    'left_side', 'right_side', 'h_double_arrow', 'size_hor',
    'nwse-resize', 'nw-resize', 'se-resize', 'top_left_corner', 'bottom_right_corner', 'size_fdiag',
    'nesw-resize', 'ne-resize', 'sw-resize', 'top_right_corner', 'bottom_left_corner', 'size_bdiag',
    'left_ptr', 'default', 'arrow', 'text', 'xterm', 'ibeam', 'pointer', 'hand2', 'hand1',
)


def cursor_signature(width, height, xhot, yhot, pixels_u32):
    """Build a comparable (width, height, xhot, yhot, sha256) cursor image signature."""
    packed = struct.pack(f'<{len(pixels_u32)}I', *(px & 0xFFFFFFFF for px in pixels_u32))
    return {
        'width': int(width),
        'height': int(height),
        'xhot': int(xhot),
        'yhot': int(yhot),
        'sha256': hashlib.sha256(packed).hexdigest(),
    }


def match_cursor_image(signature, theme_signatures):
    """Return the first cursor name whose size, hotspot, and ARGB pixels match exactly."""
    target = (
        signature['width'],
        signature['height'],
        signature['xhot'],
        signature['yhot'],
        signature['sha256'],
    )
    for name, candidate in theme_signatures:
        if (
            candidate['width'],
            candidate['height'],
            candidate['xhot'],
            candidate['yhot'],
            candidate['sha256'],
        ) == target:
            return name
    return ''


def _match_xcursor_theme(display, signature):
    class XcursorImage(c.Structure):
        _fields_ = [
            ('version', c.c_uint),
            ('size', c.c_uint),
            ('width', c.c_uint),
            ('height', c.c_uint),
            ('xhot', c.c_uint),
            ('yhot', c.c_uint),
            ('delay', c.c_uint),
            ('pixels', c.POINTER(c.c_uint32)),
        ]

    try:
        xcursor = c.CDLL('libXcursor.so.1')
    except OSError as error:
        return '', None, None, f'libXcursor.so.1 unavailable: {error}'
    xcursor.XcursorGetTheme.argtypes = [c.c_void_p]
    xcursor.XcursorGetTheme.restype = c.c_char_p
    xcursor.XcursorGetDefaultSize.argtypes = [c.c_void_p]
    xcursor.XcursorGetDefaultSize.restype = c.c_int
    xcursor.XcursorLibraryLoadImage.argtypes = [c.c_char_p, c.c_char_p, c.c_int]
    xcursor.XcursorLibraryLoadImage.restype = c.POINTER(XcursorImage)
    xcursor.XcursorImageDestroy.argtypes = [c.POINTER(XcursorImage)]

    raw_theme = xcursor.XcursorGetTheme(display)
    theme = raw_theme.decode('utf-8', errors='replace') if raw_theme else None
    size = int(xcursor.XcursorGetDefaultSize(display) or 0)
    load_sizes = [size] if size > 0 else []
    if signature['width'] > 0 and signature['width'] not in load_sizes:
        load_sizes.append(signature['width'])
    theme_sigs = []
    for candidate_size in load_sizes:
        for cursor_name in CURSOR_THEME_NAMES:
            img_ptr = xcursor.XcursorLibraryLoadImage(
                cursor_name.encode('ascii'), raw_theme, candidate_size
            )
            if not img_ptr:
                continue
            try:
                img = img_ptr.contents
                count = int(img.width) * int(img.height)
                if count <= 0 or not img.pixels:
                    continue
                pixels = [img.pixels[i] for i in range(count)]
                theme_sigs.append((
                    cursor_name,
                    cursor_signature(img.width, img.height, img.xhot, img.yhot, pixels),
                ))
            finally:
                xcursor.XcursorImageDestroy(img_ptr)
    matched = match_cursor_image(signature, theme_sigs)
    return matched, theme, size, None if matched else f'no exact match among {len(theme_sigs)} theme image(s)'


def maximize(window):
    # Send a ClientMessage to the root. Setting _NET_WM_STATE directly would
    # change the property being tested without asking xfwm4 to do anything.
    class ClientMessage(c.Structure):
        _fields_ = [('type', c.c_int), ('serial', c.c_ulong), ('send_event', c.c_int),
                    ('display', c.c_void_p), ('window', c.c_ulong), ('message_type', c.c_ulong),
                    ('format', c.c_int), ('data', c.c_long * 5)]

    class XEvent(c.Union):
        _fields_ = [('message', ClientMessage), ('pad', c.c_long * 24)]

    x = c.CDLL('libX11.so.6')
    x.XOpenDisplay.restype = c.c_void_p
    x.XDefaultRootWindow.restype = x.XInternAtom.restype = c.c_ulong
    display = c.c_void_p(x.XOpenDisplay(None))
    if not display:
        raise RuntimeError('Cannot open the X11 display')
    try:
        def atom(name):
            return x.XInternAtom(display, name.encode(), 0)
        event = XEvent()
        event.message = ClientMessage(33, 0, 1, display, int(window), atom('_NET_WM_STATE'),
                                      32, (1, atom(MAXIMIZED[0]), atom(MAXIMIZED[1]), 2, 0))
        root = c.c_ulong(x.XDefaultRootWindow(display))
        # SubstructureRedirectMask | SubstructureNotifyMask
        if not x.XSendEvent(display, root, 0, (1 << 20) | (1 << 19), c.byref(event)):
            raise RuntimeError('XSendEvent failed')
    finally:
        x.XCloseDisplay(display)


def read(*args):
    return subprocess.check_output(args, text=True, timeout=5)


def geometry(*selector):
    info = read('xwininfo', *selector, '-stats')
    fields = dict(re.findall(r'^\s*([\w -]+):\s*(-?\d+)\s*$', info, re.M))
    return [int(fields[key]) for key in ('Absolute upper-left X', 'Absolute upper-left Y',
                                        'Width', 'Height')]


def extents(properties, name):
    match = re.search(rf'^{name}\(CARDINAL\) = (\d+), (\d+), (\d+), (\d+)$', properties, re.M)
    return list(map(int, match.groups())) if match else None


def motif_hints(properties):
    match = re.search(r'^_MOTIF_WM_HINTS\([^)]+\) = (.+)$', properties, re.M)
    if not match:
        return None
    raw = match.group(1).strip()
    if 'not found' in raw:
        return None
    values = []
    for part in raw.split(','):
        token = part.strip()
        if not re.fullmatch(r'(?:0x[0-9a-fA-F]+|\d+)', token):
            return None
        values.append(int(token, 0))
    return values if len(values) == 5 else None


def observe(window):
    # The PID search gives us the X client, not xfwm4's reparenting frame.
    # Wait for the WM to publish its extents (four zeros are valid), and
    # sample again to avoid combining a configure event with stale insets.
    deadline = time.monotonic() + 5
    previous = None
    while True:
        props = read('xprop', '-id', window, '_NET_FRAME_EXTENTS', '_GTK_FRAME_EXTENTS',
                     '_MOTIF_WM_HINTS', '_NET_WM_STATE')
        frame = extents(props, '_NET_FRAME_EXTENTS')
        gtk = extents(props, '_GTK_FRAME_EXTENTS')
        motif = motif_hints(props)
        if frame is not None:
            rect = geometry('-id', window)
            if previous == (props, rect):
                break
            previous = (props, rect)
        else:
            previous = None
        if time.monotonic() >= deadline:
            raise RuntimeError(f'X11 geometry did not settle for {window}: {props}')
        time.sleep(0.1)

    x, y, width, height = rect
    left, right, top, bottom = frame
    outer = [x - left, y - top, width + left + right, height + top + bottom]
    # GPUI's client-side shadows are inside the X window. YARD saves the
    # logical content rectangle after removing these insets.
    left, right, top, bottom = gtk or (0, 0, 0, 0)
    client = [x + left, y + top, width - left - right, height - top - bottom]
    flags = next((line for line in props.splitlines() if line.startswith('_NET_WM_STATE(ATOM)')), None)
    if flags is None:
        raise RuntimeError(f'Missing X11 window state for {window}: {props}')
    axes = sum(flag in flags for flag in MAXIMIZED)
    state = ('windowed', 'partial', 'maximized')[axes]
    if '_NET_WM_STATE_FULLSCREEN' in flags:
        state = 'fullscreen'
    if '_NET_WM_STATE_HIDDEN' in flags:
        state = 'hidden'
    return dict(outer=outer, x_window=rect, client=client, frame_extents=frame,
                gtk_extents=gtk, motif_hints=motif, screen=geometry('-root'), scale=1,
                state=state, wm_state=flags)


def cursor():
    class XFixesCursorImage(c.Structure):
        _fields_ = [
            ('x', c.c_short),
            ('y', c.c_short),
            ('width', c.c_ushort),
            ('height', c.c_ushort),
            ('xhot', c.c_ushort),
            ('yhot', c.c_ushort),
            ('cursor_serial', c.c_ulong),
            ('pixels', c.POINTER(c.c_ulong)),
            ('atom', c.c_ulong),
            ('name', c.c_char_p),
        ]

    try:
        x = c.CDLL('libX11.so.6')
        xfixes = c.CDLL('libXfixes.so.3')
    except OSError as error:
        raise RuntimeError(f'libXfixes.so.3 unavailable: {error}') from error
    x.XOpenDisplay.restype = c.c_void_p
    x.XCloseDisplay.argtypes = [c.c_void_p]
    x.XFree.argtypes = [c.c_void_p]
    xfixes.XFixesGetCursorImage.argtypes = [c.c_void_p]
    xfixes.XFixesGetCursorImage.restype = c.POINTER(XFixesCursorImage)

    display = c.c_void_p(x.XOpenDisplay(None))
    if not display:
        raise RuntimeError('Cannot open the X11 display')
    try:
        image = xfixes.XFixesGetCursorImage(display)
        if not image:
            raise RuntimeError('XFixesGetCursorImage returned null')
        try:
            raw_name = image.contents.name
            name = raw_name.decode('utf-8', errors='replace') if raw_name else ''
            info = {
                'name': name,
                'name_source': 'xfixes' if name else 'none',
                'x': int(image.contents.x),
                'y': int(image.contents.y),
            }
            width = int(image.contents.width)
            height = int(image.contents.height)
            count = width * height
            if count > 0 and image.contents.pixels:
                pixels = [image.contents.pixels[i] for i in range(count)]
                sig = cursor_signature(width, height, image.contents.xhot, image.contents.yhot, pixels)
                info.update(sig)
                if not name:
                    matched, theme, theme_size, match_error = _match_xcursor_theme(display, sig)
                    info['theme'] = theme
                    info['theme_size'] = theme_size
                    if matched:
                        info['name'] = matched
                        info['name_source'] = 'xcursor-image'
                    elif match_error:
                        info['match_error'] = match_error
            return info
        finally:
            x.XFree(image)
    finally:
        x.XCloseDisplay(display)


if __name__ == '__main__':
    if sys.argv[1] == 'maximize':
        maximize(sys.argv[2])
    elif sys.argv[1] == 'cursor':
        print(json.dumps(cursor()))
    else:
        print(json.dumps(observe(sys.argv[2])))
