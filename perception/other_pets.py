"""Desktop pets of other programs on this desktop: which windows are theirs, and where they stand (Windows only).

Nothing is asked of them and nothing is sent to them; only what Windows says about every window is read. A small
window that stays on top is not enough to be a pet: input methods, lyrics and download balls look the same. So it
has to be one known by its name (NAMES), or the program the user picked in the settings (`chosen`)."""
from __future__ import annotations

import os
import sys
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from perception.window_tracker import CURRENT_PID, SELF_TITLE_KEYWORDS

Box = Tuple[int, int, int, int]                 # left, top, right, bottom in physical px

# Parts of a program's or a window's name
NAMES = ("companion", "coopanion", "desktoppet", "desktop pet", "desktop-pet", "desktop_pet", "deskpet", "desk pet", "桌宠", "桌面宠物",
         "vpet", "shimeji", "bongocat", "bongo cat", "mateengine", "mate engine", "live2dviewerex", "copiwaifu", "meuxe",
         "shikigami", "deskfamiliar", "deskcat")
# Input methods put their windows into every program; tool tips and menus come and go
NOT_CLASSES = ("sopy", "sogou", "ime", "msctfime", "qqpinyin", "baidu", "tooltips_class", "#32768", "sysshadow")
NOT_PROCESSES = ("explorer", "textinputhost", "shellexperiencehost", "searchhost", "startmenuexperiencehost", "lockapp", "dwm",
                 "snippingtool", "screenclippinghost", "ctfmon", "taskmgr")
SMALLEST, LARGEST = 48, 1400                    # px: a pet, not its tray dot
SLACK = 3
NICKNAMES = {"coopanion": "Coo"}              # its window is called "Cortico"
FEET = 90                                       # px above its lowest point: there is only the pet itself, no bubble

chosen = ""                                     # the program the user picked ("mypet", without .exe); set by ui/neighbour.py

_WS_CAPTION, _TOPMOST, _LAYERED = 0x00C00000, 0x8, 0x80000


class Window(NamedTuple):
    hwnd: int
    pid: int
    program: str                                # lower case, without .exe
    title: str
    kind: str                                   # its window class
    box: Box
    overlay: bool = False                       # it covers a whole screen, and the pet is somewhere in it

    @property
    def size(self) -> Tuple[int, int]:
        return self.box[2] - self.box[0], self.box[3] - self.box[1]


def named_like_a_pet(program: str, title: str = "") -> bool:
    words = program.lower(), title.lower()
    return any(n in w for w in words for n in NAMES)


def is_pet(w: Window, pick: Optional[str] = None) -> bool:
    pick = (chosen if pick is None else pick).lower()
    if any(w.kind.lower().startswith(k) for k in NOT_CLASSES) or w.program in NOT_PROCESSES:
        return False
    if any(k in w.title.lower() for k in SELF_TITLE_KEYWORDS):
        return False
    return w.program == pick if pick else named_like_a_pet(w.program, w.title)


def choose(windows: Sequence[Window], before: int = 0, pick: Optional[str] = None) -> Optional[Window]:
    """The pet among the floating windows; a pet may have bubbles and menus besides. before: the one it was last time."""
    pets = [w for w in windows if is_pet(w, pick) and (w.overlay or SMALLEST <= min(w.size) and max(w.size) <= LARGEST)]
    same = next((w for w in pets if w.hwnd == before), None)
    if same is not None:
        return same
    return max(pets, key=lambda w: (not w.overlay, w.size[0] * w.size[1]), default=None)


def name_of(w: Window) -> str:
    """What she calls it: its window's title if that is a short name, else its program."""
    if w.program in NICKNAMES:
        return NICKNAMES[w.program]
    title = " ".join("".join(c for c in w.title if c.isprintable() and c not in "[]{}|").split())
    return title if 0 < len(title) <= 12 else (w.program[:16] or "那只桌宠")


# ---------------------------------------------------------------- Windows
if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.WinDLL("user32")           # (its own copy: the argtypes set here are nobody else's)
    _kernel32 = ctypes.WinDLL("kernel32")
    _dwmapi = ctypes.WinDLL("dwmapi")
    _Each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    _user32.EnumWindows.argtypes = [_Each, wintypes.LPARAM]
    for _f in ("IsWindowVisible", "IsIconic"):
        getattr(_user32, _f).argtypes = [wintypes.HWND]
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowTextW.argtypes = _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.MonitorFromWindow.argtypes, _user32.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR

    class _Monitor(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_Monitor)]
    _kernel32.OpenProcess.argtypes, _kernel32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE
    _kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    _gdi32 = ctypes.WinDLL("gdi32")
    _user32.GetDC.argtypes, _user32.GetDC.restype = [wintypes.HWND], wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    _gdi32.CreateCompatibleDC.argtypes, _gdi32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
    _gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes, _gdi32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
    _gdi32.DeleteObject.argtypes, _gdi32.DeleteDC.argtypes = [wintypes.HGDIOBJ], [wintypes.HDC]
    _gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]

    class _Header(ctypes.Structure):            # BITMAPINFOHEADER
        _fields_ = [("size", wintypes.DWORD), ("w", wintypes.LONG), ("h", wintypes.LONG), ("planes", wintypes.WORD),
                    ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6)]

_programs: Dict[Tuple[int, int], str] = {}      # (window, process) -> program: asked once


def _program(hwnd: int, pid: int) -> str:
    if (hwnd, pid) not in _programs:
        name, handle = "", _kernel32.OpenProcess(0x1000, False, pid)
        if handle:
            buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                name = os.path.splitext(os.path.basename(buf.value).lower())[0]
            _kernel32.CloseHandle(handle)
        if len(_programs) > 400:
            _programs.clear()
        _programs[hwnd, pid] = name
    return _programs[hwnd, pid]


