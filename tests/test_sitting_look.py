"""Seated she is calm: her ears do not keep the walking rhythm, and her hair hangs down however far she bends over."""
import math
import os
import random
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from PyQt6.QtGui import QImage, QPainter, QTransform
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Sitting(unittest.TestCase):
    def setUp(self):
        from ui.live2d_rig import HagemiRig
        self.app = Sitting.app = QApplication.instance() or QApplication([])
        random.seed(3)
        self.rig = HagemiRig()
        if self.rig.side is None:
            self.skipTest("no side view")

    def sit(self, style):
        self.rig.sit_style = style
        self.rig.set_action("sit_loop")
        for _ in range(120):
            self.rig.step(1 / 60)

    def ears(self, seconds):
        r, far, fast = self.rig, 0.0, 0.0
        for _ in range(int(seconds * 60)):
            before = r.ear_l.x, r.ear_r.x
            r.step(1 / 60)
            far = max(far, abs(r.ear_l.x), abs(r.ear_r.x))
            fast = max(fast, abs(r.ear_l.x - before[0]) * 60, abs(r.ear_r.x - before[1]) * 60)
        return far, fast

    def test_ears(self):
        self.sit("floor_laptop")
        far, fast = self.ears(60)
        self.assertGreater(far, 3)                  # a small twitch now and then
        self.assertLess(far, 7)
        self.assertLess(fast, 40)
        self.rig.set_action("walk")
        self.assertGreater(self.ears(10)[0], 4)     # walking they still go along

    def test_hair_hangs_down(self):
        r = self.rig
        r.prepare(0.2)
        img = QImage(200, 240, QImage.Format.Format_ARGB32_Premultiplied)
        for style in ("edge", "floor", "floor_laptop", "floor_hug"):
            self.sit(style)
            seen, draw = [], r._draw
            r._draw = lambda p, pid, tf, *a: (seen.append(tf) if pid == "S:back_hair" else None, draw(p, pid, tf, *a))
            p = QPainter(img)
            r.paint(p, QTransform())
            p.end()
            r._draw = draw
            angle = math.degrees(math.atan2(seen[-1].m12(), seen[-1].m11()))
            self.assertLess(abs(angle + 2.0), 3.0, (style, angle))


if __name__ == "__main__":
    unittest.main()
