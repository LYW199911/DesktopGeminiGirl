"""What of her the mouse is on, and what she does when she is touched there."""
import os
import random
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from PyQt6.QtGui import QImage, QPainter, QTransform
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None

PX = 0.27
PARTS = {"ear_L", "ear_R", "head", "face", "hair", "hand", "belly", "tail", "leg", "keep_off"}


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Touch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from ui.live2d_rig import FINER, HagemiRig
        first = HagemiRig()
        if first.side is None or not first.gest:
            raise unittest.SkipTest("without the drawings")
        parts, signs = first._scaled_parts(PX * FINER), dict(first._fx_src)

        def load(rig):
            rig._src, rig._fx_src = {}, dict(signs)
        for name, fake in (("_load_images", load), ("_scaled_parts", lambda _rig, _scale: parts)):    # read and scaled only once
            p = mock.patch.object(HagemiRig, name, fake)
            p.start()
            cls.addClassCleanup(p.stop)

    def rig(self, action="idle", seconds=1.2, **attrs):
        from ui.live2d_rig import HagemiRig
        random.seed(3)
        r = HagemiRig()
        r._rng.seed(1)
        r.look_about = False
        r.prepare(PX)
        for k, v in attrs.items():
            setattr(r, k, v)
        r.set_action(action)
        self.run_for(r, seconds)
        self.paint(r)
        return r

    @staticmethod
    def run_for(r, seconds, each=None):
        for _ in range(round(seconds * 60)):
            r._next_blink = r._next_twitch = 9.0
            r.step(1 / 60)
            if each:
                each(r)

    @staticmethod
    def paint(r):
        img = QImage(int(900 * PX), int(1160 * PX), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        t = QTransform(-1, 0, 0, 1, 864, 0) if r.facing_left else QTransform()
        p = QPainter(img)
        r.paint(p, t * QTransform.fromScale(PX, PX))
        p.end()
        return img.constBits().asstring(img.sizeInBytes())

    def stroke(self, r, part, seconds, each=None):
        def one(r):
            r.touch(part, "stroke", 12.0, 1.0)
            if each:
                each(r)
        self.run_for(r, seconds, one)

    # ---------------------------------------------------------------- where
    def test_parts_when_she_stands(self):
        for left in (False, True):
            r = self.rig(facing_left=left)
            for part, x, y in (("head", 432, 220), ("face", 432, 470), ("ear_L", 640, 150), ("ear_R", 225, 150), ("hair", 120, 600),
                               ("hand", 225, 755), ("belly", 432, 675), ("tail", 740, 890), ("leg", 370, 1050),
                               ("keep_off", 432, 590), ("keep_off", 432, 760), ("keep_off", 370, 900), ("", 20, 1100), ("", 432, -40)):
                with self.subTest(part=part, left=left, x=x, y=y):
                    self.assertEqual(r.part_at(x, y), part)

    def test_parts_in_every_pose(self):
        for action, style in (("walk", "edge"), ("sit_loop", "edge"), ("sit_loop", "floor"), ("sit_loop", "floor_hug"),
                              ("sit_loop", "floor_laptop"), ("happy", "edge"), ("jetpack_fly", "edge")):
            with self.subTest(action=action, style=style):
                r = self.rig(action, sit_style=style)
                seen = {r.part_at(x, y) for x in range(0, 864, 16) for y in range(0, 1150, 16)}
                self.assertLessEqual(seen, PARTS | {""})
                self.assertLessEqual({"", "ear_L", "ear_R", "head", "face", "hair", "hand", "tail", "leg", "keep_off"}, seen)

    def test_nothing_between_chest_and_knee_is_open_to_touch(self):
        r = self.rig()
        for x in range(370, 500, 6):
            for y in [*range(560, 625, 6), *range(730, 930, 6)]:
                self.assertIn(r.part_at(x, y), ("keep_off", "hair", ""), (x, y))

    def test_before_the_first_picture(self):
        from ui.live2d_rig import HagemiRig
        self.assertEqual(HagemiRig().part_at(432, 220), "")

    # ---------------------------------------------------------------- what she does
    def test_untouched_nothing_changes(self):
        r = self.rig()
        self.assertFalse(r.touching())
        self.assertFalse(r.touch("", "click"))
        r.touch("", "end")
        with mock.patch.object(type(r), "_add_touch", side_effect=AssertionError):
            self.run_for(r, 0.5)

    def test_every_touch_shows_and_ends(self):
        plain = self.rig()
        self.run_for(plain, 0.3)
        plain = self.paint(plain)
        for part in sorted(PARTS):
            for how in ("click", "stroke"):
                with self.subTest(part=part, how=how):
                    r = self.rig()
                    if how == "click":
                        self.assertTrue(r.touch(part, how))
                        self.run_for(r, 0.3)
                    else:
                        self.stroke(r, part, 0.3)
                    self.assertTrue(r.touching() and r.lively())
                    self.assertNotEqual(self.paint(r), plain)
                    r.touch(part, "end")
                    self.run_for(r, 9.0)
                    self.assertFalse(r.touching())
                    self.assertEqual((r.pose["dx"], r.pose["expr"], r.pose["gesture"], r.pose["lift"]), (0.0, None, None, (0.0, 0.0)))

    def test_nothing_jumps(self):
        """Any touch after any other: her body never leaps from one frame to the next."""
        rng = random.Random(5)
        for left in (False, True):
            r, was = self.rig(facing_left=left), {}

            def smooth(r):
                now = {k: r.pose[k] for k in ("lean", "tilt", "dx", "squash")} | {"l": r.pose["lift"][0], "r": r.pose["lift"][1]}
                for k, most in (("lean", 2.5), ("tilt", 4.0), ("dx", 12.0), ("squash", 0.03), ("l", 11.0), ("r", 11.0)):
                    self.assertLess(abs(now[k] - was.get(k, now[k])), most, k)
                was.update(now)
            for _ in range(60):
                part = rng.choice(sorted(PARTS))
                if rng.random() < 0.5:
                    r.touch(part, "click")
                    self.run_for(r, rng.uniform(0.05, 0.8), smooth)
                else:
                    self.stroke(r, part, rng.uniform(0.1, 1.5), smooth)

    def test_head(self):
        r = self.rig()
        self.stroke(r, "head", 3.0)
        self.assertGreater(r.pat_amt, 0.9)                 # as long as the hand is there
        self.assertIn("fx_heart", [f[0] for f in r.pose["fx"]])
        r.touch("head", "end")
        self.run_for(r, 1.5)
        self.assertEqual(r.pat_amt, 0.0)
        leans = []
        for way in (14.0, -14.0):
            r = self.rig()
            self.run_for(r, 0.8, lambda r: r.touch("head", "stroke", way, 0.0))
            leans.append(r.roll.x)
        self.assertGreater(leans[0], leans[1] + 4.0)       # goes along with the hand

    def test_only_the_ear_that_is_clicked(self):
        for part, other in (("ear_L", "ear_r"), ("ear_R", "ear_l")):
            r, most = self.rig(), {"ear_l": 0.0, "ear_r": 0.0}

            def see(r):
                for k in most:
                    most[k] = max(most[k], abs(getattr(r, k).x))
            r.touch(part, "click")
            self.run_for(r, 0.5, see)
            self.assertGreater(most.pop("ear_" + part[-1].lower()), 8.0)
            self.assertLess(most[other], 1.0)

    def test_face(self):
        r = self.rig()
        self.assertEqual(r.part_at(360, 480), "face")
        r.touch("face", "click")
        self.run_for(r, 0.2)
        self.assertLess(r.eye_open["R"], 0.2)
        self.assertGreater(r.eye_open["L"], 0.95)
        for _ in range(2):
            r.touch("face", "click")
            self.run_for(r, 0.3)
        self.assertEqual(r.pose["expr"], "puffed")

    def test_a_tail_has_its_limits(self):
        from ui.live2d_rig import TAIL_ENOUGH
        r = self.rig()
        self.stroke(r, "tail", TAIL_ENOUGH - 0.5)
        self.assertEqual(r._tail_away, 0.0)
        self.stroke(r, "tail", 1.5)
        self.assertEqual(r._tail_away, 1.0)
        r.touch("tail", "end")
        self.run_for(r, 6.0)
        self.assertEqual(r._tail_away, 0.0)

    def tail_pixels(self, r):
        self.paint(r)
        return sum(r.part_at(x, y) == "tail" for x in range(-40, 900, 12) for y in range(300, 1150, 12))

    def test_the_tail_swings_to_both_sides(self):
        for action in ("idle", "walk", "sit_loop"):
            for clicks in (1, 2):
                with self.subTest(action=action, clicks=clicks):
                    r = self.rig(action)
                    view, root, tip = r._view, [], []
                    if clicks == 2:
                        r._clicks["tail"] = [1, r.t]
                    r.touch("tail", "click")

                    def see(r):
                        a = r._touched_tail(view, (0.0, 0.0, 0.0))
                        root.append(a[0])
                        tip.append(a[2])
                    self.run_for(r, 1.6, see)
                    self.assertGreater(max(root), 9.0)
                    self.assertLess(min(root), -9.0)
                    self.assertGreater(tip.index(max(tip)), root.index(max(root)))      # the tip comes later
                    self.assertLess(max(map(abs, root[-20:])), max(map(abs, root)))
                    self.run_for(r, 5.0)
                    self.assertFalse(r.touching())

    def test_cross_she_puts_her_tail_away(self):
        for action, style in (("idle", "edge"), ("walk", "edge"), ("sit_loop", "edge"), ("sit_loop", "floor"),
                              ("sit_loop", "floor_laptop"), ("jetpack_fly", "edge")):
            for part, clicks in (("tail", 4), ("keep_off", 1)):
                with self.subTest(action=action, style=style, part=part):
                    r = self.rig(action, sit_style=style)
                    before = self.tail_pixels(r)
                    for _ in range(clicks):
                        r.touch(part, "click")
                        self.run_for(r, 0.1)
                    self.run_for(r, 1.0, lambda r: self.assertIsNone(r._puff.name))      # not bristling as well
                    self.assertLessEqual(self.tail_pixels(r), 0.15 * before)
                    self.run_for(r, 1.8)
                    self.assertEqual(r._tail_away, 1.0)
                    self.run_for(r, 4.0)
                    self.assertEqual(r._tail_away, 0.0)

    def test_hands_off(self):
        """She refuses, more firmly each time, and stroking gets no more than that."""
        r, names = self.rig(), []
        for _ in range(4):
            r.touch("keep_off", "click")
            names.append(r._react[0])
            self.run_for(r, 0.6)
            self.assertEqual(r.pose["expr"], "puffed")
            self.assertNotEqual(r.pose["dx"], 0.0)
            self.assertEqual((r._touch_blush, r.pat_amt), (0.0, 0.0))
            self.run_for(r, 3.0)
        self.assertEqual(names, ["no", "no_more", "no_angry", "no_angry"])
        self.run_for(r, 11.0)
        r.touch("keep_off", "click")
        self.assertEqual(r._react[0], "no")                # forgiven

        r, faces = self.rig(), set()
        self.stroke(r, "keep_off", 6.0, lambda r: faces.add(r.pose["expr"]))
        self.assertLessEqual(faces, {None, "puffed"})
        r = self.rig()
        r.touch("keep_off", "click")
        self.run_for(r, 0.3)
        r.touch("head", "stroke", 9.0, 0.0)
        self.run_for(r, 0.3)
        self.assertEqual(r.pat_amt, 0.0)                   # no smile in the middle of it

    def test_clicks_in_a_row_differ(self):
        for part, least in (("hand", 3), ("belly", 2), ("leg", 2), ("face", 2), ("tail", 2)):
            r, seen = self.rig(), set()
            for _ in range(6):
                r.touch(part, "click")
                seen.add(r._react[0])
                self.run_for(r, 2.2)
            self.assertGreaterEqual(len(seen), least, part)

    def test_busy_she_goes_on(self):
        for action in ("walk", "sit_loop", "game", "jetpack_fly", "peek", "thinking"):
            for part in sorted(PARTS):
                with self.subTest(action=action, part=part):
                    a, b = self.rig(action, 0.6), self.rig(action, 0.6)
                    b.touch(part, "click")
                    self.run_for(a, 0.4)
                    self.run_for(b, 0.4)
                    self.assertEqual(b.action, action)
                    for k in ("gesture", "dx", "lean", "squash", "lift", "hop", "side", "sit", "push"):
                        self.assertEqual(b.pose[k], a.pose[k], k)

    def test_asleep_or_carried_she_takes_no_notice(self):
        for action in ("sleep_loop", "dangling"):
            r = self.rig(action)
            for part in PARTS:
                self.assertFalse(r.touch(part, "click") or r.touch(part, "stroke", 5.0, 0.0))
            self.assertFalse(r.touching())

    def test_speech_keeps_its_mouth(self):
        r = self.rig(talk_level=0.8)
        for part in sorted(PARTS):
            r.touch(part, "click")
            self.run_for(r, 0.4)
            self.assertGreater(r.mouth, 0.7)


if __name__ == "__main__":
    unittest.main()
