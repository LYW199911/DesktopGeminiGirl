import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from perception.other_pets import is_other_pet
from perception.window_tracker import (
    CURRENT_PID,
    SELF_PROCESS_NAMES,
    SELF_TITLE_KEYWORDS,
    get_foreground_window_info,
)

IS_WIN = sys.platform == "win32"

_WINDOW_ORIGINS: Dict[int, Tuple[int, int]] = {}

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    try:
        _dwmapi = ctypes.windll.dwmapi
    except Exception:
        _dwmapi = None
    _SWP_NOSIZE = 0x0001
    _SWP_NOZORDER = 0x0004
    _SWP_NOACTIVATE = 0x0010
    _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    _DWMWA_CLOAKED = 14
    _GWL_EXSTYLE = -20
    _WS_EX_TOOLWINDOW = 0x00000080
    _DWMWA_EXTENDED_FRAME_BOUNDS = 9
    _WS_EX_TRANSPARENT = 0x00000020
    _WS_EX_NOACTIVATE = 0x08000000
    _EVENT_OBJECT_LOCATIONCHANGE = 0x800B
    _OBJID_WINDOW = 0
    _WINEVENT_OUTOFCONTEXT = 0x0000
    _WinEventProc = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                       wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
    try:
        _user32.SetWinEventHook.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, _WinEventProc,
                                            wintypes.DWORD, wintypes.DWORD, wintypes.DWORD]
        _user32.SetWinEventHook.restype = wintypes.HANDLE
        _user32.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        _user32.UnhookWinEvent.restype = wintypes.BOOL
    except Exception:
        pass
    try:
        _user32.SetWindowPos.argtypes = [
            wintypes.HWND, wintypes.HWND,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.UINT,
        ]
        _user32.SetWindowPos.restype = wintypes.BOOL
    except Exception:
        pass
else:
    _user32 = None
    _kernel32 = None
    _dwmapi = None


def get_virtual_screen_bounds_px() -> Tuple[int, int, int, int]:
    """Return (left, top, width, height) of the Win32 virtual screen in physical pixels."""
    if IS_WIN and _user32:
        try:
            vx = int(_user32.GetSystemMetrics(76))
            vy = int(_user32.GetSystemMetrics(77))
            vw = int(_user32.GetSystemMetrics(78))
            vh = int(_user32.GetSystemMetrics(79))
            if vw > 0 and vh > 0:
                return vx, vy, vw, vh
        except Exception:
            pass
    return 0, 0, 1920, 1080


def remember_window_origin(hwnd: int, left: int, top: int) -> None:
    """Record a window's original (left, top) before moving it so it can be restored."""
    if hwnd and hwnd not in _WINDOW_ORIGINS:
        _WINDOW_ORIGINS[int(hwnd)] = (int(left), int(top))


def restore_moved_windows() -> int:
    """Restore all windows previously moved by Ha-Gemi back to their original positions."""
    restored = 0
    for hwnd, (ox, oy) in list(_WINDOW_ORIGINS.items()):
        if move_window_pos(hwnd, ox, oy):
            restored += 1
        _WINDOW_ORIGINS.pop(hwnd, None)
    return restored


def _occluder_rect(h: int):
    """(left, top, right, bottom) of a window you can actually see drawn on screen, else None:
    skips hidden, minimized, cloaked, click-through / tool / no-activate windows and this app's own."""
    try:
        if not _user32.IsWindowVisible(h) or _user32.IsIconic(h):
            return None
        if _dwmapi is not None:
            cloaked = wintypes.DWORD(0)
            if _dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), _DWMWA_CLOAKED, ctypes.byref(cloaked),
                                             ctypes.sizeof(cloaked)) == 0 and cloaked.value != 0:
                return None
        # Click-through overlays (the shell's handwriting canvas covers the whole screen),
        # tool palettes and no-activate popups are not windows you can see sitting on top
        if _user32.GetWindowLongW(h, _GWL_EXSTYLE) & (_WS_EX_TRANSPARENT | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE):
            return None
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        if pid.value == CURRENT_PID:
            return None
        r = wintypes.RECT()
        got = False
        if _dwmapi is not None:
            got = _dwmapi.DwmGetWindowAttribute(wintypes.HWND(h), _DWMWA_EXTENDED_FRAME_BOUNDS,
                                                ctypes.byref(r), ctypes.sizeof(r)) == 0
        if not got and not _user32.GetWindowRect(h, ctypes.byref(r)):
            return None
        if r.right - r.left < 2 or r.bottom - r.top < 2 or is_other_pet(h):
            return None
        return (r.left, r.top, r.right, r.bottom)
    except Exception:
        return None


