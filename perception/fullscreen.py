"""Whether the window in front covers a whole screen (is_fullscreen), and whether it is a game that the pet should
step back for (game_in_front; no video, Windows only)."""
from __future__ import annotations

import sys
from typing import Any, Dict, List, Tuple

from brain.activity_log import process_stem
from perception.other_pets import is_other_pet

# Cover the screen for a moment, or belong to Windows
_SHELL = {"explorer", "lockapp", "logonui", "searchhost", "searchapp", "startmenuexperiencehost", "shellexperiencehost",
          "textinputhost", "screenclippinghost", "snippingtool", "consent", "dwm"}
# Of these, the ones that lie over a game without it being left: the start menu, the search, the volume, a screenshot
_PASSING = _SHELL - {"explorer"}
_WATCHING = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "potplayermini64", "potplayer64", "potplayer", "vlc", "mpv"}


def _facts(hwnd: int) -> tuple:
    """(covers its whole screen without a title bar, handle of that screen) of a window."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    h = wintypes.HWND(hwnd)
    monitor = user32.MonitorFromWindow(h, 2)

    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    info, r = Info(ctypes.sizeof(Info)), wintypes.RECT()
    if not (user32.IsWindowVisible(h) and not user32.IsIconic(h) and user32.GetWindowRect(h, ctypes.byref(r))
            and user32.GetMonitorInfoW(wintypes.HMONITOR(monitor), ctypes.byref(info))):
        return False, monitor
    s = info.screen
    titled = user32.GetWindowLongW(h, -16) & 0x00C00000 == 0x00C00000           # WS_CAPTION: merely maximized
    return not titled and r.left <= s.left and r.top <= s.top and r.right >= s.right and r.bottom >= s.bottom, monitor


def _foreground() -> int:
    import ctypes
    from ctypes import wintypes
    ctypes.windll.user32.GetForegroundWindow.restype = wintypes.HWND
    return int(ctypes.windll.user32.GetForegroundWindow() or 0)


def _info(hwnd: int) -> Dict[str, Any]:
    from perception.window_tracker import window_info
    return window_info(hwnd)


def _stem(hwnd: int) -> str:
    return process_stem(_info(hwnd).get("process", ""))


def game_in_front(pet_hwnd: int, before: int = 0) -> int:
    """Handle of the full-screen game on the pet's screen, or 0. `before`: the one she has already stepped back
    for; it counts for as long as it fills its screen and the user is at most busy on another one
    or in the start menu, the search and the like."""
    if sys.platform != "win32":
        return 0
    front = _foreground()
    if not front:                               # between two windows
        return before
    full, screen = _facts(front)
    if front == before and full:
        return front
    if before:
        still, its_screen = _facts(before)
        if still and (screen != its_screen or _stem(front) in _PASSING):
            return before
    if not full or screen != _facts(pet_hwnd)[1]:
        return 0
    info = _info(front)
    stem = process_stem(info.get("process", ""))
    if info.get("is_self") or info.get("scene") == "video" or stem in _SHELL or stem in _WATCHING or is_other_pet(front):
        return 0
    return front


# ---- any full-screen window: a film, a game, a slide show ----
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
    if sys.platform == "win32" and is_other_pet(info.get("hwnd") or 0):
        return False
    window = (r["left"], r["top"], r["width"], r["height"])
    return any(all(abs(a - b) <= SLACK for a, b in zip(window, s)) for s in (screens() if areas is None else areas))
