"""The program in front: which it is, how it steps aside, and how it comes to the front again.
Windows' ordinary calls for other programs' windows and nothing else; each is made once, no window is fought over."""
from __future__ import annotations

import os
import sys
from typing import Optional, Tuple

_MINIMIZE, _RESTORE = 6, 9


def _user32():
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    return user32


def _ptr(handle: int):
    from ctypes import wintypes
    return wintypes.HWND(handle)


def current() -> int:
    """Its window (on a Mac: its process), or 0 when that is one of ours."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            h, pid = _user32().GetForegroundWindow(), wintypes.DWORD()
            _user32().GetWindowThreadProcessId(_ptr(h), ctypes.byref(pid))
            return 0 if pid.value == os.getpid() else int(h or 0)
        if sys.platform == "darwin":
            import AppKit
            pid = int(AppKit.NSWorkspace.sharedWorkspace().frontmostApplication().processIdentifier())
            return 0 if pid == os.getpid() else pid
    except Exception as e:
        print(f"[FrontWindow] {e}", flush=True)
    return 0


def full_screen_spot(handle: int) -> Optional[Tuple[int, int]]:
    """The middle of a window that fills its whole screen, in pixels; None for any other, also a maximised one."""
    if sys.platform == "darwin" and handle:
        from perception.fullscreen import is_fullscreen
        from perception.window_tracker import get_foreground_window_info
        info = get_foreground_window_info()
        r = info.get("rect") or {}
        return (r["left"] + r["width"] // 2, r["top"] + r["height"] // 2) if is_fullscreen(info) else None
    if sys.platform != "win32" or not handle:
        return None
    import ctypes
    from ctypes import wintypes

    from perception.fullscreen import _SHELL, SLACK, _facts, _stem, screens
    r = wintypes.RECT()
    if not _user32().GetWindowRect(_ptr(handle), ctypes.byref(r)) or _stem(handle) in _SHELL:
        return None
    window = (r.left, r.top, r.right - r.left, r.bottom - r.top)
    exact = any(all(abs(a - b) <= SLACK for a, b in zip(window, s)) for s in screens())
    if not exact and (_user32().IsZoomed(_ptr(handle)) or not _facts(handle)[0]):
        return None
    return (r.left + r.right) // 2, (r.top + r.bottom) // 2


def exclusive_game() -> bool:
    """A game has the screen to itself (exclusive full screen): no window can be shown over it."""
    if sys.platform != "win32":
        return False
    import ctypes
    state = ctypes.c_int(0)
    return ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value == 3


def put_aside(handle: int):
    """Down to the taskbar. Asks the window and does not wait for it."""
    if sys.platform == "win32" and handle:
        _user32().ShowWindowAsync(_ptr(handle), _MINIMIZE)


def bring_back(handle: int):
    """To the front again; works only while one of our own windows is there."""
    try:
        if not handle:
            return
        if sys.platform == "win32":
            user32 = _user32()
            if user32.IsIconic(_ptr(handle)):
                user32.ShowWindowAsync(_ptr(handle), _RESTORE)
            user32.SetForegroundWindow(_ptr(handle))
        elif sys.platform == "darwin":
            import AppKit
            app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(handle)
            if app is not None:
                app.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
    except Exception as e:
        print(f"[FrontWindow] {e}", flush=True)


def gone(handle: int) -> bool:
    return sys.platform == "win32" and not _user32().IsWindow(_ptr(handle))
