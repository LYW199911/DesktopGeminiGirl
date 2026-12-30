"""Where she holds on when the mouse lets go of her (a window's top or side, an edge of the screen), the tab that
shows it while she is dragged, and the window beside which she is peeking: once it goes, she is found out.
At the top of the screen she hangs head down, so that only her ears and her ahoge show (_hang_up).
While the mouse is on the bit of her that shows, she comes out a little more (_step_reach).
With normal gravity she does not stay up there: behind the edge she slides down to the ground, or to where the window ends."""
from __future__ import annotations

import math
import random
import time
from types import SimpleNamespace
from typing import NamedTuple, Optional

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PyQt6.QtGui import QCursor, QImage, QPainter, QTransform
from PyQt6.QtWidgets import QApplication, QWidget

from perception import window_interaction as wi
from ui import screens
from ui.bubble_place import CORNER, EDGE
from ui.ground import ground
from ui.pet_gravity import FALL_G, FEET_Y

LOOK = 0.1              # s; while she is dragged the windows are looked at this often
CHECK = 12              # steps between two looks at the window she peeks out from (besides the hook)
JITTER = 4              # physical px it may move without anything happening
COVERED = 3             # looks in a row with another window over that bit of its side
HOME = 20               # looks (4 s) she still waits for her window to come back, a film in full screen not counted
HOME_NEAR = 60          # px; farther away from it she walks there first
LIGHT = 175             # from this lightness of the screen on the bar is a deeper grey
WIDE = 10               # px the bar stands out from the edge
SHADE = 10              # px around it for its shadow
COME, GO, PRESS = 0.5, 0.1, 0.36        # s it takes to spring out, to go back, and to be pressed in when she holds on
SHORT = 10              # a bar shorter than this: there is nothing to hold on to
TALL = 301.0            # frame rows from her soles to the top of her head
SINK_MAX, SINK_BRAKE = 1400.0, 6000.0     # px/s, px/s^2: sliding down an edge, and more softly at its end


# What shows of her beside an edge, in frame px: (how far out, the middle of her head, its top, how far down): half her
# face, and all of it while the mouse is on her. The drawn frames have only that: the rest of the time they go TUCKED farther in
SHOWN, SHOWN_MORE = (102.0, 44.0, 34.0, 272.0), (138.0, 70.0, 39.0, 319.0)
TUCKED = 36.0
HELD, MORE, OUT = 370.0, 320.0, 212.0       # her middle, frame px behind the window's: peeking, with all of her face, and when she has come out
# Hanging head down from the top of the screen: the frame rows down to which she shows: nothing, ears and ahoge, both eyes too
TIP, TOP_EARS, TOP_EYES = 21.0, 60.0, 150.0
TOP_WIDE = 160.0                # and how broad that is
TOP_NEAR = 6                    # px from the top of the screen to her ahoge, from there on she would hold on
GO_UP = 0.32                    # s until she is gone behind the edge
OUT_OF_SIGHT = 0.18             # s nothing shows of her, before she looks down from there
AWAY = -0.5                     # _reach at which nothing shows of her
LOOK_DOWN = 0.3                 # s she looks before she drops
GLANCES, GLANCE = (25.0, 60.0), 1.8         # s between two looks down of her own, and how long one is
STAYS, GONE = 0.12, 0.3         # s the mouse has to be on her, or away from her, before she does anything
EXTRAS = 0.3                    # how often she waves or shows her tail then
SPRING, SLOW, DAMP = 12.5, 6.0, 0.72        # 1/s, 1/s, -: there after about 0.3 s, and a little beyond it at first
GLIDE, LEAP = 0.3, 14           # s her bubble takes to a new place; px in one step that are no movement of hers
BACK_IN = 0.4                   # s after the click; from then on she is in the air (HagemiRig._peek_pose)


class Hold(NamedTuple):
    kind: str           # top_perch, peek_win_left, peek_win_right, screen_left, screen_right, screen_top
    bar: QRect          # where the bar is, in Qt's coordinates
    x: int = 0          # where she goes (top_perch)
    y: int = 0
    edge: float = 0.0   # the window's side, physical px
    window: Optional[dict] = None


