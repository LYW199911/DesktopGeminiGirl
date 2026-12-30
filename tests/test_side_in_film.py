"""She holds on to the side of a window or of the screen, and something goes full screen: she is neither lost nor torn
to and fro, and once it is over she goes back to where the user had put her."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_beside_edge as be
from tests.test_gravity import HAS_QT
from ui import ground as gr

if HAS_QT:
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QScreen

BAR = 48


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class SideInFilm(be.Edge):
    def setUp(self):
        super().setUp()
        real = QScreen.availableGeometry
        kept = QScreen.__dict__["availableGeometry"]
        QScreen.availableGeometry = lambda s: real(s).adjusted(0, 0, 0, -BAR)
        self.addCleanup(setattr, QScreen, "availableGeometry", kept)
        gr.ground.__init__()
        self.addCleanup(gr.ground.__init__)
        self.film, self.front = False, 1
        for name, new in (("_covered", lambda scrs, unsure: {s.key for s in scrs} if self.film else set()),
                          ("_front", lambda: (self.front,)), ("_passing", lambda f: False)):
            p = mock.patch.object(gr, name, new)
            p.start()
            self.addCleanup(p.stop)

    def hold(self, where="window", side="right", **cfg):
        p = self.peek(where, side, **cfg)
        clock = mock.patch.object(gr, "time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        p._wander_pause_ticks = 10 ** 6
        self.ticks(p, 5)
        return p

    def own(self, on):
        """Her window itself goes full screen, or back."""
        s = self.scr.full
        if on:
            self.was, self.rect = self.rect, {"left": round(s[0] * self.scr.k), "top": round(s[1] * self.scr.k),
                                              "width": round(s[2] * self.scr.k), "height": round(s[3] * self.scr.k)}
        else:
            self.rect = self.was
        self.film, self.front = on, self.front + 1
        for call in list(self.hooks.values()):
            call()

    def other(self, on):
        """Another window lies over it in full screen, or is gone."""
        self.film, self.front, self.covered = on, self.front + 1, float(on)

    def watch(self, p, n, until=None):
        """At each step all of what shows of her is on the screen and her body makes no leap; the bubble is on the screen too."""
        def body(): return p.x() + p.width() / 2 + p._body_off() + p._slide_now()
        was = body(), p.y()
        for _ in range(n):
            self.ticks(p, 1)
            now = body(), p.y()
            if p._rig_active() or p.current_action_key != "peek":       # (the drawn frames have her in another place there)
                self.assertLess(abs(now[0] - was[0]), 7.0)
            self.assertLess(abs(now[1] - was[1]), 26)
            was = now
            self.assertGreater(now[0], self.edge.x() - 140 * p.scale_factor)
            self.assertLess(now[0], self.edge.width() + 140 * p.scale_factor)
            self.assertLessEqual(p.y() + p._soles(), self.scr.full[3] + 1)
            self.assertTrue(p.bubble.isVisible())
            self.assertTrue(p.screen().geometry().contains(p.bubble.geometry()), p.bubble.geometry())
            self.assertFalse(p._bar is not None and p._bar.on)
            if until and until():
                return
        self.assertIsNone(until, "it never came to that")

    def beside_it(self, p):
        return p._is_peeking and p.current_action_key == "peek" and p._sink_v == 0.0

    def out(self, p):
        return p.current_action_key == "idle" and p._air is None and p.y() + round(p._soles()) >= self.scr.full[3] - 2

    def test_a_film_and_back(self):
        for film in (self.own, self.other):
            for side in ("right", "left"):
                for cfg in ({}, be.PACKS, {"k": 1.5}):
                    with self.subTest(film=film.__name__, side=side, **cfg):
                        p = self.hold(side=side, **cfg)
                        place = p.pos()
                        film(True)
                        self.watch(p, 400, lambda: self.out(p))         # startled, down to the edge of the screen
                        self.watch(p, 1500)
                        self.assertTrue(self.out(p))
                        film(False)
                        self.watch(p, 500, lambda: self.beside_it(p))
                        self.assertEqual((p.pos(), len(self.hooks)), (place, 1))
                        self.assertFalse(p._peek_timer.isActive())
                        if film == self.own:
                            film(True)                                  # and once more
                            self.watch(p, 400, lambda: self.out(p))
                            film(False)
                            self.watch(p, 500, lambda: self.beside_it(p))
                        p._leave_edges()

    def test_to_and_fro_quickly(self):
        for pause in (3, 12, 30, 50, 80):
            p = self.hold()
            place = p.pos()
            for on in (True, False, True, False):
                self.own(on)
                self.watch(p, pause)
            self.watch(p, 700, lambda: self.beside_it(p))
            self.assertEqual(p.pos(), place, pause)

    def test_with_anti_gravity(self):
        p = self.hold(gravity_mode="anti")
        place = p.pos()
        self.own(True)
        self.watch(p, 300)
        self.assertEqual((p.current_action_key, p.y()), ("idle", place.y()))
        self.own(False)
        self.watch(p, 500, lambda: self.beside_it(p))
        self.assertEqual(p.pos(), place)

    def test_she_walked_away_meanwhile(self):
        p = self.hold(walk_enabled=True)
        place = p.pos()
        self.own(True)
        self.watch(p, 400, lambda: self.out(p))
        p.move_to_focus(p.x() - 200, p.y())
        self.ticks(p, 900, lambda: not p._nav_state)
        self.own(False)
        self.ticks(p, 1200, lambda: self.beside_it(p))
        self.assertEqual(p.pos(), place)

    def test_not_when_the_user_has_other_plans(self):
        def dragged(p):
            self.to(p, p.x() + 120, p.y() - 30)
            self.let_go(p)
        def closed(p): self.was = None
        def moved(p): self.was = {**self.was, "left": self.was["left"] + 60}
        def asleep(p): p.enter_sleep_animation()
        for what in (dragged, closed, moved, asleep):
            with self.subTest(what.__name__):
                p = self.hold()
                self.own(True)
                self.watch(p, 400, lambda: self.out(p))
                what(p)
                self.ticks(p, 60)
                self.own(False)
                self.ticks(p, 400)
                self.assertFalse(p._is_peeking)
                self.assertIsNone(p._home)
                self.assertEqual(self.hooks, {})
                self.assertEqual(p.y(), p._ground_y())

    def test_dragged_out_in_the_middle(self):
        p = self.hold()
        self.own(True)
        self.ticks(p, 10)                                       # still startled
        self.at = p.x() + p.width() // 2, p.y() + 100
        self.mouse(p, QEvent.Type.MouseButtonPress, *self.at)
        self.pull(p, 700, -100)
        self.own(False)
        self.pull(p, 0)
        self.let_go(p)
        self.ticks(p, 400)
        self.assertEqual((p._is_peeking, p._home, p.y()), (False, None, p._ground_y()))

    def test_at_the_edge_of_the_screen_she_stays(self):
        for side in ("left", "right"):
            for cfg in ({}, be.PACKS):
                p = self.hold("screen", side, **cfg)
                place = p.pos()
                for on in (True, False):
                    self.other(on)
                    self.watch(p, 150)
                    self.assertEqual((p.pos(), p.current_action_key), (place, "peek"))

    def test_a_film_on_another_screen(self):
        p = self.hold()
        place = p.pos()
        with mock.patch.object(gr, "_covered", lambda scrs, unsure: {"another"}):
            self.front += 1
            self.watch(p, 200)
        self.assertEqual((p.pos(), p.current_action_key), (place, "peek"))

    # ---- she stays as long as the user likes ----
    def test_there_is_no_end_to_it(self):
        for where, side in be.PLACES:
            p = self.hold(where, side)
            self.assertFalse(p._peek_timer.isActive())
            x = p.x()
            self.clock.t += 200
            for _ in range(10):
                self.ticks(p, 200)
                self.clock.t += 30
            self.assertEqual((p.current_action_key, p.x()), ("peek", x))

    def test_whatever_she_does_or_says(self):
        p = self.hold("screen", "left")
        x = p.x()
        for do in ("hips", "happy", "wave", "shy", "think", "shocked", "popcorn", "read", "tea"):
            p._run_intent(None, do, None)
            p.show_critique("本喵说一句话", duration_ms=4000)
            p.set_speaking(2.0)
            self.ticks(p, 300)
            self.assertEqual((p.current_action_key, p.x(), p._is_peeking), ("peek", x, True), do)
        self.assertFalse(p._peek_timer.isActive())

    def test_where_she_went_by_herself_she_comes_out_again(self):
        p = self.beside(None)
        p.move(-round(200 * p.scale_factor), p._ground_y())
        with mock.patch.object(p, "_hiding_side", lambda: "left"), mock.patch.object(p, "_near_edge", lambda side: True):
            p._intent_blocked = lambda: False
            self.assertTrue(p._do_intent_action(("peek", None)))
        self.assertTrue(p._peek_timer.isActive())
        self.assertLessEqual(p._peek_timer.remainingTime(), 60000)
        p._is_peeking = False
        p.enter_peek_mode("left")
        self.assertTrue(p._peek_timer.isActive())


for name in [n for n in dir(be.Edge) if n.startswith("test_")]:
    setattr(SideInFilm, name, None)                             # (they are run where they are)


if __name__ == "__main__":
    unittest.main()
