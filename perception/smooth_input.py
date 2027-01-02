"""Skye-inspired smooth desktop input primitives (Win32 ctypes, zero extra deps).

Provides:
- `cubic_bezier_points`: smooth ease-in-out Bezier trajectory between two screen points.
- `HumanStopGuard`: ~1 ms detection of human mouse nudge or Escape key to halt automation.
- `glide_to`: 1 ms timer-resolution cursor glide along a Bezier curve with live stop guard.
- `type_unicode`: IME-immune UTF-16 `SendInput` (`KEYEVENTF_UNICODE`) typing.
"""
from __future__ import annotations

import math
import sys
import time
from typing import Callable, List, Optional, Tuple

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _winmm = ctypes.windll.winmm

    _INPUT_MOUSE = 0
    _INPUT_KEYBOARD = 1
    _VK_LBUTTON = 0x01
    _MOUSEEVENTF_LEFTDOWN = 0x0002
    _MOUSEEVENTF_LEFTUP = 0x0004
    _MOUSEEVENTF_RIGHTDOWN = 0x0008
    _MOUSEEVENTF_RIGHTUP = 0x0010
    _MOUSEEVENTF_WHEEL = 0x0800
    _KEYEVENTF_KEYUP = 0x0002
    _KEYEVENTF_EXTENDEDKEY = 0x0001
    _KEYEVENTF_UNICODE = 0x0004
    _VK_ESCAPE = 0x1B
    _WHEEL_DELTA = 120

    _VK_MAP = {
        "ctrl": 0x11, "control": 0x11,
        "alt": 0x12, "menu": 0x12,
        "shift": 0x10,
        "win": 0x5B, "lwin": 0x5B, "super": 0x5B,
        "enter": 0x0D, "return": 0x0D,
        "tab": 0x09,
        "esc": 0x1B, "escape": 0x1B,
        "space": 0x20,
        "backspace": 0x08, "back": 0x08,
        "delete": 0x2E, "del": 0x2E,
        "home": 0x24, "end": 0x23,
        "pageup": 0x21, "pgup": 0x21,
        "pagedown": 0x22, "pgdn": 0x22,
        "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
        "media_play_pause": 0xB3, "media_next": 0xB0, "media_prev": 0xB1,
        "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    }
    for _i in range(26):
        _VK_MAP[chr(ord("a") + _i)] = ord("A") + _i
    for _i in range(10):
        _VK_MAP[str(_i)] = ord("0") + _i
    for _i in range(1, 13):
        _VK_MAP[f"f{_i}"] = 0x6F + _i

    # Without the flag these are the keys of the number pad: Shift+End would not select
    _EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0xAD, 0xAE, 0xAF, 0xB0, 0xB1, 0xB3}

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("mi", _MOUSEINPUT),
            ("ki", _KEYBDINPUT),
            ("hi", _HARDWAREINPUT),
        ]

    class _INPUT(ctypes.Structure):
        _fields_ = [
            ("type", wintypes.DWORD),
            ("union", _INPUT_UNION),
        ]

    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT
else:
    _user32 = None
    _winmm = None


def get_cursor_pos() -> Tuple[int, int]:
    """Return current physical cursor position `(x, y)`."""
    if not IS_WIN:
        return (0, 0)
    pt = wintypes.POINT()
    _user32.GetCursorPos(ctypes.byref(pt))
    return (int(pt.x), int(pt.y))


def escape_pressed() -> bool:
    """Return True if Escape is currently held/pressed."""
    return bool(IS_WIN and (_user32.GetAsyncKeyState(_VK_ESCAPE) & 0x8000))


