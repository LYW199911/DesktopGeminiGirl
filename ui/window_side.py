"""Where she holds on when the mouse lets go of her (a window's top or side, an edge of the screen), the tab that
shows it while she is dragged, and the window beside which she is peeking: once it goes, she is found out.
With normal gravity she does not stay up there: behind the edge she slides down to the ground, or to where the window ends."""
from __future__ import annotations

import math
import time
from types import SimpleNamespace
from typing import NamedTuple, Optional

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QImage, QPainter, QTransform
from PyQt6.QtWidgets import QApplication, QWidget

from perception import window_interaction as wi
from ui import screens
from ui.pet_gravity import FALL_G, FEET_Y

LOOK = 0.1              # s; while she is dragged the windows are looked at this often
CHECK = 12              # steps between two looks at the window she peeks out from (besides the hook)
JITTER = 4              # physical px it may move without anything happening
COVERED = 3             # looks in a row with another window over that bit of its side
LIGHT = 175             # from this lightness of the screen on the bar is a deeper grey
WIDE = 10               # px the bar stands out from the edge
SHADE = 10              # px around it for its shadow
COME, GO, PRESS = 0.5, 0.1, 0.36        # s it takes to spring out, to go back, and to be pressed in when she holds on
SHORT = 10              # a bar shorter than this: there is nothing to hold on to
TALL = 301.0            # frame rows from her soles to the top of her head
SINK_MAX, SINK_BRAKE = 1400.0, 6000.0     # px/s, px/s^2: sliding down an edge, and more softly at its end


class Hold(NamedTuple):
    kind: str           # top_perch, peek_win_left, peek_win_right, screen_left, screen_right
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
    soft = blur(tab, 0.75)
    shade = (0.45 if on_light else 0.34) * blur(tab, 4.0) * (1.0 - soft)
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
        room = tab.adjusted(-left, -SHADE, 0 if kind in ("peek_win_left", "screen_right") else SHADE, below)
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
        w, h, flat = self.width(), self.height(), self.kind == "top_perch"
        if self._picture is None:
            k = self.devicePixelRatioF() or 1.0
            self._picture = _tab_picture(*((self.tab.width(), self.tab.height()) if flat else (self.tab.height(), self.tab.width())), k, self._on_light)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        if flat:                                # drawn as if the edge were on the left
            p.setTransform(QTransform(0, -1, 1, 0, 0, h))
            w, h = h, w
        elif self.kind in ("peek_win_left", "screen_right"):
            p.setTransform(QTransform(-1, 0, 0, 1, w, 0))
        p.setOpacity(seen)
        p.drawImage(QRectF(0, h * (1.0 - long) / 2, w * out, h * long), self._picture)


class WindowSideMixin:
    _side = None                # the window she peeks out from, see _hold_side
    _peek_shift = 0             # found out: her window is under her, and her picture this much beside its usual place in it
    _sink_v = _sink_y = 0.0   # sliding down behind the edge
    _bar = None
    _seen_window = (-1.0, None)     # (when, what get_interactable_window found)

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
                                              {**win, **box}, scale_factor=self.scale_factor)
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
            self.enter_peek_mode(at.kind[7:])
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
        self.enter_peek_mode("right" if right else "left", edge_x=math.floor(x) if right else math.ceil(x))
        hwnd = int(at.window.get("hwnd") or 0)
        self._side = SimpleNamespace(hwnd=hwnd, right=right, edge=at.edge, rect=dict(at.window["frame"]), hook=0, tick=0, covered=0)
        if hwnd:
            self._side.hook = wi.watch_window_moves(hwnd, self._look_at_side)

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
        to = self._ground_y(scr.availableGeometry())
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
        self._bubble_follow()
        if self.y() == to:
            self._sink_y, self._sink_v = float(to), 0.0
            self.config_mgr.save({"pet_pos_x": self.x(), "pet_pos_y": self.y()})

    def _look_at_side(self):
        side = self._side
        if side is None or not self._is_peeking:
            return
        rect = None if wi.is_cloaked(side.hwnd) else wi.get_window_frame_rect(side.hwnd)
        if rect is None or any(abs(rect[k] - side.rect[k]) > JITTER for k in ("left", "top")) \
                or any(abs(rect[a] + rect[b] - side.rect[a] - side.rect[b]) > JITTER for a, b in (("left", "width"), ("top", "height"))):
            self._found_out()
            return
        edge = rect["left"] + (rect["width"] if side.right else 0)
        if edge != side.edge:
            side.edge = edge
            self.update()

    def _side_covered(self) -> bool:
        """Another window lies over most of the side where she is."""
        side = self._side
        s = screens.of(self._snap_screen())
        x = side.edge + (-3 if side.right else 3)
        return wi.covered_share(side.hwnd, [(x, s.phys(0, self.y() + self.height() * k)[1]) for k in (0.2, 0.35, 0.5, 0.65, 0.8)]) > 0.5

    def _found_out(self):
        """Her window went away: all of her is to be seen at once, startled, and she comes out."""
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

    def _peek_clip(self, use_rig: bool) -> Optional[QRectF]:
        """What of her window is beside the edge she hides behind; None: all of it."""
        if not self.current_action_key.startswith("peek") or self._peek_shift:
            return None
        if self._side is not None:              # to the very pixel, at every scaling
            s = screens.of(self._snap_screen())
            x = (self._side.edge - round(s.phys(self.x(), 0)[0])) / s.k
            return QRectF(x, 0, self.width() - x, self.height()) if self._side.right else QRectF(0, 0, x, self.height())
        if not use_rig:
            return None
        wide = 15 + 640.0 * self.scale_factor
        return QRectF(self.width() - wide if self._facing_left else 0.0, 0, wide, self.height())

    def _leave_edges(self):
        """She is taken off the screen."""
        self._let_side_go()
        if self._bar is not None:
            self._bar.hide()
            self._bar.deleteLater()
            self._bar = None

    def closeEvent(self, event):
        self._leave_edges()
        super().closeEvent(event)
