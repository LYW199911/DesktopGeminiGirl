import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    HAS_QT = True
except ImportError:
    HAS_QT = False


class Clock:
    """Stands in for `time` in the pet's modules: 1/60 s per step."""

    def __init__(self):
        self.t = 1000.0

    def perf_counter(self):
        return self.t

    time = perf_counter


class Reader:
    """Reads the frame packs in place of the threads: the clock of the tests runs far faster than the disk.
    later: so many times "not yet" first."""

    def __init__(self, later=0):
        self.later = later

    def submit(self, read, *sheet):
        left = iter(range(self.later))
        return SimpleNamespace(done=lambda: next(left, None) is None, result=lambda: read(*sheet))


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Gravity(unittest.TestCase):
    def pet(self, **cfg):
        from config_manager import ConfigManager
        import ui.dynamic_pet_widget as dpw
        import ui.pet_gravity as pg
        self.app = Gravity.app = QApplication.instance() or QApplication([])
        self.clock = Clock()
        base = {"gravity_mode": "normal", "move_locked": False, "walk_enabled": False, "jetpack_fly_enabled": False,
                "dev_desktop_agent_enabled": False, "window_interaction_enabled": False,
                "dynamic_idle_style": "live2d_rt", "pet_pos_x": None, "pet_pos_y": None, "target_height": 240}
        for p in (mock.patch.object(ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(ConfigManager, "load", lambda s: s.config),      # (never the user's own file)
                  mock.patch.object(dpw, "_reader", Reader()), mock.patch.object(dpw, "time", self.clock), mock.patch.object(pg, "time", self.clock)):
            p.start()
            self.addCleanup(p.stop)
        patch = mock.patch.dict(ConfigManager().config, {**base, **cfg})     # before she loads her drawings
        patch.start()
        self.addCleanup(patch.stop)
        p = dpw.DynamicDesktopPetWidget()
        p.physics_timer.stop()
        self.addCleanup(p.deleteLater)
        p._gravity_seen = p.gravity_mode()
        p._move_locked = bool(cfg.get("move_locked"))
        p._air = None
        p.move(300, p._ground_y())
        p.set_action("idle")
        self.steps(p, 2)
        return p

    def steps(self, p, n, until=None):
        for i in range(n):
            self.clock.t += 1 / 60
            p._step_60fps()
            if until and until():
                return i + 1
        return n

    def mouse(self, p, kind, x, y):
        glob = QPointF(x, y)
        ev = QMouseEvent(kind, QPointF(p.mapFromGlobal(glob)), glob, Qt.MouseButton.LeftButton,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        {QEvent.Type.MouseButtonPress: p.mousePressEvent, QEvent.Type.MouseMove: p.mouseMoveEvent,
         QEvent.Type.MouseButtonRelease: p.mouseReleaseEvent}[kind](ev)

    def on_a_window(self, k, top=600):
        """Dropped on the top edge of a window (Win32's physical px) on a screen with scaling `k`."""
        import perception.window_interaction as wi
        import ui.dynamic_pet_widget as dpw
        import ui.screens as sc
        p = self.pet(dev_desktop_agent_enabled=True, window_interaction_enabled=True)
        scr = sc.of(p.screen())._replace(k=k)
        self.rect = {"left": 150, "top": top, "width": 900, "height": 500}
        win = {"hwnd": 77, "title": "x", "process": "x.exe", "rect": self.rect}
        for o, name, new in ((sc, "of", lambda *a: scr), (dpw, "of", lambda *a: scr), (dpw, "now", lambda: [scr]),
                             (wi, "get_interactable_window", lambda *a: win), (wi, "get_window_rect", lambda h: dict(self.rect))):
            patch = mock.patch.object(o, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.drag(p, int(top / k - self.feet(p) + 10), int(500 / k - p.x() - p.width() / 2))
        self.mouse(p, QEvent.Type.MouseButtonRelease, p.x() + p.width() // 2, p.y() + p.height() // 2)
        return p

    @staticmethod
    def feet(p):
        return p.y() + p._soles()

    def test_on_a_window_edge_at_every_scaling(self):
        for k in (1.0, 1.25, 1.5, 2.0):
            with self.subTest(scaling=k):
                p = self.on_a_window(k)
                self.assertEqual(p._perched_hwnd, 77)
                self.assertAlmostEqual(self.feet(p), 600 / k, delta=1)
                x = p.x()
                self.steps(p, 30)                               # the window stays: so does she
                self.assertAlmostEqual(p.x(), x, delta=1)
                self.assertAlmostEqual(self.feet(p), 600 / k, delta=1)
                self.rect.update(left=270, top=540)             # it moves: she rides along
                self.steps(p, 30)
                self.assertAlmostEqual(p.x(), x + 120 / k, delta=1.5)
                self.assertAlmostEqual(self.feet(p), 540 / k, delta=1)

    def test_no_gap_between_her_and_the_window(self):
        p = self.on_a_window(1.0)
        self.steps(p, 30)
        im = p.grab().toImage()
        k = im.devicePixelRatio()
        low = max(y for y in range(im.height()) if sum(im.pixelColor(x, y).alpha() > 120 for x in range(im.width())) > 6)
        self.assertAlmostEqual(p.y() + low / k, 600, delta=5)

    def test_her_window_goes_while_she_sits_on_it(self):
        import perception.window_interaction as wi
        p = self.on_a_window(1.0)
        p._sit_state = {"hwnd": 0, "edge": "floor", "rel": 0.0, "dpr": 1.0, "until": 1e12, "tick": 0, "detached": False}
        with mock.patch.object(wi, "get_window_rect", lambda h: None):
            self.steps(p, 200)
        self.assertIsNone(p._sit_state)
        self.assertIsNone(p._air)                               # (not hanging there and struggling)
        self.assertNotEqual(p.current_action_key, "dangling")
        self.assertEqual(p.y(), p._ground_y())

    def test_moves_in_the_same_instant_as_the_window(self):
        import perception.window_interaction as wi
        hooks, n = {}, iter(range(1, 9))

        def watch(hwnd, call):
            k = next(n)
            hooks[k] = hwnd, call
            return k
        with mock.patch.object(wi, "watch_window_moves", watch), mock.patch.object(wi, "unwatch_window_moves", lambda h: hooks.pop(h, None)):
            p = self.on_a_window(1.0)
            self.steps(p, 2)
            (hwnd, moved), = hooks.values()
            self.assertEqual(hwnd, 77)
            x, y = p.x(), p.y()
            for i in range(1, 30):                              # dragged along, no step of her own in between
                self.rect.update(left=150 + 7 * i, top=600 - 3 * i)
                moved()
                self.assertEqual((p.x() - x, p.y() - y), (7 * i, -3 * i))
            self.mouse(p, QEvent.Type.MouseButtonPress, p.x() + p.width() // 2, p.y() + p.height() // 2)
            self.steps(p, 2)
            self.assertEqual(hooks, {})                         # taken off it: she does not look after it any more
            self.mouse(p, QEvent.Type.MouseButtonRelease, p.x() + p.width() // 2, p.y() + p.height() // 2)

    def test_walking_on_a_window_edge(self):
        p = self.on_a_window(1.5)
        p.move(p.x() + 60, p.y())
        self.assertFalse(p._repin_perch())                      # still on it: she stays at the new spot
        x = p.x()
        self.steps(p, 30)
        self.assertAlmostEqual(p.x(), x, delta=1)
        p.move(round(1050 / 1.5 - p.width() / 2) + 5, p.y())    # past its right end
        p._repin_perch()
        self.assertEqual(p._perched_hwnd, 0)

    def test_her_window_goes_to_a_screen_with_another_scaling(self):
        import ui.dynamic_pet_widget as dpw
        import ui.screens as sc
        p = self.on_a_window(1.5)
        a = sc.Scr("a", (0, 0, 1707, 960), (0, 0, 1707, 920), 1.5, True)
        b = sc.Scr("b", (2560, 0, 1920, 1080), (2560, 0, 1920, 1040), 1.0)
        off = p._perched_win_offset[0]
        with mock.patch.object(dpw, "now", lambda: [a, b]):
            x, y = p._perch_spot({**self.rect, "left": 2700, "top": 500})
        self.assertAlmostEqual(x + p.width() / 2, 2700 + off, delta=1)
        self.assertAlmostEqual(y + p._soles(), 500, delta=1)

    def drag(self, p, dy, dx=0):
        x, y = p.x() + p.width() // 2, p.y() + p.height() // 2
        self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
        for i in range(1, 11):
            self.mouse(p, QEvent.Type.MouseMove, x + dx * i // 10, y + dy * i // 10)
            self.steps(p, 1)
            self.assertEqual(p.current_action_key, "dangling")
        self.steps(p, 6)                                        # held still, then let go: she is not thrown
        self.mouse(p, QEvent.Type.MouseButtonRelease, x + dx, y + dy)

    def test_dropped_falls_to_the_taskbar(self):
        for style in ("live2d_rt", "classic"):
            p = self.pet(dynamic_idle_style=style)
            p.reload_textures()
            ground = p._ground_y()
            self.drag(p, -300)
            self.assertEqual(p.current_action_key, "dangling")
            last, seen = p.y(), []
            n = self.steps(p, 200, lambda: seen.append(p.y()) or p._air is None)
            self.assertLess(n, 60)
            self.assertEqual(seen, sorted(seen))
            self.assertGreater(seen[0], last - 1)
            self.assertEqual(p.y(), ground)
            self.steps(p, 3)
            self.assertEqual(p.current_action_key, "idle")
            geom = p.screen().availableGeometry()
            self.assertAlmostEqual(p.y() + 15 + 323 * p.scale_factor, geom.y() + geom.height(), delta=1)

    def test_anti_gravity_stands_where_dropped(self):
        for lock in (False, True):
            for style in ("live2d_rt", "classic"):
                p = self.pet(gravity_mode="anti", move_locked=lock, dynamic_idle_style=style)
                self.drag(p, -260, 60)
                at = p.pos()
                seen = set()
                self.steps(p, 600, lambda: seen.add((p.x(), p.y(), p.current_action_key, p._air)))
                self.assertEqual(seen, {(at.x(), at.y(), "idle", None)})
                self.drag(p, -90)                   # and again somewhere else
                at = p.pos()
                self.steps(p, 100)
                self.assertEqual((p.pos(), p.current_action_key), (at, "idle"))
                p._run_intent(None, "wave", None)
                p.show()
                p._run_intent(None, "wave", None)
                self.assertEqual((p.pos(), p.current_action_key), (at, "wave" if style == "live2d_rt" else "happy"))

    def test_anti_gravity_flies_between_places(self):
        rect = {"left": 0, "top": 0, "width": 10, "height": 10}
        for dx, dy in ((150, 0), (-120, 60), (0, -90), (200, 1000)):
            p = self.pet(gravity_mode="anti", walk_enabled=True, jetpack_fly_enabled=True)
            got = []
            p.focus_arrived.connect(got.append)
            self.drag(p, -260, 60)
            to = (p.x() + dx, min(p._ground_y(), p.y() + dy))
            p.move_to_focus(*to, focus_rect=rect)
            order = []
            self.steps(p, 1500, lambda: (order.append(p.current_action_key) if order[-1:] != [p.current_action_key] else None)
                       or p._nav_state is None)
            self.assertEqual(order, ["jetpack_start", "jetpack_fly", "jetpack_end", "idle"])
            self.assertEqual(((p.x(), p.y()), got, p._air), (to, [rect], None))
            self.steps(p, 200)
            self.assertEqual((p.x(), p.y(), p.current_action_key), (*to, "idle"))

    def test_anti_gravity_stays_when_she_may_not_fly(self):
        p = self.pet(gravity_mode="anti", walk_enabled=True)
        self.drag(p, -260, 60)
        at = p.pos()
        p.show()
        p.move_to_focus(p.x() + 200, p.y())
        p._run_intent("left", None, None)
        self.steps(p, 60 * 60)
        self.assertEqual((p.pos(), p._nav_state), (at, None))
        self.assertTrue(p.is_flying())          # the menu offers to bring her down, and that works
        p.request_flight(False)
        self.steps(p, 1500, lambda: p._nav_state is None)
        self.assertEqual((p.y(), p.is_flying(), p.current_action_key), (p._ground_y(), False, "idle"))

    def test_anti_gravity_click_in_flight_and_other_reactions(self):
        p = self.pet(gravity_mode="anti")
        p.request_flight(True)
        self.steps(p, 900, lambda: p._nav_state == "jetpack_fly" and p.y() < p._ground_y() - 60)
        x, y = p.x() + p.width() // 2, p.y() + p.height() - 60
        self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
        self.mouse(p, QEvent.Type.MouseButtonRelease, x, y)
        at = p.pos()
        self.steps(p, 5)
        self.assertEqual((p.pos(), p.current_action_key), (at, "jetpack_end"))
        p.trigger_happy_reaction()
        self.steps(p, 600)
        self.assertEqual((p.pos(), p.current_action_key, p._nav_state), (at, "idle", None))

    def test_take_off_hovers_until_landed(self):
        p = self.pet()
        ground = p._ground_y()
        p.request_flight(True)
        self.assertEqual(p._nav_state, "jetpack_start")
        self.steps(p, 900, lambda: p._air == "hover")
        self.assertEqual(p._air, "hover")
        self.assertLess(p.y(), ground - 100)
        up = p.y()
        self.steps(p, 3000)
        self.assertEqual((p.y(), p.current_action_key), (up, "jetpack_fly"))
        p.request_flight(False)
        seen = set()
        self.steps(p, 900, lambda: seen.add((p.current_action_key, p.y() >= ground - 4)) or p._nav_state is None)
        self.assertEqual(p.y(), ground)
        self.assertEqual({k for k, low in seen if not low}, {"jetpack_fly"})
        self.assertIn(("jetpack_end", True), seen)
        self.steps(p, 3)
        self.assertEqual(p.current_action_key, "idle")

    def test_own_flight_never_walks_in_the_air(self):
        p = self.pet(walk_enabled=True, jetpack_fly_enabled=True)
        ground = p._ground_y()
        rect = {"left": 0, "top": 0, "width": 10, "height": 10}
        got = []
        p.focus_arrived.connect(got.append)
        p.move_to_focus(200, ground - 300, focus_rect=rect)
        self.steps(p, 900, lambda: p._air == "hover")
        self.assertEqual(got, [rect])
        p.move_to_focus(500, p.y())             # level: would be a walk on the ground
        self.assertEqual((p._nav_state, p.current_action_key), ("jetpack_fly", "jetpack_fly"))
        walked_up = []
        self.steps(p, 60 * 240, lambda: p.current_action_key in ("walk", "walk_slow", "ninja_run", "idle")
                   and p.y() < p._ground_y() - 4 and walked_up.append(p.y()))
        self.assertEqual(walked_up, [])

    def test_drag_out_of_a_flight_and_click(self):
        p = self.pet()
        p.request_flight(True)
        self.steps(p, 900, lambda: p._nav_state == "jetpack_fly" and p.y() < p._ground_y() - 60)
        x, y = p.x() + p.width() // 2, p.y() + p.height() - 60
        self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
        self.mouse(p, QEvent.Type.MouseButtonRelease, x, y)
        self.steps(p, 5)
        self.assertEqual((p._air, p.current_action_key), ("hover", "jetpack_fly"))
        self.drag(p, -80)
        self.steps(p, 120, lambda: p._air is None)
        self.assertEqual(p.y(), p._ground_y())

    def test_switching_modes(self):
        p = self.pet()
        p.config_mgr.config["gravity_mode"] = "anti"
        self.steps(p, 1500, lambda: p._nav_state is None and not p._on_ground())
        self.assertEqual((p._aloft(), p.current_action_key), (True, "idle"))    # went up by herself to show it
        p.config_mgr.config["gravity_mode"] = "normal"
        self.steps(p, 1)
        self.assertEqual(p._air, "fall")
        self.steps(p, 200, lambda: p._air is None)
        self.assertEqual(p.y(), p._ground_y())
        p.request_flight(True)
        self.steps(p, 900, lambda: p._air == "hover")
        at = p.pos()
        p.config_mgr.config["gravity_mode"] = "anti"
        self.steps(p, 600)
        self.assertEqual((p.pos(), p._air, p.current_action_key), (at, None, "idle"))
        self.assertTrue(p.trigger_floor_sit())
        self.steps(p, 200)
        self.assertEqual((p.pos(), p.current_action_key), (at, "sit_loop"))
        p.config_mgr.config["gravity_mode"] = "normal"      # gets up and drops
        self.steps(p, 400)
        self.assertEqual((p.y(), p.current_action_key), (p._ground_y(), "idle"))

    def test_flying_switched_off_brings_her_down(self):
        p = self.pet(jetpack_fly_enabled=True)
        p.move_to_focus(300, p._ground_y() - 250)
        self.steps(p, 900, lambda: p._nav_state == "jetpack_fly" and p.y() < p._ground_y() - 100)
        p.config_mgr.config["jetpack_fly_enabled"] = False
        self.steps(p, 900, lambda: p._nav_state is None and p._air is None and p._on_ground())
        self.assertEqual(p.y(), p._ground_y())

    def test_lock(self):
        p = self.pet(jetpack_fly_enabled=True)
        p.move_to_focus(300, p._ground_y() - 250)
        self.steps(p, 900, lambda: p._nav_state == "jetpack_fly" and p.y() < p._ground_y() - 100)
        p.config_mgr.config["move_locked"] = True
        p.set_move_locked(True)
        at = p.pos()
        self.steps(p, 600)
        self.assertEqual((p.pos(), p._air, p.current_action_key), (at, "hover", "jetpack_fly"))
        p.request_flight(False)
        self.steps(p, 10)
        self.assertEqual(p.pos(), at)
        self.drag(p, -90)                       # let go of, she drops all the same
        self.steps(p, 200)
        self.assertEqual((p.y(), p._air), (p._ground_y(), None))

    def test_lock_in_an_anti_gravity_flight(self):
        p = self.pet(gravity_mode="anti", jetpack_fly_enabled=True)
        p.move_to_focus(300, p._ground_y() - 250)
        self.steps(p, 900, lambda: p._nav_state == "jetpack_fly" and p.y() < p._ground_y() - 100)
        p.config_mgr.config["move_locked"] = True
        p.set_move_locked(True)
        at = p.pos()
        self.steps(p, 600)
        self.assertEqual((p.pos(), p._nav_state, p.current_action_key), (at, None, "idle"))

    def test_the_model_is_offered_only_what_she_can_do(self):
        from brain.intent import intent_prompt
        for walk, fly in ((False, False), (True, False), (False, True)):
            text = intent_prompt(True, walk, fly, True, True)
            for act in ("peek=", "push="):
                self.assertEqual(act in text, walk or fly)
            self.assertIn("sit=", text)

    def test_locked_she_still_acts_in_her_place(self):
        for mode, up in (("normal", 0), ("anti", 0), ("anti", 200)):
            p = self.pet(move_locked=True, gravity_mode=mode)
            p.show()
            y = p._ground_y() - up
            p.move(300, y)
            for go, do, action in (("left", "sit", "sit_loop"), ("window", "hug", "sit_loop"), ("closer", "wave", "wave"), (None, "peek", "idle")):
                spot = (p.x() + p.width() // 2, p.y() + p.height())
                p._run_intent(go, do, None)
                self.steps(p, 240, lambda: p.current_action_key == action)
                self.assertEqual(p.current_action_key, action, (go, do, y))
                self.assertEqual((p.x() + p.width() // 2, p.y() + p.height()), spot, (go, do, y))
                self.assertFalse(p._is_peeking or p._is_moving_nav())
                p.abort_dev_actions()
                self.steps(p, 900, lambda: p.current_action_key == "idle" and p._sit_state is None)
                self.assertEqual(p.current_action_key, "idle", (go, do, y))

    def test_asleep(self):
        p = self.pet()
        p.move(300, p._ground_y() - 200)
        p._is_sleeping_anim = True
        p.set_action("sleep_loop")
        self.steps(p, 600, lambda: p._air is None)
        self.assertEqual((p.y(), p.current_action_key, p._is_sleeping_anim), (p._ground_y(), "sleep_loop", True))
        self.assertFalse(p._rig.carried)
        p.config_mgr.config["gravity_mode"] = "anti"
        self.steps(p, 5)
        self.assertIsNone(p._air)               # not woken up to fly
        p.move(300, p.y() - 200)
        self.steps(p, 5)
        at = p.pos()
        self.assertEqual((p._air, p.current_action_key), (None, "sleep_loop"))
        p.wake_from_sleep_animation()
        self.steps(p, 900, lambda: p.current_action_key == "idle")
        self.assertEqual((p.pos(), p.current_action_key, p._is_sleeping_anim), (at, "idle", False))

    def test_pose_from_the_air_and_resize(self):
        p = self.pet()
        p.request_flight(True)
        self.steps(p, 900, lambda: p._air == "hover")
        self.assertTrue(p.request_pose("wave"))
        self.steps(p, 1500, lambda: p.current_action_key == "wave")
        self.assertEqual((p.current_action_key, p.y()), ("wave", p._ground_y()))
        self.steps(p, 400)
        for h in (150, 320):
            p.update_size(h)
            self.steps(p, 5)
            self.assertEqual((p.y(), p.current_action_key), (p._ground_y(), "idle"))

    def test_settings_saved_while_she_works(self):
        """She used to get up and sit down again."""
        p = self.pet()
        self.assertTrue(p.trigger_floor_sit(style="floor_laptop"))
        self.steps(p, 90)
        rig, pose = p._rig, dict(p._rig.pose)
        self.assertEqual(p.current_action_key, "sit_loop")
        p.reload_textures()
        p.set_sprite_enabled(True)
        self.steps(p, 1)
        self.assertEqual((p.current_action_key, p._rig.sit_style), ("sit_loop", "floor_laptop"))
        self.assertIs(p._rig, rig)
        self.assertAlmostEqual(p._rig.pose["down"], pose["down"], delta=2.0)
        p.config_mgr.config["dynamic_idle_style"] = "classic"       # these drawings cannot sit there: she stands
        p.reload_textures()
        p.set_sprite_enabled(True)
        self.assertEqual((p.current_action_key, p._sit_state), ("idle", None))
        for key in ("coding", "thinking"):                      # the drawn frames
            p = self.pet(dynamic_idle_style="classic", live2d_rt_actions=False)
            p.set_action(key)
            self.steps(p, 40)
            at = p.current_frame, p.pos()
            p.reload_textures()
            p.set_sprite_enabled(True)
            self.assertEqual((p.current_action_key, (p.current_frame, p.pos())), (key, at))
        p.config_mgr.config["dynamic_idle_style"] = "live2d_rt"     # another kind of drawing
        p.reload_textures()
        p.set_sprite_enabled(True)
        self.steps(p, 30)
        self.assertIsNotNone(p._rig)
        self.assertTrue(p.current_action_key in p.actions)

    def test_settings_saved_while_she_sits_or_sleeps(self):
        """The drawings are loaded again then: she used to vanish from her seat, with only the bubble left."""
        def seen(p):
            i = p.grab().toImage()
            return any(i.pixelColor(x, y).alpha() for x in range(0, i.width(), 8) for y in range(0, i.height(), 8))

        def saved(p):
            p.reload_textures()
            p.set_sprite_enabled(True)
        for style in ("floor", "floor_hug"):
            p = self.pet()
            self.assertTrue(p.trigger_floor_sit(style=style))
            for n in (1, 90):                               # just sitting down, and sitting
                self.steps(p, n)
                key, size = p.current_action_key, p.size()
                saved(p)
                self.assertEqual((p.current_action_key, p._rig.action, p._rig.sit_style, p.size()), (key, key, style, size))
                self.steps(p, 2)
                self.assertTrue(seen(p))
            p.set_sprite_enabled(False)                     # behind a game and back: she stands
            p.set_sprite_enabled(True)
            self.assertEqual((p.current_action_key, p._sit_state), ("idle", None))
        p = self.pet()
        p.enter_sleep_animation()
        self.steps(p, 90)
        saved(p)
        self.assertIn(p.current_action_key, ("sleep_enter", "sleep_loop"))
        self.steps(p, 2)
        self.assertTrue(seen(p))


if __name__ == "__main__":
    unittest.main()
