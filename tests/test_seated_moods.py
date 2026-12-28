"""Seen from the side (seated, walking) her moods can be told apart, as when she stands facing us."""
import os
import random
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import numpy as np
    from PyQt6.QtGui import QImage, QPainter, QTransform
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None

PX = 0.27                       # about her usual size on a screen at 150 %
STYLES = ("edge", "floor", "floor_laptop", "floor_hug")
SIX = ("glad", "curious", "star", "heart", "idea", "drool")      # were all the same as no mood


@unittest.skipIf(QApplication is None, "needs PyQt6 and numpy")
class SeatedMoods(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from ui.live2d_rig import FINER, HagemiRig
        first = HagemiRig()
        parts, signs = first._scaled_parts(PX * FINER), dict(first._fx_src)

        def load(rig):
            rig._src, rig._fx_src = {}, dict(signs)
        for name, fake in (("_load_images", load), ("_scaled_parts", lambda _rig, _scale: parts)):    # read and scaled only once
            p = mock.patch.object(HagemiRig, name, fake)
            p.start()
            cls.addClassCleanup(p.stop)

    def seated(self, mood=None, left=False, style="edge", expression=None, action="sit_loop"):
        from ui.live2d_rig import HagemiRig
        random.seed(3)
        r = HagemiRig()
        if r.side is None or not r.gest:
            self.skipTest("no side view")
        r.prepare(PX)
        r.facing_left, r.sit_style, r.mood = left, style, mood
        r.set_expression(expression)
        r.set_action(action)
        self.run_for(r, 1.5)
        return r

    @staticmethod
    def run_for(r, seconds):
        for _ in range(round(seconds * 60)):
            r._next_blink = r._next_twitch = 9.0        # (the same in every picture)
            r.step(1 / 60)

    def paint(self, r):
        """(picture, ids drawn in order, signs as (name, x, y) in canvas px as seen on the screen)"""
        img = QImage(int(900 * PX), int(1160 * PX), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        base = QTransform.fromScale(PX, PX)
        if r.facing_left:
            base = QTransform(-1, 0, 0, 1, 900, 0) * base
        drawn, signs, draw, put = [], [], r._draw, r._draw_signs
        r._draw = lambda p, pid, tf, op=1.0, half=None: (drawn.append(pid) if op > 0.01 else None, draw(p, pid, tf, op, half))
        r._draw_signs = lambda p, at: (signs.extend((n, c.x() / PX, c.y() / PX) for n, c, _k, a in at if a > 0.01),
                                       drawn.extend(["sign"] * len(at)), put(p, at))
        p = QPainter(img)
        r.paint(p, base)
        p.end()
        del r._draw, r._draw_signs
        a = np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8).reshape(img.height(), img.width(), 4)
        return a.astype(int), drawn, signs

    def test_no_two_moods_look_the_same(self):
        from ui.dynamic_pet_widget import MOOD_FACES
        moods = [None, *MOOD_FACES.values()]
        for left in (False, True):
            seen = {m: self.paint(self.seated(m, left))[0] for m in moods}
            for i, a in enumerate(moods):
                for b in moods[:i]:
                    differ = int((np.abs(seen[a] - seen[b]).max(2) > 40).sum())
                    self.assertGreater(differ, 25, (a, b, left))

    def test_signs_and_mouths_in_every_seat(self):
        from ui.live2d_rig import EXPRESSIONS, MOOD_FX
        for i, style in enumerate(STYLES):
            for j, mood in enumerate(SIX):
                left = bool((i + j) % 2)
                _img, drawn, signs = self.paint(self.seated(mood, left, style))
                self.assertEqual([s[0] for s in signs], [MOOD_FX[mood]] if mood in MOOD_FX else [], (style, mood))
                self.assertEqual(drawn[-1], "sign")                 # in front of her hair and what she wears
                for _name, x, _y in signs:                          # on the side she looks to
                    self.assertTrue(x < 250 if left else x > 650, (style, mood, x))
                want = {"smile_open": "S:mouth_happy", "o": "S:mouth_o"}.get(EXPRESSIONS[mood]["mouth"], "G:mouth_drool")
                self.assertEqual([d for d in drawn if "mouth" in d], [want], (style, mood))

    def test_brows_turn_with_the_mood(self):
        up, angry = self.seated("idea"), self.seated("puffed")
        self.assertLess(up._brow_side[2], -10)
        self.assertGreater(angry._brow_side[0], 10)                 # inner ends down
        self.assertLess(angry._brow_side[1], -10)
        self.assertEqual(self.paint(up)[1].count("S:brow_near"), 2)       # once more through the fringe
        self.assertEqual(self.paint(self.seated())[1].count("S:brow_near"), 1)
        up.mood = None
        self.run_for(up, 1.0)
        self.assertLess(max(map(abs, up._brow_side)), 0.05)

    def test_talking_and_blinking(self):
        r = self.seated("heart")
        r.talk_level = 1.0
        self.run_for(r, 0.3)
        r._blink_t = 0.0
        shut = 1.0
        for _ in range(12):
            r.step(1 / 60)
            shut = min(shut, r.lid)
            _img, drawn, signs = self.paint(r)
            self.assertEqual([d for d in drawn if "mouth" in d], ["S:mouth_a"])
            self.assertEqual(len(signs), 1)
        self.assertLess(shut, 0.05)
        r.talk_level = 0.0
        self.run_for(r, 0.5)
        self.assertIn("S:mouth_happy", self.paint(r)[1])

    def test_seated_the_move_of_the_body_is_only_a_face(self):
        """The widget then shows "happy" or "think" (HagemiRig.set_expression) beside the mood."""
        self.assertEqual([s[0] for s in self.paint(self.seated("heart", expression="happy"))[2]], ["fx_heart"])
        _img, drawn, signs = self.paint(self.seated("curious", expression="think"))
        self.assertEqual([s[0] for s in signs], ["fx_question"])
        self.assertIn("S:mouth_o", drawn)
        _img, drawn, signs = self.paint(self.seated(None, expression="think"))      # waiting for an answer: as before
        self.assertEqual(signs, [])
        self.assertIn("S:mouth_closed", drawn)
        r = self.seated("curious", expression="think", action="idle")               # nor does this change her standing
        self.assertEqual(self.paint(r)[2], [])

    def test_sitting_down_in_the_middle_of_a_mood(self):
        for left in (False, True):
            r = self.seated("heart", left, action="idle")
            places = [self.paint(r)[2]]
            r.set_action("sit_enter")
            for _ in range(54):
                self.run_for(r, 1 / 60)
                places.append(self.paint(r)[2])
            self.assertEqual({len(p) for p in places}, {1})         # one heart all the way, also while the views fade over
            xy = np.array([p[0][1:] for p in places])
            self.assertLess(np.abs(np.diff(xy, axis=0)).max(), 60)  # and it does not jump
            self.assertIsNone(r._signs)

    def test_what_she_wears(self):
        for hat in ("nightcap", "hat_birthday", "hat_santa", "headphones"):
            r = self.seated("puffed", style="floor")
            r.headwear, r.scarf = hat, True
            self.run_for(r, 1.0)
            _img, drawn, signs = self.paint(r)
            self.assertIn("G:O:S:" + hat, drawn)
            self.assertEqual([s[0] for s in signs], ["fx_anger"])
        fly = self.seated("puffed", action="jetpack_fly")
        fly.fly_v = (1.0, 0.0)
        self.run_for(fly, 1.5)
        _img, drawn, _signs = self.paint(fly)
        self.assertIn("G:J:S:goggles", drawn)
        self.assertEqual(drawn.count("S:brow_near"), 1)             # no brows over the goggles

    def test_without_the_front_mouths(self):
        r = self.seated("sad")
        with mock.patch.object(r, "gest", {k: v for k, v in r.gest.items() if "mouth" not in k and "cheeks" not in k}):
            self.assertIn("S:mouth_closed", self.paint(r)[1])


if __name__ == "__main__":
    unittest.main()
