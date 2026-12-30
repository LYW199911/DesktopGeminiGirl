"""Beside an edge, when she comes out for the mouse, she waves now and then or shows her tail; when the mouse leaves, that
goes at once. (Only the live drawing has the arm and the tail for it.)"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_beside_edge as be, test_top_and_reach as tr
from tests.test_gravity import HAS_QT


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Extras(tr.Case):
    def come(self, what, where="screen", side="left", **cfg):
        p = self.peek(where, side, **cfg)
        p._some_extra = lambda: what
        self.point(p)
        self.ticks(p, 50)
        return p

    def test_she_waves_or_shows_her_tail_and_is_quickly_back(self):
        for where, side in be.PLACES:
            for what in ("wave", "tail"):
                with self.subTest(where=where, side=side, what=what):
                    p = self.come(what, where, side)
                    r = p._rig
                    self.assertEqual((r._gesture.name, r._tail_out), ("wave_out", 0.0) if what == "wave" else (None, 1.0))
                    self.assertTrue(r.lively())
                    self.point(p, False)
                    self.ticks(p, 18 + 18)                      # 0.3 s she waits, 0.3 s she needs
                    self.assertEqual((r._gesture.name, r._tail_out), (None, 0.0))
                    self.assertLess(p._reach, 0.12)
                    p.hide()

    def test_only_for_a_while(self):
        for what in ("wave", "tail"):
            p = self.come(what)
            self.ticks(p, 150)
            self.assertEqual((p._rig._gesture.name, p._rig._tail_out, p._rig._extra, p._curious), (None, 0.0, None, True))

    def test_seldom_and_never_the_same_twice(self):
        p = self.peek()
        did = [p._some_extra() for _ in range(600)]
        self.assertTrue(0.2 < sum(d is not None for d in did) / 600 < 0.4)
        shown = [d for d in did if d]
        self.assertTrue(all(a != b for a, b in zip(shown, shown[1:])))

    def test_carried_off_and_coming_out(self):
        for what in ("wave", "tail"):
            p = self.come(what)
            p._exit_peek_mode()
            self.ticks(p, 14)
            self.assertEqual((p._rig._gesture.name, p._rig._tail_out), (None, 0.0))
            self.ticks(p, 300, lambda: p.current_action_key == "idle")
            p.hide()
            p = self.come(what)
            at = p._shown(0.0).center()
            self.at = at.x(), at.y()
            self.mouse(p, be.QEvent.Type.MouseButtonPress, *self.at)
            self.pull(p, 400, -100, n=15)
            self.assertEqual((p.current_action_key, p._rig._tail_out), ("dangling", 0.0))
            p.hide()

    def test_the_drawn_frames_and_the_top_only_look(self):
        p = self.come("wave", **be.PACKS)
        self.assertFalse(p._rig_active())
        self.assertEqual(p._reach, 1.0)
        p = self.hang()
        p._some_extra = self.fail
        self.point(p)
        self.ticks(p, 60)
        self.assertEqual(p._reach, 1.0)


if __name__ == "__main__":
    unittest.main()
