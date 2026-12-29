"""Ask xfwm4 to maximize via EWMH and observe the X11 window in root coordinates."""
import ctypes as c
import json
import re
import subprocess
import sys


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


def observe(window):
    def read(*args):
        return subprocess.check_output(args, text=True, timeout=5)
    info = read('xwininfo', '-id', window, '-stats')
    fields = dict(re.findall(r'^\s*([\w -]+):\s*(-?\d+)\s*$', info, re.M))
    rect = [int(fields[key]) for key in ('Absolute upper-left X', 'Absolute upper-left Y',
                                         'Width', 'Height')]
    flags = read('xprop', '-id', window, '_NET_WM_STATE')
    axes = sum(flag in flags for flag in MAXIMIZED)
    state = ('windowed', 'partial', 'maximized')[axes]
    if '_NET_WM_STATE_FULLSCREEN' in flags:
        state = 'fullscreen'
    return dict(outer=rect, scale=1, state=state, wm_state=flags.strip())


if __name__ == '__main__':
    if sys.argv[1] == 'maximize':
        maximize(sys.argv[2])
    else:
        print(json.dumps(observe(sys.argv[2])))
