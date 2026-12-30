"""Several screens: where they are, how she can get from one to another, and which ones are in full-screen use.

On Windows every screen has its own scaling. Qt keeps a screen's corner at its physical pixel and shrinks only
its size, so beside a scaled screen there is a gap in Qt's coordinates where the eye sees none: a 2560 px
screen at 150 % ends at 1707, the next one starts at 2560. Ways between screens are therefore worked out in
physical pixels ("phys"); on a Mac both are the same. Nothing here needs Qt except now() and what calls it."""
from __future__ import annotations

import sys
from collections import deque
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from lang import tr
from ui.ground import ground, level

TOUCH = 8               # physical px between two edges that still count as touching (sizes are rounded)
STEP = 16               # floors this close (logical px): she just walks on
LEAP = 260              # up to this far up or down she jumps
SIDES = {"left": "左边的屏幕", "right": "右边的屏幕", "above": "上面的屏幕", "below": "下面的屏幕"}


class Scr(NamedTuple):
    """One screen. full, avail: (x, y, width, height) in Qt's coordinates; avail is without the taskbar."""
    name: str
    full: Tuple[int, int, int, int]
    avail: Tuple[int, int, int, int]
    k: float = 1.0                      # physical px per logical px, counted from its own corner
    main: bool = False

    @property
    def key(self) -> str:
        """Tells it from the others (two monitors of one kind have the same name)."""
        return f"{self.full[0]},{self.full[1]}"

    def phys(self, x: float, y: float) -> Tuple[float, float]:
        ox, oy = self.full[:2]
        return ox + (x - ox) * self.k, oy + (y - oy) * self.k

    def logical(self, x: float, y: float) -> Tuple[float, float]:
        ox, oy = self.full[:2]
        return ox + (x - ox) / self.k, oy + (y - oy) / self.k

    @property
    def box(self) -> Tuple[float, float, float, float]:
        """(left, top, right, bottom) in physical px."""
        x, y, w, h = self.full
        return float(x), float(y), x + w * self.k, y + h * self.k

    @property
    def floor(self) -> float:
        """Physical y of the ground: the top of the taskbar, or lower while a film covers that (ui/ground.py)."""
        return self.phys(0, level(ground.lows(), *self.full[:2], self.avail[1] + self.avail[3]))[1]

    def holds(self, x: float, y: float) -> bool:
        l, t, w, h = self.full
        return l <= x < l + w and t <= y < t + h


def of(screen, main: bool = False) -> Scr:
    """A QScreen as Scr."""
    k = (screen.devicePixelRatio() or 1.0) if sys.platform == "win32" else 1.0
    return Scr(screen.name(), screen.geometry().getRect(), screen.availableGeometry().getRect(), k, main)


def now() -> List[Scr]:
    from PyQt6.QtGui import QGuiApplication
    first = QGuiApplication.primaryScreen()
    return [of(s, s is first or s == first) for s in QGuiApplication.screens()]


# ---------------------------------------------------------------- which one
def at(scrs: Sequence[Scr], x: float, y: float) -> Optional[Scr]:
    return next((s for s in scrs if s.holds(x, y)), None)


def nearest(scrs: Sequence[Scr], x: float, y: float, before: Sequence[Scr] = ()) -> Optional[Scr]:
    """The screen this spot is on, else the one closest to it. before: the screens there were a moment ago."""
    was = at(before, x, y)
    px, py = was.phys(x, y) if was else (x, y)

    def away(s: Scr):
        l, t, r, b = s.box
        return max(l - px, 0, px - r) ** 2 + max(t - py, 0, py - b) ** 2, not s.main
    return at(scrs, x, y) or min(scrs, key=away, default=None)


def by_key(scrs: Sequence[Scr], key: str) -> Optional[Scr]:
    return next((s for s in scrs if s.key == key), None)


