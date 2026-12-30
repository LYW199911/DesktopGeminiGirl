"""Peeking from behind an edge: only a little of her shows (about half her face, now and then just an ear and her
ahoge), she comes out with a little jump rather than a slide, and both sides are mirror images of each other."""
import os
import random
import sys
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_gravity import HAS_QT
from tests import test_no_jumps

if HAS_QT:
    from PyQt6.QtCore import QPoint


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class PeekPose(test_no_jumps.NoJumps):
    def tick(self, p, n=1):
        for _ in range(n):
            self.clock.t += 1 / 60
            p._step_60fps()

    def seen(self, p):
        """Her pixels on the screen now (alpha > 60)."""
        self.look(p)
        return self.shots.pop()[..., 3] > 60

    def peeking(self, side, height=300):
        """Dragged to the edge of the screen and let go; once she peeks she keeps still until told."""
        p = self.pet(target_height=height)
        whole = self.seen(p)
        p._rig._peek_rng = random.Random(1)
        self.drop(p, side)
        for _ in range(600):
            if p.current_action_key == "peek":
                break
            self.tick(p)
        self.assertEqual(p.current_action_key, "peek")
        p._rig._peek["wait"] = 1e9                      # (she stays as she is until told)
        self.tick(p, 60)
        return p, whole

    @staticmethod
    def box(a):
        ys, xs = np.where(a)
        return xs.min(), xs.max(), ys.min(), ys.max()

    def test_only_a_little_of_her_shows(self):
        for side in ("right", "left"):
            with self.subTest(side=side):
                p, whole = self.peeking(side)
                x0, x1, y0, y1 = self.box(whole)
                a = self.seen(p)
                self.assertLess(a.sum() / whole.sum(), 0.45)                  # was about 0.8
                bx0, bx1, by0, by1 = self.box(a)
                self.assertLess((bx1 - bx0) / (x1 - x0), 0.6)
                head = a[: y0 + int(0.45 * (y1 - y0))].sum()
                self.assertGreater(head / a.sum(), 0.45)                      # mostly her head (and the hair below it)
                self.assertLess(by1, y0 + 0.9 * (y1 - y0))                    # her feet stay behind it

    def test_tucked_in_an_ear_still_shows(self):
        for side in ("right", "left"):
            with self.subTest(side=side):
                p, whole = self.peeking(side)
                half = self.seen(p).sum()
                p._rig._peek.update(to=1.0, wait=1e9)
                self.tick(p, 150)
                a = self.seen(p)
                self.assertGreater(a.sum(), 0.02 * whole.sum())               # something to click on
                self.assertLess(a.sum(), 0.4 * half)
                y0 = self.box(whole)[2]
                self.assertLess(self.box(a)[2] - y0, 0.2 * (self.box(whole)[3] - y0))      # at the top of her head

    def test_she_tucks_in_by_herself_and_comes_out_again(self):
        p, _ = self.peeking("right")
        rig = p._rig
        rig._peek_rng = random.Random(0)
        rig._peek["wait"] = 0.0
        with mock.patch("ui.live2d_rig.PEEK_TUCK_CHANCE", 1.0):
            self.tick(p, 2)
        self.assertEqual(rig._peek["to"], 1.0)
        seen = []
        for _ in range(60 * 25):
            self.tick(p)
            seen.append(rig._peek["d"])
        self.assertEqual(max(seen), 1.0)
        self.assertEqual(min(seen[seen.index(1.0):]), 0.0)          # out again after a while
        steps = np.abs(np.diff(seen))
        self.assertLess(steps.max(), 1 / 60 / 0.5)      # slowly

    def test_the_mouse_on_her_brings_her_out(self):
        p, _ = self.peeking("right")
        p._rig._peek.update(d=1.0, l=1.0, to=1.0, wait=1e9)
        clock = mock.patch("ui.window_side.time.perf_counter", lambda: self.clock.t)
        clock.start()
        self.addCleanup(clock.stop)
        edge = p.mapToGlobal(QPoint(p.width() - 15, int(p.height() - 15 - 250 * p.scale_factor)))
        with mock.patch("ui.dynamic_pet_widget.QCursor.pos", lambda: edge - QPoint(40, 0)):
            self.tick(p, 4)
            self.assertEqual(p._rig._peek["to"], 1.0)               # (only passing over her: nothing)
            self.tick(p, 10)
        self.assertEqual(p._rig._peek["to"], 0.0)
        far = edge - QPoint(600, 0)
        p._rig._peek.update(to=1.0, wait=1e9)
        with mock.patch("ui.dynamic_pet_widget.QCursor.pos", lambda: far):
            self.tick(p, 30)                                        # (gone for 0.3 s)
            p._rig._peek.update(to=1.0, wait=1e9)
            self.tick(p, 30)
        self.assertEqual(p._rig._peek["to"], 1.0)

    def out(self, p, caught=False):
        """Comes out; (body x, hop, squash) of each step, the last ones standing."""
        if caught:
            p._rig.peek_caught = True
        p._exit_peek_mode()
        self.assertEqual(p.current_action_key, "peek_exit")
        track = []
        for _ in range(200):
            self.tick(p)
            track.append((self.body(p), p._rig.pose["hop"], p._rig.pose["squash"]))
            if p.current_action_key == "idle" and len(track) > 90:
                break
        self.tick(p, 20)
        return np.array(track)

    def test_she_jumps_out(self):
        for caught in (False, True):
            for side in ("right", "left"):
                with self.subTest(caught=caught, side=side):
                    p, _ = self.peeking(side)
                    track = self.out(p, caught)
                    x, hop, squash = track.T
                    up = int(np.argmax(hop))
                    self.assertGreater(hop.max(), 30.0)                     # canvas px: a jump, not a slide
                    self.assertGreater(squash[:up].max(), 0.04)             # she crouches first
                    self.assertGreater(squash[up:].max(), 0.03)             # and is pressed down when she lands
                    self.assertLess(np.abs(np.diff(x)).max(), 6.0 * p.scale_factor / 0.8)
                    self.assertAlmostEqual(self.body(p), p.x() + p.width() / 2, delta=0.5)   # stands where she landed
                    self.assertGreater(len(track), 60)                      # about 1.3 s
                    self.assertLess(len(track), 110)

    def test_both_sides_are_mirror_images(self):
        for state in ("half", "tucked"):
            with self.subTest(state=state):
                pics = []
                for side in ("right", "left"):
                    p, _ = self.peeking(side)
                    if state == "tucked":
                        p._rig._peek.update(to=1.0, wait=1e9)
                        self.tick(p, 150)
                    pics.append(self.seen(p))
                (r, l), (rb, lb) = pics, [self.box(a) for a in pics]
                self.assertAlmostEqual(l.sum() / r.sum(), 1.0, delta=0.15)           # (her hair is not symmetric)
                self.assertAlmostEqual(lb[1] - lb[0], rb[1] - rb[0], delta=0.15 * (rb[1] - rb[0]))
                self.assertAlmostEqual(lb[2], rb[2], delta=8)
                self.assertAlmostEqual(lb[3], rb[3], delta=0.15 * (rb[3] - rb[2]))
                w = r.shape[1]
                self.assertEqual((rb[1] >= w - 40, lb[0] <= 40), (True, True))       # each at its own edge

    def test_her_eye_colours_stay_on_their_side_of_the_screen(self):
        """Turned the other way her eye colours are swapped back: the red one stays on the left, the amber one right."""
        for side in ("right", "left"):
            with self.subTest(side=side):
                p, _ = self.peeking(side)
                self.out(p)
                self.assertEqual(p._facing_left, side == "left")
                seen = np.zeros(4, int)                     # red left, red right, amber left, amber right
                for _ in range(12):                         # (she may blink, and her eyes are only a few pixels)
                    self.look(p)
                    b, g, r, a = (c.astype(int) for c in np.moveaxis(self.shots.pop(), -1, 0))
                    left = np.arange(a.shape[1])[None, :] < sum(self.box(a > 200)[:2]) / 2
                    red = (a > 200) & (r > 150) & (g < 80) & (b < 110)
                    amber = (a > 200) & (r > 170) & (g > 110) & (b < 80)
                    seen += [(red & left).sum(), (red & ~left).sum(), (amber & left).sum(), (amber & ~left).sum()]
                    self.tick(p, 5)
                self.assertGreater(seen[0], 4 * seen[1] + 20)
                self.assertGreater(seen[3], 4 * seen[2] + 20)


for _name in dir(test_no_jumps.NoJumps):                              # (only the helpers of those)
    if _name.startswith("test"):
        setattr(PeekPose, _name, None)


if __name__ == "__main__":
    unittest.main()