def _tab_picture(long: int, deep: int, k: float, on_light: bool = False) -> QImage:
    """The tab in frosted grey with its shadow, SHADE px around it but not beyond the edge, which is on the left. k: physical px per px.
    on_light: a deeper grey, to be seen on something light."""
    import numpy as np
    fine, h, w = 3, round((long + 2 * SHADE) * k), round((deep + SHADE) * k)

    def smooth(u):
        u = np.clip(u, 0.0, 1.0)
        return u * u * (3.0 - 2.0 * u)

    def blur(a, r):
        """Mirrored at the edge, so that nothing fades there."""
        a = np.hstack([a[:, ::-1], a])
        g = [np.exp(-((np.arange(n)[:, None] - np.arange(n)) / (r * k)) ** 2 / 2) for n in a.shape]
        return (g[0] / g[0].sum(1, keepdims=True) @ a @ (g[1] / g[1].sum(1, keepdims=True)).T)[:, w:]
    y = (np.arange(h * fine) + 0.5) / fine / k - SHADE
    ends = [np.clip(e / min(24.0, long / 3), 0.0, 1.0) for e in (y, long - y)]
    out = deep * np.prod([(1.0 - (1.0 - e) ** 2.6) * smooth(e / 0.35) for e in ends], axis=0)     # how far it stands out: up steeply, round at the top
    x = (np.arange(w * fine) + 0.5) / fine / k
    tab = np.clip((out[:, None] - x) * fine * k + 0.5, 0.0, 1.0).reshape(h, fine, w, fine).mean((1, 3))
    soft = blur(tab, 0.55)
    shade = (0.31 if on_light else 0.24) * blur(tab, 3.2) * (1.0 - soft)
    down = np.clip(((np.arange(h) + 0.5) / k - SHADE) / long, 0.0, 1.0)[:, None]
    across = np.clip((np.arange(w) + 0.5) / k / deep, 0.0, 1.0)
    grain = np.random.default_rng(3).normal(0.0, 2.2, (h, w))
    body = soft * (0.84 - 0.12 * across)
    rgba = np.empty((h, w, 4))
    for i, (light, less, dark) in enumerate(((210, 12, 24), (211, 12, 24), (222, 9, 40))):
        light -= 50 if on_light else 0
        rgba[..., i] = (light - less * down - less / 2 * across + grain) * body + dark * shade * (1.0 - body)
    rgba[..., 3] = 255.0 * (body + shade * (1.0 - body))
    data = np.clip(rgba + 0.5, 0, 255).astype(np.uint8)
    data[..., :3] = np.minimum(data[..., :3], data[..., 3:])
    return QImage(data.tobytes(), w, h, 4 * w, QImage.Format.Format_RGBA8888_Premultiplied).copy()


def _grab(scr, box: QRect) -> QImage:
    at = box.topLeft() - scr.geometry().topLeft()
    return scr.grabWindow(0, at.x(), at.y(), box.width(), box.height()).toImage()