def cubic_bezier_points(
    start: Tuple[float, float],
    end: Tuple[float, float],
    steps: int = 40,
    arc: float = 0.14,
) -> List[Tuple[int, int]]:
    """Compute ease-in-out cubic Bezier points from `start` to `end` with a subtle natural arc."""
    steps = max(2, int(steps))
    x0, y0 = float(start[0]), float(start[1])
    x3, y3 = float(end[0]), float(end[1])
    dx, dy = x3 - x0, y3 - y0
    dist = math.hypot(dx, dy)
    if dist < 1.0:
        return [(round(x3), round(y3))]

    # Perpendicular unit normal for gentle human-like arc
    nx, ny = -dy / dist, dx / dist
    bulge = min(90.0, dist * arc)
    x1 = x0 + dx * 0.28 + nx * bulge * 0.85
    y1 = y0 + dy * 0.28 + ny * bulge * 0.85
    x2 = x0 + dx * 0.72 + nx * bulge * 0.45
    y2 = y0 + dy * 0.72 + ny * bulge * 0.45

    pts: List[Tuple[int, int]] = []
    for i in range(steps + 1):
        u = i / steps
        t = u * u * (3.0 - 2.0 * u)  # smoothstep ease-in-out
        mt = 1.0 - t
        px = (mt ** 3) * x0 + 3.0 * (mt ** 2) * t * x1 + 3.0 * mt * (t ** 2) * x2 + (t ** 3) * x3
        py = (mt ** 3) * y0 + 3.0 * (mt ** 2) * t * y1 + 3.0 * mt * (t ** 2) * y2 + (t ** 3) * y3
        pts.append((round(px), round(py)))
    pts[0] = (round(x0), round(y0))
    pts[-1] = (round(x3), round(y3))
    return pts


class HumanStopGuard:
    """Detects human mouse movement or Escape press to halt automated cursor actions immediately."""

    def __init__(
        self,
        tolerance_px: int = 16,
        cursor_fn: Optional[Callable[[], Tuple[int, int]]] = None,
        esc_fn: Optional[Callable[[], bool]] = None,
    ):
        self.tolerance_px = max(4, int(tolerance_px))
        self._cursor_fn = cursor_fn or get_cursor_pos
        self._esc_fn = esc_fn or escape_pressed
        self.expected: Optional[Tuple[int, int]] = None
        self.prev_expected: Optional[Tuple[int, int]] = None
        self.last_actual: Optional[Tuple[int, int]] = None
        self.triggered: bool = False
        self.reason: str = ""

    def reset(self):
        self.expected = None
        self.prev_expected = None
        self.last_actual = None
        self.triggered = False
        self.reason = ""

    def expect(self, x: int, y: int):
        self.prev_expected = self.expected
        self.expected = (int(x), int(y))

    def check(self) -> bool:
        if self.triggered:
            return True
        if self._esc_fn():
            self.triggered = True
            self.reason = "esc"
            return True
        if self.expected is not None:
            cx, cy = self._cursor_fn()
            self.last_actual = (cx, cy)
            ex, ey = self.expected
            if abs(cx - ex) + abs(cy - ey) > self.tolerance_px:
                if self.prev_expected is not None:
                    px, py = self.prev_expected
                    if abs(cx - px) + abs(cy - py) <= self.tolerance_px:
                        return False
                self.triggered = True
                self.reason = "mouse"
                return True
        return False


def _release_left_if_down():
    """Ensure the left mouse button is not stuck down before moving the cursor."""
    if IS_WIN and (_user32.GetAsyncKeyState(_VK_LBUTTON) & 0x8000):
        _send_mouse_flag(_MOUSEEVENTF_LEFTUP)


def glide_to(
    x: int,
    y: int,
    duration: float = 0.45,
    steps: Optional[int] = None,
    arc: float = 0.14,
    on_point: Optional[Callable[[int, int], None]] = None,
    guard: Optional[HumanStopGuard] = None,
    release_left: bool = True,
) -> bool:
    """Smoothly glide cursor to `(x, y)` along a cubic Bezier curve. Returns False if stopped."""
    if not IS_WIN:
        return False
    if release_left:
        _release_left_if_down()
    start = get_cursor_pos()
    dur = max(0.05, float(duration))
    dist = math.hypot(x - start[0], y - start[1])
    n_steps = steps if steps is not None else max(20, min(90, int(max(dur * 120, dist / 28.0))))
    pts = cubic_bezier_points(start, (x, y), steps=n_steps, arc=arc)
    dt = dur / max(1, len(pts) - 1)

    _winmm.timeBeginPeriod(1)
    try:
        if guard is not None:
            guard.expect(*start)
        for px, py in pts:
            if guard is not None and guard.check():
                return False
            _user32.SetCursorPos(px, py)
            if guard is not None:
                ax, ay = get_cursor_pos()
                if abs(ax - px) + abs(ay - py) <= 12:
                    guard.expect(ax, ay)
                else:
                    guard.expect(px, py)
            if on_point is not None:
                on_point(px, py)
            time.sleep(dt)
        return not (guard is not None and guard.check())
    finally:
        _winmm.timeEndPeriod(1)