def saved_screen(config, w: int, h: int):
    """The QScreen she stood on when the program was closed, or None."""
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QGuiApplication
    try:
        return QGuiApplication.screenAt(QPoint(int(config.get("pet_pos_x")) + w // 2, int(config.get("pet_pos_y")) + h // 2))
    except (TypeError, ValueError):
        return None


def spot(x: float, y: float) -> Tuple[int, int]:
    """A physical desktop pixel (screenshots, the mouse) in Qt's own coordinates."""
    for s in now():
        l, t, r, b = s.box
        if l <= x < r and t <= y < b:
            x, y = s.logical(x, y)
            break
    return round(x), round(y)


def window_box(rect: Dict[str, int], screen) -> Tuple[float, float, float, float]:
    """(left, top, width, height) in Qt's coordinates of a window on this QScreen, from Win32's physical px."""
    s = of(screen)
    return (*s.logical(rect["left"], rect["top"]), rect["width"] / s.k, rect["height"] / s.k)


def windows_here(windows: list, screen) -> list:
    """Those of list_interactable_windows() with their middle on this QScreen."""
    s = of(screen)
    l, t, r, b = s.box
    return [w for w in windows if l <= w["rect"]["left"] + w["rect"]["width"] / 2 < r and t <= w["rect"]["top"] + w["rect"]["height"] / 2 < b]


# ---------------------------------------------------------------- from one to another
def side_of(a: Scr, b: Scr) -> Optional[str]:
    """On which side of `a` the screen `b` touches it: left, right, above, below, or None."""
    (al, at_, ar, ab), (bl, bt, br, bb) = a.box, b.box
    if min(ab, bb) - max(at_, bt) > TOUCH:
        if abs(bl - ar) <= TOUCH:
            return "right"
        if abs(br - al) <= TOUCH:
            return "left"
    if min(ar, br) - max(al, bl) > TOUCH:
        if abs(bt - ab) <= TOUCH:
            return "below"
        if abs(bb - at_) <= TOUCH:
            return "above"
    return None


def open_edge(scrs: Sequence[Scr], here: Scr, side: str, y: float) -> bool:
    """Nothing but the end of the desktop on this side (left, right) at the height y (Qt's coordinates):
    she can hide behind it. side = "above": y is an x."""
    if side == "above":
        x = here.phys(y, 0)[0]
        return not any(side_of(here, s) == side and s.box[0] <= x < s.box[2] for s in scrs)
    level = here.phys(0, y)[1]
    return not any(side_of(here, s) == side and s.box[1] <= level < s.box[3] for s in scrs)


def path(scrs: Sequence[Scr], a: Scr, b: Scr, avoid: Sequence[str] = ()) -> List[Scr]:
    """The screens to cross from a to b, both included. Without a way through touching ones: [a, b],
    or [] if that is only because of those to avoid."""
    def search(blocked):
        came, todo = {a.key: None}, deque([a])
        while todo:
            s = todo.popleft()
            if s.key == b.key:
                out = [s]
                while came[out[-1].key] is not None:
                    out.append(came[out[-1].key])
                return out[::-1]
            for n in scrs:
                if n.key not in came and n.key not in blocked and side_of(s, n):
                    came[n.key] = s
                    todo.append(n)
        return []
    return search(avoid) or ([] if avoid and search(()) else [a, b])


def way(a: Scr, b: Scr) -> str:
    """How she gets over to the next screen on foot: "walk", "leap" (up or down a little), "drop" (off the
    edge), or "fly" if she cannot."""
    if side_of(a, b) not in ("left", "right"):
        return "fly"
    down = (b.floor - a.floor) / a.k
    if abs(down) <= STEP:
        return "walk"
    if abs(down) <= LEAP and a.floor > b.box[1] and b.floor > a.box[1]:
        return "leap"
    return "drop" if down > 0 and a.floor - 60 * a.k > b.box[1] else "fly"


def choose(route: Sequence[Scr], walk: bool, fly: bool, asked: bool = False, aloft: bool = False, anti: bool = False) -> Optional[str]:
    """"walk" or "fly", or None if she may not. asked: the user sends her, so switched-off ways count if
    there is no other. aloft: she is in the air. anti: anti-gravity, where nothing falls."""
    ways = [way(a, b) for a, b in zip(route, route[1:])]
    on_foot = not aloft and "fly" not in ways and not (anti and "drop" in ways)
    if walk and on_foot:
        return "walk"
    if fly:
        return "fly"
    return ("walk" if on_foot else "fly") if asked else None


def crossing(a: Scr, b: Scr, x: float, y: float, margin: float = 0.0) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Where to leave a and where to come out on b, in physical px, for somebody at (x, y) on a.
    margin: she keeps this far from the ends of the edge they share, if it is long enough."""
    (al, at_, ar, ab), (bl, bt, br, bb) = a.box, b.box
    side = side_of(a, b)

    def within(v, low, high):
        m = min(margin, max(0.0, (high - low) / 2 - 2))
        return max(low + m, min(high - m, v))
    if side in ("left", "right"):
        y = within(y, max(at_, bt), min(ab, bb))
        return (ar if side == "right" else al, y), (bl if side == "right" else br, y)
    if side:
        x = within(x, max(al, bl), min(ar, br))
        return (x, ab if side == "below" else at_), (x, bt if side == "below" else bb)
    out = (max(al, min(ar, (bl + br) / 2)), max(at_, min(ab, (bt + bb) / 2)))      # they do not touch: over the gap
    return out, (max(bl, min(br, out[0])), max(bt, min(bb, out[1])))


# ---------------------------------------------------------------- for the menu
def titles(scrs: Sequence[Scr], here: Scr) -> List[Tuple[str, str]]:
    """[(key, "右边的屏幕")] for every screen but this one."""
    hl, ht, hr, hb = here.box
    out, seen = [], {}
    for s in sorted((s for s in scrs if s.key != here.key), key=lambda s: (s.full[0], s.full[1])):
        l, t, r, b = s.box
        dx, dy = ((l + r) - (hl + hr)) / (hr - hl + r - l), ((t + b) - (ht + hb)) / (hb - ht + b - t)
        side = side_of(here, s) or (("right" if dx > 0 else "left") if abs(dx) >= abs(dy) else ("below" if dy > 0 else "above"))
        seen[side] = seen.get(side, 0) + 1
        out.append([s.key, side, seen[side], s.main])
    return [(key, tr(SIDES[side]) + (f" {n}" if seen[side] > 1 else "") + (tr("（主屏幕）") if main else ""))
            for key, side, n, main in out]


# ---------------------------------------------------------------- in full-screen use
def full_screen_keys(scrs: Sequence[Scr], unsure=None) -> set:
    """The screens where a film, a game or a slide show fills everything. unsure: the answer if that cannot be told."""
    from perception.full_screen import covered
    try:
        return {scrs[i].key for i in covered([s.box for s in scrs])}
    except Exception as e:                              # better alone than in front of a film
        print(f"[screens] cannot tell what is in full screen: {e}")
        return {s.key for s in scrs} if unsure is None else set(unsure)
