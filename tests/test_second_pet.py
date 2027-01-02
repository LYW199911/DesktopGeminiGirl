"""The second pet: the rules for the two with a clock of their own, and both real widgets on Qt's offscreen platform."""
import json
import os
import random
import re
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import pet_chat as pc
from brain.pet_chat import Seen, Together
from tests.test_gravity import Reader

try:
    from PyQt6.QtCore import QEvent, QObject, QPointF, Qt, pyqtSignal
    from PyQt6.QtGui import QColor, QImage, QMouseEvent
    from PyQt6.QtWidgets import QApplication, QMenu
except ImportError:
    QApplication = None


class Clock:
    def __init__(self):
        self.t = 1000.0

    def perf_counter(self):
        return self.t

    time = monotonic = perf_counter


def at(x, y=900.0, screen="0,0", **more):
    return Seen(screen, x, y, 100.0, **more)


class Rules(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.busy = False
        self.rules = Together(self.clock.monotonic, random.Random(3), lambda: 15, lambda: self.busy)

    def run_for(self, seconds, a, b, **how):
        """[(when, command)] of that time, looked at every 0.4 s"""
        out, end = [], self.clock.t + seconds
        while self.clock.t < end:
            self.clock.t += 0.4
            out += [(self.clock.t, c) for c in self.rules.step(a, b, **how)]
        return out

    @staticmethod
    def names(done):
        return [c[0] for _, c in done]

    def test_they_say_hello_line_by_line(self):
        done = self.run_for(60, at(500), at(650))
        self.assertEqual(self.names(done)[0], "look")
        lines = [(t, c) for t, c in done if c[0] == "say"]
        self.assertIn(len(lines), (2, 3))
        self.assertEqual(set(self.names(done)), {"look", "say"})
        for (t, one), (t2, two) in zip(lines, lines[1:]):
            self.assertNotEqual(one[1], two[1])                     # they take turns
            self.assertGreaterEqual(t2 - t, one[4])                 # and let each other finish
        self.assertFalse(self.rules.talking)

    def test_soon_again_is_only_a_wave_and_a_moment_apart_is_nothing(self):
        near, far = at(650), at(1500)
        self.run_for(60, at(500), near)
        self.run_for(20, at(500), far)
        self.assertEqual(self.run_for(20, at(500), near), [])
        self.run_for(60, at(500), far)
        self.assertEqual(self.names(self.run_for(20, at(500), near)), ["look", "wave"])
        self.rules._idea_at = 1e9
        self.run_for(700, at(500), far)
        self.assertIn("say", self.names(self.run_for(20, at(500), near)))

    def test_not_too_often(self):
        done = self.run_for(8 * 3600, at(500), at(650))
        starts = [t for (t, c), (_, before) in zip(done[1:], done) if c[0] == "say" and before[0] == "look"]
        self.assertGreater(len(starts), 8)
        self.assertLess(len(starts), 8 * 5)
        self.assertGreater(min(b - a for a, b in zip(starts, starts[1:])), pc.TALK_GAP - 1)
        self.assertIn("sit", self.names(done))
        said = [c[2] for _, c in done if c[0] == "say"]
        self.assertGreater(len(set(said)), 20)

    def test_the_same_talk_does_not_come_back_soon(self):
        picked = [self.rules._pick("chat") for _ in range(200)]
        for i, one in enumerate(picked):
            self.assertNotIn(one, picked[i + 1:i + 6])

    def test_quiet_and_locked(self):
        self.assertEqual(self.run_for(3600, at(500), at(650), quiet=True), [])
        self.assertEqual(self.run_for(pc.CALM - 1, at(500), at(650)), [])          # a pause after the main pet was busy
        self.assertIn("say", self.names(self.run_for(5, at(500), at(650))))
        self.assertEqual(self.names(self.run_for(3, at(500), at(650), quiet=True)), ["hush"])      # she has something to say herself

    def test_nothing_begins_before_a_film(self):
        self.busy = True
        self.assertEqual(self.run_for(2 * 3600, at(500), at(650)), [])
        self.busy = False
        self.assertIn("look", self.names(self.run_for(1800, at(500), at(650))))

    def test_carried_away_in_the_middle(self):
        self.run_for(4, at(500), at(650))
        self.assertTrue(self.rules.talking)
        self.assertEqual(self.names(self.run_for(2, at(500), at(900, 300, still=False, free=False))), ["hush"])

    def test_room_for_both(self):
        self.rules._away_since = None
        self.assertEqual(self.names(self.run_for(3, at(500), at(520)))[:1], ["aside"])
        self.assertEqual(self.run_for(3, at(500), at(520), fixed=True), [])
        self.assertEqual(self.run_for(3, at(500), at(520, still=False, free=False)), [])
        self.assertEqual(self.run_for(3, at(500), at(520, 400)), [])                # high above her
        self.assertEqual(self.run_for(3, at(500), at(520, screen="1920,0")), [])
        self.assertEqual(self.run_for(3, at(500), at(500 + 100 * pc.SAME_SPOT + 1)), [])

    def test_she_makes_room_while_the_main_pet_talks(self):
        self.assertEqual(self.names(self.run_for(2, at(500), at(510), quiet=True)), ["aside"])

    def test_a_visit(self):
        far = at(1500)
        done = self.run_for(pc.FIRST_IDEA[1] + 1, at(500), far)
        self.assertEqual(set(self.names(done)), {"go"})
        self.assertLessEqual(len(done), pc.GO_FOR / pc.GO_AGAIN + 1)
        self.setUp()
        self.rules._idea_at = self.clock.t + 5
        self.assertEqual(self.names(self.run_for(6, at(500), far)), ["go"])
        self.assertEqual(self.names(self.run_for(2, at(500), at(1000, still=False, free=False))), [])
        done = self.run_for(20, at(500), at(640))                                   # there she is
        self.assertEqual(self.names(done)[:2], ["look", "say"])

    def test_she_stays_where_she_may_not_go(self):
        done = self.run_for(2 * 3600, at(500), at(1500), can_go=False)
        self.assertEqual(done, [])

    def test_lines(self):
        for when, lines in pc.TALKS:
            self.assertIn(when, ("meet", "morning", "noon", "night", "chat", "sit"))
            for who, text, _ in lines:
                self.assertIn(who, ("a", "b"))
                self.assertLess(len(text), 28)
                self.assertNotIn("主人", text)               # the user chooses what they are called
                self.assertEqual(set(re.findall(r"{(.*?)}", text)) - {"a", "b"}, set())
        self.assertGreater(len(pc.TALKS), 24)
        self.assertEqual([pc.day_part(h) for h in (7, 12, 15, 23, 2)], ["morning", "noon", "", "night", "night"])


if QApplication is not None:
    class Window(QObject):
        settings_applied = pyqtSignal()

    class Controller(QObject):
        """What the keeper uses of main.DesktopPetController."""

        def __init__(self, cfg, pet):
            super().__init__()
            self.config_mgr, self.pet, self.settings_win = cfg, pet, Window()
            self._is_sleeping = self._is_analyzing = self._voice_recording = self._voice_transcribing = False
            self.auto_mode, self.speaking, self.calls = True, False, []
            self.click_consent = SimpleNamespace(pending=lambda: False)
            self.speaker = SimpleNamespace(is_playing=lambda: self.speaking)
            self.live, self.companion = SimpleNamespace(running=False), SimpleNamespace(quiet=lambda: False)

        def show_settings(self):
            self.calls.append("settings")

        def quit(self):
            self.calls.append("quit")

        def set_sleep_mode(self, on):
            self._is_sleeping = on
            if hasattr(self.pet, "enter_sleep_animation"):
                self.pet.enter_sleep_animation() if on else self.pet.wake_from_sleep_animation()


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Both(unittest.TestCase):
    def start(self, kind="dynamic", **cfg):
        import config_manager as cm
        import ui.bubble_place as bp
        import ui.dynamic_pet_widget as dpw
        import ui.pet_gravity as pg
        import ui.pet_travel as pt
        import ui.second_pet as sp
        from ui import screens
        self.app = Both.app = QApplication.instance() or QApplication([])
        self.clock, self.sp = Clock(), sp
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.saved = []

        def save(mgr, new=None):
            self.saved.append(dict(new or {}))
            mgr.config.update(new or {})
            return []
        for p in (mock.patch.object(cm.ConfigManager, "save", save), mock.patch.object(cm.ConfigManager, "load", lambda s: s.config),
                  mock.patch.object(bp, "windows_on", lambda s: []), mock.patch.object(dpw, "time", self.clock),
                  mock.patch.object(dpw, "_reader", Reader()),
                  mock.patch.object(pg, "time", self.clock), mock.patch.object(pt, "time", self.clock),
                  mock.patch.object(sp, "time", self.clock), mock.patch.object(sp, "PICTURES", tmp.name),
                  mock.patch.object(sp, "last_input_idle_seconds", lambda: 1.0),
                  mock.patch.object(screens, "full_screen_keys", lambda scrs: set()),
                  mock.patch("perception.focus_navigator._find_salient_patch", lambda *a: None),      # no picture of the screen
                  mock.patch("perception.window_tracker.get_foreground_window_info", lambda *a, **k: {"is_self": True})):
            p.start()
            self.addCleanup(p.stop)
        img = QImage(60, 90, QImage.Format.Format_ARGB32)
        img.fill(QColor("#3080ff"))
        img.save(os.path.join(tmp.name, "blue.png"))
        self.cfg = cm.ConfigManager()
        patch = mock.patch.dict(self.cfg.config, {**json.loads(json.dumps(cm.DEFAULT_CONFIG)), "second_pet_enabled": True, "walk_enabled": False,
                                                  "dynamic_idle_style": "live2d_rt", "target_height": 160, "pet_pos_x": None,
                                                  "pet_pos_y": None, **cfg}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        if kind == "static":
            from ui.pet_widget import DesktopPetWidget
            main = DesktopPetWidget(target_height=160)
            main._anim_timer.stop()
        else:
            main = dpw.DynamicDesktopPetWidget()
            main.physics_timer.stop()
        main.show()
        self.c = Controller(self.cfg, main)
        self.k = sp.SecondPetKeeper(self.c)
        self.addCleanup(main.deleteLater)
        self.addCleanup(main.hide)
        self.addCleanup(self.k.close)
        self.tick()
        return main, self.k.pet

    def tick(self):
        self.k.tick()
        self.k.timer.stop()                         # the clock is ours
        if self.k.pet:
            self.k.pet.physics_timer.stop()

    def run_for(self, seconds, each=None, draw=0):
        for i in range(int(seconds * 60)):
            self.clock.t += 1 / 60
            for p in (self.c.pet, self.k.pet):
                if p is not None and p.isVisible() and hasattr(p, "_step_60fps"):
                    p._step_60fps()
            if i % 24 == 0:
                self.tick()
                if each:
                    each()
            if draw and i % draw == 0:
                for p in (self.c.pet, self.k.pet):
                    p.grab()

    def middle(self, p):
        return p.x() + p.width() / 2

    def apart(self):
        return abs(self.middle(self.c.pet) - self.middle(self.k.pet)) / self.k.pet.body()

    def test_off_there_is_none(self):
        _, second = self.start(second_pet_enabled=False)
        self.assertIsNone(second)
        self.assertFalse(self.k.timer.isActive())
        self.cfg.config["second_pet_enabled"] = True
        self.c.settings_win.settings_applied.emit()
        self.assertTrue(self.k.pet.isVisible())
        self.cfg.config["second_pet_enabled"] = False
        self.c.settings_win.settings_applied.emit()
        self.assertIsNone(self.k.pet)
        self.assertFalse(self.k.timer.isActive())

    def test_her_own_place_name_and_colours(self):
        main, p = self.start(second_pet_name="小樱", pet_name="哈哈", pet_headwear="nightcap", pet_scarf=True)
        self.assertEqual((p.bubble.title_label.text(), p._rig.headwear, p._rig.scarf), ("小樱", None, False))
        self.assertNotEqual(p._rig.palette, main._rig.palette)
        self.assertGreater(self.apart(), pc.SAME_SPOT)
        self.assertEqual(p.y(), p._ground_y())
        p._remember_place()
        self.assertEqual(self.saved[-1], {"second_pet_x": p.x(), "second_pet_y": p.y()})
        p.set_palette({"hair": "#112233"})
        self.assertEqual((self.cfg.get("second_pet_palette"), self.cfg.get("pet_palette")), ({"hair": "#112233"}, {}))
        self.assertFalse(p.config_mgr.get("dev_desktop_agent_enabled", True))
        x = p.x() - 30
        self.k.close()
        self.cfg.config["second_pet_x"] = x                     # there again after the next start
        self.tick()
        self.assertEqual(self.k.pet.x(), x)

    def test_no_chatting_while_the_main_pet_is_needed(self):
        main, _p = self.start()
        c = self.k.c
        main.bubble.hide()
        quiet = lambda: self.k._state(main)[0]
        self.assertFalse(quiet())
        c.companion.quiet = lambda: True            # a focus session
        self.assertTrue(quiet())
        c.companion.quiet = lambda: False
        c.live.running = True                       # watching along
        self.assertTrue(quiet())
        c.live.running = False
        main.face_capture.tracker = SimpleNamespace(stop=lambda: None, current=lambda: None)
        self.assertTrue(quiet())
        main.face_capture.tracker = None
        self.assertFalse(quiet())

    def test_hiding_size_lock_and_sleep_go_for_both(self):
        main, p = self.start()
        main.hide()
        self.app.processEvents()
        self.assertFalse(p.isVisible())
        main.show()
        self.app.processEvents()
        self.assertTrue(p.isVisible())
        main.update_size(300)
        self.app.processEvents()
        self.assertEqual((p.scale_factor, p.height(), p.y()), (main.scale_factor, main.height(), p._ground_y()))
        self.cfg.config["move_locked"] = True
        self.tick()
        self.assertTrue(p._move_locked)
        self.cfg.config["move_locked"] = False
        self.tick()
        self.assertFalse(p._move_locked)
        self.c.set_sleep_mode(True)
        self.run_for(3)
        self.assertEqual((p._is_sleeping_anim, p.current_action_key, p._sleep_curled), (True, "sleep_loop", False))
        p.mousePressEvent(self.mouse(p, QEvent.Type.MouseButtonPress, *self.of(p)))
        p.mouseReleaseEvent(self.mouse(p, QEvent.Type.MouseButtonRelease, *self.of(p)))
        self.assertFalse(self.c._is_sleeping)                   # a click wakes both
        self.run_for(6)
        self.assertEqual((p._is_sleeping_anim, main._is_sleeping_anim), (False, False))
        main.set_sprite_enabled(False)
        self.tick()
        self.assertFalse(p.isVisible())

    def of(self, p):
        c = p.geometry().center()
        return c.x(), c.y()

    def mouse(self, p, kind, x, y, button=None):
        button = button or Qt.MouseButton.LeftButton
        return QMouseEvent(kind, QPointF(p.mapFromGlobal(QPointF(x, y))), QPointF(x, y), button, button, Qt.KeyboardModifier.NoModifier)

    def drop(self, p, x, y):
        cx, cy = self.of(p)
        p.mousePressEvent(self.mouse(p, QEvent.Type.MouseButtonPress, cx, cy))
        for px, py in ((cx + 20, cy - 20), (x, y)):
            p.mouseMoveEvent(self.mouse(p, QEvent.Type.MouseMove, px, py))
            self.run_for(0.1)
        p.mouseReleaseEvent(self.mouse(p, QEvent.Type.MouseButtonRelease, x, y))

    def test_dropped_on_each_other(self):
        for look in ("rig", "picture"):
            main, p = self.start(second_pet_look=look, second_pet_picture="blue.png")
            self.drop(p, self.middle(main) + 5, 300)
            self.run_for(1)
            self.assertEqual(p.y(), p._ground_y())
            self.assertLess(self.apart(), pc.SAME_SPOT)
            self.run_for(6)                                     # (first she gets over the fall)
            self.assertGreater(self.apart(), 1.0, look)
            self.assertEqual((p.y(), p._hop), (p._ground_y(), None))
            p.trigger_floor_sit()
            self.drop(main, self.middle(p), 300)
            self.run_for(9)
            self.assertGreater(self.apart(), 1.0, look)
            self.k.close()

    def test_locked_nobody_makes_room(self):
        main, p = self.start(move_locked=True)
        p.move(main.x(), main.y())
        self.run_for(5)
        self.assertEqual(p.x(), main.x())
        self.assertFalse(p.bubble.isVisible() or main.bubble.isVisible())

    def test_a_talk_keeps_her_own_last_words(self):
        for kind in ("dynamic", "static"):
            main, p = self.start(kind)
            main.show_critique("我自己的锐评", duration_ms=1000)
            main.bubble.hide()
            seen = []

            def look():
                on = [w.bubble._full_text for w in (main, p) if w.bubble.isVisible()]
                self.assertLess(len(on), 2)                     # one speaks at a time
                seen.extend(t for t in on if t not in seen)
                if kind == "dynamic":
                    self.assertEqual(main.last_critique_text, "我自己的锐评")
            self.run_for(30, look)
            self.assertGreaterEqual(len(seen), 2, kind)
            self.assertFalse(any("{" in t for t in seen))
            main.bubble.hide()
            self.tick()
            self.assertEqual(main.bubble._full_text, "我自己的锐评", kind)
            self.k.close()

    def test_the_main_pet_has_the_floor(self):
        main, p = self.start()
        self.run_for(3)
        self.assertTrue(self.k.rules.talking)
        main.show_critique("看这里！", duration_ms=8000)
        self.run_for(1)
        self.assertFalse(p.bubble.isVisible())
        self.assertTrue(main.bubble.isVisible())
        self.assertEqual((main.bubble._full_text, main.last_critique_text), ("看这里！", "看这里！"))
        for name in ("_is_analyzing", "speaking"):
            main.bubble.hide()
            setattr(self.c, name, True)
            self.k.rules._away_since = 0.0
            self.run_for(10)
            self.assertFalse(p.bubble.isVisible() or main.bubble.isVisible(), name)
            setattr(self.c, name, False)
        self.c.auto_mode = False
        self.run_for(10)
        self.assertFalse(p.bubble.isVisible())

    def test_side_by_side(self):
        main, p = self.start()
        self.k._do([("look",), ("sit",)])
        self.run_for(4)
        self.assertEqual([w.current_action_key for w in (main, p)], ["sit_loop"] * 2)
        self.assertNotEqual(main._facing_left, p._facing_left)
        self.run_for(90)
        self.assertIsNone(main._sit_state or p._sit_state)

    def test_she_comes_over(self):
        for cfg in ({"walk_enabled": True}, {"walk_enabled": True, "second_pet_look": "picture", "second_pet_picture": "blue.png"}, {"walk_enabled": False}):
            main, p = self.start(**cfg)
            main._wander_pause_ticks = p._wander_pause_ticks = 10 ** 6      # no walks of their own meanwhile
            p.move(-60, p._ground_y())
            self.assertGreater(self.apart(), 2)
            self.assertEqual(p.visit(), cfg["walk_enabled"])
            self.assertTrue(p.visit(asked=True) or p._is_moving_nav())
            self.run_for(15)
            self.assertLess(self.apart(), pc.BESIDE, cfg)
            self.assertGreater(self.apart(), pc.SAME_SPOT, cfg)
            self.k.close()

    def test_asked_over_while_she_sits(self):
        _, p = self.start()
        p.move(-60, p._ground_y())
        self.assertTrue(p.trigger_floor_sit())
        self.run_for(2)
        self.assertTrue(p.request_pose("visit"))
        self.run_for(8)
        self.assertLess(self.apart(), pc.BESIDE)

    def test_a_picture_that_is_gone(self):
        _, p = self.start(second_pet_look="picture", second_pet_picture="blue.png")
        self.assertIsNone(p._rig)
        self.assertTrue(all(a["frames"] is None for a in p.actions.values()))       # none of the main character's drawings
        c = p.grab().toImage().pixelColor(p.width() // 2, round(p._soles()) - 20)
        self.assertEqual(c.name(), "#3080ff")
        self.cfg.config["second_pet_picture"] = "gone.png"
        self.tick()
        self.assertIsNotNone(self.k.pet._rig)

    def test_her_menu(self):
        main, p = self.start()
        shown = []
        with mock.patch.object(QMenu, "exec", lambda menu, *a: shown.append({x.text(): x for x in menu.actions()})):
            p._show_context_menu(p.pos())
            p.mousePressEvent(self.mouse(p, QEvent.Type.MouseButtonPress, *self.of(p), Qt.MouseButton.RightButton))
            p._on_right_long_press()
            p.mouseReleaseEvent(self.mouse(p, QEvent.Type.MouseButtonRelease, *self.of(p), Qt.MouseButton.RightButton))
        self.assertEqual(len(shown), 2)                         # no voice input for her
        menu = shown[0]
        self.assertLess(len(menu), 8)
        menu["设置中心"].trigger()
        menu["退出程序"].trigger()
        self.assertEqual(self.c.calls, ["settings", "quit"])
        menu["让她先回去"].trigger()
        self.app.processEvents()
        self.assertIsNone(self.k.pet)
        self.assertFalse(self.cfg.get("second_pet_enabled"))

    def test_one_hides_at_an_edge(self):
        main, p = self.start()
        g = main.screen().availableGeometry()
        self.drop(main, g.x() + g.width() - 5, 400)
        self.assertTrue(main._is_peeking)
        self.assertEqual((p._can_hide("left"), p._can_hide("right")), (True, False))
        main._exit_peek_mode()
        self.run_for(3)
        main.move(g.x() + g.width() // 2 - main.width() // 2, main._ground_y())
        self.assertTrue(p._can_hide("right"))

    def test_nobody_goes_where_the_other_one_stands(self):
        main, p = self.start(walk_enabled=True)
        for one, two in ((main, p), (p, main)):
            two.move(250, two._ground_y())
            one.move(-60, one._ground_y())
            one.move_to_focus(255, one.y())
            self.assertTrue(one._is_moving_nav())
            for _ in range(900):
                self.clock.t += 1 / 60
                one._step_60fps()
            self.assertGreater(self.apart(), 1.0)
            self.assertLess(self.apart(), pc.BESIDE)

    def minutes(self, minutes, kind="dynamic", **cfg):
        random.seed(5)
        main, p = self.start(kind, walk_enabled=True, jetpack_fly_enabled=True, **cfg)
        self.k.rules.rng, self.k.rules._idea_at = random.Random(5), self.clock.t + 40
        done, room = set(), [0, 0]

        def look():
            done.add(p.current_action_key)
            both_still = not (getattr(main, "_nav_state", None) or p._nav_state)
            room[0] += 1
            room[1] += both_still and self.apart() < pc.SAME_SPOT and abs(main.y() - p.y()) < 100
            g = p.screen().availableGeometry()
            self.assertTrue(g.adjusted(-5, -5, 5, 5).contains(p.geometry().center()), (p.geometry(), p.current_action_key))
        self.run_for(minutes * 60, look, draw=45)
        self.assertGreater(len(done), 2)
        self.assertLess(room[1] / room[0], 0.05)                # they hardly ever stand on one spot
        return done

    def test_some_minutes_together(self):
        done = self.minutes(6)
        self.assertTrue(done & {"walk", "walk_slow", "ninja_run"}, done)
        self.assertGreater(len(done), 5, done)

    def test_some_minutes_with_a_picture_and_anti_gravity(self):
        self.minutes(3, second_pet_look="picture", second_pet_picture="blue.png", gravity_mode="anti")

    def test_some_minutes_beside_the_other_drawings(self):
        self.minutes(2, dynamic_idle_style="classic")
        self.k.close()
        self.minutes(2, "static")


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Settings(unittest.TestCase):
    def setUp(self):
        import ui.second_pet as sp
        self.app = Settings.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        p = mock.patch.object(sp, "PICTURES", os.path.join(tmp.name, "second_pet"))
        p.start()
        self.addCleanup(p.stop)

    def card(self, **values):
        from config_manager import DEFAULT_CONFIG
        from ui.second_pet_settings import SecondPetCard
        cfg = {**DEFAULT_CONFIG, **values}
        card = SecondPetCard(cfg)
        self.addCleanup(card.deleteLater)
        card.load(cfg)
        return card, {k: cfg[k] for k in card.values()}

    def test_what_is_loaded_is_saved(self):
        for values in ({}, {"second_pet_enabled": True, "second_pet_name": "小白", "second_pet_look": "picture", "second_pet_picture": "x.png"},
                       {"second_pet_character": "custom", "second_pet_character_text": "老学究", "second_pet_talk": "rare", "second_pet_size": 70},
                       {"second_pet_palette": {"hair": "#123456"}}, {"second_pet_palette": {}}, {"second_pet_name": ""}):
            card, before = self.card(**values)
            self.assertEqual(card.values(), before)
        self.assertFalse(self.card()[1]["second_pet_enabled"])

    def test_only_what_matters_is_shown(self):
        card, _ = self.card()
        rows = [card.row_color, card.row_picture, card.row_about]
        self.assertTrue(all(r.isHidden() for r in card.rows_on))
        self.assertTrue(all(r.isHidden() for r in rows))
        card.chk_on.setChecked(True)
        self.assertFalse(any(r.isHidden() for r in card.rows_on))
        self.assertEqual([r.isHidden() for r in rows], [False, True, True])
        card.combo_character.setCurrentIndex(card.combo_character.findData("custom"))
        self.assertFalse(card.row_about.isHidden())
        card.combo_character.setCurrentIndex(0)
        card.combo_look.setCurrentIndex(1)
        self.assertEqual([r.isHidden() for r in rows], [True, False, True])

    def test_a_picture_is_copied_small_and_without_its_white(self):
        from ui.second_pet_settings import take_picture
        big = QImage(3000, 1500, QImage.Format.Format_RGB32)
        big.fill(QColor("white"))
        for x in range(1200, 1800):
            for y in range(600, 900, 1):
                big.setPixelColor(x, y, QColor("#803010"))
        path = os.path.join(self.dir, "big.png")
        big.save(path)
        asked = []
        name = take_picture(path, lambda: asked.append(1) or True)
        out = QImage(os.path.join(self.dir, "second_pet", name))
        self.assertEqual((len(asked), abs(out.width() - 200) < 4, abs(out.height() - 100) < 4), (1, True, True))    # cut to what is drawn
        see_through = QImage(100, 100, QImage.Format.Format_ARGB32)
        see_through.fill(QColor(0, 0, 0, 0))
        see_through.save(path)
        self.assertTrue(take_picture(path, lambda: self.fail("nothing white here")))
        with open(path, "w") as f:
            f.write("no picture")
        self.assertEqual(take_picture(path, lambda: True), "")


if __name__ == "__main__":
    unittest.main()
