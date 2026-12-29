"""Where she holds on when the mouse lets go of her (a window's top or side, an edge of the screen), the glowing bar that
shows it while she is dragged, and the window beside which she is peeking: once it goes, she is found out."""
from __future__ import annotations

import math
import time
from types import SimpleNamespace
from typing import NamedTuple, Optional

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter
from PyQt6.QtWidgets import QApplication, QWidget

from perception import window_interaction as wi
from ui import screens

LOOK = 0.1              # s; while she is dragged the windows are looked at this often
CHECK = 12              # steps between two looks at the window she peeks out from (besides the hook)
JITTER = 4              # physical px it may move without anything happening
COVERED = 3             # looks in a row with another window over that bit of its side
WIDE = 18               # of the bar's window; the bar itself is a third of it


class Hold(NamedTuple):
    kind: str           # top_perch, peek_win_left, peek_win_right, screen_left, screen_right
    bar: QRect          # where the bar is, in Qt's coordinates
    x: int = 0          # where she goes (top_perch)
    y: int = 0
    edge: float = 0.0   # the window's side, physical px
    window: Optional[dict] = None


class SnapBar(QWidget):
    """Only to be seen: no focus, no clicks, not in the taskbar."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        box = QRectF(self.rect())
        for inset, alpha in ((0.0, 45), (3.0, 80), (6.0, 255)):
            g = QLinearGradient(box.topLeft(), box.bottomRight())
            for at, c in ((0.0, "#ff8fd0"), (1.0, "#a97bff")):
                c = QColor(c)
                c.setAlpha(alpha)
                g.setColorAt(at, c)
            p.setBrush(g)
            r = box.adjusted(inset, inset, -inset, -inset)
            p.drawRoundedRect(r, min(r.width(), r.height()) / 2, min(r.width(), r.height()) / 2)


class WindowSideMixin:
    _side = None                # the window she peeks out from, see _hold_side
    _peek_shift = 0             # found out: her window is under her, and her picture this much beside its usual place in it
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
        if win:
            frame = screens.window_box(win["frame"], scr)
            box = {k: dict(zip(("left", "top", "width", "height"), map(round, b)))
                   for k, b in (("rect", screens.window_box(win["rect"], scr)), ("frame", frame))}
            snap = wi.find_window_snap_target(self.x(), self.y(), self.width(), self.height(), *geom.getRect(),
                                              {**win, **box}, scale_factor=self.scale_factor)
            l, t, w, h = box["frame"].values()
            if snap and snap[0] == "top_perch":
                bar = QRect(l, snap[2] + self.height() - round(12 * self.scale_factor) - WIDE // 2, w, WIDE)
                return Hold("top_perch", bar.intersected(geom), snap[1], snap[2], window=win)
            if snap and self.actions.get("peek") and getattr(self, "_picture", None) is None:   # (a picture has no hands)
                right = snap[0] == "peek_win_right"
                bar = QRect(round(frame[0] + (frame[2] if right else 0.0)) - WIDE // 2, t, WIDE, h)
                return Hold(snap[0], bar.intersected(geom.adjusted(-WIDE, 0, WIDE, 0)), window=win,
                            edge=win["frame"]["left"] + (win["frame"]["width"] if right else 0))
        if self.actions.get("peek"):
            pad = int(round(200 * self.scale_factor))
            if self.x() + pad <= geom.x() + 4 and self._can_hide("left"):
                return Hold("screen_left", QRect(geom.x(), geom.y(), WIDE, geom.height()))
            if self.x() + self.width() - pad >= geom.x() + geom.width() - 4 and self._can_hide("right"):
                return Hold("screen_right", QRect(geom.x() + geom.width() - WIDE, geom.y(), WIDE, geom.height()))
        return None

    def _take_hold(self, at: Hold):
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
        if at is None:
            if self._bar is not None and self._bar.isVisible():
                self._bar.hide()
            return
        if self._bar is None:
            self._bar = SnapBar()
        if self._bar.geometry() != at.bar:
            self._bar.setGeometry(at.bar)
        if not self._bar.isVisible():
            self._bar.show()
            self.raise_()                       # (she is in front of it)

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
