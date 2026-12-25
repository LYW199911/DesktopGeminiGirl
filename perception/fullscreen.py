"""Whether the window in front covers a whole screen: a film, a game, a slide show."""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Tuple

SHELL = ("explorer.exe", "finder", "访达")          # the desktop itself covers the screen too
SLACK = 2                       # px; a maximised window reaches 8 px beyond the screen, a full-screen one does not


def screens() -> List[Tuple[int, int, int, int]]:
    """(left, top, width, height) of every screen, in the units of the window tracker."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            found = []
            proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

            def add(_monitor, _dc, r, _data):
                r = r.contents
                found.append((r.left, r.top, r.right - r.left, r.bottom - r.top))
                return True
            ctypes.windll.user32.EnumDisplayMonitors(None, None, proto(add), 0)
            return found
        if sys.platform == "darwin":
            import Quartz
            _, ids, count = Quartz.CGGetActiveDisplayList(16, None, None)
            bounds = [Quartz.CGDisplayBounds(i) for i in ids[:count]]
            return [(int(b.origin.x), int(b.origin.y), int(b.size.width), int(b.size.height)) for b in bounds]
    except Exception:
        pass
    return []


def is_fullscreen(info: Dict[str, Any], areas=None) -> bool:
    """info: perception.window_tracker.get_foreground_window_info()"""
    r = info.get("rect") or {}
    if info.get("is_self") or info.get("process", "").lower() in SHELL or not r.get("width") or not r.get("height"):
        return False
    window = (r["left"], r["top"], r["width"], r["height"])
    return any(all(abs(a - b) <= SLACK for a, b in zip(window, s)) for s in (screens() if areas is None else areas))
