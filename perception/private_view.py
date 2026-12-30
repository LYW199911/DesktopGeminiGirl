"""Blacks out private windows (brain/activity_log.is_private) in a picture of the screen before it is sent.

The window in front is dealt with by the caller, which does not look at all while that one is private; this
is for the others that show beside it, and for one that comes up in the moment the picture is taken."""
from __future__ import annotations

import sys
from typing import Dict, List, NamedTuple, Optional, Sequence, Set, Tuple

from PIL import Image, ImageDraw, ImageFont

from brain.activity_log import is_private, shows_keys

_kept_out: Set[int] = set()        # windows of her own that show what must not get into a picture


def keep_out(window: int, on: bool = True):
    (_kept_out.add if on else _kept_out.discard)(int(window))


HIDDEN = (38, 34, 48)
MOSTLY = 0.85            # with this much of it hidden the picture is not worth sending


class Window(NamedTuple):
    rect: Tuple[int, int, int, int]     # left, top, right, bottom, in the units of the capture
    private: bool
    covers: bool                        # nothing behind it shows through


def windows_on_screen(blocklist: Sequence[str] = (), allow: Optional[Tuple[str, str]] = None, only_keys: bool = False) -> List[Window]:
    """Every visible window of other programs, and those of her own that are kept out, the front one first. `allow`: (process, title) the user has
    told her to look at all the same; never a file with API keys in it. `only_keys`: those files alone count as private."""
    def secret(process: str, title: str) -> bool:
        if only_keys:
            return shows_keys(process, title)
        return is_private(process, title, list(blocklist)) and ((process, title) != allow or shows_keys(process, title))

    if sys.platform == "win32":
        return _windows_win32(secret)
    if sys.platform == "darwin":
        return _windows_mac(secret)
    return []


def _windows_win32(secret) -> List[Window]:
    import ctypes
    from ctypes import wintypes

    from perception.window_interaction import _occluder_rect
    from perception.window_tracker import CURRENT_PID, window_info
    user32, dwmapi = ctypes.windll.user32, ctypes.windll.dwmapi
    out: List[Window] = []

    def solid(h) -> bool:
        if not user32.GetWindowLongW(h, -20) & 0x00080000:         # WS_EX_LAYERED
            return True
        alpha, flags = ctypes.c_ubyte(), wintypes.DWORD()
        return bool(user32.GetLayeredWindowAttributes(h, None, ctypes.byref(alpha), ctypes.byref(flags))
                    and flags.value == 2 and alpha.value == 255)

    def look(hwnd, _):
        h = wintypes.HWND(hwnd)
        if not user32.IsWindowVisible(h) or user32.IsIconic(h):
            return True
        cloaked = wintypes.DWORD()                  # other virtual desktops, suspended store apps
        dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        r = wintypes.RECT()
        own = pid.value == CURRENT_PID
        if cloaked.value or own and int(hwnd or 0) not in _kept_out:
            return True
        if dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) and not user32.GetWindowRect(h, ctypes.byref(r)):
            return True
        if r.right - r.left < 2 or r.bottom - r.top < 2:
            return True
        if own:
            out.append(Window((r.left, r.top, r.right, r.bottom), True, False))
            return True
        info = window_info(hwnd)
        private = bool(info.get("title")) and secret(info.get("process", ""), info["title"])
        covers = not private and _occluder_rect(hwnd) is not None and solid(h)
        if private or covers:
            out.append(Window((r.left, r.top, r.right, r.bottom), private, covers))
        return True

    if not user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(look), 0):
        raise OSError("EnumWindows failed")
    return out


def _windows_mac(secret) -> List[Window]:
    import os

    import Quartz
    out: List[Window] = []
    for w in Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                                               Quartz.kCGNullWindowID) or []:
        b = w.get("kCGWindowBounds") or {}
        left, top, width, height = (int(b.get(k, 0)) for k in ("X", "Y", "Width", "Height"))
        own = int(w.get("kCGWindowOwnerPID", -1)) == os.getpid()
        if own and not _kept_out or width < 2 or height < 2:
            continue
        if own:                         # (which of hers it is cannot be told from Qt's number: all of them)
            out.append(Window((left, top, left + width, top + height), True, False))
            continue
        process = str(w.get("kCGWindowOwnerName", "") or "").strip()
        private = secret(process, str(w.get("kCGWindowName", "") or "").strip() or process)
        covers = not private and int(w.get("kCGWindowLayer", 0)) == 0 and float(w.get("kCGWindowAlpha", 1.0)) >= 1.0
        if private or covers:
            out.append(Window((left, top, left + width, top + height), private, covers))
    return out


def own_windows() -> List[Window]:
    """What is on screen, if a window of her own is to be kept out; for pictures whose private windows are dealt with elsewhere."""
    return windows_on_screen() if _kept_out else []


def hide(img: Image.Image, box: Dict[str, int], windows: Sequence[Window]) -> float:
    """Blacks out in `img`, a picture of `box`, what can be seen of the private windows. Returns the share hidden."""
    if not any(w.private for w in windows):
        return 0.0
    kx, ky = img.width / max(1, box["width"]), img.height / max(1, box["height"])
    mask = Image.new("L", img.size, 0)
    draw, private = ImageDraw.Draw(mask), []
    for w in reversed(windows):                     # from the back to the front
        l, t, r, b = ((w.rect[0] - box["left"]) * kx, (w.rect[1] - box["top"]) * ky,
                      (w.rect[2] - box["left"]) * kx, (w.rect[3] - box["top"]) * ky)
        if r <= 0 or b <= 0 or l >= img.width or t >= img.height:
            continue
        draw.rectangle((int(l), int(t), int(r + 0.999) - 1, int(b + 0.999) - 1), fill=255 if w.private else 0)
        if w.private:
            private.append((max(0, l), max(0, t), min(img.width, r), min(img.height, b)))
    share = mask.histogram()[255] / float(img.width * img.height)
    if share:
        cover = Image.new("RGB", img.size, HIDDEN)
        for l, t, r, b in private:                  # so that the AI does not wonder what the patch is
            try:
                size = max(14, min(40, int((r - l) / 14)))
                ImageDraw.Draw(cover).text(((l + r) / 2, (t + b) / 2), "private window, not shown", fill=(150, 140, 170),
                                           font=ImageFont.load_default(size), anchor="mm")
            except (TypeError, ValueError, OSError):    # an old Pillow, or one without FreeType
                pass
        img.paste(cover, (0, 0), mask)
    return share