def visible_fraction(rect: Dict[str, int], above) -> float:
    """Share of `rect` (physical px) not covered by the window rects in `above`, by a 7x5 grid."""
    hits = total = 0
    for i in range(7):
        x = rect["left"] + rect["width"] * (i + 0.5) / 7.0
        for j in range(5):
            y = rect["top"] + rect["height"] * (j + 0.5) / 5.0
            total += 1
            if not any(l <= x < r and t <= y < b for (l, t, r, b) in above):
                hits += 1
    return hits / float(total or 1)


MIN_VISIBLE_TO_INTERACT = 0.5   # a window mostly hidden behind others (e.g. a fullscreen app) is left alone


def list_interactable_windows(screen_geom=None, limit: int = 8) -> List[Dict[str, Any]]:
    """Enumerate visible, non-minimized, non-maximized, non-self windows (Windows)."""
    if not IS_WIN or not _user32:
        w = get_interactable_window(screen_geom)
        return [w] if w else []

    results: List[Dict[str, Any]] = []
    above: List[tuple] = []       # windows in front of the one being looked at (EnumWindows is top-down)
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        if len(results) >= limit:
            return False
        occ = _occluder_rect(int(hwnd or 0))
        try:
            return _consider(hwnd)
        finally:
            if occ is not None:
                above.append(occ)

    def _consider(hwnd):
        if not is_window_movable_win32(hwnd):
            return True
        # Skip tool windows and DWM-cloaked invisible Windows 11 UWP windows
        try:
            ex_style = _user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
            if ex_style & _WS_EX_TOOLWINDOW:
                return True
        except Exception:
            pass
        if _dwmapi is not None:
            try:
                cloaked = wintypes.DWORD(0)
                if _dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                    if cloaked.value != 0:
                        return True
            except Exception:
                pass
        length = _user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title.lower() == "program manager":
            return True
        if any(kw in title.lower() for kw in SELF_TITLE_KEYWORDS):
            return True

        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == CURRENT_PID:
            return True

        proc_name = ""
        h_proc = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if h_proc:
            pbuf = ctypes.create_unicode_buffer(1024)
            psize = wintypes.DWORD(1024)
            if _kernel32.QueryFullProcessImageNameW(h_proc, 0, pbuf, ctypes.byref(psize)):
                proc_name = os.path.basename(pbuf.value).lower()
            _kernel32.CloseHandle(h_proc)
        if proc_name in SELF_PROCESS_NAMES or is_other_pet(int(hwnd)):
            return True

        rect = get_window_rect(hwnd)
        if not rect or rect["width"] < 220 or rect["height"] < 140:
            return True
        if visible_fraction(rect, above) < MIN_VISIBLE_TO_INTERACT:
            return True              # hidden behind other windows (a fullscreen app, say)

        results.append({
            "hwnd": int(hwnd),
            "title": title,
            "process": proc_name,
            "rect": rect,
        })
        return True

    try:
        _user32.EnumWindows(EnumWindowsProc(_cb), 0)
    except Exception:
        pass
    return results


def is_window_movable_win32(hwnd: int) -> bool:
    """Return True if hwnd is a visible, non-minimized, non-maximized Win32 window."""
    if not IS_WIN or not hwnd or not _user32:
        return False
    try:
        if not _user32.IsWindow(hwnd) or not _user32.IsWindowVisible(hwnd):
            return False
        if _user32.IsIconic(hwnd) or _user32.IsZoomed(hwnd):
            return False
        return True
    except Exception:
        return False


def get_window_rect(hwnd: int) -> Optional[Dict[str, int]]:
    """Query current rect of a specific window handle; returns None if closed/minimized/maximized."""
    if not IS_WIN or not hwnd or not _user32:
        return None
    if not is_window_movable_win32(hwnd):
        return None
    try:
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        w = max(0, rect.right - rect.left)
        h = max(0, rect.bottom - rect.top)
        if w < 180 or h < 120:
            return None
        return {"left": int(rect.left), "top": int(rect.top), "width": int(w), "height": int(h)}
    except Exception:
        return None


