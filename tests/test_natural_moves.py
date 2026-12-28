"""Carried by the mouse and thrown, setting off and stopping on foot, going to a window before she pushes it, and
fewer pictures while she only stands there."""
import math
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests.test_no_jumps as nj
from tests.test_gravity import HAS_QT

if HAS_QT:
    from PyQt6.QtCore import QEvent, QPointF


class Pets(unittest.TestCase):
    pet, look, steps, near_end = nj.NoJumps.pet, nj.NoJumps.look, nj.NoJumps.steps, nj.NoJumps.near_end
    change, worst, mouse = staticmethod(nj.NoJumps.change), nj.NoJumps.worst, nj.NoJumps.mouse

    def ticks(self, p, n, until=None):
        """Steps without looking. The places she was at."""
        at = [p.pos()]
        for _ in range(n):
            self.clock.t += 1 / 60
            p._step_60fps()
            at.append(p.pos())
            if until and until():
                return at
        self.assertIsNone(until, "it never came to that")
        return at

    @staticmethod
    def longest(at):
        return max(math.hypot(b.x() - a.x(), b.y() - a.y()) for a, b in zip(at, at[1:]))

    def pick_up(self, p, y=0.3, up=0):
        self.at = p.x() + p.width() // 2, p.y() + int(y * p.height())
        self.mouse(p, QEvent.Type.MouseButtonPress, *self.at)
        self.pull(p, 0, -up / 10 * 60, 10)

    def pull(self, p, vx, vy=0.0, n=20, events=1, look=False):
        """The mouse goes on at (vx, vy) px/s for n steps, and reports it `events` times a step."""
        x, y = self.at
        for i in range(n * events):
            self.at = x + vx * (i + 1) / events / 60, y + vy * (i + 1) / events / 60
            with mock.patch.object(self, "look", lambda p: None):
                self.mouse(p, QEvent.Type.MouseMove, *self.at)
            if (i + 1) % events == 0:
                self.steps(p, 1) if look else self.ticks(p, 1)

    def let_go(self, p):
        self.mouse(p, QEvent.Type.MouseButtonRelease, *self.at)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Carried(Pets):
    def test_the_tilt_follows_the_speed_not_the_number_of_events(self):
        seen = []
        for events in (1, 2, 8):
            p = self.pet()
            self.pick_up(p, up=200)
            self.pull(p, 900, n=24, events=events)
            seen.append(p.tilt_angle)
            self.pull(p, 0, n=40)                               # the mouse stands still (and says so)
            self.assertLess(abs(p.tilt_angle), 1.0)
        self.assertGreater(min(seen), 8.0)
        self.assertLess(max(seen) - min(seen), 0.5)
        p = self.pet()
        self.pick_up(p, up=200)
        self.pull(p, -900, n=24)
        self.ticks(p, 40)                                       # it stands still: no events at all
        self.assertLess(abs(p.tilt_angle), 1.0)

    def test_the_spot_she_is_held_by_stays_under_the_mouse_and_her_feet_trail(self):
        for kw in ({}, {"second": True}, {"dynamic_idle_style": "classic"}):
            for way in (1, -1):
                for hold in (0.25, 0.4):
                    with self.subTest(way=way, hold=hold, **kw):
                        p = self.pet(**kw)
                        self.pick_up(p, hold, up=200)
                        self.pull(p, way * 1200, n=20)
                        held, feet = QPointF(p._drag_pos), QPointF(p.width() / 2, p.height() - 15)
                        on_screen = p._swing().map(held) + QPointF(p.pos())
                        self.assertAlmostEqual(on_screen.x(), self.at[0], delta=1.5)
                        self.assertAlmostEqual(on_screen.y(), self.at[1], delta=1.5)
                        self.assertLess(way * (p._swing().map(feet).x() - feet.x()), -15)

    def test_no_jump_when_let_go_or_caught_in_the_air(self):
        for kw in ({}, {"dpr": 1.25}, {"dpr": 1.5}, {"second": True}):
            with self.subTest(**kw):
                p = self.pet(**kw)
                self.pick_up(p, up=330)
                self.pull(p, 600, -100, n=15)
                tilt = p.tilt_angle
                self.assertGreater(tilt, 5)
                self.look(p)
                self.shots = self.shots[-1:]
                self.let_go(p)                                  # (is drawn at once)
                self.assertLess(self.worst(), 0.03)
                self.assertEqual(p._air, "fall")
                self.ticks(p, 5)
                self.assertGreater(abs(p.tilt_angle), 3)
                self.look(p)
                self.shots = self.shots[-1:]
                self.at = p.x() + p.width() // 2, p.y() + 70
                self.mouse(p, QEvent.Type.MouseButtonPress, *self.at)
                self.assertLess(self.worst(), 0.12)             # (whole pixels)
                self.assertEqual((p._throw, p._fall_v), (None, 0.0))
                at = p.pos()
                self.ticks(p, 20)
                self.assertEqual(p.pos(), at)                   # held: she does not fall

    def test_hidden_or_asleep_in_the_hand(self):
        p = self.pet()
        self.pick_up(p, up=200)
        self.pull(p, 800)
        p.set_sprite_enabled(False)
        p.set_sprite_enabled(True)
        p.physics_timer.stop()
        self.assertFalse(p.is_dragging)
        self.assertEqual((p.tilt_angle, p._held_k), (0.0, 0.0))
        self.ticks(p, 200, lambda: p._air is None and p.y() == p._ground_y())
        p.hide()

        p = self.pet()
        self.pick_up(p, up=200)
        self.pull(p, 800)
        p.enter_sleep_animation()
        self.pull(p, 800)
        self.let_go(p)
        x = p.x()
        at = self.ticks(p, 600, lambda: p._air is None and p.y() >= p._ground_y() - 12)
        self.assertEqual({q.x() for q in at}, {x})              # asleep she only sinks
        self.assertLess(self.longest(at), 13)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Thrown(Pets):
    def fling(self, p, vx, vy=0.0, up=250):
        self.pick_up(p, up=up)
        self.pull(p, vx, vy, 12)
        x = p.x()
        self.let_go(p)
        at = self.ticks(p, 300, lambda: p._air is None)
        self.assertEqual(p.y(), p._ground_y())
        self.assertIsNone(p._throw)
        self.ticks(p, 30)
        self.assertEqual(p.x(), at[-1].x())
        return p.x() - x, at

    def test_she_flies_on_and_lands(self):
        for kw in ({}, {"move_locked": True}, {"second": True}, {"dynamic_idle_style": "classic"}):
            for way in (1, -1):
                with self.subTest(way=way, **kw):
                    p = self.pet(**kw)
                    p._move_locked = bool(kw.get("move_locked"))
                    p.move(p.x() - way * 100, p.y())
                    far, at = self.fling(p, way * 600)
                    self.assertGreater(way * far, 40)
                    self.assertLess(way * far, 200)
                    self.assertLess(abs(at[-1].x() - at[-2].x()), 3)            # no dead stop
                    self.assertLess(abs((at[2].x() - at[1].x()) - way * 9), 4)  # as fast as she was carried
                    p.hide()

    def test_put_down_slowly_or_held_still_first(self):
        p = self.pet()
        self.assertEqual(self.fling(p, 150)[0], 0)
        p = self.pet()
        self.pick_up(p, up=250)
        self.pull(p, 1500, n=8)
        self.ticks(p, 6)                                        # a tenth of a second is enough
        x = p.x()
        self.let_go(p)
        self.ticks(p, 300, lambda: p._air is None)
        self.assertEqual(p.x(), x)

    def test_never_off_the_screen(self):
        for vx, vy in ((9000, 0), (-9000, 0), (0, -9000), (6000, -6000), (-6000, 3000)):
            with self.subTest(vx=vx, vy=vy):
                p = self.pet()
                g, pad = self.edge, int(200 * p.scale_factor)
                self.pick_up(p, up=200)
                p._drag_v = (vx, vy)
                with mock.patch.object(p, "_can_hide", lambda side: False):
                    self.let_go(p)
                at = self.ticks(p, 400, lambda: p._air is None)
                self.assertGreaterEqual(min(q.x() for q in at), g.x() - pad)
                self.assertLessEqual(max(q.x() for q in at), g.x() + g.width() - p.width() + pad)
                self.assertGreaterEqual(min(q.y() for q in at), g.y() - 22 * p.scale_factor - 1)
                self.assertLess(self.longest(at), 36)
                self.assertEqual(p.y(), p._ground_y())

    def test_with_anti_gravity_she_stays_where_she_is_let_go(self):
        p = self.pet(gravity_mode="anti")
        self.pick_up(p, up=200)
        self.pull(p, 900, n=12)
        at = p.pos()
        self.let_go(p)
        self.ticks(p, 60)
        self.assertEqual((p.pos(), p._air), (at, None))
        self.assertLess(abs(p.tilt_angle), 0.5)

    def test_from_below_the_ground_line_she_hops_up(self):
        for sleeping in (False, True):
            with self.subTest(sleeping=sleeping):
                p = self.pet()
                if sleeping:
                    p.enter_sleep_animation()
                self.pick_up(p, 0.2, up=-60)
                self.ticks(p, 10)
                self.assertEqual(p.y(), p._ground_y() + 60)
                self.let_go(p)
                at = self.ticks(p, 200, lambda: p._air is None and p.y() <= p._ground_y())
                self.assertEqual(p.y(), p._ground_y())
                self.assertLess(self.longest(at), 12)
                self.assertGreater(min(q.y() for q in at), p._ground_y() - 12)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class OnFoot(Pets):
    def walk(self, p, far):
        x = p.x()
        with mock.patch("random.random", lambda: 0.9):
            p.move_to_focus(x + far, p.y())
        self.assertEqual(p._nav_state, "walking")
        while p._rig is not None and (p._rig._view != "side" or p._rig._turn_u < 0.5):
            self.ticks(p, 1)
            self.assertEqual(p.x(), x)                          # she turns before she goes
        at = self.ticks(p, 2000, lambda: p._nav_state is None)
        self.assertEqual(p.x(), x + far)
        return [abs(b.x() - a.x()) for a, b in zip(at, at[1:])]

    def test_sets_off_and_stops(self):
        for kw in ({}, {"second": True}, {"dynamic_idle_style": "classic"}):
            for far in (150, -300, 430):
                with self.subTest(far=far, **kw):
                    p = self.pet(walk_enabled=True, **kw)
                    p.move(self.edge.x() + (20 if far > 0 else 350), p.y())
                    v = self.walk(p, far)
                    mid = sum(v[len(v) // 3:2 * len(v) // 3]) / (len(v) // 3)
                    self.assertLess(sum(v[:8]) / 8, 0.5 * mid)
                    self.assertLess(sum(v[-6:]) / 6, 0.6 * mid)
                    p.hide()

    def test_short_ways(self):
        p = self.pet(walk_enabled=True)
        for far in (13, -14, 20):
            self.walk(p, far)
            self.ticks(p, 60)

    def test_after_a_stop_on_the_way_she_starts_again(self):
        p = self.pet(walk_enabled=True)
        p.move(self.edge.x() + 20, p.y())
        x = p.x()
        p.move_to_focus(x + 430, p.y())
        self.ticks(p, 60)
        self.assertGreater(p._walk_v, 1.0)
        p.set_action("happy")
        self.ticks(p, 3)
        self.assertEqual(p._walk_v, 0.0)
        p.set_action(p._nav_walk_action)
        self.ticks(p, 2000, lambda: p._nav_state is None)
        self.assertEqual(p.x(), x + 430)

    def test_her_legs_go_as_fast_as_the_ground(self):
        p = self.pet(walk_enabled=True)
        p.move(self.edge.x() + 20, p.y())
        p.move_to_focus(p.x() + 430, p.y())
        import ui.dynamic_pet_widget as dpw
        k = dpw.RIG_TO_LOGICAL * p.scale_factor
        off = []
        for _ in range(600):
            self.ticks(p, 1)
            if p._nav_state is None:
                break
            if p._walk_v > 0.8:
                off.append(abs(p._rig._walk_speed * k / (p._walk_v * 62.5) - 1.0))
        self.assertLess(sum(off) / len(off), 0.15)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class AtAWindow(Pets):
    def setUp(self):
        import perception.window_interaction as wi
        import ui.dynamic_pet_widget as dpw
        import ui.screens as sc
        self.rect, self.k = {"left": 450, "top": 300, "width": 260, "height": 500}, 1.0

        def goes(hwnd, x, y):
            self.rect.update(left=x, top=y)
            return True
        real = sc.of
        for o, name, new in ((wi, "list_interactable_windows", lambda *a, **k: [{"hwnd": 7, "title": "x", "process": "x", "rect": dict(self.rect)}]),
                             (wi, "get_window_rect", lambda h: dict(self.rect) if self.rect else None), (wi, "move_window_pos", goes),
                             (wi, "get_virtual_screen_bounds_px", lambda: (0, 0, 1600, 900)), (wi, "remember_window_origin", lambda *a: None),
                             (sc, "of", lambda *a: real(*a)._replace(k=self.k)), (dpw, "of", lambda *a: real(*a)._replace(k=self.k))):
            patch = mock.patch.object(o, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def pet_here(self, **kw):
        p = self.pet(**{"dev_desktop_agent_enabled": True, "walk_enabled": True, "jetpack_fly_enabled": True, **kw})
        p.move(self.edge.x() - 60, p._ground_y())
        self.ticks(p, 1)
        return p

    def go(self, p, mode="push", announce=False):
        at = p.pos()
        ok = getattr(p, "trigger_window_" + mode)(announce=announce)
        self.assertEqual(p.pos(), at)                           # never there at once
        return ok

    def test_on_foot_to_a_window_that_reaches_down_to_her(self):
        p = self.pet_here()
        left = self.rect["left"]
        self.assertTrue(self.go(p))
        self.assertEqual((p._nav_state, self.rect["left"]), ("walking", left))
        at = self.ticks(p, 3000, lambda: p._carry_state is not None)
        self.assertEqual(p.current_action_key, "push_start")
        self.assertEqual(self.rect["left"], left)               # it waits for her
        self.assertAlmostEqual(p.x() + p.width() - 240 * p.scale_factor, left, delta=2)
        at += self.ticks(p, 600, lambda: p.current_action_key == "idle")
        self.assertGreater(self.rect["left"], left + 50)
        self.assertLess(self.longest(at), 7)
        self.assertEqual(p.y(), p._ground_y())

    def test_scaled_screens(self):
        self.rect.update(left=600, top=360, width=300, height=700)
        for k in (1.25, 1.5):
            with self.subTest(scaling=k):
                self.k, self.rect["left"] = k, 600
                p = self.pet_here()
                self.assertTrue(self.go(p))
                self.ticks(p, 3000, lambda: p._carry_state is not None)
                self.assertAlmostEqual(p.x() + p.width() - 240 * p.scale_factor, 600 / k, delta=2)
                p.hide()

    def test_flies_to_a_window_high_up_and_carries_one(self):
        self.rect.update(top=40, height=200)
        for mode in ("push", "carry"):
            with self.subTest(mode=mode):
                self.rect.update(left=450, top=40)
                p = self.pet_here()
                self.assertTrue(self.go(p, mode))
                self.assertEqual(p._nav_state, "jetpack_start")
                at = self.ticks(p, 3000, lambda: p._carry_state is not None)
                at += self.ticks(p, 900, lambda: p._carry_state is None)
                self.assertLess(self.longest(at), 14)
                self.assertGreater(self.rect["left"], 500)
                p.hide()

    def test_where_she_may_not_go_she_stays_unless_asked(self):
        p = self.pet_here(walk_enabled=False, jetpack_fly_enabled=False)
        self.assertFalse(self.go(p))
        self.assertEqual((p._nav_state, p._sit_nav, p._carry_state), (None, None, None))
        self.assertTrue(self.go(p, announce=True))
        self.assertLess(self.longest(self.ticks(p, 3000, lambda: p._carry_state is not None)), 7)
        self.rect.update(left=450, top=40, height=200)
        p = self.pet_here(jetpack_fly_enabled=False)
        self.assertFalse(self.go(p))                            # up there she only gets by flying
        p = self.pet_here()
        p._move_locked = True
        self.assertFalse(self.go(p) or self.go(p, announce=True) or self.go(p, "carry", True))

    def test_the_window_moves_or_goes_meanwhile(self):
        p = self.pet_here()
        self.go(p)
        self.ticks(p, 60)
        self.rect["left"] += 60
        self.ticks(p, 3000, lambda: p._carry_state is not None)
        self.assertAlmostEqual(p.x() + p.width() - 240 * p.scale_factor, self.rect["left"], delta=2)
        self.rect.update(left=450)
        p = self.pet_here()
        self.go(p)
        self.ticks(p, 60)
        self.rect.clear()
        self.ticks(p, 3000, lambda: p._nav_state is None)
        self.ticks(p, 60)
        self.assertEqual((p.current_action_key, p._carry_state, p._sit_nav, p.y()), ("idle", None, None, p._ground_y()))

    def test_stopped_on_the_way(self):
        for stop in ("press", "lock", "abort"):
            with self.subTest(stop=stop):
                p = self.pet_here()
                self.go(p)
                self.ticks(p, 60)
                if stop == "press":
                    self.pick_up(p, up=60)
                    self.ticks(p, 6)
                    self.let_go(p)
                elif stop == "lock":
                    p.set_move_locked(True)
                else:
                    p.abort_dev_actions()
                self.ticks(p, 200)
                self.assertEqual((p._sit_nav, p._carry_state, p._nav_state, p.current_action_key), (None, None, None, "idle"))
                p.hide()

    def test_asked_while_she_sits_she_gets_up_first(self):
        p = self.pet_here()
        self.assertTrue(p.trigger_floor_sit())
        self.assertFalse(self.go(p))
        self.assertTrue(self.go(p, announce=True))
        self.ticks(p, 4000, lambda: p._carry_state is not None)
        self.assertIsNone(p._sit_state)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class FewerPictures(Pets):
    def pet(self, **kw):
        p = super().pet(**kw)
        if p._rig is not None:
            p._rig.lively = lambda: False                       # (no blink or glance in between, they come at random)
        return p

    def pictures(self, p, n=60, each=None):
        with mock.patch.object(p, "update", mock.Mock()) as drawn:
            for _ in range(n):
                if each:
                    each()
                self.ticks(p, 1)
        return drawn.call_count

    def test_half_of_them_while_she_stands_there(self):
        for kw in ({}, {"second": True}, {"dynamic_idle_style": "classic"}):
            with self.subTest(**kw):
                p = self.pet(**kw)
                self.ticks(p, 90)
                self.assertEqual(self.pictures(p), 30)
                p.hide()

    def test_the_second_pet_moves_smoothly_and_speaks_at_half(self):
        p = self.pet(second=True, walk_enabled=True)
        p.set_speaking(3000)
        self.assertEqual(self.pictures(p, 40), 20)
        p.move_to_focus(p.x() + 150, p.y())
        self.assertEqual(self.pictures(p, 40), 40)

    def test_all_of_them_when_something_happens(self):
        p = self.pet(walk_enabled=True)

        def after(what):
            for _ in range(300):
                self.ticks(p, 1)
            self.assertEqual(self.pictures(p, 40), 20)
            what()
            self.assertGreaterEqual(self.pictures(p, 40), 39)
        after(lambda: p.set_speaking(3000))
        after(lambda: p.set_emotion("sad", 9000))
        after(lambda: p._express("thinking"))
        after(lambda: p._rig.pat())
        after(lambda: p.set_outfit(headwear="hat_santa"))
        after(lambda: setattr(p, "_facing_left", not p._facing_left))
        after(lambda: p.trigger_gesture("wave"))
        after(lambda: p.move_to_focus(p.x() + 150, p.y()))
        self.ticks(p, 800)
        p._wander_pause_ticks = 10 ** 6                         # (arriving sets it anew: no walk of her own now)
        after(lambda: self.pick_up(p, up=50))
        self.assertEqual(self.pictures(p, 40), 40)              # in the hand always
        self.let_go(p)
        self.assertGreaterEqual(self.pictures(p, 40), 40)

    def test_all_of_them_while_she_blinks_or_looks_about(self):
        p = self.pet()
        self.ticks(p, 90)
        p._rig.lively = lambda: True
        self.assertEqual(self.pictures(p, 20), 20)
        p._rig.lively = lambda: False
        self.assertIn(self.pictures(p, 20), (10, 11))           # and back to half at once

    def test_her_movement_goes_on_at_the_old_pace(self):
        p = self.pet()
        self.ticks(p, 90)
        with mock.patch.object(p._rig, "step", mock.Mock()) as steps:
            self.ticks(p, 60)
        self.assertEqual(steps.call_count, 60)


if __name__ == "__main__":
    unittest.main()
