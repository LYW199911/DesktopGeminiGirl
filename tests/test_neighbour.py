"""Desktop pets of other programs: which windows are theirs, what she does about them, and what she must not mistake them for."""
import json
import os
import random
import re
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import neighbour as nb
from brain.pet_chat import Seen
from perception import fullscreen, other_pets as op

try:
    from PyQt6.QtCore import QObject, QRect, pyqtSignal
    from PyQt6.QtWidgets import QApplication
except ImportError:
    QApplication = None


def win(program="companion", title="", kind="Chrome_WidgetWin_1", box=(100, 700, 300, 900), hwnd=1, **more):
    return op.Window(hwnd, 77, program, title, kind, box, **more)


class Which(unittest.TestCase):
    def test_known_by_name(self):
        for w in (win(), win("vpet-simulator.windows"), win("electron", "我的桌宠"), win("python", "Desktop Pet")):
            self.assertTrue(op.is_pet(w, ""), w)

    def test_not_everything_that_floats(self):
        for w in (win("claude", kind="SoPY_Status"), win("companion", kind="SoPY_Status"), win("cloudmusic", "桌面歌词"), win("thunder"),
                  win("explorer", "companion"), win("python", "哈Gemi desktop pet")):
            self.assertFalse(op.is_pet(w, ""), w)

    def test_the_users_choice(self):
        self.assertTrue(op.is_pet(win("mypet"), "mypet"))
        self.assertFalse(op.is_pet(win("companion"), "mypet"))
        self.assertFalse(op.is_pet(win("mypet", kind="SoPY_Status"), "mypet"))

    def test_the_pet_among_its_windows(self):
        dot, pet, bubble = win(box=(0, 0, 20, 20), hwnd=1), win(hwnd=2), win(box=(0, 0, 400, 300), hwnd=3)
        self.assertIsNone(op.choose([dot], 0, ""))
        self.assertEqual(op.choose([dot, pet], 0, "").hwnd, 2)
        self.assertEqual(op.choose([bubble, pet], 2, "").hwnd, 2)               # still the one it was
        whole = win(box=(0, 0, 1920, 1080), hwnd=4, overlay=True)
        self.assertEqual(op.choose([whole], 0, "").hwnd, 4)
        self.assertEqual(op.choose([whole, pet], 0, "").hwnd, 2)

    def test_its_name(self):
        self.assertEqual(op.name_of(win(title="小白")), "小白")
        self.assertEqual(op.name_of(win(title="[x]|{b}")), "xb")                 # no tags of ours
        self.assertEqual(op.name_of(win(title="a very long title of a window")), "companion")


class InAWindowAsLargeAsTheScreen(unittest.TestCase):
    def test_the_body_without_its_bubble(self):
        import numpy as np
        a = np.zeros((270, 480), bool)
        self.assertIsNone(op.body_in_picture(a))
        a[240:270, 300:330] = True                  # the pet, on the ground
        a[120:180, 200:420] = True                  # its bubble
        self.assertEqual(op.body_in_picture(a), (300, 234, 330, 270))
        a[260:270] = True
        self.assertIsNone(op.body_in_picture(a))

    def test_coo(self):
        w = win("coopanion", "Cortico", overlay=True)
        self.assertTrue(op.is_pet(w, ""))
        self.assertEqual(op.name_of(w), "Coo")


class NotAGame(unittest.TestCase):
    def test_a_pet_spread_over_the_screen(self):
        info = {"hwnd": 5, "process": "companion.exe", "scene": "general", "rect": {"left": 0, "top": 0, "width": 1920, "height": 1080}}
        area = [(0, 0, 1920, 1080)]
        with mock.patch.object(fullscreen.sys, "platform", "win32"), mock.patch.object(fullscreen, "_foreground", lambda: 5), \
                mock.patch.object(fullscreen, "_facts", {5: (True, "A"), 1: (False, "A")}.get), \
                mock.patch("perception.window_tracker.window_info", lambda h: info):
            for pet in (False, True):
                with mock.patch.object(fullscreen, "is_other_pet", lambda h: pet):
                    self.assertEqual(fullscreen.game_in_front(1), 0 if pet else 5)
                    self.assertEqual(fullscreen.is_fullscreen(info, area), not pet)


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


def at(x, y=900.0, screen="0,0", **more):
    return Seen(screen, x, y, 100.0, **more)