def get_window_frame_rect(hwnd: int) -> Optional[Dict[str, int]]:
    """Like get_window_rect, but the frame you can see: Windows 10/11 windows carry invisible
    resize borders (about 7 px on the sides and bottom) that GetWindowRect includes."""
    rect = get_window_rect(hwnd)
    if rect is None or _dwmapi is None:
        return rect
    try:
        r = wintypes.RECT()
        if _dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), _DWMWA_EXTENDED_FRAME_BOUNDS,
                                         ctypes.byref(r), ctypes.sizeof(r)) == 0:
            w, h = r.right - r.left, r.bottom - r.top
            if w > 0 and h > 0:
                return {"left": int(r.left), "top": int(r.top), "width": int(w), "height": int(h)}
    except Exception:
        pass
    return rect


def is_cloaked(hwnd: int) -> bool:
    """On another virtual desktop, or a hidden store app: it counts as visible, but nobody sees it."""
    if not IS_WIN or _dwmapi is None:
        return False
    v = wintypes.DWORD(0)
    try:
        return _dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), _DWMWA_CLOAKED, ctypes.byref(v), ctypes.sizeof(v)) == 0 and v.value != 0
    except Exception:
        return False


def covered_share(hwnd: int, points) -> float:
    """Share of these screen points (physical px, just inside `hwnd`) that lie under other visible windows, this app's own aside."""
    if not IS_WIN or not _user32 or not points:
        return 0.0
    left = set(points)

    def _cb(h, _lparam):
        h = int(h or 0)
        if h == int(hwnd):
            return False                       # everything after this is underneath it
        occ = _occluder_rect(h)
        if occ is not None:
            l, t, r, b = occ
            left.difference_update([p for p in left if l <= p[0] < r and t <= p[1] < b])
        return bool(left)

    try:
        _user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(_cb), 0)
    except Exception:
        return 0.0
    return 1.0 - len(left) / len(set(points))


def edge_is_uncovered(hwnd: int, x0: int, x1: int, y: int) -> bool:
    """True if no other visible window (except this app's own) lies over the screen points
    (x0..x1, y), which should be just inside `hwnd`. Physical pixels."""
    if not IS_WIN or not _user32:
        return True
    xs = [x0 + (x1 - x0) * i / 6.0 for i in range(7)]
    covered = [False]
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(h, _lparam):
        h = int(h or 0)
        if h == int(hwnd):
            return False                       # everything after this is underneath it
        occ = _occluder_rect(h)
        if occ is not None:
            l, t, r, b = occ
            if t <= y < b and any(l <= x < r for x in xs):
                covered[0] = True
                return False
        return True

    try:
        _user32.EnumWindows(EnumWindowsProc(_cb), 0)
    except Exception:
        return True
    return not covered[0]


_MOVE_HOOKS: Dict[int, Any] = {}


def watch_window_moves(hwnd: int, callback) -> int:
    """Call `callback()` as soon as window `hwnd` moves or resizes (a WinEvent hook, delivered
    on this thread's message loop). Returns a handle for unwatch_window_moves, or 0."""
    if not IS_WIN or not _user32 or not hwnd:
        return 0
    try:
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        target = int(hwnd)

        def _proc(_hook, _event, h, id_object, _id_child, _thread, _time):
            if id_object == _OBJID_WINDOW and int(h or 0) == target:
                try:
                    callback()
                except Exception as e:
                    print(f"[window_interaction] move callback failed: {e}")

        cfunc = _WinEventProc(_proc)
        handle = _user32.SetWinEventHook(_EVENT_OBJECT_LOCATIONCHANGE, _EVENT_OBJECT_LOCATIONCHANGE, None,
                                         cfunc, pid.value, 0, _WINEVENT_OUTOFCONTEXT)
        if not handle:
            return 0
        _MOVE_HOOKS[int(handle)] = cfunc       # the C callback must stay alive while hooked
        return int(handle)
    except Exception as e:
        print(f"[window_interaction] watch failed: {e}")
        return 0


