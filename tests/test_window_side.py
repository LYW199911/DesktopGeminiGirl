"""Peeking out from beside a window: no gap, found out when the window goes, and the bar that shows where she would hold on."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_gravity import HAS_QT
from tests.test_natural_moves import Pets

if HAS_QT:
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QImage

BORDER = 8                      # of a window that nobody sees: left, right and below


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class WindowSide(Pets):
    def beside(self, side="right", k=1.0, second=False, **cfg):
        """A pet and a window (self.rect: the frame one sees, physical px; None: closed), let go beside it."""
        import perception.window_interaction as wi
        import ui.dynamic_pet_widget as dpw
        import ui.screens as sc
        p = self.pet(second=second, dpr=k, **{"dev_desktop_agent_enabled": True, "window_interaction_enabled": True, **cfg})
        scr = sc.of(p.screen())._replace(k=k)
        self.scr, self.hooks, self.cloaked, self.covered, self.asked = scr, {}, False, 0.0, 0
        self.rect = {"left": round(260 * k), "top": round(150 * k), "width": round(220 * k), "height": round(360 * k)}

        def real(hwnd=0):
            r = self.rect
            return r and {"left": r["left"] - BORDER, "top": r["top"], "width": r["width"] + 2 * BORDER, "height": r["height"] + BORDER}

        def front(*_):
            self.asked += 1
            return {"hwnd": 77, "title": "x", "process": "x.exe", "rect": real()} if self.rect else None

        def watch(hwnd, call):
            self.hooks[len(self.hooks) + 1] = call
            return len(self.hooks)
        for o, name, new in ((sc, "of", lambda *a: scr), (dpw, "of", lambda *a: scr), (dpw, "now", lambda: [scr]), (sc, "now", lambda: [scr]),
                             (wi, "get_interactable_window", front), (wi, "get_window_rect", real),
                             (wi, "get_window_frame_rect", lambda h: dict(self.rect) if self.rect else None),
                             (wi, "is_cloaked", lambda h: self.cloaked), (wi, "covered_share", lambda h, pts: self.covered),
                             (wi, "watch_window_moves", watch), (wi, "unwatch_window_moves", lambda h: self.hooks.pop(h, None))):
            patch = mock.patch.object(o, name, new, create=True)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch("ui.window_side.time", self.clock)
        patch.start()
        self.addCleanup(patch.stop)
        if side:
            self.carry(p, side)
            self.let_go(p)
            self.assertTrue(p._is_peeking)
        return p

    def carry(self, p, side, off=0):
        """In the hand to where her body touches that side of the window."""
        pad, r = round(200 * p.scale_factor), self.rect or self.was
        x = (r["left"] + r["width"]) / self.scr.k - pad if side == "right" else r["left"] / self.scr.k - p.width() + pad
        self.to(p, round(x) + off, round(r["top"] / self.scr.k) + 60)

    def to(self, p, x, y):
        if not p.is_dragging:
            self.at = p.x() + p.width() // 2, p.y() + 100
            self.mouse(p, QEvent.Type.MouseButtonPress, *self.at)
        self.at = self.at[0] + x - p.x(), self.at[1] + y - p.y()
        self.mouse(p, QEvent.Type.MouseMove, *self.at)
        self.ticks(p, 8)

    def drawn(self, p):
        """The columns of her window with something of her in them."""
        k = self.scr.k
        img = QImage(round(p.width() * k), round(p.height() * k), QImage.Format.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(k)
        img.fill(0)
        p.render(img, flags=p.RenderFlag.DrawChildren)
        a = np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8).reshape(img.height(), img.width(), 4)[:, :, 3]
        return np.where((a > 60).any(0))[0]

    def wide(self, p):
        cols = self.drawn(p)
        return cols[-1] - cols[0]

    def gap(self, p, side):
        """Physical px between the window one sees and the picture of her; below 0: she lies over it."""
        cols, x = self.drawn(p), round(self.scr.phys(p.x(), 0)[0])
        r = self.rect
        return x + cols[0] - r["left"] - r["width"] if side == "right" else r["left"] - x - cols[-1] - 1

    # ---- no gap ----
    def test_no_gap(self):
        for k, h in ((1.0, 240), (1.5, 240), (1.25, 180), (1.5, 280)):
            for side in ("right", "left"):
                with self.subTest(scaling=k, height=h, side=side):
                    p = self.beside(side, k, target_height=h)
                    p.update_size(h)
                    self.ticks(p, 300, lambda: p.current_action_key == "peek")
                    self.ticks(p, 30)
                    self.assertEqual(self.gap(p, side), 0)

    def test_drawn_frames_do_not_lie_over_it(self):
        for side in ("right", "left"):
            p = self.beside(side, 1.5, live2d_rt_actions=False, dynamic_idle_style="classic")
            self.assertFalse(p._rig_active())
            self.ticks(p, 300, lambda: p.current_action_key == "peek")
            self.assertTrue(0 <= self.gap(p, side) <= 1, self.gap(p, side))

    def test_at_the_edge_of_the_screen_it_is_as_before(self):
        p = self.beside(None)
        self.rect = None
        g = self.edge
        self.to(p, g.right() - p.width() + round(200 * p.scale_factor) + 10, p.y())
        self.let_go(p)
        self.assertEqual((p._is_peeking, p.x()), (True, g.x() + g.width() - p.width() + 15))
        self.assertEqual(self.hooks, {})

    # ---- the window goes ----
    def ends(self, p, how):
        """She is found out, comes out and stands on the ground; her body makes no leap on the way."""
        self.assertEqual(p.current_action_key, "peek_exit", how)
        self.assertEqual(self.hooks, {})
        def body(): return p.x() + p.width() / 2 + p._body_off() + p._slide_now()
        was, far = body(), 0.0
        for _ in range(400):
            self.ticks(p, 1)
            now = body()
            was, far = now, max(far, abs(now - was))
            if not p._is_peeking and p._air is None and p.y() == p._ground_y():
                break
        self.assertFalse(p._is_peeking, how)
        self.assertEqual(p.y(), p._ground_y(), how)
        self.assertLess(far, 6.0, how)

    def test_found_out(self):
        def moved(): self.rect["left"] += 40
        def taller(): self.rect["height"] += 60
        def closed(): self.rect = None                      # (minimised and maximised: the same)
        def other_desktop(): self.cloaked = True
        for how in (moved, taller, closed, other_desktop):
            for side in ("right", "left"):
                for hook in (True, False):
                    for early in (True, False):
                        p = self.beside(side)
                        self.ticks(p, 20 if early else 300, None if early else lambda: p.current_action_key == "peek")
                        self.assertEqual(len(self.hooks), 1)
                        how()
                        if hook:
                            for call in list(self.hooks.values()):
                                call()
                        else:
                            self.ticks(p, 15)               # (looked at now and then)
                        self.ends(p, (how.__name__, side, hook, early))

    def test_all_of_her_is_to_be_seen_then(self):
        p = self.beside("right")
        self.ticks(p, 300, lambda: p.current_action_key == "peek")
        self.rect["left"] -= 200
        self.ticks(p, 15)
        self.drawn(p)                                       # (the fade begins when it is first seen)
        self.clock.t += 0.3                                 # (faded over)
        self.assertGreater(self.gap(p, "right"), 80)        # (startled she is still bent over: her legs reach toward it)
        whole = self.wide(p)
        self.ticks(p, 300, lambda: p.current_action_key == "idle")
        self.clock.t += 1.0
        self.assertGreater(whole, 0.85 * self.wide(p))

    def test_a_tremble_is_nothing(self):
        p = self.beside("right")
        self.ticks(p, 300, lambda: p.current_action_key == "peek")
        for by in (2, -3, 3):
            self.rect["left"] += by
            self.ticks(p, 30)
            self.assertEqual((p.current_action_key, self.gap(p, "right")), ("peek", 0))

    def test_another_window_over_it(self):
        p = self.beside("right")
        self.ticks(p, 300, lambda: p.current_action_key == "peek")
        self.covered = 1.0
        self.ticks(p, 30)                                   # for a moment
        self.covered = 0.0
        self.ticks(p, 120)
        self.assertEqual(p.current_action_key, "peek")
        self.covered = 1.0
        self.ticks(p, 90)
        self.assertNotEqual(p.current_action_key, "peek")

    def test_nothing_is_watched_any_more(self):
        def dragged(p): self.to(p, p.x() + 100, p.y() - 40)
        def asleep(p):                                      # (comes out first)
            p.enter_sleep_animation()
            self.ticks(p, 200, lambda: p._is_sleeping_anim)
        def stepped_back(p): p.set_sprite_enabled(False)
        def replaced(p): p.hide(), p.close()
        def other_screen(p): p._before_brought_back()
        def clicked(p):
            self.mouse(p, QEvent.Type.MouseButtonPress, p.x() + 50, p.y() + 50)
            self.mouse(p, QEvent.Type.MouseButtonRelease, p.x() + 50, p.y() + 50)
            self.ticks(p, 200)
        for how in (dragged, asleep, stepped_back, replaced, other_screen, clicked):
            p = self.beside("right")
            self.assertEqual(len(self.hooks), 1)
            how(p)
            if p.isVisible() or how in (dragged, asleep, other_screen):
                self.ticks(p, 1)
            self.assertEqual((self.hooks, p._side), ({}, None), how.__name__)

    # ---- gravity behind an edge ----
    def feet(self, p):
        return round(p.y() + p._soles())

    def held(self, side="right", up=300, **cfg):
        """Let go beside the window, or (side None) at the left edge of the screen, high up."""
        p = self.beside(None, **cfg)
        if side:
            self.carry(p, side)
        else:
            self.to(p, self.edge.x() - round(200 * p.scale_factor), p._ground_y() - up)
        self.let_go(p)
        self.assertTrue(p._is_peeking)
        return p

    def slides(self, p, to, n=400):
        """She gets there without leaps, stays there, and peeks all the time."""
        at, keys, gaps = [p.y()], set(), set()
        for _ in range(n):
            self.ticks(p, 1)
            at.append(p.y())
            keys.add(p.current_action_key)
            if p._side is not None and len(at) > 20 and len(at) % 6 == 0 and len(self.drawn(p)):    # (before that she comes over
                gaps.add(self.gap(p, "right" if p._side.right else "left"))                                 # from the hand; she may be all behind it)
        self.assertEqual(self.feet(p), to)
        self.assertTrue(p._is_peeking and p._air is None)
        self.assertLessEqual(keys, {"peek_enter", "peek"})
        self.assertLessEqual(gaps, {0})
        steps = [b - a for a, b in zip(at, at[1:])]
        self.assertLess(max(map(abs, steps)), 25)
        self.assertTrue(all(s >= 0 for s in steps) or all(s <= 0 for s in steps))
        moved = [abs(s) for s in steps if s]
        self.assertLess(moved[-1], 6)                       # lands softly
        return steps

    def test_down_to_the_end_of_the_window(self):
        for side in ("right", "left"):
            for lock in (False, True):
                p = self.held(side)
                p._move_locked = lock
                self.slides(p, 510)

    def test_down_to_the_ground(self):
        ground = self.pet()._ground_y()
        for second in (False, True):
            p = self.held(None, second=second)
            self.slides(p, round(ground + p._soles()))
        p = self.beside(None)
        self.rect["height"] = 2000                          # it goes on below the taskbar
        self.carry(p, "right")
        self.let_go(p)
        self.slides(p, round(ground + p._soles()))

    def test_let_go_below_the_end_of_the_window(self):
        p = self.beside(None)
        self.carry(p, "right")
        self.to(p, p.x(), 510 - p.height() // 2 + 5)
        self.let_go(p)
        self.assertGreater(self.feet(p), 560)
        self.assertLess(sum(self.slides(p, 510)), -50)

    def test_anti_gravity_and_changing_it(self):
        for side in ("right", None):
            p = self.held(side, gravity_mode="anti")
            y = p.y()
            self.ticks(p, 200)
            self.assertEqual((p.y(), p._is_peeking), (y, True))
            p.config_mgr.save({"gravity_mode": "normal"})
            self.ticks(p, 12)
            self.assertGreater(p.y(), y)
            p.config_mgr.save({"gravity_mode": "anti"})     # in the middle of it
            y = p.y()
            self.ticks(p, 100)
            self.assertEqual((p.y(), p._is_peeking), (y, True))
            p.config_mgr.save({"gravity_mode": "normal"})
            self.slides(p, 510 if side else round(p._ground_y() + p._soles()))

    def test_the_window_goes_while_she_slides(self):
        for closed in (True, False):
            p = self.held("right")
            self.ticks(p, 10)
            self.assertTrue(210 < p.y() and self.feet(p) < 510)
            if closed:
                self.rect = None
            else:
                self.rect["left"] -= 90
            self.ticks(p, 14, lambda: p.current_action_key == "peek_exit")
            y = p.y()
            self.ticks(p, 10)
            self.assertEqual(p.y(), y)                      # startled she stops
            self.ends(p, closed)

    def test_the_bubble_comes_along(self):
        p = self.held(None)
        p.show_critique("x", duration_ms=60000)
        self.addCleanup(p.bubble.hide)
        self.ticks(p, 12)
        x, y = p._calc_bubble_pos(p.bubble.width(), p.bubble.height())
        self.assertLessEqual(max(abs(p.bubble.x() - x), abs(p.bubble.y() - y)), 1)

    # ---- the bar ----
    def bar(self, p):
        return p._bar is not None and p._bar.on

    def test_a_bar_means_she_will_hold_on(self):
        seen = set()
        for side in ("right", "left"):
            for off in (-120, -45, -34, -31, -10, 0, 20, 31, 34, 50, 120):
                p = self.beside(None)
                self.carry(p, side, off)
                bar = self.bar(p)
                self.let_go(p)
                self.assertEqual(p._is_peeking, bar, (side, off))
                self.assertFalse(self.bar(p))
                seen.add(bar)
        self.assertEqual(seen, {True, False})

    def test_where_it_is_and_that_it_goes(self):
        p = self.beside(None)
        for side, edge in (("right", 480), ("left", 260)):
            self.carry(p, side)
            bar = p._bar.tab
            self.assertEqual(bar.x() if side == "right" else bar.x() + bar.width(), edge)       # outside, close to it
        self.carry(p, "right", 120)
        self.assertFalse(self.bar(p))
        self.carry(p, "right")
        self.assertTrue(self.bar(p))
        self.was, self.rect = self.rect, None               # closed under her hand
        self.ticks(p, 10)
        self.assertFalse(self.bar(p))

    def rows(self, p):
        """From where to where on the screen she is drawn, top and bottom."""
        img = QImage(p.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p.render(img, flags=p.RenderFlag.DrawChildren)
        a = np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8).reshape(img.height(), img.width(), 4)[:, :, 3]
        r = np.where((a > 60).any(1))[0]
        return p.y() + r[0], p.y() + r[-1] + 1

    def test_as_high_as_she_is_and_at_once_where_she_is(self):
        for h in (180, 240):
            p = self.beside(None, target_height=h)
            p.update_size(h)
            for side in ("right", "left", "screen"):
                if side == "screen":
                    self.to(p, self.edge.x() - round(200 * p.scale_factor), 300)
                else:
                    self.carry(p, side, 0)
                top, bottom = self.rows(p)
                bar = p._bar.tab
                self.assertLessEqual(max(abs(bar.y() - top), abs(bar.y() + bar.height() - bottom)), 6, (h, side))
                y, asked = bar.y(), self.asked
                for by in (7, -4, 12):              # each move of the mouse, without waiting for a step
                    self.at = self.at[0], self.at[1] + by
                    with mock.patch.object(self, "look", lambda p: None):
                        self.mouse(p, QEvent.Type.MouseMove, *self.at)
                    y += by
                    self.assertEqual((p._bar.tab.y(), p._bar.tab.height()), (y, bar.height()))
                self.assertEqual(self.asked, asked)

    def test_it_stays_on_the_window_and_the_screen(self):
        p = self.beside(None)
        side = 150, 510
        for y in (150 - p.height() // 2 - 10, 300, 510 - p.height() // 2 + 5):
            self.carry(p, "right")
            self.to(p, p.x(), y)
            bar = p._bar.tab
            self.assertTrue(self.bar(p) and side[0] <= bar.y() and bar.y() + bar.height() <= side[1] and bar.height() > 60, bar)
        self.rect.update(top=self.edge.bottom() - 100, height=400)
        self.carry(p, "right")
        self.to(p, p.x(), self.edge.bottom() - 150)
        self.assertLessEqual(p._bar.tab.bottom(), self.edge.bottom())

    def look_of_it(self, p):
        """The bar's window in RGBA, not premultiplied."""
        img = p._bar.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        return np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8).reshape(img.height(), img.width(), 4).astype(int)

    @mock.patch("ui.window_side._grab", lambda *a: QImage())       # (whatever else is on the screen)
    def test_the_tab_is_a_grey_trapezoid(self):
        p = self.beside(None)
        for side in ("right", "left"):
            self.carry(p, side)
            self.ticks(p, 60)
            a = self.look_of_it(p)
            a = a if side == "right" else a[:, ::-1]        # (the edge is on the left)
            tab = p._bar.tab
            long, short = ((a[:, x, 3] > 128).sum() for x in (0, tab.width() - 2))
            self.assertLessEqual(abs(long - tab.height()), 8)
            self.assertTrue(10 < long - short < 50, (long, short))
            c = a[a.shape[0] // 2, tab.width() // 2]
            self.assertLess(max(c[:3]) - min(c[:3]), 20)
            self.assertTrue(150 < c[3] < 235 and c[:3].min() > 170, c)
            self.assertTrue(0 < a[a.shape[0] // 2, tab.width() + 3, 3] < 90)       # its shadow

    def test_it_can_be_told_from_what_is_behind_it(self):
        for behind in (20, 90, 160, 200, 235, 255):
            pic = QImage(40, 40, QImage.Format.Format_RGB32)
            pic.fill(0x010101 * behind)
            with mock.patch("ui.window_side._grab", lambda *a: pic):
                p = self.beside(None)
                self.carry(p, "right")
            self.ticks(p, 60)
            a = self.look_of_it(p)
            r, g, b, alpha = a[a.shape[0] // 2, p._bar.tab.width() // 2]
            seen = (g * alpha + behind * (255 - alpha)) / 255
            self.assertGreater(abs(seen - behind), 25, behind)

    def test_she_is_not_taken_for_what_is_behind_it(self):
        from ui.window_side import SnapBar
        from PyQt6.QtCore import QRect
        p = self.pet()
        full = QImage(p.size(), QImage.Format.Format_ARGB32_Premultiplied)
        for ground, her in ((255, 20), (20, 255)):
            full.fill(0)
            p.render(full, flags=p.RenderFlag.DrawChildren)
            rows = [y for y in range(full.height()) if full.pixelColor(full.width() // 2, y).alpha() > 200]
            box = QRect(full.width() // 2 - 5, rows[0] - 40, 10, rows[-1] - rows[0] + 60)
            pic = QImage(box.size(), QImage.Format.Format_RGB32)
            for y in range(box.height()):
                for x in range(box.width()):
                    on_her = full.pixelColor(box.x() + x, box.y() + y).alpha() > 0
                    pic.setPixel(x, y, 0x010101 * (her if on_her else ground))
            with mock.patch("ui.window_side._grab", lambda *a: pic):
                self.assertEqual(SnapBar._behind(box.translated(p.pos()), p), ground)
                self.assertEqual(SnapBar._behind(box.translated(p.pos())), her)     # (as it would be else)

    def test_it_springs_out_and_is_pressed_in(self):
        p = self.beside(None)
        self.carry(p, "right", 120)
        self.carry(p, "right")
        bar = p._bar
        def out(): return (self.look_of_it(p)[bar.height() // 2, :, 3] > 128).sum()
        self.assertTrue(bar.on)
        bar._since = self.clock.t - 0.03
        self.assertLess(out(), 6)
        self.ticks(p, 60)
        self.assertTrue(9 <= out() <= 11, out())
        with mock.patch.object(type(bar), "update") as again:       # at rest nothing is drawn
            self.ticks(p, 30)
            self.to(p, p.x(), p.y() + 9)
            again.assert_not_called()
        self.let_go(p)
        self.assertTrue(bar.isVisible() and bar.pressed and not bar.on)
        self.ticks(p, 5)
        self.assertLess(out(), 8)
        self.ticks(p, 30)
        self.assertFalse(bar.isVisible())

    def test_out_of_reach_it_goes_at_once(self):
        p = self.beside(None)
        self.carry(p, "right")
        self.carry(p, "right", 120)
        self.assertFalse(p._bar.on)
        self.ticks(p, 8)
        self.assertFalse(p._bar.isVisible())

    def test_on_top_and_at_the_edge_of_the_screen(self):
        p = self.beside(None)
        self.rect.update(top=420, height=140)
        self.to(p, 370 - p.width() // 2, 420 - p.height() + 14)
        bar = p._bar.tab
        self.assertTrue(self.bar(p) and bar.width() > bar.height())
        self.assertEqual(bar.y() + bar.height(), 420)
        self.assertLessEqual(abs(bar.width() - 240 * p.scale_factor), 2)
        self.to(p, p.x() + 15, p.y())
        self.assertEqual(p._bar.tab.x(), bar.x() + 15)
        self.let_go(p)
        self.assertEqual((p._perched_hwnd, self.bar(p)), (77, False))
        self.to(p, self.edge.x() - round(200 * p.scale_factor), p.y() - 100)
        self.assertTrue(self.bar(p))
        self.let_go(p)
        self.assertTrue(p._is_peeking and p._side is None)

    def test_without_leave_there_is_none(self):
        for off in ("dev_desktop_agent_enabled", "window_interaction_enabled"):
            p = self.beside(None, **{off: False})
            self.carry(p, "right")
            self.assertFalse(self.bar(p))
            self.let_go(p)
            self.assertEqual((p._is_peeking, self.asked), (False, 0))
        p = self.beside(None, second=True)                  # (the second pet keeps away from windows)
        self.carry(p, "right")
        self.assertFalse(self.bar(p))

    def test_what_kind_of_window_it_is(self):
        p = self.beside(None)
        self.carry(p, "right")
        flags, W = p._bar.windowFlags(), Qt.WindowType
        for f in (W.WindowTransparentForInput, W.WindowDoesNotAcceptFocus, W.WindowStaysOnTopHint, W.Tool, W.FramelessWindowHint):
            self.assertTrue(flags & f == f)
        self.assertTrue(p._bar.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))

    def test_windows_are_looked_at_rarely_but_at_the_end(self):
        p = self.beside(None)
        self.carry(p, "right")
        self.asked, (x, y) = 0, self.at
        for i in range(1000):                               # one second with a fast mouse
            self.clock.t += 0.001
            with mock.patch.object(self, "look", lambda p: None):
                self.mouse(p, QEvent.Type.MouseMove, x + i % 5, y)
        self.assertLessEqual(self.asked, 11)
        self.was, self.rect = self.rect, None               # gone since the last look
        self.let_go(p)
        self.assertFalse(p._is_peeking)


if __name__ == "__main__":
    unittest.main()