class Rules(unittest.TestCase):
    def setUp(self):
        self.clock, self.busy = Clock(), False
        self.rules = nb.Neighbour(self.clock, random.Random(3), lambda: self.busy)

    def run_for(self, seconds, name, me=at(500), other=at(1500), **how):
        out, end = [], self.clock.t + seconds
        while self.clock.t < end:
            self.clock.t += 1
            out += [(self.clock.t, c) for c in self.rules.step(name, me, other, **how)]
        return out

    @staticmethod
    def said(done):
        return [c[2] for _, c in done if c[0] == "say"]

    def test_hello_once_and_goodbye(self):
        self.assertEqual(self.run_for(30, "", other=None), [])
        hello = self.said(self.run_for(100, "小白"))
        self.assertEqual(len(hello), 1)
        self.assertIn("小白", hello[0])
        self.assertEqual(self.run_for(2, "", other=None), [])                    # only a flicker
        self.assertEqual(self.run_for(20, "小白"), [])
        self.assertEqual(len(self.said(self.run_for(20, "", other=None))), 1)
        self.assertEqual(self.run_for(60, "小白"), [])                            # soon back: not again

    def test_busy(self):
        self.assertEqual(self.run_for(100, "小白", quiet=True), [])
        self.assertEqual(len(self.said(self.run_for(20, "小白"))), 1)             # a little late
        self.setUp()
        self.assertEqual(self.run_for(nb.HELLO_LATE + 20, "小白", quiet=True), [])
        self.assertEqual(self.run_for(60, "小白"), [])                            # too late
        self.setUp()
        self.busy = True
        self.assertEqual(self.run_for(2 * 3600, "小白"), [])                      # a film

    def test_not_too_often(self):
        done = self.run_for(8 * 3600, "小白", other=at(620))
        said = self.said(done)
        self.assertTrue(10 < len(said) < 30, len(said))
        self.assertGreater(len(set(said)), 6)

    def test_she_goes_over_and_then_talks(self):
        self.run_for(20, "小白")
        done = self.run_for(nb.FIRST_IDEA[1], "小白")
        self.assertEqual([c[0] for _, c in done], ["go"])
        self.setUp()
        self.run_for(20, "小白")
        self.rules._idea_at = self.clock.t + 70
        self.assertEqual([c[0] for _, c in self.run_for(75, "小白")], ["go"])
        self.assertEqual([c[0] for _, c in self.run_for(5, "小白", me=at(1380))], ["look", "say"])

    def test_she_may_not_walk_or_cannot_tell_where(self):
        for how in ({"can_go": False}, {"other": None}):
            self.setUp()
            done = self.run_for(3600, "小白", **how)
            self.assertNotIn("go", [c[0] for _, c in done])
            self.assertGreater(len(self.said(done)), 1)

    def test_room(self):
        self.assertEqual([c for _, c in self.run_for(20, "小白", other=at(510), quiet=True)], [("aside",)])
        self.assertNotIn("aside", [c[0] for _, c in self.run_for(100, "小白", other=at(510), can_go=False)])

    def test_put_together(self):
        self.run_for(100, "小白")
        self.assertEqual([c[0] for _, c in self.run_for(5, "小白", other=at(620))], ["look", "say"])
        self.run_for(70, "小白")
        self.assertEqual([c[0] for _, c in self.run_for(5, "小白", other=at(620))], ["look"])

    def test_lines(self):
        from brain.emotions import EMOTIONS
        for lines in nb.LINES.values():
            for emotion, words, _ in lines:
                self.assertIn(emotion, EMOTIONS)
                self.assertEqual(re.findall(r"{(.*?)}", words), ["b"])
                self.assertNotIn("主人", words)

    def test_gestures_exist(self):
        if QApplication is None:
            self.skipTest("needs PyQt6")
        from ui.dynamic_pet_widget import GESTURE_KEYS
        self.assertEqual({g for lines in nb.LINES.values() for *_, g in lines} - {""} - set(GESTURE_KEYS), set())


