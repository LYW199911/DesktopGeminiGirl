"""Gravity for the dynamic pet.

normal: let go of her in the air and she drops onto the taskbar, also while moving is locked. If
        she took off with the jetpack she keeps hovering on it, and only walks again once she is
        back on the ground.
anti:   she stands wherever she is put, as if there were a floor (_aloft). When she goes somewhere
        from up there she takes the jetpack, and at the other end she puts it away and stands again.

`_air` is None (standing on something, or some navigation / carry / sit moves her), "fall" or "hover"."""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtWidgets import QApplication

from ui import screens
from ui.ground import ground, level

MODES = ("normal", "anti")
JET_KEYS = ("jetpack_start", "jetpack_fly", "jetpack_end")
FEET_Y = 323.0                      # frame row her soles rest on, in every action pack and the rig
FALL_G, FALL_MAX = 2600.0, 1900.0   # px/s^2, px/s
DOZE_G, DOZE_MAX = 420.0, 170.0     # asleep she sinks like a feather
HEM_SITS, HEM_CURLED = 11.0, 7.0     # rows of the frame that she reaches below the ground, sitting and curled up asleep
HEM_SEC = 0.3                       # (at the edge of the screen they would be cut off: there she is that much higher)
SNAP = 12                           # this close to the ground counts as standing on it
LAND_SEC = 0.28
THROW_SLOW, THROW_FAST = 180.0, 420.0       # px/s of the hand: below it she was put down, from there on thrown
THROW_X, THROW_UP = 1000.0, 750.0           # px/s: no throw is faster than this
HOP_OVER = 6                                # px above the ground line, coming up from below it


