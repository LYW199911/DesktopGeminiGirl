"""Every arm she raises starts at her shoulder: no gap between the body and the sleeve."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage, QPainter, QTransform
from PyQt6.QtWidgets import QApplication

from ui.live2d_rig import ACTIONS, GESTURES, HagemiRig, _about

app = QApplication.instance() or QApplication([])


def drawn(paint):
    im = QImage(864, 1152, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(QColor(0, 0, 0, 0))
    p = QPainter(im)
    paint(p)
    p.end()
    return im


class GestureShoulders(unittest.TestCase):
    def shown(self, name):
        """The body and the arms of a gesture at rest in it, nothing else."""
        rig = HagemiRig()
        rig.prepare(1.0)
        rig._gesture.name, rig._gesture.k = name, 1.0
        flat = QTransform()

        def paint(p):
            rig._draw_torso(p, flat)
            rig._draw_gesture(p, flat, flat, flat)
        return drawn(paint)

    def solid(self, im, points):
        for x, y in points:
            self.assertGreater(im.pixelColor(x, y).alpha(), 250, (x, y))

    def test_the_drawn_shoulders_reach_the_sleeve(self):
        spots = {"wave_out": [(345, 575), (350, 590), (356, 605)], "cheer": [(345, 560), (345, 580), (340, 590)],
                 "heart": [(345, 575), (340, 585), (350, 595)], "hips": [(348, 572), (354, 590)],
                 "point": [(350, 560), (346, 575), (346, 595)], "poke": [(355, 560), (360, 590)]}
        for name, points in spots.items():
            with self.subTest(name):
                im = self.shown(name)
                self.solid(im, points)
                if "L" in GESTURES[name] or "both" in GESTURES[name]:
                    self.solid(im, [(864 - x, y) for x, y in points])
        self.solid(self.shown("wave"), [(864 - x, y) for x, y in spots["wave_out"]])

    def test_no_round_shoulder_hangs_below_a_raised_arm(self):
        for name, at in (("cheer", (350, 613)), ("point", (351, 609))):
            self.assertLess(self.shown(name).pixelColor(*at).alpha(), 30, name)

    def test_resting_arm_turned_out_stays_joined(self):
        rig = HagemiRig()
        rig.prepare(1.0)
        flat = QTransform()
        for side, sign in (("R", 1.0), ("L", -1.0)):
            x = (lambda v: v) if side == "R" else (lambda v: 864 - v)
            for deg in (25.0, 40.0, 55.0):
                arm = _about(x(361.0), 580.0, rot=sign * deg)

                def paint(p):
                    rig._draw(p, "torso", flat)
                    rig._draw_shoulder(p, side, arm, flat, 1.0)
                im = drawn(paint)
                cuff = arm.map(x(358.0), 605.0)
                for k in (0.15, 0.35, 0.55, 0.75, 1.0):     # from just outside the cuff straight to her body
                    q = round(cuff[0] + (x(358.0) - cuff[0]) * k), round(cuff[1] + (600.0 - cuff[1]) * k)
                    self.assertGreater(im.pixelColor(*q).alpha(), 250, (side, deg, q))

    def test_a_raised_sleeve_has_a_drawn_cuff(self):
        """White frill against pale skin: without a line of its own the two look unconnected."""
        rig = HagemiRig()
        rig.prepare(1.0)
        flat = QTransform()
        for deg, lined in ((0.0, False), (30.0, True)):
            arm = _about(361.0, 580.0, rot=deg)

            def paint(p):
                rig._draw(p, "torso", flat)
                rig._draw(p, "arm_R_upper", arm)
                rig._draw_shoulder(p, "R", arm, flat, 1.0)
            im = drawn(paint)
            x, y = arm.map(348.0, 601.0)
            dark = min(im.pixelColor(round(x) + dx, round(y) + dy).lightness() for dx in range(-3, 4) for dy in range(-3, 4))
            (self.assertLess if lined else self.assertGreater)(dark, 170, deg)

    def test_hands_on_hips_is_no_broader_than_at_rest(self):
        im = self.shown("hips")
        rig = HagemiRig()
        rig.prepare(1.0)
        idle = drawn(lambda p: (rig._draw(p, "torso", QTransform()), rig._draw(p, "arm_R_upper", QTransform())))

        def edge(pic, y):
            return next(x for x in range(200, 432) if pic.pixelColor(x, y).alpha() > 128)
        for y in (560, 570, 600):       # (between them the frill starts, a little higher than at rest)
            self.assertGreaterEqual(edge(im, y), edge(idle, y) - 4, y)

    def test_the_magnifier_arm_has_no_notch_on_the_shoulder(self):
        rig = HagemiRig()
        rig.prepare(1.0)
        flat, arm = QTransform(), _about(352.0, 588.0, rot=38.0)

        def paint(p):
            rig._draw(p, "torso", flat)
            rig._draw_shoulder(p, "R", arm, flat, 1.0)
            rig._draw(p, "G:rock_R", arm)
        im = drawn(paint)
        self.solid(im, [(352, 562), (348, 565), (345, 568), (342, 572), (342, 580)])

    def test_the_actions_still_exist(self):
        for a in ("wave", "heart", "happy", "point", "hips", "poke", "inspect", "dangling", "shocked"):
            self.assertIn(a, ACTIONS)


if __name__ == "__main__":
    unittest.main()
