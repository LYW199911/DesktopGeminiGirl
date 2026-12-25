"""The reminders on their way to her bubble and back (ui/companion.py), and the page in the settings."""
import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from PyQt6.QtCore import QObject
    from PyQt6.QtWidgets import QApplication
    from main import DesktopPetController
    from ui import companion as comp
    from ui.companion_page import CompanionPage
except ImportError:
    QObject, QApplication = object, None
    comp = CompanionPage = DesktopPetController = None

from config_manager import DEFAULT_CONFIG


class Owner(QObject):
    """As much of the controller as is needed; what she says goes through the real method."""
    QUICK_REPLY_MS = 14000

    def __init__(self, **config):
        super().__init__()
        self.config = {**DEFAULT_CONFIG, "remind_sit": False, "remind_water": True, "remind_water_minutes": 5,
                       "remind_quiet_from": "", "remind_intro_shown": True, **config}
        self.config_mgr = SimpleNamespace(get=lambda k, d=None: self.config.get(k, d), save=self.config.update)
        self.logger = mock.Mock()
        self.shown = []
        self.pet = SimpleNamespace(isVisible=lambda: True, raise_=lambda: None, set_emotion=lambda *a: None,
                                   interaction_dialog=SimpleNamespace(isVisible=lambda: False),
                                   show_critique=lambda text, duration_ms, replies: self.shown.append((text, duration_ms, replies)))
        self.speaker = SimpleNamespace(enabled=False, is_playing=lambda: False, speak_async=lambda t: None)
        self.click_consent = SimpleNamespace(pending=lambda: False)
        self._is_sleeping = self._is_analyzing = self._voice_recording = self._voice_transcribing = False
        self._code_dialog = None
        self._game_hwnd = 0
        self._sprite_on = lambda: not self._game_hwnd
        self._last_line = ("", 0.0)
        self._analyze_watchdog = mock.Mock()
        self._set_pet_thinking = lambda on: None
        self._dispatch_dev_tags = lambda text: (text, False)
        self._apply_intent = lambda intent: None

    def _on_critique_ready(self, *args):
        DesktopPetController._on_critique_ready(self, *args)


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Base(unittest.TestCase):
    def setUp(self):
        self.app = Base.app = QApplication.instance() or QApplication([])
        self.now = 1_772_600_000.0
        self.idle = 0.0
        self.info = {"title": "notes", "process": "a.exe", "scene": "work", "rect": None, "is_self": False}
        for p in (mock.patch.object(comp.time, "time", lambda: self.now),
                  mock.patch.object(comp, "last_input_idle_seconds", lambda: self.idle),
                  mock.patch.object(comp, "get_foreground_window_info", lambda: dict(self.info))):
            p.start()
            self.addCleanup(p.stop)

    def companion(self, **config):
        self.owner = Owner(**config)
        c = comp.Companion(self.owner)
        c.timer.stop()
        self.owner.companion = c
        self.addCleanup(self.owner.deleteLater)
        return c

    def run_for(self, c, minutes):
        for _ in range(int(minutes * 12)):
            self.now += 5
            c.tick()
        return self.owner.shown


