"""Whether a full-screen game (or another full-screen program, but no video) is in front of the pet. Windows only."""
from __future__ import annotations

import sys

from brain.activity_log import process_stem

# Cover the screen for a moment, or belong to Windows
_SHELL = {"explorer", "lockapp", "logonui", "searchhost", "searchapp", "startmenuexperiencehost", "shellexperiencehost",
          "textinputhost", "screenclippinghost", "snippingtool", "consent", "dwm"}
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


def game_in_front(pet_hwnd: int, before: int = 0) -> int:
    """Handle of the full-screen game on the pet's screen, or 0. `before`: the one she has already stepped back
    for; it counts for as long as it fills its screen and the user is at most busy on another one."""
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
        if still and screen != its_screen:
            return before
    if not full or screen != _facts(pet_hwnd)[1]:
        return 0
    from perception.window_tracker import window_info
    info = window_info(front)
    stem = process_stem(info.get("process", ""))
    if info.get("is_self") or info.get("scene") == "video" or stem in _SHELL or stem in _WATCHING:
        return 0
    return front
