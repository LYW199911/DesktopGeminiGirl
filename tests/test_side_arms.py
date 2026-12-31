"""From the side her arms stay joined to her body."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage, QPainter, QTransform
from PyQt6.QtWidgets import QApplication

from ui.live2d_rig import HagemiRig

app = QApplication.instance() or QApplication([])


class SideArms(unittest.TestCase):
    def parts(self, *names):
        rig = HagemiRig()
        rig.prepare(1.0)
        im = QImage(864, 1152, QImage.Format.Format_ARGB32_Premultiplied)
        im.fill(QColor(0, 0, 0, 0))
        p = QPainter(im)
        for name in names:
            rig._draw(p, "S:" + name, QTransform())
        p.end()
        return im

    def test_no_hollow_under_the_near_arm(self):
        body = self.parts("torso")
        for x, y in ((420, 575), (412, 600), (425, 600), (410, 625), (428, 625)):
            self.assertEqual(body.pixelColor(x, y).alpha(), 255, (x, y))

    def test_far_upper_arm_shows_past_the_body(self):
        arm, body = self.parts("arm_far"), self.parts("torso")
        seen = sum(arm.pixelColor(x, y).alpha() > 200 and body.pixelColor(x, y).alpha() < 50
                   for x in range(500, 560) for y in range(550, 596))
        self.assertGreater(seen, 150)

    def test_far_arm_turns_at_its_own_shoulder(self):
        rig = HagemiRig()
        x, y = rig.side["joints"]["shoulder_far"]
        self.assertEqual(self.parts("arm_far").pixelColor(round(x), round(y)).alpha(), 255)

    def test_far_hand_comes_out_of_its_cuff(self):
        order = HagemiRig().side_order
        self.assertLess(order.index("hand_far"), order.index("arm_far_lower"))

    def test_her_hair_falls_over_the_near_shoulder(self):
        rig = HagemiRig()
        rig.prepare(1.0)
        rig._view, rig._turn_u = "side", 1.0
        calls, draw = [], rig._draw
        rig._draw = lambda p, name, *a, **k: (calls.append((name, p.hasClipping())), draw(p, name, *a, **k))
        drawn = QImage(864, 1152, QImage.Format.Format_ARGB32_Premultiplied)
        drawn.fill(QColor(0, 0, 0, 0))
        p = QPainter(drawn)
        rig.paint(p, QTransform())
        p.end()
        arm = calls.index(("S:arm_near_upper", False))
        self.assertIn(("S:bangs_front", True), calls[arm:])


if __name__ == "__main__":
    unittest.main()
