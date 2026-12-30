"""Going from screen to screen (the ways are worked out in ui/screens.py), and staying in sight when a
screen goes away or changes.

A trip (`_trip`) takes her over every border on the way: on foot where the floors meet, with a leap if one is
a little higher or lower, off the edge if it is far lower, else on the jetpack. On the last screen the normal
navigation (`_nav_target`) carries on to the spot."""
from __future__ import annotations

import math
import random
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRect, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QGuiApplication

from lang import tr
from ui import screens
from ui.pet_gravity import FALL_G, FEET_Y, SNAP

ROAM_FIRST = 300.0                  # seconds after the start before she thinks of another screen
ROAM_GAP = (480.0, 1500.0)          # and between two trips of her own
ROAM_CHANCE = 0.25                  # each time she decides where to go next
RUN, STROLL = 4.6, 1.5              # px per tick, as in the normal navigation
LIFT = 120                          # she flies this much above the ground she started from
LEAP_SPEED = 300.0                  # px/s forwards in the air


class ScreenWatch(QObject):
    """One for all pets: says when the screens have changed and settled, and once more later (Windows moves
    windows about by itself for a while)."""
    changed = pyqtSignal()
    SETTLE_MS, AGAIN_MS = 700, 3000
    _one = None

    @classmethod
    def instance(cls) -> "ScreenWatch":
        if cls._one is None or sip.isdeleted(cls._one):         # (it goes with the application)
            cls._one = cls()
        return cls._one

    def __init__(self):
        super().__init__(QGuiApplication.instance())
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._settled)
        self._again = False
        app = QGuiApplication.instance()
        app.screenAdded.connect(self._added)
        app.screenRemoved.connect(self._stir)
        app.primaryScreenChanged.connect(self._stir)
        for s in app.screens():
            self._listen(s)

    def _listen(self, screen):
        for sig in (screen.geometryChanged, screen.availableGeometryChanged, screen.logicalDotsPerInchChanged):
            sig.connect(self._stir)

    def _added(self, screen):
        self._listen(screen)
        self._stir()

    def _stir(self, *_):
        self._again = True
        self._timer.start(self.SETTLE_MS)

    def _settled(self):
        self.changed.emit()
        if self._again:
            self._again = False
            self._timer.start(self.AGAIN_MS)


class StaysInSight:
    """For both kinds of pet widget: the menu entry for the other screens, and back to a visible place."""

    def _init_sight(self):
        self._screens_seen = screens.now()
        ScreenWatch.instance().changed.connect(self._screens_changed)

    def _here(self, scrs):
        """The screen her middle is on."""
        c = self.geometry().center()
        own = self.screen()
        return screens.at(scrs, c.x(), c.y()) or (own and screens.by_key(scrs, screens.of(own).key)) or screens.nearest(scrs, c.x(), c.y())

    def add_screen_entries(self, menu):
        """「去右边的屏幕」, or a submenu when there are several; nothing with one screen."""
        scrs = screens.now()
        if len(scrs) < 2:
            return
        names = screens.titles(scrs, self._here(scrs))
        if len(names) > 1:
            menu = menu.addMenu(tr("去别的屏幕"))
        for key, title in names:
            a = QAction(title if len(names) > 1 else tr("去{title}", title=title), self)
            a.triggered.connect(lambda _checked=False, k=key: self.send_to_screen(k))
            menu.addAction(a)

    def send_to_screen(self, key: str) -> bool:
        """The still picture: she is simply there, at the same place on the other screen."""
        scrs = screens.now()
        a, b = self._here(scrs), screens.by_key(scrs, key)
        if b is None or b.key == a.key:
            return False

        def same(v, size, low, room, low2, room2):
            share = (v - low) / max(1, room - size)
            return round(low2 + max(0.0, min(1.0, share)) * max(0, room2 - size))
        self.move(same(self.x(), self.width(), a.avail[0], a.avail[2], b.avail[0], b.avail[2]),
                  same(self.y(), self.height(), a.avail[1], a.avail[3], b.avail[1], b.avail[3]))
        self._bubble_goes_along()
        self._remember_place()
        return True

    def _remember_place(self):
        self.config_mgr.save({"pet_pos_x": self.x(), "pet_pos_y": self.y()})

    def _bubble_goes_along(self):
        if self.bubble.isVisible():
            self.bubble.move(*self._calc_bubble_pos(self.bubble.width(), self.bubble.height()))

    # ---- a screen went away or changed ----
    def _screens_changed(self):
        scrs = screens.now()
        if not scrs:
            return                                  # all of them are off: wait for the next change
        if getattr(self, "is_dragging", False):
            QTimer.singleShot(1000, self._screens_changed)
            return
        old, self._screens_seen = self._screens_seen, scrs
        x, y = self._place_in_sight(scrs, old)
        if (x, y) != (self.x(), self.y()):
            self._before_brought_back()
            self.move(x, y)
            self._bubble_goes_along()

    def _place_in_sight(self, scrs, old):
        here, x, y = self._from_old(scrs, old)
        l, t, w, h = here.avail
        return max(l, min(x, l + w - self.width())), max(t, min(y, t + h - self.height()))

    def _from_old(self, scrs, old):
        """(the screen for her, x, y): where she is, or if that screen is gone the same spot seen from the nearest one."""
        c = self.geometry().center()
        here, before = screens.nearest(scrs, c.x(), c.y(), old), screens.at(old, c.x(), c.y())
        if before is None or here.holds(c.x(), c.y()):
            return here, self.x(), self.y()
        w, h = self.width() / 2, self.height() / 2
        x, y = here.logical(*before.phys(self.x() + w, self.y() + h))
        return here, round(x - w), round(y - h)

    def _before_brought_back(self):
        pass


