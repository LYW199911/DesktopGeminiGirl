"""Which screens are filled by a film, a game or a slide show, so that the pet keeps away from them."""
from __future__ import annotations

import sys
from typing import List, Sequence, Set, Tuple

Box = Tuple[float, float, float, float]         # left, top, right, bottom; physical px on Windows, points on a Mac

SLACK = 3                                       # px: sizes of scaled screens are rounded
MIN_VISIBLE = 0.5                               # less of it to be seen: it is behind other windows
SHELL = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd")


def fills(win: Box, screen: Box) -> bool:
    return (win[0] <= screen[0] + SLACK and win[1] <= screen[1] + SLACK
            and win[2] >= screen[2] - SLACK and win[3] >= screen[3] - SLACK)


def pick(windows: Sequence[Tuple[Box, bool]], screens: Sequence[Box]) -> Set[int]:
    """windows: [(box, only maximised)], the front one first. Returns the indices of the screens in full-screen use."""
    from perception.window_interaction import visible_fraction
    out, done, above = set(), set(), []
    for box, maximised in windows:
        for i, s in enumerate(screens):
            if i in done or not fills(box, s):
                continue
            done.add(i)                         # whatever is behind it cannot be seen
            rect = {"left": s[0], "top": s[1], "width": s[2] - s[0], "height": s[3] - s[1]}
            if not maximised and visible_fraction(rect, above) >= MIN_VISIBLE:
                out.add(i)
        above.append(box)
    return out


def covered(screens: Sequence[Box]) -> Set[int]:
    return pick(_windows(), screens)


def _windows() -> List[Tuple[Box, bool]]:
    if sys.platform == "win32":
        return _windows_win32()
    return _windows_mac() if sys.platform == "darwin" else []


def _windows_win32():
    import ctypes
    from ctypes import wintypes
    from perception.window_interaction import _occluder_rect
    user32 = ctypes.windll.user32
    out = []

    def look(hwnd, _lparam):
        h = int(hwnd or 0)
        box = _occluder_rect(h)                 # None: hidden, minimised, a tool window or the pet itself
        if box is not None:
            name = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(wintypes.HWND(h), name, 64)
            if name.value not in SHELL:
                # A maximised window fills a screen without a taskbar too; in full screen the title bar is gone
                titled = user32.GetWindowLongW(wintypes.HWND(h), -16) & 0x00C00000 == 0x00C00000
                out.append((box, bool(titled and user32.IsZoomed(wintypes.HWND(h)))))
        return True
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows(kind(look), 0)
    return out


def _windows_mac():
    """A window in full screen has a space of its own and also covers the menu bar."""
    import os
    try:
        import Quartz
    except ImportError:
        return []
    out = []
    for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                                               Quartz.kCGNullWindowID) or []:
        b = w.get("kCGWindowBounds") or {}
        if int(w.get("kCGWindowLayer", 0)) == 0 and int(w.get("kCGWindowOwnerPID", -1)) != os.getpid():
            x, y = float(b.get("X", 0)), float(b.get("Y", 0))
            out.append(((x, y, x + float(b.get("Width", 0)), y + float(b.get("Height", 0))), False))
    return out