def type_unicode(
    text: str,
    interval: float = 0.015,
    guard: Optional[HumanStopGuard] = None,
) -> bool:
    """Type `text` via Win32 `SendInput` (`KEYEVENTF_UNICODE`), immune to IME state."""
    if not IS_WIN:
        return False
    raw = text.encode("utf-16-le")
    for i in range(0, len(raw), 2):
        if guard is not None and guard.check():
            return False
        code_unit = raw[i] | (raw[i + 1] << 8)
        inp_down = _INPUT(type=_INPUT_KEYBOARD)
        inp_down.union.ki = _KEYBDINPUT(wVk=0, wScan=code_unit, dwFlags=_KEYEVENTF_UNICODE, time=0, dwExtraInfo=0)
        inp_up = _INPUT(type=_INPUT_KEYBOARD)
        inp_up.union.ki = _KEYBDINPUT(
            wVk=0, wScan=code_unit, dwFlags=_KEYEVENTF_UNICODE | _KEYEVENTF_KEYUP, time=0, dwExtraInfo=0
        )
        arr = (_INPUT * 2)(inp_down, inp_up)
        _user32.SendInput(2, arr, ctypes.sizeof(_INPUT))
        if interval > 0:
            time.sleep(interval)
    return True


def _send_mouse_flag(dw_flags: int, mouse_data: int = 0):
    inp = _INPUT(type=_INPUT_MOUSE)
    inp.union.mi = _MOUSEINPUT(
        dx=0, dy=0, mouseData=wintypes.DWORD(mouse_data & 0xFFFFFFFF).value,
        dwFlags=dw_flags, time=0, dwExtraInfo=0,
    )
    arr = (_INPUT * 1)(inp)
    _user32.SendInput(1, arr, ctypes.sizeof(_INPUT))


def click_at(
    x: int,
    y: int,
    button: str = "left",
    double: bool = False,
    duration: float = 0.22,
    on_point: Optional[Callable[[int, int], None]] = None,
    guard: Optional[HumanStopGuard] = None,
) -> bool:
    """Smoothly glide to `(x, y)` and click (left/right, single/double). Aborts if guard triggers."""
    if not IS_WIN:
        return False
    if not glide_to(x, y, duration=duration, on_point=on_point, guard=guard):
        return False
    if guard is not None and guard.check():
        return False
    btn = (button or "left").lower()
    down, up = (_MOUSEEVENTF_RIGHTDOWN, _MOUSEEVENTF_RIGHTUP) if btn == "right" else (_MOUSEEVENTF_LEFTDOWN, _MOUSEEVENTF_LEFTUP)
    times = 2 if (double and btn != "right") else 1
    for idx in range(times):
        _send_mouse_flag(down)
        try:
            time.sleep(0.015)
        finally:
            _send_mouse_flag(up)
        if idx == 0 and times == 2:
            time.sleep(0.06)
    return True


def long_press_at(
    x: int,
    y: int,
    hold_seconds: float = 2.5,
    duration: float = 0.18,
    on_point: Optional[Callable[[int, int], None]] = None,
    guard: Optional[HumanStopGuard] = None,
) -> bool:
    """Glide to `(x, y)`, hold left mouse button for `hold_seconds`, then release."""
    if not IS_WIN:
        return False
    if not glide_to(x, y, duration=duration, on_point=on_point, guard=guard):
        return False
    if guard is not None and guard.check():
        return False
    hold = max(0.3, min(5.0, float(hold_seconds)))
    ticks = max(1, int(hold / 0.05))
    _send_mouse_flag(_MOUSEEVENTF_LEFTDOWN)
    try:
        for _ in range(ticks):
            if guard is not None and guard.check():
                return False
            time.sleep(0.05)
        return True
    finally:
        _send_mouse_flag(_MOUSEEVENTF_LEFTUP)


