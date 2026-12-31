"""The arm she holds things with stays in one piece."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage, QPainter, QTransform
from PyQt6.QtWidgets import QApplication

from ui.live2d_rig import GESTURES, HagemiRig
from ui.rig_palette import group_of

app = QApplication.instance() or QApplication([])


class HoldingArm(unittest.TestCase):
    def drawn(self, t, action="tea"):
        """Which pieces are drawn, and how, `t` seconds into an action."""
        rig, seen, self.turns = HagemiRig(), {}, {}
        rig.prepare(1.0)
        rig.set_action(action)
        for _ in range(round(t * 30)):
            rig.step(1 / 30)
        real = rig._draw

        def draw(painter, pid, tf, *rest, **more):
            seen[pid] = (tf.m31(), tf.m32())
            self.turns[pid] = tf
            real(painter, pid, tf, *rest, **more)
        rig._draw = draw
        shoulder = rig._draw_shoulder

        def arm(painter, side, turn, *rest):
            self.turns["shoulder_" + side] = turn
            shoulder(painter, side, turn, *rest)
        rig._draw_shoulder = arm
        im = QImage(864, 1152, QImage.Format.Format_ARGB32_Premultiplied)
        im.fill(QColor(0, 0, 0, 0))
        p = QPainter(im)
        rig.paint(p, QTransform())
        p.end()
        return seen

    def test_only_the_forearm_lifts_for_a_sip(self):
        low, high = self.drawn(1.0), self.drawn(2.4)
        for side in "LR":
            self.assertLess(abs(low["G:puff_" + side][1] - high["G:puff_" + side][1]), 8)
            self.assertGreater(low["G:fore_" + side][1] - high["G:fore_" + side][1], 50)
            self.assertNotIn("G:hold_" + side, high)

    def test_never_four_arms_while_a_gesture_comes_or_goes(self):
        rig = HagemiRig()
        rig.prepare(1.0)
        shown, real = {}, rig._draw

        def draw(painter, pid, tf, op=1.0, *rest, **more):
            shown[pid] = op
            real(painter, pid, tf, op, *rest, **more)
        rig._draw = draw
        im = QImage(864, 1152, QImage.Format.Format_ARGB32_Premultiplied)
        for name, side, arm in (("shy", "R", "G:shy_R"), ("hide", "L", "G:cover_L"), ("rub_eye", "R", "G:rub_R")):
            for action in (name, "idle"):
                rig.set_action(action)
                for i in range(24):
                    rig.step(1 / 60)
                    shown.clear()
                    p = QPainter(im)
                    rig.paint(p, QTransform())
                    p.end()
                    self.assertEqual(shown.get(arm, 0.0) + shown.get(f"arm_{side}_upper", 0.0), 1.0, (name, action, i))

    def test_a_cheering_hand_is_before_the_star_clip(self):
        rig = HagemiRig()
        rig.prepare(1.0)
        rig.set_action("happy")
        for _ in range(30):
            rig.step(1 / 30)
        order, real = [], rig._draw
        rig._draw = lambda painter, pid, *a, **k: (order.append(pid), real(painter, pid, *a, **k))
        im = QImage(864, 1152, QImage.Format.Format_ARGB32_Premultiplied)
        p = QPainter(im)
        rig.paint(p, QTransform())
        p.end()
        last = {pid: i for i, pid in enumerate(order)}
        self.assertGreater(last["G:cheer_L"], last["hair_clip_star"])

    def test_the_sign_leaves_her_face_free(self):
        rig = HagemiRig()
        board = rig.gest["P:sign"]["bounds"]
        top = GESTURES["sign"]["prop"][2] - board["h"] / 2
        self.assertGreater(top, rig.rig["mouthCenter"][1])

    def test_upper_arm_turns_with_the_sleeve_about_the_shoulder(self):
        for action, t in (("idle", 2.0), ("dangling", 1.3), ("sleep_wake", 1.1)):
            self.drawn(t, action)
            for side, x in (("R", 361.0), ("L", 503.0)):
                arm, sleeve = self.turns["shoulder_" + side], self.turns[f"arm_{side}_upper"]
                self.assertEqual(arm, sleeve)
                at, home = arm.map(x, 580.0), self.turns["torso"].map(x, 580.0)     # the joint stays in the body
                self.assertLess(abs(at[0] - home[0]) + abs(at[1] - home[1]), 6, action)

    def test_pieces_exist_and_take_the_colour_of_the_clothes(self):
        rig = HagemiRig()
        for name in ("hold", "puff", "fore"):
            for side in "LR":
                self.assertIn(f"{name}_{side}", rig.gest)
                self.assertEqual(group_of(f"G:{name}_{side}"), "clothes")
        self.assertIsNone(group_of("G:shoulder_L"))                 # bare skin

    def test_the_fist_reaches_what_it_holds(self):
        rig = HagemiRig()
        for name, g in GESTURES.items():
            if g.get("L") == "hold_L" and "prop" in g:
                b = rig.gest["hold_R"]["bounds"]
                self.assertLess(b["x"], g["prop"][1])


if __name__ == "__main__":
    unittest.main()
