"""Hanging head down from the top of the screen, only ears and ahoge to be seen; and coming out a little more, there and
beside an edge, while the mouse is on her."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_beside_edge as be
from tests.test_gravity import HAS_QT
from ui import ground as gr, screens as sc, window_side as ws

if HAS_QT:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent, QScreen
    from PyQt6.QtWidgets import QApplication

AWAY = (-5000, -5000)
LOOKS = ({}, be.PACKS, {"second": True})


class Case(be.Edge):
    def setUp(self):
        super().setUp()
        self.mouse_at = QPoint(*AWAY)
        p = mock.patch.object(ws.QCursor, "pos", lambda: self.mouse_at)
        p.start()
        self.addCleanup(p.stop)

    def up(self, p, y=-30, x=None):
        """In the hand to the top of the screen, and held still there."""
        self.to(p, (self.edge.width() - p.width()) // 2 if x is None else x, y)
        self.ticks(p, 10)

    def hang(self, settle=True, bubble=True, **cfg):
        p = self.beside(None, **cfg)
        self.addCleanup(p.bubble.hide)
        self.rect = None
        if bubble:
            p.show_critique("本喵已就位", duration_ms=600000)
        self.up(p)
        self.let_go(p)
        self.assertTrue(p._hanging())
        if settle:
            p._top.look = 1e9
            self.ticks(p, 120, lambda: self.rests(p))
            self.ticks(p, 30)
        return p

    @staticmethod
    def rests(p):
        return (p._top is None or p._top.phase == "hang") and p._reach_v == 0.0

    def point(self, p, on=True):
        self.mouse_at = p._shown(0.0).center() if on else QPoint(*AWAY)

    def rows(self, p):
        """Frame rows of her that show below the top of the screen."""
        her = self.seen(p)
        self.assertLessEqual(her.y(), self.edge.y() + 1)
        return (her.y() + her.height() - self.edge.y()) / p.scale_factor


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Top(Case):
    def test_ears_and_ahoge(self):
        for cfg in LOOKS:
            with self.subTest(**cfg):
                p = self.hang(**cfg)
                self.assertTrue(32 < self.rows(p) < 45, self.rows(p))
                self.point(p)
                self.ticks(p, 40)
                self.assertTrue(120 < self.rows(p) < 138, self.rows(p))         # both eyes (frame rows 120 to 139)
                self.point(p, False)
                self.ticks(p, 45)
                self.assertTrue(32 < self.rows(p) < 45, self.rows(p))
                p.hide()

    def test_the_way_up_is_smooth(self):
        for cfg in LOOKS:
            p = self.beside(None, **cfg)
            self.rect = None
            self.up(p)
            self.assertEqual((p._bar.kind, p._bar.on, p._bar.tab.y()), ("screen_top", True, self.edge.y()))
            before = self.seen(p)
            self.let_go(p)
            after = self.seen(p)
            self.assertLessEqual(max(abs(before.x() - after.x()), abs(before.bottom() - after.bottom())), 6)    # (she lets her arms down)
            self.assertFalse(p._bar.on)
            low, was = [], p._top.lift
            away = 0
            for _ in range(45):
                self.ticks(p, 1)
                if p._top.phase == "hang":
                    break
                self.assertLess(p._reach, -0.4)                 # not turned round yet: that is out of sight only
                if p._top.phase == "up":
                    self.assertLess(abs(p._top.lift - was), 30)
                    was = p._top.lift
                else:                                           # all of her is behind the edge first
                    away += 1
                    self.assertEqual(sum(p.grab().toImage().pixelColor(x, y).alpha() > 40 for x in range(0, p.width(), 4) for y in range(0, p.height(), 4)), 0)
            self.assertEqual(p._top.phase, "hang")
            self.assertGreater(away, 5)
            for _ in range(60):
                self.ticks(p, 1)
                low.append(p._reach)
            self.assertLess(max(abs(a - b) for a, b in zip(low, low[1:])), 0.12)
            self.assertLess(max(low), 0.1)                      # only her ears come out, not all of her face
            self.assertAlmostEqual(low[-1], 0.0, delta=0.01)
            p.hide()

    def test_she_stays_there(self):
        for cfg in ({}, {"gravity_mode": "anti"}, {"walk_enabled": True, "jetpack_fly_enabled": True}, {"second": True}):
            p = self.hang(**cfg)
            p._move_locked = "second" in cfg
            p._wander_pause_ticks = 5
            at = p.pos()
            for _ in range(8):
                self.clock.t += 30
                self.ticks(p, 150)
            p.set_emotion("happy")
            p.trigger_gesture("wave")
            p.set_thinking(True)
            p.set_thinking(False)
            p.move_to_focus(100, 200)
            self.ticks(p, 200)
            self.assertEqual((p.pos(), p._hanging(), p.current_action_key), (at, True, "idle"))
            p.hide()

    def test_only_the_top_of_the_screen_and_only_put_there(self):
        p = self.beside(None)
        self.rect = None
        self.up(p, y=30)                                        # near is not enough
        self.assertIsNone(p._hold_here(fresh=True))
        self.up(p)
        self.pull(p, 700, -200, n=8)                            # thrown up there
        self.assertNotEqual(p._thrown(), (0.0, 0.0))
        self.let_go(p)
        self.assertFalse(p._hanging())
        self.ticks(p, 300, lambda: p._air is None)
        self.assertEqual(p.y(), p._ground_y())
        p = self.beside(None)                                   # a window's top: she stands on it, as before
        self.rect["top"] = 275
        self.carry(p, "right")
        self.to(p, 200, self.rect["top"] - p.height() + 8)
        self.assertEqual(p._hold_here(fresh=True).kind, "top_perch")

    def test_not_where_another_screen_goes_on(self):
        def scr(name, x, y): return sc.Scr(name, (x, y, 800, 600), (x, y, 800, 560), 1.0, name == "a")
        a = scr("a", 0, 0)
        for others, free in (([], True), ([scr("b", 800, 0)], True), ([scr("b", 0, 600)], True), ([scr("b", 0, -600)], False),
                             ([scr("b", 500, -600)], True), ([scr("b", 300, -600)], False)):
            self.assertEqual(sc.open_edge([a, *others], a, "above", 400), free, others)

    def test_the_bubble_is_under_her(self):
        for cfg in LOOKS:
            p = self.hang(**cfg)
            for on in (False, True, False):
                self.point(p, on)
                for _ in range(60):
                    self.ticks(p, 1)
                    b = p.bubble.geometry()
                    self.assertTrue(self.edge.contains(b))
                    self.assertLessEqual(abs(b.y() - p._shown(p._reach).bottom()), 14)
                self.assertEqual(p.bubble._tail_from, "below")
                self.assertLess(abs(self.tip(p.bubble).x() - p.x() - p.width() / 2), 12)
            p.hide()

    def test_down_again(self):
        T = QEvent.Type
        def click(p):
            self.at = p._shown(0.0).center().x(), p._shown(0.0).center().y()
            self.mouse(p, T.MouseButtonPress, *self.at)
            self.mouse(p, T.MouseButtonRelease, *self.at)
        for how, then in ((click, "idle"), (lambda p: p.request_pose("wave"), "wave"), (lambda p: p.enter_sleep_animation(), "sleep_enter"),
                          (lambda p: p.request_pose("floor"), "sit_enter")):
            for early in (False, True):
                with self.subTest(then=then, early=early):
                    p = self.hang(settle=not early)
                    how(p)
                    self.assertTrue(p._hanging())
                    was = p.y() + p._top.lift
                    seen = False
                    for _ in range(260):
                        self.ticks(p, 1)
                        now = p.y() + (p._top.lift if p._top else 0.0)
                        if seen:                                # from the edge down to the ground in one go
                            self.assertTrue(-0.5 <= now - was < 33, now - was)
                        seen, was = seen or p._top is not None and p._top.phase == "drop", now
                        if p.current_action_key == then and p._top is None and p._air is None:
                            break
                    self.assertEqual((p.current_action_key, p._is_peeking, p.y()), (then, False, p._ground_y()))
                    p.hide()

    def test_down_with_anti_gravity(self):
        p = self.hang(gravity_mode="anti")
        p._exit_peek_mode()
        self.ticks(p, 200, lambda: p._top is None)
        self.ticks(p, 60)
        self.assertEqual((p.current_action_key, p.y(), p._air, p._is_peeking), ("idle", self.edge.y(), None, False))
        self.assertGreaterEqual(self.seen(p).y(), self.edge.y())

    def test_a_double_click_lets_her_hang(self):
        T = QEvent.Type
        p = self.hang()
        at = p._shown(0.0).center()
        self.at = at.x(), at.y()
        self.mouse(p, T.MouseButtonPress, *self.at)
        self.mouse(p, T.MouseButtonRelease, *self.at)
        self.ticks(p, 9)
        p.mouseDoubleClickEvent(QMouseEvent(T.MouseButtonDblClick, QPointF(at - p.pos()), QPointF(at), Qt.MouseButton.LeftButton,
                                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        self.mouse(p, T.MouseButtonRelease, *self.at)
        self.ticks(p, 200)
        self.assertEqual((p._hanging(), p._top.phase), (True, "hang"))

    def test_carried_off(self):
        for cfg in LOOKS:
            for out in (False, True):
                with self.subTest(out=out, **cfg):
                    p = self.hang(**cfg)
                    self.point(p, out)
                    self.ticks(p, 40)
                    at = p._shown(0.0).center()
                    self.at = at.x() + 8, at.y()
                    held = (p._rig_transform() * p._her_transform()).inverted()[0].map(QPoint(*self.at) - p.pos())
                    self.mouse(p, QEvent.Type.MouseButtonPress, *self.at)
                    self.assertGreater(self.edge.height(), 0)
                    for i in range(40):
                        self.at = self.at[0], self.at[1] + 8
                        self.mouse(p, QEvent.Type.MouseMove, *self.at)
                        there = (p._rig_transform() * p._her_transform()).map(held) + p.pos()
                        self.assertLess((there - QPoint(*self.at)).manhattanLength(), 6)        # by the same bit of her
                        self.ticks(p, 1)
                    self.assertFalse(p._hanging())
                    self.ticks(p, 60)
                    self.assertLess(abs(p.tilt_angle), 2.0)
                    self.let_go(p)
                    self.ticks(p, 400, lambda: p._air is None and p.y() == p._ground_y())
                    p.hide()

    def test_other_size_settings_and_out_of_sight(self):
        p = self.hang()
        p.physics_timer.start = lambda *_: None
        mid = p.x() + p.width() / 2
        for h in (320, 180, 240):
            p.update_size(h)
            self.ticks(p, 5)
            self.assertLessEqual(abs(p.x() + p.width() / 2 - mid), 3)
            self.assertEqual(p.y(), self.edge.y())
        p.reload_textures()
        p.set_sprite_enabled(True)
        self.ticks(p, 5)
        self.assertTrue(p._hanging())
        p.set_sprite_enabled(False)
        p.set_sprite_enabled(True)
        self.ticks(p, 300, lambda: p._air is None and p.y() == p._ground_y())
        self.assertFalse(p._hanging())

    def test_a_film_in_full_screen(self):
        p = self.hang()
        at, film = p.pos(), [False]
        gr.ground.__init__()
        self.addCleanup(gr.ground.__init__)
        with mock.patch.object(gr, "_covered", lambda scrs, unsure: {s.key for s in scrs} if film[0] else set()), \
                mock.patch.object(gr, "_front", lambda: (film[0],)), mock.patch.object(gr, "time", self.clock), \
                mock.patch.object(QScreen, "availableGeometry", lambda s: s.geometry().adjusted(0, 0, 0, -48)):
            for on in (True, False):
                film[0] = on
                self.ticks(p, 200)
                self.assertEqual((p.pos(), p._hanging()), (at, True))
                self.assertTrue(self.edge.contains(p.bubble.geometry()))

    def test_now_and_then_she_looks(self):
        p = self.hang()
        p._top.look = self.clock.t + 1.0
        reach = []
        for _ in range(60 * 12):
            self.ticks(p, 1)
            reach.append(p._reach)
        self.assertGreater(max(reach), 0.9)
        self.assertLess(max(abs(a - b) for a, b in zip(reach, reach[1:])), 0.05)        # (at her leisure)
        self.assertLess(sum(r > 0.1 for r in reach), 60 * 4)
        self.assertGreater(p._top.look - self.clock.t, 5.0)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Reach(Case):
    def cases(self, all_of_them=False):
        if not all_of_them:
            yield "screen left", self.peek("screen", "left")
            yield "window right, drawn", self.peek("window", "right", **be.PACKS)
            yield "top", self.hang()
            return
        for cfg in LOOKS:
            for where, side in be.PLACES if "second" not in cfg else be.PLACES[:2]:
                yield f"{where} {side} {cfg}", self.peek(where, side, **cfg)
            yield f"top {cfg}", self.hang(**cfg)

    def until(self, p, value):
        """Seconds until she is that far out, and stays about there."""
        t, last = self.clock.t, None
        for _ in range(120):
            self.ticks(p, 1)
            if abs(p._reach - value) > 0.06:
                last = self.clock.t - t
        return last

    def test_out_and_back_quickly(self):
        for name, p in self.cases(True):
            with self.subTest(name):
                rest, bubble = self.seen(p), p.bubble.pos()
                self.point(p)
                came = self.until(p, 1.0)
                self.assertTrue(0.2 <= came - ws.STAYS <= 0.36, came)
                out = self.seen(p)
                self.assertGreater(out.width() * out.height(), 1.2 * rest.width() * rest.height())
                self.assertTrue(self.edge.contains(p.bubble.geometry()))
                self.assertFalse(p.bubble.geometry().intersects(out.adjusted(12, 12, -12, -12)))
                self.point(p, False)
                self.ticks(p, 15)
                self.assertGreater(p._reach, 0.98)              # it may only have slipped off
                self.point(p, False)
                left = 15 / 60 + self.until(p, 0.0)
                self.assertTrue(0.2 <= left - ws.GONE <= 0.38, left)
                back = self.seen(p)
                self.assertLessEqual(max(abs(a - b) for a, b in zip(back.getRect(), rest.getRect())), 12)      # (she breathes)
                self.assertLess((p.bubble.pos() - bubble).manhattanLength(), 6)
                p._leave_edges()
                p.hide()

    def test_no_leaps_when_it_comes_and_goes(self):
        for name, p in self.cases():
            was, top = p._reach, 0.0
            for i in range(300):
                if i % 11 == 0:
                    self.point(p, (i // 11) % 5 not in (1, 3))
                self.ticks(p, 1)
                top, was = max(top, abs(p._reach - was)), p._reach
            self.assertLess(top, 0.17, name)
            p.hide()

    def test_just_passing_by(self):
        for name, p in self.cases():
            self.point(p)
            self.ticks(p, 6)
            self.point(p, False)
            self.ticks(p, 60)
            self.assertEqual((p._reach, p._curious), (0.0, False), name)
            p.hide()

    def test_at_her_edge_she_does_not_go_to_and_fro(self):
        for name, p in self.cases():
            r = p._shown(0.0)
            for at in (r.topLeft(), r.topRight(), r.bottomLeft(), r.bottomRight()):
                self.mouse_at = at
                self.ticks(p, 60)
                seen = set()
                for _ in range(200):
                    self.ticks(p, 1)
                    seen.add(p._curious)
                self.assertEqual(seen, {True}, name)
                self.mouse_at = QPoint(*AWAY)
                self.ticks(p, 60)
            p.hide()

    def test_held_menu_and_clicks_going_through(self):
        for name, p in self.cases():
            self.point(p)
            self.ticks(p, 40)
            with mock.patch.object(QApplication, "activePopupWidget", lambda: p):
                self.point(p, False)
                self.ticks(p, 100)
                self.assertEqual(p._reach, 1.0, name)           # her menu is open
            self.point(p)
            self.at = self.mouse_at.x(), self.mouse_at.y()
            self.mouse(p, QEvent.Type.MouseButtonPress, *self.at)
            self.point(p, False)
            self.ticks(p, 60)
            self.assertEqual(p._reach, 1.0, name)               # held
            p.is_dragging = False
            self.ticks(p, 60)
            self.assertEqual(p._reach, 0.0, name)
            window = mock.Mock(flags=lambda: Qt.WindowType.WindowTransparentForInput)
            with mock.patch.object(p, "windowHandle", lambda: window):
                self.point(p)
                self.ticks(p, 60)
                self.assertEqual(p._reach, 0.0, name)
            p.hide()

    def test_tucked_in_she_comes_out_at_once(self):
        p = self.peek()
        pk = p._rig._peek
        pk.update(to=1.0, wait=5.0)
        self.ticks(p, 120)
        self.assertEqual((pk["d"], pk["l"]), (1.0, 1.0))
        self.point(p)
        self.ticks(p, 30)
        self.assertEqual((pk["d"], p._curious), (0.0, True))
        self.point(p, False)                                    # and then half her face again: she is not held up by her own pace
        self.ticks(p, 42)
        self.assertLess(abs(p._reach), 0.06)
        self.assertEqual(pk["to"], 0.0)

    def test_nothing_to_do_while_she_rests(self):
        for name, p in self.cases():
            self.ticks(p, 90)
            self.assertFalse(p._reaching(), name)
            if p._rig is not None:
                still, p._fade = 0, None                        # (nothing is painted here, which would end it)
                for _ in range(120):
                    self.ticks(p, 1)
                    still += p._standing_still()
                self.assertGreater(still, 40, name)             # (30 pictures a second, unless she blinks)
            p.hide()

    def test_coming_out_and_carried_off_from_there(self):
        for name, p in self.cases():
            if "top" in name:
                continue
            def body(): return p.x() + p.width() / 2 + p._body_off() + p._slide_now()
            self.point(p)
            self.ticks(p, 40)
            was = body()
            p._exit_peek_mode()
            for _ in range(300):
                self.ticks(p, 1)
                now = body()
                self.assertLess(abs(now - was), 7.0, name)
                was = now
                self.assertTrue(self.edge.contains(p.bubble.geometry()), name)
            self.assertFalse(p._is_peeking, name)
            p.hide()


for name in [n for n in dir(be.Edge) if n.startswith("test_")]:
    setattr(Case, name, None)                                   # (they are run where they are)


if __name__ == "__main__":
    unittest.main()