def drag_to(
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    duration: float = 0.35,
    on_point: Optional[Callable[[int, int], None]] = None,
    guard: Optional[HumanStopGuard] = None,
) -> bool:
    """Glide to `(x1, y1)`, hold left button, glide to `(x2, y2)`, and release."""
    if not IS_WIN:
        return False
    if not glide_to(x1, y1, duration=0.20, on_point=on_point, guard=guard):
        return False
    _send_mouse_flag(_MOUSEEVENTF_LEFTDOWN)
    try:
        time.sleep(0.04)
        return glide_to(x2, y2, duration=duration, on_point=on_point, guard=guard, release_left=False)
    finally:
        _send_mouse_flag(_MOUSEEVENTF_LEFTUP)


def scroll_at(
    x: int,
    y: int,
    delta: int = -3,
    on_point: Optional[Callable[[int, int], None]] = None,
    guard: Optional[HumanStopGuard] = None,
) -> bool:
    """Glide to `(x, y)` and scroll wheel (`delta > 0` up, `delta < 0` down) in smooth bursts."""
    if not IS_WIN:
        return False
    if not glide_to(x, y, duration=0.18, on_point=on_point, guard=guard):
        return False
    rem = max(-24, min(24, int(delta)))
    if rem == 0:
        return True
    step_sign = 1 if rem > 0 else -1
    rem = abs(rem)
    while rem > 0:
        if guard is not None and guard.check():
            return False
        chunk = min(3, rem)
        _send_mouse_flag(_MOUSEEVENTF_WHEEL, step_sign * chunk * _WHEEL_DELTA)
        rem -= chunk
        if rem > 0:
            time.sleep(0.012)
    return True


HOLD_KEYS = {"right_alt": 0xA5, "right_ctrl": 0xA3, "right_shift": 0xA1, "f8": 0x77, "insert": 0x2D,
             "scroll_lock": 0x91, "pause": 0x13}


def hold_key_down(name: str) -> bool:
    """Is this key held right now? Only looked at, never taken from the program in front."""
    vk = HOLD_KEYS.get(name)
    return bool(IS_WIN and vk and _user32.GetAsyncKeyState(vk) & 0x8000)


def keep_alt_from_the_menu():
    """Alt pressed and let go alone opens the menu of the window in front; with another key in between it does not.
    0xE8 is assigned to nothing."""
    if not IS_WIN:
        return
    arr = (_INPUT * 2)()
    for i, flags in enumerate((0, _KEYEVENTF_KEYUP)):
        arr[i].type = _INPUT_KEYBOARD
        arr[i].union.ki = _KEYBDINPUT(wVk=0xE8, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
    _user32.SendInput(2, arr, ctypes.sizeof(_INPUT))


def press_hotkey(keys, guard: Optional[HumanStopGuard] = None) -> bool:
    """Press a key or hotkey combination (e.g. `['ctrl', 'c']` or `'ctrl+l'`)."""
    if not IS_WIN:
        return False
    if guard is not None and guard.check():
        return False
    if isinstance(keys, str):
        parts = [p.strip().lower() for p in keys.replace("+", " ").split() if p.strip()]
    else:
        parts = [str(p).strip().lower() for p in keys if str(p).strip()]
    vks = [_VK_MAP.get(p) for p in parts]
    if not vks or None in vks:              # never half a combination: "ctrl+?" is not Ctrl
        return False
    downs = []
    ups = []
    for vk in vks:
        d = _INPUT(type=_INPUT_KEYBOARD)
        d.union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=_KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0, time=0, dwExtraInfo=0)
        downs.append(d)
    for vk in reversed(vks):
        u = _INPUT(type=_INPUT_KEYBOARD)
        u.union.ki = _KEYBDINPUT(wVk=vk, wScan=0, dwFlags=_KEYEVENTF_KEYUP | (_KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0), time=0, dwExtraInfo=0)
        ups.append(u)
    seq = downs + ups
    arr = (_INPUT * len(seq))(*seq)
    _user32.SendInput(len(seq), arr, ctypes.sizeof(_INPUT))
    return True