class _Trip:
    def __init__(self, route, mode: str, goal, asked: bool, px: float, py: float, level: float):
        self.route, self.mode, self.asked = route, mode, asked
        self.i = 0                      # the screen of route she is on
        self.mark = goal                # is her _nav_target as long as nobody sends her elsewhere
        self.px, self.py = px, py       # physical px; on foot: between her soles, flying: her middle
        self.level = level              # physical y she flies at from screen to screen
        self.on = route[0].key          # the screen whose scaling the window has
        self.seam, self.dir = None, 1   # the border she has just crossed on foot
        self.arc = None                 # (x0, y0, speed forwards, speed up, seconds it takes), leaping
        self.arc_at = 0.0
        self.ticks = 0


class TravelMixin(StaysInSight):
    """For the dynamic pet."""

    def _init_travel(self):
        self._trip = None
        self._roam_at = time.perf_counter() + ROAM_FIRST
        self._init_sight()

    # ---- setting off ----
    def _roam(self) -> bool:
        """Now and then, if the settings allow it, she visits another screen by herself."""
        if not self.config_mgr.get("roam_screens", False) or time.perf_counter() < self._roam_at or random.random() >= ROAM_CHANCE:
            return False
        scrs = screens.now()
        if len(scrs) < 2:
            return False
        self._roam_at = time.perf_counter() + random.uniform(*ROAM_GAP)
        here, busy = self._here(scrs), screens.full_screen_keys(scrs)
        others = [s.key for s in scrs if s.key != here.key and s.key not in busy]
        random.shuffle(others)
        return any(self.travel(key, avoid=busy - {here.key}) for key in others)

    def send_to_screen(self, key: str) -> bool:
        """Chosen in the menu. What she is doing (sitting, sleeping, peeking) she ends first."""
        if self._move_locked:
            self.show_critique("现在是「禁止移动」，先右键点「恢复移动」才能去别的屏幕喵~", duration_ms=4000)
            return False
        if self._air == "hover" and not self._is_sleeping_anim:
            return self.travel(key, asked=True)
        return self.request_pose("screen:" + key)

    def travel(self, key: str, asked: bool = False, avoid=()) -> bool:
        """Set off for another screen. asked: the user wants it, so the switches for walking and flying do not matter."""
        scrs = screens.now()
        here, there = self._here(scrs), screens.by_key(scrs, key)
        if (there is None or there.key == here.key or self._move_locked or self.is_dragging or self._is_sleeping_anim or self._is_peeking
                or self._carry_state or self._sit_state is not None or self._air == "fall" or self._is_moving_nav()):
            return False
        route = screens.path(scrs, here, there, avoid)
        walk_on, fly_on = self.config_mgr.move_modes()
        anti = self.gravity_mode() == "anti"
        up = self._air == "hover" or not self._on_ground()          # (also on top of a window)
        mode = screens.choose(route, walk_on, fly_on, asked, up, anti) if route else None
        if mode is None:
            return False
        if mode == "walk" and fly_on and not asked and random.random() < 0.3:
            mode = "fly"
        goal = self._spot_on(there, here)
        c = self.geometry().center()
        middle = here.phys(self.x() + self.width() / 2, self.y() + self.height() / 2)
        level = min(middle[1], there.phys(0, goal[1] + self.height() / 2)[1]) - (0 if up else LIFT * here.k)
        soles = here.phys(c.x(), self.y() + self._soles())
        self._trip = _Trip(route, mode, goal, asked, middle[0], middle[1] if mode == "fly" else soles[1], level)
        self._perched_hwnd = 0
        self._sit_nav = self._nav_focus_rect = None
        self._nav_target, self._jet_free = goal, asked
        self._nav_fx, self._nav_fy = float(self.x()), float(self.y())
        if mode == "walk":
            leaps = any(screens.way(a, b) != "walk" for a, b in zip(route, route[1:]))
            far = abs(there.phys(goal[0], 0)[0] - self._trip.px) > 520 * here.k
            self._nav_state, self._nav_walk_action = "walking", "ninja_run" if leaps or far else "walk"
        else:
            self._nav_state = "jetpack_fly" if self._air == "hover" else "jetpack_start"
            self._fly_ticks = 0
        self._air = None
        self.set_action(self._trip_action())
        return True

    def _soles(self) -> float:
        """From the top of the widget to her soles."""
        return 15 + FEET_Y * self.scale_factor

    def _spot_on(self, there, here):
        """Where she goes on that screen: down to the ground, or with anti-gravity as high as she stands now."""
        g = QRect(*there.avail)
        low, high = g.x() + 12, max(g.x() + 12, g.x() + g.width() - self.width() - 12)
        x, y = int(low + (high - low) * random.uniform(0.15, 0.85)), self._ground_y(g)
        if self._aloft():
            top, ground = here.avail[1] + 12, self._ground_y(QRect(*here.avail))
            share = max(0.0, min(1.0, (self.y() - top) / max(1, ground - top)))
            y = int(g.y() + 12 + share * max(0, y - g.y() - 12))
        return x, y

    # ---- on the way (60 times a second) ----
    def _trip_action(self) -> str:
        return self._nav_walk_action if self._trip.mode == "walk" else self._nav_state

    def _step_trip(self):
        t = self._trip
        if self._nav_target is not t.mark or not self._nav_state:
            self._trip = None                       # picked up, locked, or sent somewhere else
            return
        walk_on, fly_on = self.config_mgr.move_modes()
        if not t.asked and not (walk_on if t.mode == "walk" else fly_on):
            self._stop_nav()
            self._put_down()
            return
        if t.arc is None and self.current_action_key != self._trip_action():
            if self.current_action_key == "idle":       # a reaction is over: on she goes
                self.set_action(self._trip_action())
            return
        if t.mode == "walk":
            self._step_trip_walk(t)
        elif self._nav_state == "jetpack_fly":
            self._step_trip_fly(t)
        self._bubble_goes_along()

    def _put(self, scr, px: float, py: float, below_top: float):
        """The widget there: its middle at the physical x, the row `below_top` at the physical y of this screen."""
        def go():
            x, y = scr.logical(px, py)
            self.move(round(x - self.width() / 2), round(y - below_top))
        go()
        if self._trip.on != scr.key:                    # another scaling: the size in Qt's coordinates stays
            self._trip.on = scr.key
            self._apply_size()
            go()

    def _step_trip_walk(self, t):
        last = t.i == len(t.route) - 1
        a = t.route[t.i]
        body = 0.36 * self.width() * a.k
        now = time.perf_counter()
        step = (RUN if self._nav_walk_action == "ninja_run" else STROLL) * a.k
        if last:                                        # well over the border: the normal walk takes over
            if abs(t.px - t.seam) >= body:
                self._arrive(t)
                return
            t.px += t.dir * step
            self._put(a, t.px, a.floor, self._soles())
            return
        b = t.route[t.i + 1]
        right = screens.side_of(a, b) == "right"
        d, seam = (1, a.box[2]) if right else (-1, a.box[0])
        self._facing_left = d < 0
        if t.arc is None:
            kind = screens.way(a, b)
            down = b.floor - a.floor                    # physical px, > 0: b is lower
            t.px += d * step
            if kind != "walk":
                rise = max(0.0, -down) + (30.0 if down < 0 else 14.0) * a.k
                g = FALL_G * a.k
                secs = math.sqrt(2 * rise / g) + math.sqrt(2 * (rise + down) / g)
                far = max(0.5 * body, min(1.3 * body, LEAP_SPEED * a.k * secs))
                if d * (t.px - seam) >= (0.5 * body if down > 0 else -0.6 * far):
                    t.arc, t.arc_at = (t.px, a.floor, d * far / secs, math.sqrt(2 * g * rise), secs), now
                    if down > self.height() * a.k:
                        self.set_action("dangling")
            elif d * (t.px - seam) > 0:
                self._over(t, seam, d)
                self._put(b, t.px + d * 3 * b.k, b.floor, self._soles())
                return
        y = a.floor
        if t.arc is not None:
            x0, y0, forwards, upwards, secs = t.arc
            s = min(secs, now - t.arc_at)
            t.px, y = x0 + forwards * s, y0 - upwards * s + FALL_G * a.k * s * s / 2
            if s >= secs:
                t.arc = None
                self._over(t, seam, d)
                self._land_t = now
                self.set_action(self._trip_action())
                self._put(b, t.px, b.floor, self._soles())
                return
        # Qt goes by the window's middle: keep it clearly on one screen or on the other
        over = d * (t.px - seam)
        self._put(b if over > 0 else a, seam + d * (max(over, 3 * b.k) if over > 0 else min(over, -3 * a.k)), y, self._soles())

    def _over(self, t, seam: float, d: int):
        t.i, t.seam, t.dir = t.i + 1, seam, d

    def _step_trip_fly(self, t):
        from ui.dynamic_pet_widget import JET_SPEED
        a, b = t.route[t.i], t.route[t.i + 1]
        goal = t.route[-1].phys(t.mark[0] + self.width() / 2, 0)[0]
        half = self.height() / 2
        out, into = screens.crossing(a, b, goal, t.level, half * max(a.k, b.k))
        dx, dy = out[0] - t.px, out[1] - t.py
        dist = math.hypot(dx, dy)
        t.ticks += 1
        speed = min(JET_SPEED, 0.4 + t.ticks * 0.08)
        if dist > (speed + 2.0) * a.k:
            self._fly_v = (abs(dx) / dist * speed / JET_SPEED, -dy / dist * speed / JET_SPEED)
            t.px += dx / dist * speed * a.k
            t.py += dy / dist * speed * a.k
            if abs(dx) > 4:
                self._facing_left = dx < 0
            self._put(a, t.px, t.py, half)
            return
        side = screens.side_of(a, b)
        nx, ny = {"right": (1, 0), "left": (-1, 0), "below": (0, 1), "above": (0, -1)}.get(side, (0, 0))
        if side is None:
            l, top, r, bottom = b.box
            nx, ny = (1 if into[0] <= l else -1 if into[0] >= r else 0), (1 if into[1] <= top else -1 if into[1] >= bottom else 0)
        t.px, t.py = into[0] + nx * 3 * b.k, into[1] + ny * 3 * b.k
        t.i += 1
        self._put(b, t.px, t.py, half)
        if t.i == len(t.route) - 1:
            self._arrive(t)

    def _arrive(self, t):
        """On the last screen: the normal navigation takes her to the spot."""
        self._trip = None
        self._nav_fx, self._nav_fy = float(self.x()), float(self.y())
        self._fly_ticks = t.ticks
        self.config_mgr.save({"pet_pos_x": t.mark[0], "pet_pos_y": t.mark[1]})

    def _stop_nav(self):
        self._trip = self._nav_state = self._nav_target = self._nav_focus_rect = self._sit_nav = None

    # ---- hiding at the edge ----
    def _can_hide(self, side: str) -> bool:
        """No other screen goes on there: beside one she would peek out of nothing."""
        scrs = screens.now()
        here = self._here(scrs)
        if side == "top":
            x = self.x() + self.width() / 2
            return not any(abs(o.center().x() - x) < 0.8 * o.width() and o.y() <= here.avail[1] + 4 and here.holds(o.center().x(), o.center().y())
                           for o in [*self.company(), *self.neighbours()]) and screens.open_edge(scrs, here, "above", x)
        edge = here.avail[0] if side == "left" else here.avail[0] + here.avail[2]
        if any(abs(o.center().x() - edge) < 1.5 * o.width() and here.holds(o.center().x(), o.center().y())
               for o in [*self.company(), *self.neighbours()]):
            return False                            # another pet is there already
        return len(scrs) < 2 or screens.open_edge(scrs, here, side, self.y() + self.height() / 2)

    def _hiding_side(self):
        """The nearer edge she can hide behind, or None."""
        g = QRect(*self._here(screens.now()).avail)
        near = ("left", "right") if self.x() + self.width() / 2 < g.x() + g.width() / 2 else ("right", "left")
        return next((s for s in near if self._can_hide(s)), None)

    # ---- another pet beside her (company(): their bodies) ----
    def beside(self, other: QRect, gap: float = 1.2):
        """Her x next to that body: on the side she is on, or on the other one if there is no room. None: nowhere."""
        scrs, c = screens.now(), other.center()
        g = screens.at(scrs, c.x(), c.y()) or screens.nearest(scrs, c.x(), c.y())
        half = self._bubble_anchor()[1].width() / 2
        off = gap * (other.width() / 2 + half)
        left, right = g.avail[0] + half, g.avail[0] + g.avail[2] - half
        x = self.x() + self.width() / 2
        if abs(x - c.x()) < 0.1 * other.width() or self._here(scrs).key != g.key:
            x = (left + right) / 2                  # where there is more room
        for side in ((-1, 1) if x < c.x() else (1, -1)):
            if left <= c.x() + side * off <= right:
                return round(c.x() + side * off - self.width() / 2)
        return None

    def _clear_of_others(self, x: int, y: int) -> int:
        """She does not go and stand where another pet is standing, but beside her."""
        mine = self._bubble_anchor()[1].translated(x - self.x(), y - self.y())
        for o in [*self.company(), *self.neighbours()]:
            if mine.intersects(o) and abs(mine.center().x() - o.center().x()) < 0.45 * (mine.width() + o.width()):
                aside = self.beside(o)
                return x if aside is None else aside
        return x

    # ---- a screen went away or changed ----
    def _place_in_sight(self, scrs, old):
        c = self.geometry().center()
        before = screens.at(old, c.x(), c.y())
        here, x, y = self._from_old(scrs, old)
        if self._nav_target and not self._still_there(scrs):
            self._stop_nav()
        g, pad = QRect(*here.avail), int(200 * self.scale_factor)       # (that much of the frame is empty at each side)
        ground = self._ground_y(g)
        stood = before is not None and not self._perched_hwnd and self.y() >= self._ground_y(QRect(*before.avail)) - SNAP
        x = max(g.x() - pad, min(x, g.x() + g.width() - self.width() + pad))
        y = max(g.y() - int(40 * self.scale_factor), min(y, ground))
        if stood and self._air is None and not self._nav_state:
            y = ground
        return x, y

    def _still_there(self, scrs) -> bool:
        """The way she is going still exists."""
        if self._trip is not None:
            return all(s in scrs for s in self._trip.route)
        x, y = self._nav_target
        return screens.at(scrs, x + self.width() / 2, y + self.height() / 2) is not None

    def _before_brought_back(self):
        self._stop_nav()
        self._perched_hwnd = 0
        if self._sit_state is not None and self._sit_state["hwnd"]:
            self._sit_leave()
        if self._is_peeking:
            self._is_peeking = False
            self._peek_timer.stop()
            self.set_action("idle")
