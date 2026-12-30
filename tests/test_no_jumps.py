"""No jumps in her picture: hiding at an edge and coming out again, and the way from the live drawing to a frame
pack (curled-up sleep) and back. Looks at the pictures themselves, also at the ones between two steps."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_gravity import HAS_QT, Clock

if HAS_QT:
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QImage, QMouseEvent
    from PyQt6.QtWidgets import QApplication


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class NoJumps(unittest.TestCase):
    def pet(self, second=False, dpr=1.0, **cfg):
        from config_manager import ConfigManager
        import ui.dynamic_pet_widget as dpw
        import ui.pet_gravity as pg
        import ui.pet_travel as pt
        import ui.second_pet as sp
        self.app = NoJumps.app = QApplication.instance() or QApplication([])
        self.clock = Clock()
        base = {"gravity_mode": "normal", "move_locked": False, "walk_enabled": False, "jetpack_fly_enabled": False,
                "dev_desktop_agent_enabled": False, "window_interaction_enabled": False, "live2d_gaze_follow": False,
                "dynamic_idle_style": "live2d_rt", "live2d_rt_actions": True, "pet_pos_x": None, "pet_pos_y": None,
                "second_pet_x": None, "second_pet_y": None, "second_pet_look": "rig", "target_height": 240}
        for p in (mock.patch.object(ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(ConfigManager, "load", lambda s: s.config),      # (never the user's own file)
                  *(mock.patch.object(m, "time", self.clock) for m in (dpw, pg, pt))):
            p.start()
            self.addCleanup(p.stop)
        patch = mock.patch.dict(ConfigManager().config, {**base, **cfg})
        patch.start()
        self.addCleanup(patch.stop)
        p = sp.SecondPet(ConfigManager()) if second else dpw.DynamicDesktopPetWidget()
        p.physics_timer.stop()
        self.addCleanup(p.deleteLater)
        p.devicePixelRatioF = lambda: dpr
        p._move_locked, p._wander_pause_ticks = False, 10 ** 6
        if p._rig is not None:
            p._rig.prepare(dpw.RIG_TO_LOGICAL * p.scale_factor * dpr, wait=True)
        self.edge = p.screen().availableGeometry()
        p.move(self.edge.center().x() - p.width() // 2, p._ground_y())
        p.set_action("idle")
        self.shots = []
        self.steps(p, 2)
        return p

    # ---- what is on the screen ----
    def look(self, p):
        img = QImage(p.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p.render(img, flags=p.RenderFlag.DrawChildren)
        bits = img.constBits()
        bits.setsize(img.sizeInBytes())
        a = np.frombuffer(bits, np.uint8).reshape(img.height(), img.width(), 4)
        g = self.edge
        out = np.zeros((g.height() + 200, g.width(), 4), np.int16)
        x, y = p.x() - g.x(), p.y() - g.y() + 100
        x0, x1, y0, y1 = max(0, x), min(out.shape[1], x + a.shape[1]), max(0, y), min(out.shape[0], y + a.shape[0])
        out[y0:y1, x0:x1] = a[y0 - y:y1 - y, x0 - x:x1 - x]
        self.shots.append(out)

    def steps(self, p, n, until=None):
        """With `until` only the last picture before it and the one at it are looked at (drawing takes the time)."""
        for i in range(n):
            self.clock.t += 1 / 60
            if until and p.actions[p.current_action_key]["loop"] is False:
                self.near_end(p)
            p._step_60fps()
            if until is None:
                self.look(p)
            elif until():
                self.look(p)
                return
        self.assertIsNone(until, "it never came to that")

    def near_end(self, p):
        """The action may be over with the next step: keep the picture before it."""
        fps = p.actions[p.current_action_key]["base_fps"] * p.playback_speed_multiplier
        length = p._rig.action_length(p.current_action_key) if p._rig_active() else None
        count = p.actions[p.current_action_key]["count"] if length is None else round(length * fps)
        if p.current_frame >= count - 1:
            self.look(p)

    @staticmethod
    def change(a, b):
        """From one picture to the other, as a share of all of her (0: none, 2: somewhere else)."""
        return np.abs(a - b).sum() / 4 / max(1, a[..., 3].sum(), b[..., 3].sum())

    def worst(self):
        return max(self.change(a, b) for a, b in zip(self.shots, self.shots[1:]))

    def mouse(self, p, kind, x, y):
        glob = QPointF(x, y)
        ev = QMouseEvent(kind, QPointF(p.mapFromGlobal(glob)), glob, Qt.MouseButton.LeftButton,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        {QEvent.Type.MouseButtonPress: p.mousePressEvent, QEvent.Type.MouseMove: p.mouseMoveEvent,
         QEvent.Type.MouseButtonRelease: p.mouseReleaseEvent}[kind](ev)
        self.look(p)                                # it may well be drawn before the next step

    def body(self, p):
        return p.x() + p.width() / 2 + p._body_off() + p._slide_now()

    # ---- hiding at an edge ----
    def drop(self, p, side):
        """Dragged to the edge and let go, so that half of her is over it."""
        x, y = p.x() + p.width() / 2, p.y() + 60
        self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
        x = self.edge.right() - 20 if side == "right" else self.edge.left() + 20
        self.mouse(p, QEvent.Type.MouseMove, x, y)
        self.steps(p, 20)
        self.shots = self.shots[-1:]
        self.mouse(p, QEvent.Type.MouseButtonRelease, x, y)
        self.assertEqual(p.current_action_key, "peek_enter")
        return x, y

    def in_and_out(self, p, side):
        x, y = self.drop(p, side)
        self.steps(p, 40)
        into = self.worst()
        self.steps(p, 200, lambda: p.current_action_key == "peek")
        self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
        self.mouse(p, QEvent.Type.MouseButtonRelease, x, y)
        self.assertEqual(p.current_action_key, "peek_exit")
        self.shots = []
        self.steps(p, 200, lambda: p.current_action_key == "idle")
        self.assertGreater(len(self.shots), 1)
        at = self.body(p)
        self.steps(p, 25)
        self.assertAlmostEqual(self.body(p), p.x() + p.width() / 2, delta=0.5)      # she and her window are together again
        self.assertAlmostEqual(self.body(p), at, delta=1.5)
        return into, self.worst()

    def test_hides_and_comes_out_without_a_jump(self):
        for side in ("right", "left"):
            for left in (False, True):
                with self.subTest(side=side, facing_left=left):
                    p = self.pet()
                    p._facing_left = left
                    into, out = self.in_and_out(p, side)
                    self.assertLess(into, 0.35)
                    self.assertLess(out, 0.35)

    def test_on_a_sharper_screen_and_for_the_second_pet(self):
        for kw in ({"dpr": 1.5}, {"second": True}):
            with self.subTest(**kw):
                self.assertLess(max(self.in_and_out(self.pet(**kw), "right")), 0.35)

    def test_pulled_out_of_her_hiding_place_she_stays_under_the_mouse(self):
        for side in ("right", "left"):
            with self.subTest(side=side):
                p = self.pet()
                x, y = self.drop(p, side)
                self.steps(p, 200, lambda: p.current_action_key == "peek")
                at = self.body(p)
                self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
                self.shots = self.shots[-1:]
                step = -8 if side == "right" else 8
                self.mouse(p, QEvent.Type.MouseMove, x + step, y)
                self.assertEqual(p.current_action_key, "dangling")
                self.assertAlmostEqual(self.body(p), at + step, delta=1.5)
                self.steps(p, 25)
                self.assertAlmostEqual(self.body(p), at + step, delta=1.5)
                self.shots[0] = np.roll(self.shots[0], step, axis=1)    # (the mouse moved her by that: only peeking out she is narrow)
                self.assertLess(self.worst(), 0.35)

    def test_music_that_changes_its_tempo(self):
        from perception.music_beat import Beat
        p = self.pet()
        beat = Beat(self.clock.t, 0.8)
        p.music_beat = lambda: beat
        turns = []
        for i in range(900):
            if i in (300, 600):
                beat = Beat(self.clock.t + 0.13, 0.4 if i == 300 else 0.9, 1)
            elif self.clock.t - beat.at > 1.0:
                n = beat.count(self.clock.t)
                beat = Beat(beat.at + (n - beat.number) * beat.period, beat.period, n)
            self.clock.t += 1 / 60
            p._step_60fps()
            turns.append(p._music_turn)
            if i in (299, 599, 899):                            # with the beat again
                off = (turns[-1] - beat.count(self.clock.t) - beat.phase(self.clock.t) + 1.0) % 2.0 - 1.0
                self.assertAlmostEqual(off, 0.0, delta=0.06)
        steps = np.diff(turns)[60:] % 2.0
        self.assertGreater(steps.min(), 0.0)                    # never back
        self.assertLess(steps.max(), 1.6 / 60 / 0.4)            # and no leap
        self.assertLess(np.abs(np.diff(steps)).max(), 0.035)

    def test_she_does_not_leap_across_the_screen_to_hide(self):
        p = self.pet()                                          # neither walking nor flying is allowed
        with mock.patch.object(p, "isVisible", lambda: True), mock.patch.object(p, "_near_edge", lambda side: False):
            x = p.x()
            self.assertFalse(p._do_intent_action(("peek", None)))
            self.assertEqual((p.x(), p._is_peeking), (x, False))
        p.move(self.edge.right() - p.width() // 2 - 60, p.y())
        self.assertTrue(p._near_edge("right"))
        with mock.patch.object(p, "isVisible", lambda: True):
            self.assertTrue(p._do_intent_action(("peek", None)))

    # ---- while the frames of an action are read from the disk ----
    def held_back(self, p):
        """She is seen, and no pack arrives before the event returned here is set."""
        import threading
        import ui.dynamic_pet_widget as dpw
        go, read = threading.Event(), dpw.read_sheet
        self.addCleanup(go.set)
        for patch in (mock.patch.object(p, "isVisible", lambda: True),
                      mock.patch.object(dpw, "read_sheet", lambda *a: go.wait(20) and read(*a))):
            patch.start()
            self.addCleanup(patch.stop)
        return go

    def arrive(self, p, go):
        go.set()
        p.actions[p.current_action_key]["read"].result(20)
        self.steps(p, 1)
        self.assertIsNone(p._before)

    def test_the_drawings_before_go_on_until_the_new_ones_are_there(self):
        p = self.pet(dynamic_idle_style="classic", walk_enabled=True)
        go, x = self.held_back(p), p.x()
        p.move_to_focus(x - 200, p.y())
        self.assertEqual(p.current_action_key, "walk_slow")
        self.steps(p, 40)
        self.assertEqual((p.current_frame, p.x()), (0, x))              # the walk has not begun ...
        self.assertGreater(self.change(self.shots[0], self.shots[-1]), 0.0)      # ... and she breathes on
        self.assertLess(self.worst(), 0.35)
        self.arrive(p, go)
        self.steps(p, 40)
        self.assertLess(p.x(), x)

    def test_changing_her_mind_while_they_are_read(self):
        p = self.pet(dynamic_idle_style="classic")
        go = self.held_back(p)
        p.set_action("happy")
        p.set_action("shocked")
        self.assertIs(p._before[0], p.actions["idle"])
        p.set_action("idle")
        self.assertIsNone(p._before)
        p.set_action("happy")
        self.arrive(p, go)
        self.steps(p, 900, lambda: p.current_action_key == "idle")      # shown to its end
        p._evict_unused_actions()
        self.assertEqual([k for k, a in p.actions.items() if a["read"]], [])

    def test_hidden_while_they_are_read(self):
        p = self.pet(dynamic_idle_style="classic")
        self.held_back(p)
        p.set_action("happy")
        p.set_sprite_enabled(False)
        self.assertIsNone(p._before)

    def test_the_live_drawing_goes_on_and_fades_over(self):
        p = self.pet()
        go = self.held_back(p)
        self.nap(p)
        self.assertTrue(p._sleep_curled and p._rig_active())
        self.steps(p, 20)
        self.assertLess(self.worst(), 0.35)
        self.arrive(p, go)
        self.assertFalse(p._rig_active())
        self.steps(p, 25)
        self.assertLess(self.worst(), 0.35)

    def test_actions_with_the_same_drawings_share_them(self):
        p = self.pet(dynamic_idle_style="classic")
        p.set_action("wave")
        self.assertIs(p.actions["wave"]["frames"], p.actions["idle"]["frames"])

    # ---- between the live drawing and a frame pack ----
    def nap(self, p):
        with mock.patch("random.random", lambda: 0.1):          # the curled-up sleep
            p.enter_sleep_animation()
        self.look(p)

    def without_fade(self, p):
        fade, p._fade = p._fade, None
        shots, self.shots = self.shots, []
        self.look(p)
        new, self.shots, p._fade = self.shots[0], shots, fade
        return new

    def cut(self, p):
        """How far apart the two pictures are: the change without a fade."""
        return self.change(self.shots[-1], self.without_fade(p))

    def test_curled_up_sleep_fades_in_and_out(self):
        for dpr in (1.0, 1.5):
            with self.subTest(dpr=dpr):
                p = self.pet(dpr=dpr)
                before = self.shots[-1]
                self.nap(p)
                self.assertFalse(p._rig_active())
                self.assertLess(self.change(self.shots[-1], before), 0.03)      # the first picture is still the old one
                cut = self.cut(p)
                self.steps(p, 25)
                self.assertIsNone(p._fade)
                self.assertLess(self.worst(), 0.3 * cut)
                self.steps(p, 400, lambda: p.current_action_key == "sleep_loop")
                p.wake_from_sleep_animation()
                self.steps(p, 900, lambda: p.current_action_key == "idle")
                self.assertFalse(p._sleep_curled)
                self.assertIsNotNone(p._fade)
                self.shots = self.shots[-2:]                # the last one of the pack, and the first of the fade
                cut = self.cut(p)
                self.steps(p, 25)
                self.assertTrue(p._rig_active())
                self.assertLess(self.worst(), 0.3 * cut)

    def test_she_stays_solid_during_the_fade(self):
        p = self.pet()
        self.nap(p)
        old = self.shots[-1][..., 3]
        self.steps(p, 7)
        mid, new = self.shots[-1][..., 3], self.without_fade(p)[..., 3]
        both = (old > 253) & (new > 253)
        self.assertGreater(both.sum(), 5000)
        self.assertGreater(mid[both].min(), 248)                # nothing of the desktop shines through her

    def test_woken_or_dragged_in_the_middle_of_a_fade(self):
        p = self.pet()
        self.nap(p)
        cut = self.cut(p)
        self.steps(p, 6)
        p.wake_from_sleep_animation()
        self.look(p)
        self.steps(p, 30)
        self.assertLess(self.worst(), 0.4 * cut)
        self.steps(p, 900, lambda: p.current_action_key == "idle")
        self.assertFalse(p._is_sleeping_anim)

        p = self.pet()
        self.nap(p)
        self.steps(p, 4)
        x, y = p.x() + p.width() // 2, p.y() + 60
        off = x - p.x()
        self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
        for i in range(1, 25):
            self.mouse(p, QEvent.Type.MouseMove, x + 5 * i, y - 5 * i)
            self.steps(p, 1)
            self.assertEqual(x + 5 * i - p.x(), off)            # she stays in her place under the mouse
        self.assertEqual((p.current_action_key, p._is_sleeping_anim, p._fade), ("sleep_enter", True, None))

    def test_a_slow_loading_pack_does_not_eat_the_fade(self):
        p = self.pet()
        with mock.patch("random.random", lambda: 0.1):
            p.enter_sleep_animation()
        self.clock.t += 0.4                                     # as long as reading a pack may take
        before = self.shots[-1]
        self.look(p)
        self.assertLess(np.abs(self.shots[-1] - before).max(), 6)
        self.assertIsNotNone(p._fade)

    def test_hearts_are_not_kept_in_the_old_picture(self):
        p = self.pet()
        plain = p._layer(p._paint_now).toImage()
        p.trigger_happy_reaction()
        self.assertEqual(len(p.particles), 7)
        self.assertEqual(p._layer(p._paint_now).toImage(), plain)       # (they are drawn on top, once)

    def test_only_where_it_is_needed(self):
        p = self.pet()
        for key in ("happy", "walk", "thinking", "sit_enter", "idle"):
            p._sit_state = None
            p.set_action(key)
            self.assertIsNone(p._fade, key)                     # the live drawing has its own way from pose to pose
            self.assertEqual(p._slide_now(), 0.0)
        p.enter_sleep_animation()
        p.set_sprite_enabled(False)
        self.assertEqual((p._fade, p._slide_now()), (None, 0.0))
        p.set_sprite_enabled(True)
        p.physics_timer.stop()
        self.assertIsNone(p._fade)
        p.hide()
        second = self.pet(second=True)
        with mock.patch("random.random", lambda: 0.1):
            second.enter_sleep_animation()
        self.assertTrue(second._rig_active())
        self.assertIsNone(second._fade)
        packs = self.pet(dynamic_idle_style="classic")          # frame packs only: as they always were
        packs.enter_sleep_animation()
        self.assertIsNone(packs._fade)


if __name__ == "__main__":
    unittest.main()