class Saying(Base):
    def test_a_reminder_with_its_two_buttons(self):
        c = self.companion(quick_replies_enabled=False, relationship="friend", user_address="小明")
        shown = self.run_for(c, 6)
        self.assertEqual(len(shown), 1)
        text, ms, buttons = shown[0]
        self.assertEqual(buttons, ["好了", "等会儿"])
        self.assertGreaterEqual(ms, 30000)
        self.assertNotIn("主人", text)
        self.assertNotIn("[", text)

    def test_the_first_one_tells_where_to_switch_them_off(self):
        c = self.companion(remind_intro_shown=False)
        self.assertIn("设置中心「陪伴」", self.run_for(c, 6)[0][0])
        self.assertTrue(self.owner.config["remind_intro_shown"])
        self.assertNotIn("设置中心", self.run_for(c, 11)[1][0])

    def test_answers(self):
        c = self.companion()
        self.run_for(c, 5.1)
        self.assertTrue(c.quiet())                      # she does not talk over her own question
        self.assertFalse(comp.takes_reply(self.owner, "这个网页好看吗"))
        self.assertTrue(comp.takes_reply(self.owner, "等会儿"))
        self.assertIn("10分钟", self.owner.shown[-1][0])
        self.assertFalse(self.owner.shown[-1][2])
        self.assertFalse(c.quiet())
        self.assertFalse(comp.takes_reply(self.owner, "好了"))       # that is for the AI now

    def test_an_answer_to_something_she_said_later_is_not_ours(self):
        c = self.companion()
        self.run_for(c, 5.1)
        self.owner._last_line = ("要不要点开看看？", self.now)
        self.assertFalse(comp.takes_reply(self.owner, "好了"))

    def test_waits(self):
        def film():
            self.info.update(scene="video", rect={"left": 0, "top": 0, "width": 100, "height": 100})
        waits = {
            "game": lambda: self.info.update(scene="game"), "full screen": film,
            "locked": lambda: self.info.update(title="", process=""),
            "away": lambda: setattr(self, "idle", 130.0),
            "asleep": lambda: setattr(self.owner, "_is_sleeping", True),
            "thinking": lambda: setattr(self.owner, "_is_analyzing", True),
            "listening": lambda: setattr(self.owner, "_voice_recording", True),
            "asking": lambda: setattr(self.owner.click_consent, "pending", lambda: True),
            "talking": lambda: setattr(self.owner.speaker, "is_playing", lambda: True),
            "hidden": lambda: setattr(self.owner.pet, "isVisible", lambda: False),
            "typing to her": lambda: setattr(self.owner.pet.interaction_dialog, "isVisible", lambda: True)}
        info = dict(self.info)
        for name, wait in waits.items():
            self.info, self.idle = dict(info), 0.0
            c = self.companion()
            wait()
            with mock.patch("perception.fullscreen.screens", lambda: [(0, 0, 100, 100)]):
                self.assertEqual(self.run_for(c, 8), [], name)

    def test_they_wait_while_she_has_stepped_back_for_a_game(self):
        c = self.companion()
        self.owner._game_hwnd = 7               # (the user is at another screen just now)
        self.run_for(c, 8)
        self.assertEqual(self.owner.shown, [])
        self.owner._game_hwnd = 0
        self.run_for(c, 1)
        self.assertEqual(len(self.owner.shown), 1)

    def test_they_wait_while_she_watches_along(self):
        c = self.companion()
        self.owner.live = mock.Mock(running=True)
        self.run_for(c, 8)
        self.assertEqual(self.owner.shown, [])
        c.start_focus(25)
        self.owner.live.stop.assert_called_once()

    def test_a_film_in_a_window_does_not_hold_them(self):
        self.info["scene"], self.idle = "video", 400.0
        self.assertEqual(len(self.run_for(self.companion(), 6)), 1)

    def test_a_controller_without_one(self):
        self.assertFalse(comp.keeps_quiet(SimpleNamespace()))
        self.assertFalse(comp.takes_reply(SimpleNamespace(), "好了"))


class PageTest(Base):
    def test_defaults_and_odd_values_come_back(self):
        p = CompanionPage()
        self.addCleanup(p.widget.deleteLater)
        p.load(DEFAULT_CONFIG)
        self.assertEqual(p.values(), {k: DEFAULT_CONFIG[k] for k in p.controls})
        odd = {"remind_water": True, "remind_water_minutes": 47, "remind_sleep_at": "20:15", "remind_quiet_from": "13:20",
               "remind_quiet_to": "14:40"}
        p.load({**DEFAULT_CONFIG, **odd})
        self.assertEqual({k: p.values()[k] for k in odd}, odd)

    def test_nonsense_becomes_the_default(self):
        p = CompanionPage()
        self.addCleanup(p.widget.deleteLater)
        p.load({**DEFAULT_CONFIG, "remind_water_minutes": "often", "remind_sleep_at": "late", "remind_quiet_to": None})
        self.assertEqual(p.values(), {k: DEFAULT_CONFIG[k] for k in p.controls})

    def test_no_quiet_hours(self):
        p = CompanionPage()
        self.addCleanup(p.widget.deleteLater)
        p.load({**DEFAULT_CONFIG, "remind_quiet_from": ""})
        self.assertEqual(p.values()["remind_quiet_from"], "")
        self.assertFalse(p.controls["remind_quiet_to"].isEnabled())

    def test_every_control_is_a_real_setting(self):
        p = CompanionPage()
        self.addCleanup(p.widget.deleteLater)
        self.assertEqual([k for k in p.controls if k not in DEFAULT_CONFIG], [])


if __name__ == "__main__":
    unittest.main()
