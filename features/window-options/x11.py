"""Ask xfwm4 to maximize via EWMH and observe the X11 window in root coordinates."""
import ctypes as c
import json
import re
import subprocess
import sys
import time


MAXIMIZED = ('_NET_WM_STATE_MAXIMIZED_HORZ', '_NET_WM_STATE_MAXIMIZED_VERT')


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


def observe(window):
    # The PID search gives us the X client, not xfwm4's reparenting frame.
    # Wait for the WM to publish its extents (four zeros are valid), and
    # sample again to avoid combining a configure event with stale insets.
    deadline = time.monotonic() + 5
    previous = None
    while True:
        props = read('xprop', '-id', window, '_NET_FRAME_EXTENTS', '_GTK_FRAME_EXTENTS', '_NET_WM_STATE')
        frame = extents(props, '_NET_FRAME_EXTENTS')
        gtk = extents(props, '_GTK_FRAME_EXTENTS')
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
                gtk_extents=gtk, screen=geometry('-root'), scale=1, state=state, wm_state=flags)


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
            return {'name': name, 'x': int(image.contents.x), 'y': int(image.contents.y)}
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