class SnapBar(QWidget):
    """A frosted tab like the handle of a side bar: its long side on the edge, the short one towards her. It springs out
    of the edge, and is pressed into it when she holds on; in between it is only moved, not drawn again.
    Only to be seen: no focus, no clicks, not in the taskbar."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.kind, self.tab = "", QRect()       # (its window is larger, for the shadow)
        self.on = False                         # she would hold on; False: gone, or just going
        self.pressed = False                    # going because she has taken hold
        self._since, self._picture = -9.0, None     # (when it came or began to go)
        self._on_light = False

    def come(self, kind: str, tab: QRect, pet: Optional[QWidget] = None):
        if kind != self.kind or tab.size() != self.tab.size():
            self._picture = None
            self.update()
        if not self.on or kind != self.kind:
            self._since = time.perf_counter()
            if not self.isVisible():            # (once, before it covers that itself)
                light = self._behind(tab, pet) > LIGHT
                if light != self._on_light:
                    self._on_light, self._picture = light, None
        self.on, self.pressed, self.kind, self.tab = True, False, kind, QRect(tab)
        left, below = (0 if kind in ("peek_win_right", "screen_left") else SHADE), (0 if kind == "top_perch" else SHADE)
        room = tab.adjusted(-left, 0 if kind == "screen_top" else -SHADE, 0 if kind in ("peek_win_left", "screen_right") else SHADE, below)
        if self.geometry() != room:
            self.setGeometry(room)
        if not self.isVisible():
            self.show()
            self.raise_()                       # (in front of her: her body is right there)

    @staticmethod
    def _behind(tab: QRect, pet: Optional[QWidget] = None) -> float:
        """How light the screen is there, 0..255, looking past the pet: her hair often lies over it already."""
        scr = QApplication.screenAt(tab.center())
        if scr is None:
            return 0.0
        img = _grab(scr, tab)
        if img.isNull():
            return 0.0
        her = QImage(tab.size(), QImage.Format.Format_ARGB32_Premultiplied)
        her.fill(0)
        if pet is not None:
            pet.render(her, pet.pos() - tab.topLeft(), flags=QWidget.RenderFlag.DrawChildren)
        across, down = (24, 2) if tab.width() > tab.height() else (2, 24)
        free, seen = [], []
        for i in range(across):
            for j in range(down):
                x, y = (i + 0.5) / across, (j + 0.5) / down
                light = img.pixelColor(int(x * img.width()), int(y * img.height())).lightness()
                seen.append(light)
                if her.pixelColor(int(x * her.width()), int(y * her.height())).alpha() == 0:
                    free.append(light)
        seen = sorted(free or seen)
        return float(seen[len(seen) // 2])

    def go(self):
        if self.on:
            self.on, self._since = False, time.perf_counter()

    def step(self):
        t = time.perf_counter() - self._since
        if self.isVisible() and (not self.on or t < COME + 0.1):
            if not self.on and t >= (PRESS if self.pressed else GO):
                self.hide()
            self.update()

    def _now(self):
        """(how far it stands out, how long it is, how much of it can be seen), each 1 at rest."""
        t = max(0.0, time.perf_counter() - self._since)
        if self.on:
            k = 1.0 - math.exp(-9.0 * t) * math.cos(15.0 * t) if t < COME else 1.0
            return k, min(1.04, 0.35 + 0.65 * k), 1.0
        if self.pressed:
            return 1.0 - 0.5 * math.sin(math.pi * min(1.0, t / 0.2)), 1.0, min(1.0, max(0.0, (PRESS - t) / 0.2))
        k = max(0.0, 1.0 - t / GO)
        return k, 0.7 + 0.3 * k, k

    def paintEvent(self, _event):
        out, long, seen = self._now()
        if out <= 0.0 or seen <= 0.0:
            return
        w, h, flat = self.width(), self.height(), self.kind in ("top_perch", "screen_top")
        if self._picture is None:
            k = self.devicePixelRatioF() or 1.0
            self._picture = _tab_picture(*((self.tab.width(), self.tab.height()) if flat else (self.tab.height(), self.tab.width())), k, self._on_light)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if flat:                                # drawn as if the edge were on the left
            p.setTransform(QTransform(0, -1, 1, 0, 0, h) if self.kind == "top_perch" else QTransform(0, 1, 1, 0, 0, 0))
            w, h = h, w
        elif self.kind in ("peek_win_left", "screen_right"):
            p.setTransform(QTransform(-1, 0, 0, 1, w, 0))
        p.setOpacity(seen)
        p.drawImage(QRectF(0, h * (1.0 - long) / 2, w * out, h * long), self._picture)


class WindowSideMixin:
    _side = None                # the window she peeks out from, see _hold_side
    _home = None                # the window she was beside when it went full screen or under a film, see _step_home
    _peek_shift = 0             # found out: her window is under her, and her picture this much beside its usual place in it
    _sink_v = _sink_y = 0.0   # sliding down behind the edge
    _bar = None
    _clicked_out = None         # a click made her come out: (when, what she did before, ms she would have stayed)
    _riding = False
    _anchor_was = None          # where her bubble was fastened at the last step, see _ride_bubble
    _ride_at = None             # where that put the bubble
    _place, _glide = (0, 0), (0.0, 0.0, 0.0)    # its place there; (px it is beside that still, since when)
    _seen_window = (-1.0, None)     # (when, what get_interactable_window found)
    _top = None                 # she hangs from the top of the screen, see _hang_up
    _reach, _reach_v = 0.0, 0.0     # how far she comes out for the mouse, 0..1 (a little beyond, too), and its speed
    _curious = False            # the mouse is on her
    _extra_was = None           # what she did for it the last time, see _some_extra
    _mouse_since, _reach_at, _perked = None, 0.0, -99.0     # when it came or went; the last step; the last twitch of her ears

    # ---- where she would hold on ----
    def _snap_screen(self):
        return self.screen() or QApplication.primaryScreen()

    def _window_to_hold(self, fresh: bool):
        if not (self.config_mgr.get("dev_desktop_agent_enabled", False) and self.config_mgr.get("window_interaction_enabled", False)):
            return None
        now = time.perf_counter()
        if fresh or not 0.0 <= now - self._seen_window[0] < LOOK:
            found = None
            try:
                found = wi.get_interactable_window(self._snap_screen().availableGeometry())
                if found:
                    found = {**found, "frame": wi.get_window_frame_rect(found["hwnd"]) or found["rect"]}
            except Exception as e:
                print(f"[DynamicPet] No window to hold on to: {e}", flush=True)
            self._seen_window = now, found
        return self._seen_window[1]

    def _hold_here(self, fresh: bool = False) -> Optional[Hold]:
        """What she would hold on to if she were let go now, or None: she stands or falls. The bar and the release both ask here."""
        scr = self._snap_screen()
        if scr is None:
            return None
        geom, win = scr.availableGeometry(), self._window_to_hold(fresh)
        pad = int(round(200 * self.scale_factor))       # (empty at each side of her)
        tall = round(TALL * self.scale_factor)
        head = self.y() + round(self._soles()) - tall
        if win:
            frame = screens.window_box(win["frame"], scr)
            box = {k: dict(zip(("left", "top", "width", "height"), map(round, b)))
                   for k, b in (("rect", screens.window_box(win["rect"], scr)), ("frame", frame))}
            snap = wi.find_window_snap_target(self.x(), self.y(), self.width(), self.height(), *geom.getRect(),
                                              {**win, **box}, scale_factor=self.scale_factor, feet=self._soles())
            l, t, w, h = box["frame"].values()
            if snap and snap[0] == "top_perch":
                broad = round(240 * self.scale_factor)
                bar = QRect(self.x() + (self.width() - broad) // 2, t - WIDE, broad, WIDE).intersected(QRect(l, t - WIDE, w, WIDE))
                return Hold("top_perch", bar, snap[1], snap[2], window=win)
            if snap and self.actions.get("peek") and getattr(self, "_picture", None) is None:   # (a picture has no hands)
                right = snap[0] == "peek_win_right"
                x = math.floor(frame[0] + frame[2]) if right else math.ceil(frame[0]) - WIDE
                bar = QRect(x, head, WIDE, tall).intersected(QRect(x, t, WIDE, h)).intersected(geom)
                if bar.height() >= SHORT:
                    return Hold(snap[0], bar, window=win, edge=win["frame"]["left"] + (win["frame"]["width"] if right else 0))
        if self.actions.get("peek"):
            if self.x() + pad <= geom.x() + 4 and self._can_hide("left"):
                return Hold("screen_left", QRect(geom.x(), head, WIDE, tall).intersected(geom))
            if self.x() + self.width() - pad >= geom.x() + geom.width() - 4 and self._can_hide("right"):
                return Hold("screen_right", QRect(geom.x() + geom.width() - WIDE, head, WIDE, tall).intersected(geom))
            if self.y() + 15 + TIP * self.scale_factor <= geom.y() + TOP_NEAR and self._thrown() == (0.0, 0.0) and self._can_hide("top"):
                broad = round(240 * self.scale_factor)
                return Hold("screen_top", QRect(self.x() + (self.width() - broad) // 2, geom.y(), broad, WIDE).intersected(geom))
        return None

    def _take_hold(self, at: Hold):
        if self._bar is not None:
            self._bar.pressed = True
        if at.kind == "top_perch":
            self.move(at.x, at.y)
            self._air = None
            self._perched_hwnd = int(at.window.get("hwnd") or 0)
            self._perched_win_offset = self._perch_offset(at.window["rect"])
            self.set_action("idle")
        elif at.kind.startswith("screen"):
            self.enter_peek_mode(at.kind[7:], duration_ms=None)
        else:
            self._hold_side(at)

    # ---- the bar ----
    def _show_bar(self):
        """At each step, and each time the mouse carries her on."""
        at = self._hold_here() if self.is_dragging and self._moved_while_pressed and not self._is_sleeping_anim else None
        if at is not None:
            if self._bar is None:
                self._bar = SnapBar()
            self._bar.come(at.kind, at.bar, self)
        elif self._bar is not None:
            self._bar.go()

    # ---- beside a window ----
    def _hold_side(self, at: Hold):
        right = at.kind == "peek_win_right"
        x = screens.of(self._snap_screen()).logical(at.edge, 0)[0]
        # (whole px, so that the picture reaches at least up to the side; _peek_clip cuts off the rest)
        self.enter_peek_mode("right" if right else "left", duration_ms=None, edge_x=math.floor(x) if right else math.ceil(x))
        hwnd = int(at.window.get("hwnd") or 0)
        self._side = SimpleNamespace(hwnd=hwnd, right=right, edge=at.edge, rect=dict(at.window["frame"]), hook=0, tick=0, covered=0)
        if hwnd:
            self._side.hook = wi.watch_window_moves(hwnd, self._look_at_side)
        self._bubble_to_edge()                          # (not over that window)

    def _let_side_go(self):
        side, self._side = self._side, None
        if side is not None and side.hook:
            wi.unwatch_window_moves(side.hook)

    def _step_side(self):
        side = self._side
        if side is not None and not self._is_peeking:       # dragged away, asleep, brought to another screen...
            self._let_side_go()
        elif side is not None and side.hwnd:
            side.tick += 1
            if side.tick % CHECK == 0:
                self._look_at_side()
                if self._side is not None and side.tick % (2 * CHECK) == 0:
                    side.covered = side.covered + 1 if self._side_covered() else 0
                    if side.covered >= COVERED:
                        self._found_out()
        if self._home is not None:
            self._step_home()
        self._step_reach()
        if self.is_dragging or self._bar is not None:
            self._show_bar()
            if self._bar is not None:
                self._bar.step()

    def _sink(self, dt: float):
        """Behind an edge, with normal gravity: down to the ground or to the window's lower edge; up to it, if she is below."""
        if self.gravity_mode() == "anti" or self.current_action_key == "peek_exit":
            self._sink_v = 0.0
            return
        scr, side = self._snap_screen(), self._side
        g = scr.availableGeometry()
        low, high = self._ground_y(g), int(round(g.y() + g.height() - 15 - FEET_Y * self.scale_factor))
        to = min(low, max(high, self.y()))              # (the ground goes down for a film: here she stays as she is)
        if side is not None:
            end = screens.of(scr).logical(0, side.rect["top"] + side.rect["height"])[1]
            to = min(to, int(round(end - 15 - FEET_Y * self.scale_factor)))
        if to == self.y():
            self._sink_v = 0.0
            return
        if abs(self._sink_y - self.y()) >= 1.0:        # just let go here
            self._sink_y, self._sink_v = float(self.y()), 0.0
        rest = to - self._sink_y
        if rest > 0.0:
            self._sink_v = min(self._sink_v + FALL_G * dt, SINK_MAX, 60.0 + math.sqrt(2 * SINK_BRAKE * rest))
            self._sink_y = min(float(to), self._sink_y + self._sink_v * dt)
        else:                                           # (a jump that ends right there)
            self._sink_y = to + max(0.0, math.sqrt(-rest) - math.sqrt(FALL_G / 2) * dt) ** 2
        self.move(self.x(), int(round(self._sink_y)))
        if self.y() == to:
            self._sink_y, self._sink_v = float(to), 0.0
            self.config_mgr.save({"pet_pos_x": self.x(), "pet_pos_y": self.y()})

    def _look_at_side(self):
        side = self._side
        if side is None or not self._is_peeking:
            return
        rect = None if wi.is_cloaked(side.hwnd) else wi.get_window_frame_rect(side.hwnd)
        if rect is None or not self._same_place(rect, side.rect):
            self._found_out()
            return
        edge = rect["left"] + (rect["width"] if side.right else 0)
        if edge != side.edge:
            side.edge = edge
            self.update()

    def _side_covered(self, side=None, y=None) -> bool:
        """Another window lies over most of the side where she is."""
        side, y = side or self._side, self.y() if y is None else y
        s = screens.of(self._snap_screen())
        x = side.edge + (-3 if side.right else 3)
        return wi.covered_share(side.hwnd, [(x, s.phys(0, y + self.height() * k)[1]) for k in (0.2, 0.35, 0.5, 0.65, 0.8)]) > 0.5

    def _step_home(self):
        """Her window went full screen, or a film lay over it: when it is back where it was, she goes back to its side.
        Not if she was carried off meanwhile, nor if the window stays away for longer than the film."""
        home = self._home
        if self._is_peeking and self.current_action_key != "peek_exit" or self.is_dragging and self._moved_while_pressed:
            self._home = None
            return
        home.tick += 1
        if home.tick % CHECK:
            return
        free = not (self.is_dragging or self._is_peeking or self._air or self._nav_state or self._carry_state or self._perched_hwnd
                    or self._sit_state is not None or self._is_sleeping_anim or self._action_queue) and self.current_action_key == "idle"
        if not (home.walks and self._nav_state) and not ground.film(self._here(screens.now()).key):
            home.left -= 1
        rect = None if not free or wi.is_cloaked(home.side.hwnd) else wi.get_window_frame_rect(home.side.hwnd)
        if rect is not None and self._same_place(rect, home.side.rect) and not self._side_covered(home.side, home.y):
            if abs(self.x() - home.x) <= HOME_NEAR or home.walks:
                self._home = None
                if abs(self.x() - home.x) <= 3 * HOME_NEAR:         # (else something is in her way)
                    edge = rect["left"] + (rect["width"] if home.side.right else 0)
                    self._hold_side(Hold("peek_win_right" if home.side.right else "peek_win_left", QRect(), edge=edge,
                                         window={"hwnd": home.side.hwnd, "frame": rect}))
                return
            home.walks = True
            self.move_to_focus(home.x, self.y())
        elif home.left <= 0:
            self._home = None

    @staticmethod
    def _same_place(a: dict, b: dict) -> bool:
        return all(abs(a[k] - b[k]) <= JITTER for k in ("left", "top")) \
            and all(abs(a[k] + a[n] - b[k] - b[n]) <= JITTER for k, n in (("left", "width"), ("top", "height")))

    def _found_out(self):
        """Her window went away: all of her is to be seen at once, startled, and she comes out."""
        side = self._side
        if side is not None and self._is_peeking and self.current_action_key != "peek_exit":
            out = round(OUT * self.scale_factor)
            self._home = SimpleNamespace(side=side, x=self._beside_edge() + (-out if side.right else out), y=self.y(), tick=0, left=HOME, walks=False)
        self._let_side_go()
        if not self._is_peeking:
            return
        off = int(round(self._body_off()))
        self._keep_picture()
        self._peek_shift = -off
        self.move(self.x() + off, self.y())     # (the picture stays where it is, its other half needs room)
        self._rig_last_pos = None
        self.__dict__.pop("_rig_x_hist", None)
        if self._rig is not None:
            self._rig.set_expression("surprised", 1.6)
            self._rig.peek_caught = True        # startled, and out in a hurry (see HagemiRig._peek_pose)
        if self.current_action_key != "peek_exit":
            self._exit_peek_mode()
        self.update()

    def _shift_now(self) -> int:
        return self._peek_shift if self.current_action_key.startswith("peek") else 0

    # ---- the mouse on her ----
    def _tucked(self) -> float:
        """px: the drawn frames beside an edge, farther behind it than they are drawn."""
        if not self._is_peeking or not self.current_action_key.startswith("peek") or self._rig_active():
            return 0.0
        return (1.0 - self._reach) * TUCKED * self.scale_factor * (-1.0 if self._facing_left else 1.0)

    def _shown(self, out: float) -> QRect:
        """The bit of her that shows, on the screen, when she is `out` far (see _reach)."""
        s = self.scale_factor
        if self._top is not None:
            wide = TOP_WIDE * s
            return QRect(round(self.x() + (self.width() - wide) / 2), self.y(), round(wide), round((TOP_EARS - TIP + (TOP_EYES - TOP_EARS) * out) * s))
        wide, _, top, low = (a + (b - a) * out for a, b in zip(SHOWN, SHOWN_MORE))
        edge = self.x() + self._edge_in_widget()
        return QRect(round(edge if self._facing_left else edge - wide * s), round(self.y() + 14 + top * s), round(wide * s), round((low - top) * s))

    def _mouse_on_her(self) -> bool:
        window, cur = self.windowHandle(), QCursor.pos()
        if window is not None and window.flags() & Qt.WindowType.WindowTransparentForInput:
            return False
        if self._curious:                       # all the place she takes when she is out: so she does not go to and fro
            return self._shown(1.0).united(self._shown(0.0)).adjusted(-6, -6, 6, 6).contains(cur)
        return self._shown(0.0).contains(cur) and not (self.bubble.isVisible() and self.bubble.geometry().contains(cur))

    def _step_reach(self):
        """She comes out a little more while the mouse is on her, and goes back when it has left. Asked at her own steps only."""
        now = time.perf_counter()
        dt, self._reach_at = max(0.0, min(0.05, now - self._reach_at)), now
        if not self._is_peeking:
            self._reach = self._reach_v = 0.0
            self._curious, self._mouse_since, self._top = False, None, None
            return
        top, key, to, fast = self._top, self.current_action_key, None, SPRING
        if top is not None:
            self._step_top(now)
            if self._top is None:
                return
        if key == "peek" or top is not None and top.phase == "hang":
            if not self.is_dragging and QApplication.activePopupWidget() is None:       # (held, or with her menu open, she stays as she is)
                on = self._mouse_on_her()
                if on == self._curious:
                    self._mouse_since = None
                elif self._mouse_since is None:
                    self._mouse_since = now
                elif now - self._mouse_since >= (STAYS if on else GONE):
                    self._curious, self._mouse_since = on, None
                    if top is None and self._rig_active():
                        self._rig.peek_extra(self._some_extra() if on else None)
                    if on and top is not None and self._rig_active() and now - self._perked > 4.0:
                        self._perked = now
                        self._rig.perk_up()
            to = 1.0 if self._curious else 0.0
            if self._curious and self._rig is not None:
                self._rig.peek_notice()
            if top is not None and not self._curious:       # now and then she looks by herself
                if now >= top.look + GLANCE:
                    top.look = now + random.uniform(*GLANCES)
                elif now >= top.look:
                    to = 1.0
                if now >= top.look or top.slow:
                    fast = SLOW
                top.slow = fast == SLOW and (to > 0.0 or self._reach > 0.02)
            elif top is not None:
                top.look, top.slow = max(top.look, now + GLANCES[0]), False
        else:
            self._curious, self._mouse_since = False, None
            if top is not None and top.phase in ("up", "away"):      # (turned round only once she is out of sight)
                self._reach, self._reach_v = AWAY, 0.0
            elif top is not None:                           # a look, and up behind the edge
                to, fast = (1.0, SPRING) if now - top.since < LOOK_DOWN else (-0.7, 26.0)
            elif not self._rig_active():
                to = 1.0
        if to is not None and (self._reach != to or self._reach_v):
            n = max(1, math.ceil(dt * 120.0))
            for _ in range(n):
                self._reach_v += (fast * fast * (to - self._reach) - 2.0 * DAMP * fast * self._reach_v) * dt / n
                self._reach += self._reach_v * dt / n
            if abs(to - self._reach) < 0.004 and abs(self._reach_v) < 0.05:
                self._reach, self._reach_v = to, 0.0
        if self._rig is not None:
            self._rig.peek_out = self._reach if top is None else 0.0

    def _some_extra(self):
        """Mostly she only looks; now and then she waves, or shows her tail, never the same as the last time."""
        name = random.choice([n for n in ("wave", "tail") if n != self._extra_was]) if random.random() < EXTRAS else None
        self._extra_was = name or self._extra_was
        return name

    def _reaching(self) -> bool:
        return self._reach_v != 0.0 or self._top is not None and self._top.phase != "hang"

    # ---- hanging from the top of the screen ----
    def _hanging(self) -> bool:
        return self._top is not None and self._is_peeking

    def _head_down(self) -> bool:
        return self._hanging() and self._top.phase in ("hang", "out")

    def _bubble_only(self) -> str:
        return "below" if self._head_down() or self._hanging() and self._top.phase in ("up", "away") else ""

    def _hang_up(self):
        """She slips up behind the top of the screen, and her ears come out there head down. Her window stays just below the
        edge, whose end is the end of the window: nothing has to be cut off, and there is always something to take hold of."""
        now, y = time.perf_counter(), self._snap_screen().availableGeometry().y()
        self.set_action("idle")
        self.target_tilt = 0.0
        self._top = SimpleNamespace(phase="up", since=now, y=float(self.y() - y), lift=float(self.y() - y), leave=False,
                                    look=now + random.uniform(*GLANCES), slow=False)
        self._perched_hwnd = 0
        self._is_peeking = True
        self._peek_timer.stop()
        self._rig_last_pos = None               # (no wind in her hair from this)
        self.move(self.x(), y)
        self._reach, self._reach_v = AWAY, 0.0
        self._bubble_to_edge()

    def _come_down(self):
        top = self._top
        top.leave = True
        if top.phase == "hang":
            top.phase, top.since = "out", time.perf_counter()

    def _step_top(self, now: float):
        top, gone = self._top, -self._soles() - 2.0
        y = self._snap_screen().availableGeometry().y()
        if self.y() != y and not self.is_dragging:
            self.move(self.x(), y)
        u = now - top.since
        if top.phase == "up":
            k = min(1.0, u / GO_UP)
            top.lift = top.y + (min(top.y, gone) - top.y) * k * k
            if k >= 1.0:
                top.phase, top.since = "away", now
        elif top.phase == "away" and u >= OUT_OF_SIGHT:
            top.phase, top.since = "out" if top.leave else "hang", now
        elif top.phase == "out" and u >= LOOK_DOWN and self._reach <= -0.42:
            top.phase, top.since, top.lift = "drop", now, gone
            self.set_action("dangling")
            self._bubble_to_edge()
        elif top.phase == "drop":
            normal = self.gravity_mode() == "normal"
            k = min(1.0, u / 0.4)
            top.lift = gone + 0.5 * FALL_G * u * u if normal else gone * (1.0 - k * k * (3.0 - 2.0 * k))
            if top.lift >= -0.01 and not self.is_dragging:
                self._top, self._is_peeking = None, False
                if normal:
                    self._start_fall(0.0, FALL_G * u)
                elif not self._flush_action_queue():
                    self.set_action("idle")
            top.lift = min(0.0, top.lift)

    def _top_transform(self) -> QTransform:
        """From her upright picture to how she is seen at the top of the screen."""
        if not self._hanging():
            return QTransform()
        if not self._head_down():
            return QTransform.fromTranslate(0.0, self._top.lift)
        rows = TOP_EARS + (TOP_EYES - TOP_EARS) * self._reach
        return QTransform(-1.0, 0.0, 0.0, -1.0, float(self.width()), 15.0 + rows * self.scale_factor)

    def _taken_down(self, way: float):
        """The mouse carries her off: held by the same bit of her she swings round until she is upright."""
        hold = self._top_transform().inverted()[0].map(QPointF(self._drag_pos))
        if self._top.phase in ("hang", "out"):
            self.tilt_angle, self._tilt_v = -180.0 if way > 0 else 180.0, 0.0
            self._held_k = 1.0
        self._drag_pos, self._top = hold.toPoint(), None
        self._rig_last_pos = None

    def _peek_clip(self, use_rig: bool) -> Optional[QRectF]:
        """What of her window is beside the edge she hides behind; None: all of it."""
        if not self.current_action_key.startswith("peek") or self._peek_shift:
            return None
        if self._side is not None:              # to the very pixel, at every scaling
            s = screens.of(self._snap_screen())
            x = (self._side.edge - round(s.phys(self.x(), 0)[0])) / s.k
            return QRectF(x, 0, self.width() - x, self.height()) if self._side.right else QRectF(0, 0, x, self.height())
        if not use_rig and not self._tucked():
            return None
        wide = 15 + 640.0 * self.scale_factor
        return QRectF(self.width() - wide if self._facing_left else 0.0, 0, wide, self.height())

    # ---- where she is to be seen beside the edge ----
    def _edge_in_widget(self) -> float:
        """x of the edge she hides behind. She shows on its right if she faces left, else on its left."""
        if self._side is not None:
            s = screens.of(self._snap_screen())
            return (self._side.edge - round(s.phys(self.x(), 0)[0])) / s.k
        return self._shift_now() + (15 if self._facing_left else self.width() - 15)

    def _beside_edge(self) -> int:
        """x of her window when she hides behind that edge."""
        if self._side is not None:
            x = screens.of(self._snap_screen()).logical(self._side.edge, 0)[0]
            edge = math.floor(x) if self._side.right else math.ceil(x)
        else:
            g = self._snap_screen().availableGeometry()
            edge = g.x() if self._facing_left else g.x() + g.width()
        return edge - 15 if self._facing_left else edge - self.width() + 15

    def _peek_anchor(self, head: QPoint, body: QRect):
        """_bubble_anchor beside an edge: the bit of her that shows. The same while she goes in, tucks in and looks out
        again, so that her bubble keeps still; coming out it goes over to head and body as she stands."""
        s, way = self.scale_factor, 1 if self._facing_left else -1
        rig, r = self._rig_active(), self._reach
        wide, mid, top, low = (a + (b - a) * r for a, b in zip(SHOWN, SHOWN_MORE))
        edge = self.x() + self._edge_in_widget()
        a = [edge + way * mid * s, self.y() + 14 + top * s, edge if way > 0 else edge - wide * s, self.y() + 14 + top * s, wide * s, (low - top) * s]
        if self.current_action_key == "peek_exit":
            if rig:
                out = abs(self._rig.pose["dx"]) * (301.0 / (1120.0 - 34.0))
                held = HELD + (MORE - HELD) * r
                u = (held - out) / (held - OUT)
            else:
                u = self.current_frame / max(1, self.actions["peek_exit"]["count"] - 1)
            u = max(0.0, min(1.0, u))
            off = self._shift_now() - way * OUT * s
            b = [head.x() + off, head.y(), body.x() + off, body.y(), body.width(), body.height()]
            a = [p + (q - p) * u for p, q in zip(a, b)]
        a = [round(v) for v in a]
        return QPoint(*a[:2]), QRect(*a[2:])

    def _face_at(self):
        """In her window: where hearts come from."""
        if self._head_down():
            shown = self._bubble_anchor()[1]
            return self.width() / 2.0, shown.height() + 10
        if not self.current_action_key.startswith("peek"):
            return self.width() / 2.0, self.height() / 3.0
        head = self._bubble_anchor()[0]
        return head.x() - self.x(), head.y() - self.y() + 70 * self.scale_factor

    def _mic_x(self) -> float:
        """How wide draw_listening_mic is to take her window for: the sign goes beside her head."""
        if not self.current_action_key.startswith("peek") and not self._head_down():
            return self.width()
        body = self._bubble_anchor()[1]
        return 28 + (body.x() + body.width() + 14 if self._facing_left or self._head_down() else body.x() - 14) - self.x()

    def _dialog_from(self) -> QPoint:
        """What the box for words to her takes for the corner of her window."""
        if not self.current_action_key.startswith("peek") or self._facing_left:
            return self.pos()
        return QPoint(self._bubble_anchor()[1].x() - int(self.width() * 0.32), self.y())

    # ---- her bubble goes along ----
    def _bubble_area(self, screen, bw: int) -> QRect:
        """Not over the window she hides behind, if there is room beside it."""
        g = super()._bubble_area(screen, bw)
        if self._side is None or not self.current_action_key.startswith("peek"):
            return g
        edge, need = round(self.x() + self._edge_in_widget()), bw + 2 * EDGE
        if self._side.right:
            left = max(g.x(), min(edge, g.x() + g.width() - need))
            return QRect(left, g.y(), g.x() + g.width() - left, g.height())
        return QRect(g.x(), g.y(), min(g.width(), max(edge - g.x(), need)), g.height())

    def _fastened(self):
        """The point of her the bubble hangs on, for the side it is on."""
        head, b = self._bubble_anchor()
        return {"left": (b.x(), b.y()), "right": (b.x() + b.width(), b.y()), "below": (head.x(), b.y() + b.height())}.get(
            getattr(self, "_bubble_side", ""), (head.x(), head.y()))

    def _bubble_to_edge(self):
        """She has just gone to an edge: her bubble finds its place there and glides over."""
        b = self.bubble
        if b.isVisible() and not b.moved_by_hand:
            was = b.pos()
            x, y = self._place = self._calc_bubble_pos(b.width(), b.height())
            self._anchor_was, self._ride_at = self._fastened(), was
            self._glide = was.x() - x, was.y() - y, time.perf_counter()

    def _ride_bubble(self):
        """At each step: beside an edge, in a fall and on moving ground the bubble goes along just as she does, without looking for a new place."""
        b = self.bubble
        if not b.isVisible() or b.moved_by_hand:
            self._anchor_was = None
            return
        at, was, self._anchor_was = self._fastened(), self._anchor_was, self._fastened()
        riding = self.current_action_key.startswith("peek") or self._hanging() or self._air == "fall" or self._on_lift
        go, self._riding = riding or self._riding, riding       # (and the last bit)
        if self._ride_at != b.pos():
            self._glide, self._place = (0.0, 0.0, 0.0), (b.x(), b.y())      # a new line, or something else has moved it
        gx, gy, since = self._glide
        if was is None or self.is_dragging or not (go or since):
            self._ride_at = b.pos()
            return
        now = time.perf_counter()
        dx, dy = at[0] - was[0], at[1] - was[1]
        x, y = self._place[0] + dx, self._place[1] + dy
        if abs(dx) > LEAP:                                      # (that was no step of hers)
            gx, gy, since = b.x() - x, b.y() - y, now
        g = self._bubble_area(self._snap_screen(), b.width())
        x = max(g.x() + EDGE, min(x, g.x() + g.width() - EDGE - b.width()))
        y = max(g.y() + EDGE, min(y, g.y() + g.height() - EDGE - b.height()))
        side = getattr(self, "_bubble_side", "")
        if side in ("above", "below"):
            b.set_tail(side, max(CORNER, min(b.width() - CORNER, round(at[0] - x))))
        u = min(1.0, max(0.0, (now - since) / GLIDE)) if since else 1.0
        k = 1.0 - u * u * (3.0 - 2.0 * u)
        self._place, self._glide = (x, y), (gx, gy, since) if k > 0.0 else (0.0, 0.0, 0.0)
        b.move(round(x + gx * k), round(y + gy * k))
        self._ride_at = b.pos()

    def _bubble_look(self):
        if not self._riding or self.current_action_key == "peek" and self._sink_v == 0.0 or self._head_down() and self._top.phase == "hang":
            super()._bubble_look()

    # ---- a double click ----
    def _click_out(self):
        self._clicked_out = time.perf_counter(), self.current_action_key, self._peek_timer.remainingTime()
        self._exit_peek_mode()

    def _back_in(self) -> bool:
        """It was the first half of a double click, and she has not jumped out yet: she stays."""
        was, self._clicked_out = self._clicked_out, None
        if was is not None and self._head_down() and self._top.phase == "out" and self._reach > 0.0:
            self._top.phase, self._top.leave = "hang", False
            return True
        if was is None or self.current_action_key != "peek_exit" or not self._is_peeking or self._peek_shift \
                or time.perf_counter() - was[0] > BACK_IN:
            return False
        near = abs(self._body_off()) < 285 * self.scale_factor      # (only just on her way in)
        self.set_action("peek_enter" if was[1] == "peek_enter" and near and self._rig_active() else "peek")
        if was[2] >= 0:                         # (else there is no end to it)
            self._peek_timer.start(max(10000, was[2]))
        return True

    def _leave_edges(self):
        """She is taken off the screen."""
        self._let_side_go()
        self._top = None
        if self._bar is not None:
            self._bar.hide()
            self._bar.deleteLater()
            self._bar = None

    def closeEvent(self, event):
        self._leave_edges()
        super().closeEvent(event)
