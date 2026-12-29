"""Left alone she glances about now and then; in a jump her hair, skirt and tail move with it."""
import os
import random
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "needs PyQt6")
class LookAbout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        from ui.live2d_rig import HagemiRig
        p = mock.patch.object(HagemiRig, "_load_images", lambda _rig: None)      # (nothing is painted here)
        p.start()
        cls.addClassCleanup(p.stop)

    def rig(self, action="idle", seed=1, **attrs):
        from ui.live2d_rig import HagemiRig
        random.seed(3)
        r = HagemiRig()
        r._rng.seed(seed)
        r.set_action(action)
        for k, v in attrs.items():
            setattr(r, k, v)
        return r

    @staticmethod
    def eyes(r, seconds, fps=60, each=None):
        out = []
        for _ in range(round(seconds * fps)):
            r.step(1 / fps)
            out.append((r.gx, r.gy))
            if each:
                each(r)
        return out

    def test_she_glances_quietly(self):
        for action in ("idle", "sit_loop"):
            for fps in (30, 60):
                with self.subTest(action=action, fps=fps):
                    path = self.eyes(self.rig(action), 240, fps)
                    self.assertEqual(set(path[:int(2.4 * fps)]), {(0.0, 0.0)})        # not at once
                    away = sum(p != (0.0, 0.0) for p in path) / len(path)
                    self.assertTrue(0.08 < away < 0.32, away)
                    # her eyes jump and then rest: they are seldom on their way, and never for long
                    moving = [a != b for a, b in zip(path, path[1:])]
                    self.assertLess(sum(moving) / len(moving), 0.04)
                    longest = max(len(s) for s in "".join("m" if m else " " for m in moving).split())
                    self.assertLessEqual(longest / fps, 0.2)
                    starts = sum(a == (0.0, 0.0) != b for a, b in zip(path, path[1:]))
                    self.assertTrue(12 <= starts <= 40, starts)

    def test_the_mouse_has_her_eyes_at_once(self):
        r = self.rig()
        while r._glance is None or r._glance[2] < 0.3:
            r.step(1 / 60)
        self.assertNotEqual(r.gx, 0.0)
        r.gaze_target = (-0.9 if r.gx > 0 else 0.9, 0.2)
        r.step(1 / 60)
        self.assertIsNone(r._glance)
        self.eyes(r, 0.25)
        self.assertAlmostEqual(r.gx, r.gaze_target[0], delta=0.08)

    def test_when_she_does_not(self):
        from perception.face_track import Face
        for name, action, attrs in (
                ("told where to look", "idle", {"gaze_target": (0.4, 0.1)}), ("asleep", "sleep_loop", {}),
                ("carried", "dangling", {}), ("walking", "walk", {}), ("thinking", "thinking", {}),
                ("smiling eyes", "idle", {"expression": "happy"}), ("drawn eyes", "idle", {"mood": "star"}),
                ("sleepy", "idle", {"mood": "sleepy"}), ("shy looks away already", "idle", {"mood": "shy"}),
                ("talking", "idle", {"talk_level": 0.5}), ("the user's face", "idle", {"face": Face()}),
                ("switched off", "idle", {"look_about": False})):
            with self.subTest(name):
                def check(r):
                    self.assertIsNone(r._glance)
                self.eyes(self.rig(action, **attrs), 30, 30, check)

    def test_two_pets_do_not_look_away_together(self):
        from ui.live2d_rig import HagemiRig
        paths = []
        for _ in range(2):
            random.seed(3)
            paths.append(self.eyes(HagemiRig(), 60, 30))
        self.assertNotEqual(*paths)

    def test_seated_she_looks_ahead(self):
        for left in (False, True):
            r, seen = self.rig("sit_loop", facing_left=left), []
            self.eyes(r, 400, 30, lambda r: seen.append(r._glance[1][0]) if r._glance and r._glance[2] == 0.0 else None)
            ahead = [x * (-1 if left else 1) for x in seen if x]
            self.assertGreater(sum(x > 0 for x in ahead) / len(ahead), 0.55)
            self.assertGreater(min(ahead), -0.4)            # hardly behind her

    def test_a_jump_moves_what_hangs_on_her(self):
        for action, length in (("happy", 2.2), ("shocked", 1.9)):
            for fps in (12, 30, 60, 120):
                with self.subTest(action=action, fps=fps):
                    r, rise, fall, most = self.rig(action), [], [], []

                    def note(r, was=[0.0]):
                        hop = r.pose["hop"]
                        if hop > (25.0 if hop > was[0] else 6.0):
                            (rise if hop > was[0] else fall).append(r.air.at())
                        was[0] = hop
                        most.append(max(abs(s.at()) for s in (r.air, r.air_hair, r.air_tail)))
                    self.eyes(r, length, fps, note)
                    if fps >= 30:               # (fewer pictures hardly show a jump: only the limits count)
                        self.assertLess(min(rise), -0.3)
                        self.assertGreater(max(fall), 0.3)
                    self.assertLessEqual(max(most), 1.15)
                    r.set_action("idle")
                    self.eyes(r, 2.0, fps)
                    self.assertEqual([(s.x, s.v) for s in (r.air, r.air_hair, r.air_tail)], [(0.0, 0.0)] * 3)

    def test_nothing_hangs_loose_without_a_jump(self):
        from ui.live2d_rig import ACTIONS
        for action in ACTIONS:
            if action in ("happy", "shocked", "peek_exit"):     # (she jumps out of hiding)
                continue
            with self.subTest(action):
                def check(r):
                    self.assertEqual((r.air.x, r.air_hair.x, r.air_tail.x), (0.0, 0.0, 0.0))
                self.eyes(self.rig(action), min(ACTIONS[action] or 5.0, 6.0), 60, check)

    def test_lively(self):
        r = self.rig(look_about=False)
        n = []
        self.eyes(r, 60, 60, lambda r: n.append(r.lively()))
        self.assertLess(sum(n) / len(n), 0.2)
        r = self.rig()
        r.step(1 / 60)
        self.assertFalse(r.lively())

        def check(r):
            if r._glance and 0.0 < r._glance[2] < 0.6 * r._glance[3] or r.blink < 0.9 or r.air.x:
                self.assertTrue(r.lively())
        self.eyes(r, 40, 60, check)
        for action in ("happy", "walk", "dangling", "jetpack_fly"):
            r = self.rig(action)
            r.step(1 / 60)
            self.assertTrue(r.lively(), action)
        r = self.rig("happy")
        self.eyes(r, 2.0)
        r.set_action("idle")
        self.eyes(r, 0.33)
        self.assertTrue(r.lively())                # still swinging


if __name__ == "__main__":
    unittest.main()
