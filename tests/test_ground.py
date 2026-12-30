"""The ground goes down to the edge of the screen while something in full screen covers the taskbar, and she with it
(ui/ground.py, GravityMixin._ride_ground). Made-up screens with a made-up taskbar; no window is looked at."""
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_screens as ts
from ui import ground as gr, screens

if ts.QApplication is not None:
    from PyQt6.QtCore import QEvent, QPoint
    from PyQt6.QtGui import QScreen

BAR = 48


@unittest.skipIf(ts.QApplication is None, "needs PyQt6")
class Film(unittest.TestCase):
    reader = ts.OnScreens.reader
    steps, put, on, key = ts.OnScreens.steps, ts.OnScreens.put, ts.OnScreens.on, ts.OnScreens.key

    def setUp(self):
        self.films, self.front, self.bar = set(), 1, BAR
        real, me = QScreen.availableGeometry, self
        kept = QScreen.__dict__["availableGeometry"]
        QScreen.availableGeometry = lambda s: real(s).adjusted(0, 0, 0, -me.bar)
        self.addCleanup(setattr, QScreen, "availableGeometry", kept)
        gr.ground.__init__()
        self.addCleanup(gr.ground.__init__)
        self.looks = 0

        def covered(scrs, unsure):
            self.looks += 1
            return {s.key for s in scrs if s.name in self.films}
        for p in (mock.patch.object(gr, "_covered", covered), mock.patch.object(gr, "_front", lambda: (self.front,)),
                  mock.patch.object(gr, "_passing", lambda f: False)):
            p.start()
            self.addCleanup(p.stop)

    def pet(self, name="A", **cfg):
        p = ts.OnScreens.pet(self, **cfg)
        clock = mock.patch.object(gr, "time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        p._wander_pause_ticks = 10 ** 6
        self.put(p, name)
        self.steps(p, 5)
        return p

    def film(self, *names):
        self.films, self.front = set(names), self.front + 1

    def go(self, p, n=90, until=None):
        """Her height at every step; no step may be a jump."""
        ys = [p.y()]
        self.steps(p, n, until, lambda: ys.append(p.y()))
        self.assertLess(max(abs(a - b) for a, b in zip(ys, ys[1:])), 13, ys)
        return ys

    def sit(self, p, style="floor_hug"):
        self.assertTrue(p.trigger_floor_sit(style=style))
        self.steps(p, 400, lambda: p.current_action_key == "sit_loop")
        p._sit_state["until"] = self.clock.t + 10 ** 6

    def down_and_up(self, p, still, hem=0):
        """The whole way: down, a squash, and up again, while `still()` stays the same."""
        x, up, was = p.x(), p.y(), still()
        self.film(self.on(p))
        ys, squash, low = [up], [], up + BAR - round(hem * p.scale_factor)
        for _ in range(60):
            self.steps(p, 1)
            ys.append(p.y())
            squash.append(p._land_squash())
            self.assertEqual((still(), p._air, p.x()), (was, None, x))
        self.assertEqual(ys, sorted(ys))
        self.assertEqual(ys[-1], low)
        first, last = max(i for i, y in enumerate(ys) if y == up), ys.index(low)
        self.assertLess(first, 25)                              # noticed within 0.4 s
        self.assertTrue(8 <= last - first <= 18, last - first)  # and down in a quarter of a second
        self.assertGreater(max(squash), 0.9)
        self.assertEqual(squash[-1], 0.0)
        self.film()
        ys = self.go(p)
        self.assertEqual(ys, sorted(ys, reverse=True))
        self.assertEqual((ys[-1], still(), p.x()), (up, was, x))

    # ---- on the ground ----
    def test_seated(self):
        from ui.dynamic_pet_widget import FLOOR_SITS
        p = self.pet()
        for style in FLOOR_SITS:
            with self.subTest(style):
                self.sit(p, style)
                self.down_and_up(p, lambda: (p.current_action_key, p._sit_state and p._sit_state["edge"], p._rig.sit_style), 11)
                p._sit_state["until"] = 0.0
                self.steps(p, 400, lambda: p._sit_state is None and p.current_action_key == "idle")

    def test_asleep_standing_and_locked(self):
        for cfg in ({"dynamic_idle_style": "live2d_rt"}, {"dynamic_idle_style": "frames"}):
            with self.subTest(cfg):
                p = self.pet("B", **cfg)
                self.assertEqual(p._rig is None, cfg["dynamic_idle_style"] == "frames")
                self.down_and_up(p, lambda: p.current_action_key)
                p.set_move_locked(True)
                self.down_and_up(p, lambda: p.current_action_key)
                p.set_action("coding")
                self.down_and_up(p, lambda: p._sit_state)
                p.enter_sleep_animation()
                self.steps(p, 400, lambda: p.current_action_key == "sleep_loop")
                self.down_and_up(p, lambda: (p.current_action_key, p._is_sleeping_anim), 7 if p._rig is None or p._sleep_curled else 0)
                p.hide()

    def test_on_foot(self):
        p = self.pet(walk_enabled=True)
        p.move_to_focus(p.x() + 700, p.y())
        self.steps(p, 60)
        x = p.x()
        self.film("A")
        self.go(p, 60)
        self.assertGreater(p.x(), x + 30)
        self.assertEqual((p._nav_state, p.y()), ("walking", p._ground_y()))
        self.steps(p, 2000, lambda: not p._nav_state)
        self.assertEqual(p._soles() + p.y(), 960)

    def test_flying_down_to_it(self):
        p = self.pet(jetpack_fly_enabled=True)
        p.take_off()
        self.steps(p, 900, lambda: p._air == "hover")
        up = p.y()
        self.film("A")
        self.go(p)
        self.assertEqual((p.y(), p._air), (up, "hover"))
        p.land()
        self.steps(p, 60)
        self.film()                                             # it comes up while she is on the way
        self.steps(p, 900, lambda: not p._nav_state and not p._air)
        self.assertEqual((p.y(), p.current_action_key), (p._ground_y(), "idle"))
        self.assertAlmostEqual(p.y() + p._soles(), 960 - BAR, delta=1)

    def test_dropped_and_from_a_window(self):
        p = self.pet()
        self.film("A")
        self.steps(p, 60)
        p.move(p.x(), p.y() - 300)
        self.steps(p, 200)
        self.assertAlmostEqual(p.y() + p._soles(), 960, delta=1)

    # ---- which screen, and changing its mind ----
    def test_only_her_screen(self):
        p = self.pet("A")
        up = p.y()
        self.film("B", "C")
        self.go(p)
        self.assertEqual(p.y(), up)
        self.film("A", "B")
        self.go(p)
        self.assertEqual(p.y(), up + BAR)

    def test_turning_round_on_the_way(self):
        p = self.pet()
        self.sit(p)
        up = p.y()
        for wait in (12, 14, 17, 20, 25, 30, 22, 13, 40, 16):
            self.film(*(() if self.films else ("A",)))
            ys = self.go(p, wait)
            self.assertTrue(up - 3 <= min(ys) and max(ys) <= up + BAR, ys)
            self.assertEqual((p.current_action_key, p._air), ("sit_loop", None))
        self.film("A")
        self.go(p)
        self.assertEqual(p.y(), up + BAR - 7)
        self.film()
        self.go(p)
        self.assertEqual(p.y(), up)

    def test_sits_down_and_gets_up_during_the_film(self):
        """Seated, her shoes would be cut off by the edge of the screen: she is a little higher then."""
        p = self.pet()
        up = p.y()
        self.film("A")
        self.steps(p, 60)
        self.assertEqual(p.y(), up + BAR)
        p.trigger_floor_sit(style="floor_hug")
        ys = self.go(p, 200)
        self.assertEqual((ys[-1], ys), (up + BAR - 7, sorted(ys, reverse=True)))
        self.assertLess(max(a - b for a, b in zip(ys, ys[1:])), 3)
        p._sit_state["until"] = 0.0
        ys = self.go(p, 400)
        self.assertEqual((p._sit_state, ys[-1], ys), (None, up + BAR, sorted(ys)))

    def test_over_to_a_screen_with_a_film(self):
        p = self.pet("A", walk_enabled=True)
        self.film("B")
        self.steps(p, 60)
        self.assertTrue(p.send_to_screen(self.key("B")))
        self.steps(p, 5000, lambda: not p._trip and not p._nav_state and not p._air)
        self.assertEqual(self.on(p), "B")
        self.assertAlmostEqual(p.y() + p._soles(), 1280, delta=1)

    # ---- where the ground is not hers ----
    def test_others_stay(self):
        p = self.pet(dev_desktop_agent_enabled=True, window_interaction_enabled=True)
        p._moved_while_pressed = False
        cases = {"window": lambda: setattr(p, "_sit_state", {"hwnd": 5, "edge": "top", "rel": 0.0, "dpr": 1.0, "until": 1e9, "tick": 0, "detached": False}),
                 "standing on a window": lambda: setattr(p, "_perched_hwnd", 5),
                 "in the hand": lambda: setattr(p, "is_dragging", True),
                 "beside an edge": lambda: (p.enter_peek_mode("left"), self.steps(p, 200))}
        for name, start in cases.items():
            with self.subTest(name), mock.patch.object(p, "_follow_sit_window", lambda fly: None), mock.patch.object(p, "_feel_hand", lambda: None), \
                    mock.patch("perception.window_interaction.get_window_rect", lambda h: {"left": 0}), \
                    mock.patch.object(p, "_perch_spot", lambda r: (p.x(), p.y())):
                self.put(p, "A", 200)
                self.steps(p, 5)
                start()
                y = p.y()
                self.film("A")
                self.assertEqual(set(self.go(p)), {y})
                self.film()
                self.assertEqual(set(self.go(p)), {y})
                p._sit_state, p._perched_hwnd, p.is_dragging, p._is_peeking = None, 0, False, False

    def test_let_go_and_out_from_the_edge_during_the_film(self):
        p = self.pet()
        self.put(p, "A", 200)
        p.enter_peek_mode("left")
        self.steps(p, 200)
        self.film("A")
        self.steps(p, 60)
        p._exit_peek_mode()
        self.steps(p, 400, lambda: not p._is_peeking and p._air is None and p.y() == p._ground_y())
        self.assertAlmostEqual(p.y() + p._soles(), 960, delta=1)
        p.enter_peek_mode("left")
        self.steps(p, 200)
        self.assertAlmostEqual(p.y() + p._soles(), 960, delta=1)
        self.film()
        self.go(p)
        self.assertAlmostEqual(p.y() + p._soles(), 960 - BAR, delta=1)

    def test_anti_gravity(self):
        p = self.pet(gravity_mode="anti")
        for lift in (0, 5, 200):
            self.put(p, "A", dy=lift)
            self.steps(p, 5)
            y = p.y()
            self.film("A")
            self.assertEqual(set(self.go(p)), {y})
            self.film()
            self.assertEqual(set(self.go(p)), {y})
        self.film("A")
        self.steps(p, 60)
        self.put(p, "A")                                        # put down at the edge of the screen
        y = p.y()
        self.steps(p, 5)
        self.film()
        ys = self.go(p)
        self.assertEqual((ys[-1], ys), (y - BAR, sorted(ys, reverse=True)))

    # ---- who goes along ----
    def test_bubble_and_second_pet(self):
        from ui.second_pet import SecondPet
        main = self.pet()
        clock = mock.patch("ui.second_pet.time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        p = SecondPet(main.config_mgr)
        self.addCleanup(p.leave)
        p.physics_timer.stop()
        p.setUpdatesEnabled(False)
        p.show()
        p._wander_pause_ticks = 10 ** 6
        self.put(p, "A", 900)
        self.sit(main)
        main.show_critique("看电影啦喵~", duration_ms=60000)
        for q in (main, p):
            self.steps(q, 60)
        self.assertTrue(main.bubble.isVisible())
        up = main.y(), p.y()
        for names, by in ((("A",), BAR), ((), 0)):
            off = main.bubble.pos() - main.pos()
            self.film(*names)
            for i in range(90):
                self.clock.t += 1 / 60
                if i == 20:
                    p.hop_to(p.x() + 60)                        # in the middle of a hop, too
                main._step_60fps()
                p._step_60fps()
                gap = main.bubble.pos() - main.pos() - off
                self.assertLessEqual(abs(gap.x()) + abs(gap.y()), 1)
            self.assertEqual((main.y(), p.y()), (up[0] + by - (7 if by else 0), up[1] + by))      # (one sits)
        main.bubble.hide()

    # ---- when it counts ----
    def test_looking_is_rare_and_sure(self):
        p = self.pet()
        self.steps(p, 200)
        self.looks = 0
        self.steps(p, 600)                                      # ten seconds in which nothing happens
        self.assertLessEqual(self.looks, 6)
        y = p.y()
        self.film("A")                                          # there for one look only
        self.steps(p, 60, lambda: gr.ground._seen)
        self.film()
        self.assertEqual(set(self.go(p)), {y})
        self.films = {"A"}                                      # the window in front is the same: seen a little later
        self.go(p, 200)
        self.assertEqual(p.y(), y + BAR)
        with mock.patch.object(gr, "_passing", lambda f: True):    # the start menu over the film
            self.film()
            self.go(p, 200)
        self.assertEqual(p.y(), y + BAR)

    def test_a_taskbar_that_hides(self):
        self.bar = 0
        p = self.pet()
        y = p.y()
        self.film("A")
        self.assertEqual(set(self.go(p)), {y})
        self.assertAlmostEqual(y + p._soles(), 960, delta=1)

    def test_never_below_the_screen(self):
        p = self.pet()
        self.film("A")
        self.steps(p, 60)
        self.bar = 0                                            # switched to hiding during the film
        self.steps(p, 300)
        self.assertAlmostEqual(p.y() + p._soles(), 960, delta=1)

    def test_the_game_she_steps_back_for(self):
        import main
        p = self.pet()
        y = p.y()
        c = types.SimpleNamespace(config_mgr={"fullscreen_step_back": True}, pet=p, _game_hwnd=0, _game_shown=0)
        with mock.patch.object(main, "game_in_front", lambda *a: 7):
            gr.ground.leaves = lambda: main.DesktopPetController._hides_on(c)
            self.film("A")
            self.assertEqual(set(self.go(p)), {y})              # she will be gone in a moment
            c._game_shown = 7                                   # called back from the tray: she stays in front of it
            self.go(p, 200)
            self.assertEqual(p.y(), y + BAR)
            c._game_shown, c.config_mgr["fullscreen_step_back"] = 0, False
            self.go(p, 200)
            self.assertEqual(p.y(), y + BAR)


if __name__ == "__main__":
    unittest.main()