class GravityMixin:
    def _init_gravity(self):
        self._air = None
        self._air_t = time.perf_counter()
        self._fall_v = 0.0
        self._fall_y = 0.0
        self._fall_from = 0
        self._throw = None              # (from x, how far sideways, for how long, since how long) she flies
        self._jet_free = False          # this flight was asked for: the settings' flying switch does not matter
        self._land_t = 0.0
        self._lows = ground.lows()      # how far below the taskbar's top the ground is, see _ride_ground
        self._rode_at = 0.0
        self._hem = 0.0                 # 0..HEM_SITS
        self._on_lift = False           # it has just carried her
        self._gravity_seen = self.gravity_mode()

    def gravity_mode(self) -> str:
        mode = self.config_mgr.get("gravity_mode", "normal")
        return mode if mode in MODES else "normal"

    def set_gravity_mode(self, mode: str):
        self.config_mgr.save({"gravity_mode": mode})
        self.show_critique("反重力启动！把我拖到哪里，我就站在哪里喵~" if mode == "anti"
                           else "重力恢复正常喵~ 松手的话我会掉下去的！", duration_ms=4000)

    # ---- the ground ----
    def _ground_y(self, geom=None) -> int:
        """Widget top at which her soles touch the ground of the screen she is on: the taskbar, or the edge of the
        screen while something in full screen covers that."""
        return int(round(self._ground_line(geom)))

    def _ground_line(self, geom=None, lows=None) -> float:
        if geom is None:
            mid = QPoint(self.x() + self.width() // 2, self.y() + self.height() // 2)
            screen = QApplication.screenAt(mid) or self.screen() or QApplication.primaryScreen()
            if screen is None:
                return self.y()
            geom = screen.availableGeometry()
        return (level(self._lows if lows is None else lows, geom.x() + geom.width() / 2, geom.y() + geom.height() / 2,
                      geom.y() + geom.height(), self._hem * self.scale_factor) - 15 - FEET_Y * self.scale_factor)

    def _on_ground(self) -> bool:
        return self.y() >= self._ground_y() - SNAP

    def _aloft(self) -> bool:
        """Anti-gravity: she stands in the middle of the air."""
        return (self.gravity_mode() == "anti" and self._air is None and not self._perched_hwnd
                and not self._on_ground())

    def _has_footing(self) -> bool:
        return self._air is None and bool(self._perched_hwnd or self._on_ground() or self._aloft())

    def _bubble_follow(self):
        self._ride_bubble()

    # ---- the ground goes down for a film, and up again ----
    def _ride_ground(self):
        """What stands, walks, sits or sleeps on the ground goes along with it, just as it is. With anti-gravity she
        stays where she is when it goes down; only from below the taskbar she is lifted up again."""
        self._on_lift = False
        now = time.perf_counter()
        dt, self._rode_at = max(0.0, min(0.05, now - self._rode_at)), now
        ground.step()
        lows, was = ground.lows(), self._lows
        anti = self.gravity_mode() == "anti"
        hem = (HEM_SITS if self._sit_state is not None and self._sit_state["edge"] == "floor" else
               HEM_CURLED if self._is_sleeping_anim and (self._rig is None or self._sleep_curled) else 0.0)
        if was:                                 # (else it makes no difference yet)
            step = HEM_SITS * dt / HEM_SEC
            hem = max(self._hem - step, min(self._hem + step, hem))
        if lows == was and hem == self._hem:
            return
        spot, before, line = self._nav_ground(), self._ground_y(), self._ground_line()
        stands = (abs(self._standing_y() - before) <= SNAP and self._air is None and self._trip is None
                  and self._nav_state != "jetpack_fly" and not (self.is_dragging or self._is_peeking or self._carry_state or self._perched_hwnd)
                  and (self._sit_state is None or self._sit_state["edge"] == "floor"))
        self._lows, self._hem = lows, hem
        if anti and not (stands and self._ground_line() < line):
            self._lows, stands = ground.goals(), False
        by = self._ground_y() - before
        if spot is not None and self._nav_target[1] == spot:            # on her way down to it
            trip = self._trip is not None and self._trip.mark is self._nav_target
            self._nav_target = (self._nav_target[0], self._nav_ground())
            if trip:
                self._trip.mark = self._nav_target
        if stands and by:
            self._go_with_ground(by)
            self._on_lift = True
            if by > 0 and lows != was and self._ground_line() >= self._ground_line(lows=ground.goals()):
                self._land_t = now

    def _nav_ground(self):
        """Her place on the ground where she is going, or None."""
        if not self._nav_target:
            return None
        x, y = self._nav_target
        at = screens.at(screens.now(), x + self.width() / 2, y + self.height() / 2)
        return self._ground_y(QRect(*at.avail)) if at else None

    def _standing_y(self) -> int:
        return self.y()

    def _go_with_ground(self, by: int):
        self.move(self.x(), self.y() + by)

    # ---- in the air ----
    def _start_fall(self, vx: float = 0.0, vy: float = 0.0):
        """vx, vy: how fast (px/s) she was moving when the hand let go of her."""
        self._air = "fall"
        self._fall_y = float(self.y())
        self._fall_from = self.y()
        self._throw = None
        g = DOZE_G if self._is_sleeping_anim else FALL_G
        ground, top = self._ground_y(), self._throw_top()
        if abs(vx) > 1.0 and self.y() > ground - 40:
            vy = min(vy, -0.25 * abs(vx))       # along the ground: a little hop
        up = min(max(0.0, -vy), math.sqrt(2 * g * max(0.0, self.y() - top)))
        if self.y() > ground:                   # let go below the ground line: she hops up onto it
            up = max(up, math.sqrt(2 * g * (self.y() - ground + HOP_OVER)))
        self._fall_v = -up if up else max(0.0, vy)
        if abs(vx) > 1.0:
            # Sideways she is slowed down until she lands, and stays on this screen
            v, rest = self._fall_v, max(0.0, ground - self.y() + up * up / (2 * g))
            secs = up / g + math.sqrt(2 * rest / g) if up else (math.sqrt(v * v + 2 * g * rest) - v) / g
            left, right = self._throw_room()
            to = max(left, min(right, self.x() + vx * secs / 2))
            if secs > 0.05 and abs(to - self.x()) > 1:
                self._throw = [float(self.x()), to - self.x(), secs, 0.0]
        if not self._is_sleeping_anim:
            self.set_action("dangling")

    def _throw_room(self):
        """How far left and right she may be thrown: all of her stays on the screen she is on."""
        l, _, w, _ = self._here(screens.now()).avail
        pad = int(200 * self.scale_factor)      # (that much of the frame is empty at each side)
        return min(self.x(), l - pad), max(self.x(), l + w - self.width() + pad)

    def _throw_top(self) -> float:
        return self._here(screens.now()).avail[1] - 22 * self.scale_factor

    def _thrown(self):
        """What the hand gives her on the way: nothing if it moved slowly, and never too much."""
        vx, vy = self._drag_v
        k = max(0.0, min(1.0, (math.hypot(vx, vy) - THROW_SLOW) / (THROW_FAST - THROW_SLOW)))
        return k * THROW_X * math.tanh(vx / THROW_X), k * THROW_UP * math.tanh(vy / THROW_UP)

    def _start_hover(self, free: bool = False):
        """Stay up here: on the jetpack, or with anti-gravity simply standing."""
        self._nav_state = None
        self._nav_target = None
        self._nav_focus_rect = None
        if self.gravity_mode() == "anti":
            self._air = None
            if self._is_sleeping_anim:
                return
            if self.current_action_key == "jetpack_fly" and self.actions.get("jetpack_end"):
                self._nav_state = "jetpack_end"     # puts the jetpack away first
                self.set_action("jetpack_end")
            else:
                self.set_action("idle")
            return
        self._air = "hover"
        self._jet_free = free
        self._fly_v = (0.0, 0.0)
        if not self._is_sleeping_anim:
            self.set_action("jetpack_fly")

    def _lose_support(self):
        """What she stood on is gone (a window closed or she walked off its end)."""
        self._perched_hwnd = 0
        if self._on_ground():
            self.set_action("idle")
            return
        self._sit_state = None          # (sat there on the window: nobody falls or flies sitting down)
        if self.gravity_mode() == "anti":
            self._start_hover()
        else:
            self._start_fall()

    def _settle(self) -> bool:
        """Nothing else moves her: stand if there is ground under her, else fall or hover.
        True while she is in the air or still putting the jetpack away."""
        if self._air == "hover":
            if not self._is_sleeping_anim:
                self.set_action("jetpack_fly")
            return True
        if self._air == "fall":
            return True
        gap = self._ground_y() - self.y()
        anti = self.gravity_mode() == "anti"
        if gap < -SNAP and not anti:
            self._start_fall()                  # (below the ground line: up onto it)
            return True
        if (abs(gap) if anti else gap) <= SNAP:
            if gap and not (anti and self._move_locked):
                self.move(self.x(), self.y() + gap)
            if self.current_action_key == "jetpack_fly":
                self.set_action("idle")
            return False
        if anti:
            if self.current_action_key != "jetpack_fly" or self._is_sleeping_anim:
                return False            # she stands where she was put
            self._start_hover()
        elif self.current_action_key in JET_KEYS and not self._is_sleeping_anim:
            self._start_hover()
        else:
            self._start_fall()
        return True

    def _put_down(self):
        """She was let go of, or stopped on her way."""
        if not self._settle():
            self.set_action("idle")

    def _let_go(self):
        """The mouse let go of her: she goes on as she was moving, and down."""
        if self._air is None and self.gravity_mode() == "normal":
            vx, vy = self._thrown()
            if (vx, vy) != (0.0, 0.0) or abs(self._ground_y() - self.y()) > 2:
                self._start_fall(vx, vy)
                return
        self._put_down()

    def _step_gravity(self, fly_on: bool):
        now = time.perf_counter()
        dt = min(0.05, now - self._air_t)
        self._air_t = now
        if self.is_dragging:
            return
        mode = self.gravity_mode()
        if mode != self._gravity_seen:
            self._gravity_seen = mode
            self._gravity_changed(mode)
        if self._nav_state == "jetpack_end" and self._nav_target is None and self.current_action_key != "jetpack_end":
            self._nav_state = None          # something else played before the jetpack was away
        if self._is_peeking and self._top is None:
            self._sink(dt)
        if (self._nav_state or self._carry_state or self._is_peeking or self._sit_state is not None
                or self._perched_hwnd or self.current_action_key == "push_end"):
            return
        if self._air is None:
            self._settle()
        elif self._air == "hover" and mode == "normal":
            if self._is_sleeping_anim:
                self._start_fall()
            elif not fly_on and not self._jet_free and not self._move_locked:
                self.land()             # flying was switched off, or she only had it to carry a window
        if self._air == "fall":
            self._step_fall(dt)
        if self._rig is not None:
            self._rig.carried = bool(self._air and self._is_sleeping_anim)

    def _step_fall(self, dt: float):
        g, top = (DOZE_G, DOZE_MAX) if self._is_sleeping_anim else (FALL_G, FALL_MAX)
        self._fall_v = min(top, self._fall_v + g * dt)
        self._fall_y += self._fall_v * dt
        self._fall_from = min(self._fall_from, self._fall_y)
        x = self.x()
        if self._throw is not None:
            x0, far, secs, t = self._throw
            self._throw[3] = t = t + dt
            u = min(1.0, t / secs)
            x = int(round(x0 + far * u * (2.0 - u)))
        ground = self._ground_y()
        if self._fall_y < ground or self._fall_v < 0.0:
            self.move(x, int(round(self._fall_y)))
            self._bubble_follow()
            return
        self.move(x, ground)
        self._bubble_follow()
        self._air = self._throw = None
        self.config_mgr.save({"pet_pos_x": self.x(), "pet_pos_y": self.y()})
        if self._is_sleeping_anim:
            return
        self._land_t = time.perf_counter()
        if not self._flush_action_queue():
            hard = ground - self._fall_from > 1.6 * self.height()
            self.set_action("shocked" if hard else "idle")

    def _land_squash(self) -> float:
        """How much she is pressed together by the landing, 0..1."""
        k = (time.perf_counter() - self._land_t) / LAND_SEC
        return math.sin(math.pi * k) if 0.0 < k < 1.0 else 0.0

    def _gravity_changed(self, mode: str):
        if self._nav_state == "jetpack_fly":
            if mode == "normal":
                self.land()
        elif self._air == "hover":
            if mode == "anti":
                self._start_hover()     # (puts the jetpack away and stands there)
        elif mode == "normal" and self._sit_state is not None and self._sit_state["edge"] == "floor":
            if not self._on_ground() and not self._perched_hwnd:
                self._sit_state["until"] = 0.0      # nothing under her any more: up, and down she goes
        elif mode == "anti" and self._free_to_take_off() and self._on_ground():
            self.take_off()             # show her what it does

    # ---- asked for from the menu ----
    def is_flying(self) -> bool:
        return self._air == "hover" or self._nav_state in ("jetpack_start", "jetpack_fly") or self._aloft()

    def _free_to_take_off(self) -> bool:
        return not (self._move_locked or self.is_dragging or self._is_sleeping_anim or self._is_peeking
                    or self._carry_state or self._sit_state is not None or self._is_moving_nav() or self._air)

    def take_off(self) -> bool:
        """Rise from where she stands and stay up there."""
        if not self._free_to_take_off():
            return False
        mid = QPoint(self.x() + self.width() // 2, self.y() + self.height() // 2)
        screen = QApplication.screenAt(mid) or self.screen() or QApplication.primaryScreen()
        geom = screen.availableGeometry()
        up = min(320, int(geom.height() * 0.35))
        self.move_to_focus(self.x(), max(geom.y() + 12, self.y() - up), fly=True, free=True)
        return True

    def request_flight(self, up: bool):
        if up:
            self.request_pose("take_off")
        elif self._move_locked:
            self.show_critique("现在是「禁止移动」，先右键点「恢复移动」才能起飞和降落喵~", duration_ms=4000)
        elif self._nav_state == "jetpack_start" and self._on_ground():
            self._nav_target = (self.x(), self._ground_y())     # not off the ground yet
        else:
            self.land()

    def land(self) -> bool:
        """Fly down to the ground under her."""
        if self._move_locked or not self.is_flying() or self.is_dragging or self._is_sleeping_anim:
            return False
        if self._sit_state is not None or self._is_peeking:
            return self.request_pose("land")        # gets up, or comes out, first
        self._sit_nav = None
        self.move_to_focus(self.x(), self._ground_y(), fly=True, free=True)
        return True
