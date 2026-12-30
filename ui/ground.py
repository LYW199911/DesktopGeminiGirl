"""The ground she stands and sits on: the top of the taskbar, or the edge of the screen while a film, a game or a
slide show in full screen covers the taskbar there.

The ground itself moves, once for all pets: it drops away and stops short, and rises again gently. Whoever is on it
goes along just as she is (GravityMixin._ride_ground). It may turn round at any moment; its speed goes on.

Looking is cheap: a glance at the window in front (2 µs), and only when that has changed, or every two seconds,
at all windows (screens.full_screen_keys, 0.5 ms). It is done from the pets' own steps, so nobody looks while they are hidden."""
from __future__ import annotations

import math
import sys
import time
from typing import Dict, Tuple

Rect = Tuple[int, int, int, int]

GLANCE = 0.15                   # seconds between two glances; a change has to be seen twice
AFTER = 1.0                     # so long after a change of the window in front every glance is a real look
AGAIN = 2.0                     # and at the latest after this time
DROP_G = 2000.0                 # px/s^2
RISE = 11.0                     # 1/s: how fast it comes up again (there after about 0.6 s)


class Ground:
    def __init__(self):
        self.floors: Dict[Rect, list] = {}      # {screen: [px below the top of the taskbar, px/s, where it goes]}
        self.leaves = lambda: set()             # the screens (Scr.key) she hides on for a game (set by the controller)
        self._t = self._glanced = 0.0
        self._looked = self._changed = -1e9
        self._front = None
        self._seen = self._now = frozenset()

    # ---- which screens ----
    def _glance(self, now: float):
        if 0.0 <= now - self._glanced < GLANCE:
            return
        self._glanced = now
        front = _front()
        if front != self._front:
            self._front, self._changed = front, now
        if now - self._changed > AFTER and now - self._looked < AGAIN and self._seen == self._now:
            return
        self._looked = now
        self._look()

    def _look(self):
        from ui import screens
        if _passing(self._front):
            return                              # the start menu, a screenshot: it is as it was
        scrs = screens.now()
        keys = _covered(scrs, self._now)
        if keys:
            keys = keys - self.leaves()
        seen = frozenset(keys)
        if seen == self._seen:                  # the second time
            self._now = seen
        self._seen = seen
        for s in scrs:
            deep = s.full[1] + s.full[3] - s.avail[1] - s.avail[3] if s.key in self._now else 0     # (0: the taskbar hides by itself)
            if deep or s.full in self.floors:
                self.floors.setdefault(s.full, [0.0, 0.0, 0.0])[2] = float(max(0, deep))
        for gone in set(self.floors) - {s.full for s in scrs}:
            del self.floors[gone]

    def film(self, key) -> bool:
        """Something in full screen covers that screen (Scr.key)."""
        return key in self._now

    # ---- where it is ----
    def step(self):
        now = time.perf_counter()
        self._glance(now)
        dt, self._t = max(0.0, min(0.05, now - self._t)), now
        for screen, f in list(self.floors.items()):
            low, v, goal = f
            if goal > 0.0 and low != goal:
                v += DROP_G * dt
                low += v * dt
                if low >= goal:
                    low, v = goal, 0.0
            elif low != goal:
                bottom, k = max(low, 0.0), math.exp(-RISE * dt)
                a = v + RISE * low
                low, v = (low + a * dt) * k, (v - RISE * a * dt) * k
                if v > 0.0 and low > bottom:    # it was still dropping: not below the edge of the screen
                    low, v = bottom, 0.0
                if abs(low) < 0.5 and abs(v) < 20.0:
                    low = v = 0.0
            f[0], f[1] = low, v
            if low == goal == 0.0:
                del self.floors[screen]

    def lows(self) -> Dict[Rect, float]:
        """{screen: how far below the top of its taskbar the ground is}, only where it is."""
        return {screen: f[0] for screen, f in self.floors.items() if f[0]}

    def goals(self) -> Dict[Rect, float]:
        return {screen: f[2] for screen, f in self.floors.items() if f[2]}


def level(lows: Dict[Rect, float], x: float, y: float, bottom: float, hem: float = 0.0) -> float:
    """The ground at this spot; bottom: the end of the screen's free area; hem: so much has to stay free above the
    edge of the screen. All in Qt's coordinates."""
    for (l, t, w, h), low in lows.items():
        if l <= x < l + w and t <= y < t + h:
            return min(bottom + low, max(bottom, t + h - hem))
    return bottom


ground = Ground()


# ---------------------------------------------------------------- the windows
def _covered(scrs, unsure) -> set:
    from PyQt6.QtGui import QGuiApplication
    from ui import screens
    if QGuiApplication.platformName() in ("offscreen", "minimal"):
        return set()                            # (its screens are made up, the windows would be real ones)
    return screens.full_screen_keys(scrs, unsure)


def _front():
    """Something that is different as soon as another window is in front, or the same one has another size or frame."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    from perception.fullscreen import _foreground
    h, r, user32 = _foreground(), wintypes.RECT(), ctypes.windll.user32
    user32.GetWindowRect(wintypes.HWND(h), ctypes.byref(r))
    return h, r.left, r.top, r.right, r.bottom, user32.GetWindowLongW(wintypes.HWND(h), -16)


def _passing(front) -> bool:
    if not front or not front[0]:
        return False
    from perception.fullscreen import _PASSING, _stem
    try:
        return _stem(front[0]) in _PASSING
    except Exception:
        return False