def unwatch_window_moves(handle: int) -> None:
    if not handle or not IS_WIN or not _user32:
        return
    try:
        _user32.UnhookWinEvent(wintypes.HANDLE(handle))
    except Exception:
        pass
    _MOVE_HOOKS.pop(int(handle), None)


def move_window_pos(hwnd: int, x: int, y: int) -> bool:
    """Move a non-maximized window without activating or resizing it."""
    if not is_window_movable_win32(hwnd):
        return False
    try:
        flags = _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE
        return bool(_user32.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0, flags))
    except Exception:
        return False


def get_interactable_window(screen_geom=None) -> Optional[Dict[str, Any]]:
    """Return foreground window info if it is a normal, non-self, non-maximized window."""
    info = get_foreground_window_info()
    if not info or info.get("is_self", False):
        return None
    title = (info.get("title") or "").strip()
    proc = (info.get("process") or "").lower()
    if not title or proc in ("explorer.exe",) and title.lower() in ("program manager", ""):
        return None
    rect = info.get("rect")
    if not rect:
        return None
    w = int(rect.get("width", 0))
    h = int(rect.get("height", 0))
    if w < 220 or h < 140:
        return None

    hwnd = int(info.get("hwnd") or 0)
    if IS_WIN and hwnd:
        if not is_window_movable_win32(hwnd) or is_other_pet(hwnd):
            return None
    elif screen_geom is not None:
        # Cross-platform maximized heuristic
        if w >= screen_geom.width() - 20 and h >= screen_geom.height() - 40:
            return None

    return {
        "hwnd": hwnd,
        "title": title,
        "process": proc,
        "rect": {
            "left": int(rect["left"]),
            "top": int(rect["top"]),
            "width": w,
            "height": h,
        },
    }


def find_window_snap_target(
    pet_x: int,
    pet_y: int,
    pet_w: int,
    pet_h: int,
    screen_left: int,
    screen_top: int,
    screen_w: int,
    screen_h: int,
    win_info: Optional[Dict[str, Any]],
    scale_factor: float = 0.65,
    feet: Optional[float] = None,
) -> Optional[Tuple[str, int, int, Dict[str, Any]]]:
    """
    Detect if (pet_x, pet_y) is near an interactable window's top edge (perch)
    or left/right side edge (window peek).
    Returns (kind, snap_x, snap_y, win_info) where kind is
    'top_perch', 'peek_win_left', or 'peek_win_right'.
    win_info may have the "frame" one can see besides its "rect" (see get_window_frame_rect): she hides behind that.
    feet: px from the top of the pet to the soles (default: just above the lower end of the picture).
    """
    if not win_info or not win_info.get("rect"):
        return None

    r = win_info["rect"]
    wl, wt, ww, wh = r["left"], r["top"], r["width"], r["height"]
    wr = wl + ww
    wb = wt + wh

    pet_cx = pet_x + pet_w // 2
    pet_cy = pet_y + pet_h // 2
    foot_y = int(round(pet_h - 12 * scale_factor if feet is None else feet))
    pet_foot_y = pet_y + foot_y

    # 1. Top titlebar perch: pet feet near win_top and horizontally over the window
    min_perch_y = screen_top - int(round(10 * scale_factor))
    if abs(pet_foot_y - wt) <= 36 and (wl - 20) <= pet_cx <= (wr + 20):
        snap_y = wt - foot_y
        if snap_y >= min_perch_y:
            snap_x = max(screen_left, min(screen_left + screen_w - pet_w, pet_x))
            return ("top_perch", snap_x, snap_y, win_info)

    # 2. Left/right window edge peek: vertically overlapping window and body near side edge
    frame = win_info.get("frame") or r
    wl, wr = frame["left"], frame["left"] + frame["width"]
    body_pad = int(round(200 * scale_factor))
    if (wt - 20) <= pet_cy <= (wb + 10):
        # Left edge of window -> peek leftward out from wl
        if abs((pet_x + pet_w - body_pad) - wl) <= 32 and (wl - int(pet_w * 0.45)) >= screen_left:
            return ("peek_win_left", wl, pet_y, win_info)
        # Right edge of window -> peek rightward out from wr
        if abs((pet_x + body_pad) - wr) <= 32 and (wr + int(pet_w * 0.45)) <= (screen_left + screen_w):
            return ("peek_win_right", wr, pet_y, win_info)

    return None
