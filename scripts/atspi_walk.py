"""Skip a stale native node during a snapshot, keeping sibling traversal alive."""
from functools import wraps
import inspect


def skip_stale_node(function, error_type=None):
    if error_type is None:
        from gi.repository import GLib
        error_type = GLib.Error  # PyGObject's GLib.GError alias.
    if inspect.isgeneratorfunction(function):
        @wraps(function)
        def guarded(*args, **kwargs):
            try:
                yield from function(*args, **kwargs)
            except error_type:
                return
    else:
        @wraps(function)
        def guarded(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except error_type:
                return None
    return guarded