def look_at(hwnd: int) -> Optional[Window]:
    """The window, if it floats above the others without a title bar and belongs to another program; else None."""
    if sys.platform != "win32" or not hwnd or not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
        return None
    if not _user32.GetWindowLongW(hwnd, -20) & _TOPMOST or _user32.GetWindowLongW(hwnd, -16) & _WS_CAPTION == _WS_CAPTION:
        return None
    pid, r, cloaked = wintypes.DWORD(), wintypes.RECT(), wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == CURRENT_PID or not _user32.GetWindowRect(hwnd, ctypes.byref(r)) or r.right - r.left < 2 or r.bottom - r.top < 2:
        return None
    _dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
    if cloaked.value:                           # on another virtual desktop
        return None
    title, kind = ctypes.create_unicode_buffer(128), ctypes.create_unicode_buffer(128)
    _user32.GetWindowTextW(hwnd, title, 128)
    _user32.GetClassNameW(hwnd, kind, 128)
    m = _Monitor(ctypes.sizeof(_Monitor))
    s = m.work                                  # (Coopanion leaves the taskbar free)
    covers = bool(_user32.GetMonitorInfoW(_user32.MonitorFromWindow(hwnd, 2), ctypes.byref(m))
                  and r.left <= s.left + SLACK and r.top <= s.top + SLACK
                  and r.right >= s.right - SLACK and r.bottom >= s.bottom - SLACK)
    return Window(int(hwnd), pid.value, _program(int(hwnd), pid.value), title.value.strip(), kind.value,
                  (r.left, r.top, r.right, r.bottom), covers)


def floating() -> List[Window]:
    """Every window that could be a pet, the front one first."""
    if sys.platform != "win32":
        return []
    found: List[Window] = []

    def look(hwnd, _):
        w = look_at(int(hwnd or 0))
        if w is not None:
            found.append(w)
        return True
    _user32.EnumWindows(_Each(look), 0)
    return found


def body_in_picture(solid) -> Optional[Box]:
    """solid: rows x columns, true where the window is not see-through. The pet stands at the bottom of it; what is
    higher up or farther to the side is a bubble. (left, top, right, bottom) of its body, or None."""
    rows = solid.any(axis=1).nonzero()[0]
    if not len(rows):
        return None
    bottom = int(rows[-1]) + 1
    columns = solid[max(0, bottom - FEET // STEP):bottom].any(axis=0).nonzero()[0]
    left, right = int(columns[0]), int(columns[-1]) + 1
    if right - left > 0.4 * solid.shape[1]:     # a whole bar: no pet to be made out
        return None
    return left, max(0, bottom - round(1.2 * (right - left))), right, bottom


STEP = 4                                        # every so many px of the picture are looked at


def body_box(w: Window) -> Optional[Box]:
    """Where the pet is inside a window that covers the whole screen (physical px), from the picture of that one
    window. The picture stays in memory for that moment. None: it is hidden, or keeps out of screenshots. Slow (some
    10 ms, or more if its program hangs): not for the thread of the user interface."""
    if sys.platform != "win32":
        return None
    import numpy as np
    wide, high = w.size
    screen = _user32.GetDC(None)
    dc, bmp = _gdi32.CreateCompatibleDC(screen), _gdi32.CreateCompatibleBitmap(screen, wide, high)
    old = _gdi32.SelectObject(dc, bmp)
    try:
        if not _user32.PrintWindow(w.hwnd, dc, 2):          # PW_RENDERFULLCONTENT: also what the graphics card draws
            return None
        head = _Header(ctypes.sizeof(_Header), wide, -high, 1, 32)
        bits = np.empty((high, wide, 4), np.uint8)
        _gdi32.SelectObject(dc, old)
        if not _gdi32.GetDIBits(dc, bmp, 0, high, bits.ctypes.data_as(ctypes.c_void_p), ctypes.byref(head), 0):
            return None
        box = body_in_picture((bits[::STEP, ::STEP, :3] > 24).any(axis=2))      # (see-through is black here)
    finally:
        _gdi32.SelectObject(dc, old)
        _gdi32.DeleteObject(bmp)
        _gdi32.DeleteDC(dc)
        _user32.ReleaseDC(None, screen)
    if box is None:
        return None
    x, y = w.box[:2]
    return x + box[0] * STEP, y + box[1] * STEP, x + box[2] * STEP, y + box[3] * STEP


def find(before: int = 0) -> Optional[Window]:
    return choose(floating(), before)


def is_other_pet(hwnd: int) -> bool:
    """That window is another pet, or see-through and spread over a whole screen: nothing is hidden behind it,
    it is no full-screen game and not to be carried away."""
    try:
        w = look_at(int(hwnd or 0))
        return w is not None and (is_pet(w) or w.overlay and bool(_user32.GetWindowLongW(hwnd, -20) & _LAYERED))
    except Exception:
        return False


def programs() -> List[Tuple[str, str]]:
    """[(program, what is shown for it)] the user can pick from: whatever floats on the desktop just now."""
    out: Dict[str, str] = {}
    for w in floating():
        usable = w.overlay or SMALLEST <= min(w.size) and max(w.size) <= LARGEST
        if w.program and usable and is_pet(w, w.program):
            title = w.title if 0 < len(w.title) <= 24 else ""
            if w.program not in out or title and "（" not in out[w.program]:
                out[w.program] = f"{w.program}（{title}）" if title and title.lower() != w.program else w.program
    return sorted(out.items())