if QApplication is not None:
    class Window(QObject):
        settings_applied = pyqtSignal()

    class Controller(QObject):
        critique_ready = pyqtSignal(str)

        def __init__(self, cfg, pet):
            super().__init__()
            self.config_mgr, self.pet, self.settings_win, self.said, self.errors = cfg, pet, Window(), [], []
            self._is_sleeping = self._is_analyzing = self._voice_recording = self._voice_transcribing = False
            self.auto_mode = True
            self.click_consent, self.speaker = SimpleNamespace(pending=lambda: False), SimpleNamespace(is_playing=lambda: False)
            self.logger = SimpleNamespace(error=self.errors.append)
            self.critique_ready.connect(self.said.append)


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Beside(unittest.TestCase):
    def start(self, **cfg):
        import config_manager as cm
        import ui.bubble_place as bp
        import ui.dynamic_pet_widget as dpw
        import ui.neighbour as un
        from ui import screens
        self.app = Beside.app = QApplication.instance() or QApplication([])
        self.there = None
        for p in (mock.patch.object(cm.ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(cm.ConfigManager, "load", lambda s: s.config), mock.patch.object(bp, "windows_on", lambda s: []),
                  mock.patch.object(screens, "full_screen_keys", lambda s: set()), mock.patch.object(un, "last_input_idle_seconds", lambda: 1.0),
                  mock.patch.object(un.sys, "platform", "win32"), mock.patch.object(op, "find", lambda before=0: self.there),
                  mock.patch.object(op, "chosen", "")):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = cm.ConfigManager()
        patch = mock.patch.dict(self.cfg.config, {**json.loads(json.dumps(cm.DEFAULT_CONFIG)), "dynamic_idle_style": "live2d_rt",
                                                  "target_height": 160, "pet_pos_x": None, "pet_pos_y": None, "walk_enabled": True, **cfg}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.pet = dpw.DynamicDesktopPetWidget()
        self.pet.physics_timer.stop()
        self.pet.show()
        self.addCleanup(self.pet.deleteLater)
        self.addCleanup(self.pet.hide)
        self.c = Controller(self.cfg, self.pet)
        self.k = un.NeighbourKeeper(self.c)
        self.addCleanup(self.k.close)
        self.clock = self.k.rules.now = Clock()
        self.k.timer.stop()

    def ticks(self, n):
        for _ in range(n):
            self.clock.t += 1
            self.k.tick()
        self.assertEqual(self.c.errors, [])

    def test_she_greets_it_and_makes_room(self):
        self.start()
        self.ticks(5)
        self.assertEqual(self.c.said, [])
        c = self.pet._bubble_anchor()[1].center()
        ground = round(self.pet.y() + self.pet._soles())
        self.there = win(title="小白", box=(c.x() - 50, ground - 120, c.x() + 50, ground))
        self.pet.set_action("idle")
        self.ticks(3)
        self.assertEqual(len(self.pet.neighbours()), 1)
        self.ticks(6)
        self.assertEqual(self.pet._nav_state, "walking")
        self.there = self.there._replace(title="小白 12:01")                     # its title is a clock
        self.ticks(30)
        self.assertEqual(len(self.c.said), 1)
        self.assertIn("小白", self.c.said[0])
        self.there = None
        self.ticks(1)
        self.assertEqual(list(self.pet.neighbours()), [])

    def test_in_a_window_as_large_as_the_screen(self):
        self.start()
        self.there = win("coopanion", box=(0, 0, 800, 760), overlay=True)
        with mock.patch.object(op, "body_box", lambda w: (100, 600, 200, 720)):
            self.ticks(1)
            self.assertEqual(list(self.pet.neighbours()), [])           # not known yet
            self.k._looker.join(5)
            self.ticks(1)
        self.assertEqual(list(self.pet.neighbours()), [QRect(100, 600, 100, 120)])

    def test_off(self):
        self.start(neighbour_enabled=False)
        self.assertFalse(self.k.timer.isActive())
        self.cfg.config.update(neighbour_enabled=True, neighbour_program="MyPet")
        self.c.settings_win.settings_applied.emit()
        self.assertTrue(self.k.timer.isActive())
        self.assertEqual(op.chosen, "mypet")

    def test_where_it_is_on_a_scaled_screen(self):
        from ui.neighbour import on_desktop
        from ui.screens import Scr
        scrs = [Scr("a", (0, 0, 1707, 960), (0, 0, 1707, 920), 1.5, True), Scr("b", (2560, 0, 1920, 1080), (2560, 0, 1920, 1040))]
        self.assertEqual(on_desktop((300, 600, 600, 900), scrs), QRect(200, 400, 200, 200))
        self.assertEqual(on_desktop((2600, 100, 2700, 200), scrs), QRect(2600, 100, 100, 100))
        self.assertIsNone(on_desktop((9000, 0, 9100, 100), scrs))

    def test_the_card(self):
        self.start()
        from ui.neighbour import NeighbourCard
        with mock.patch.object(op, "programs", lambda: [("mypet", "mypet（小白）")]):
            card = NeighbourCard()
            self.addCleanup(card.deleteLater)
            for want in ({"neighbour_enabled": True, "neighbour_program": ""}, {"neighbour_enabled": True, "neighbour_program": "mypet"},
                         {"neighbour_enabled": False, "neighbour_program": "gone"}):
                card.load(want)
                self.assertEqual(card.values(), want)


if __name__ == "__main__":
    unittest.main()
