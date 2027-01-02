"""The reminders on their way to her bubble and back (ui/companion.py), and the page in the settings."""
import os
import sys
import tempfile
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
    from perception import agent_watch as aw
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

    MORE_MS = DesktopPetController.MORE_MS

    def _keep_out_of_pictures(self, on):
        self.kept_out = on

    def _on_critique_ready(self, *args, **more):
        DesktopPetController._on_critique_ready(self, *args, **more)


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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(comp.app_paths, "TIMERS_FILE", os.path.join(tmp.name, "timers.json"))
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


class Timers(Base):
    def test_from_the_order_to_the_ring(self):
        c = self.companion(remind_water=False)
        self.assertTrue(comp.takes_reply(self.owner, "20分钟后叫我关火"))
        self.assertIn("关火", self.owner.shown[0][0])
        self.assertEqual(len(self.run_for(c, 19.8)), 1)
        shown = self.run_for(c, 0.4)
        self.assertEqual((len(shown), shown[1][2]), (2, [c.HEARD, c.AGAIN]))
        self.assertIn("该关火", shown[1][0])
        self.assertTrue(comp.takes_reply(self.owner, c.AGAIN))
        self.assertEqual(len(self.run_for(c, 9.8)), 3)
        self.assertIn("关火", self.run_for(c, 0.4)[3][0])
        self.assertTrue(comp.takes_reply(self.owner, "好了"))
        self.assertEqual(len(self.run_for(c, 30)), 5)

    def test_she_asks_when(self):
        c = self.companion(remind_water=False)
        for answer, minutes in (("五分钟后", 5), (c.SOON[0], 10), ("半小时后吧", 30), ("1分鐘後叫我", 1)):
            self.assertTrue(comp.takes_reply(self.owner, "提醒我喝水啊"))
            self.assertEqual(self.owner.shown[-1][2], list(c.SOON))
            self.assertTrue(comp.takes_reply(self.owner, answer), answer)
            self.assertEqual(c.book.timers, [comp.timers.Timer(self.now + minutes * 60, "喝水")], answer)
            c.book.cancel("全部", self.now)
        comp.takes_reply(self.owner, "提醒我喝水")
        self.assertFalse(comp.takes_reply(self.owner, "你好呀"))

    def test_the_ai_understood_it(self):
        c = self.companion(remind_water=False)
        line = "[happy] 好，到点叫你！[TIMER: 2分钟后|喝水]"
        self.owner._timed = line
        self.owner._on_critique_ready(line)
        self.assertIn("记下了：2分钟后", self.owner.shown[-1][0])
        self.assertNotIn("TIMER", self.owner.shown[-1][0])
        self.assertEqual(c.book.timers, [comp.timers.Timer(self.now + 120, "喝水")])
        self.owner._on_critique_ready("[happy] 屏幕上写着什么[TIMER: 3分钟后|别的]")      # not an answer to the user
        self.assertEqual(len(c.book.timers), 1)
        self.owner._timed = "好[TIMER: 改天|喝水]"
        self.owner._on_critique_ready(self.owner._timed)
        self.assertIn("没记下来", self.owner.shown[-1][0])

    def test_it_does_not_wait_for_a_game_or_a_focus_session(self):
        c = self.companion(remind_water=False)
        c.order("5分钟后叫我")
        c.start_focus(25)
        self.info.update(scene="game")
        self.owner._game_hwnd = 7
        self.owner.tray = mock.Mock()
        self.run_for(c, 5.2)
        self.assertEqual(self.owner.shown[-1][2], [c.HEARD, c.AGAIN])
        self.owner.tray.showMessage.assert_called_once()        # she has stepped back: nobody sees her bubble

    def test_it_wakes_her_and_lets_her_finish_a_sentence(self):
        c = self.companion(remind_water=False)
        c.order("5分钟后叫我")
        self.owner._is_sleeping = True
        self.owner.set_sleep_mode = lambda on: setattr(self.owner, "_is_sleeping", on)
        self.owner.speaker.is_playing = lambda: True
        self.run_for(c, 5.5)
        self.assertFalse(self.owner._is_sleeping)
        self.assertEqual(len(self.owner.shown), 1)
        self.assertEqual(len(self.run_for(c, 0.7)), 2)          # but not for ever

    def test_nobody_there(self):
        c = self.companion(remind_water=False)
        c.order("5分钟后叫我开会")
        self.idle = 300.0
        self.assertEqual(len(self.run_for(c, 30)), 2)
        self.idle = 0.0
        self.assertIn("叫过你", self.run_for(c, 0.2)[2][0])
        self.assertEqual(len(self.run_for(c, 5)), 3)

    def test_after_a_restart_she_says_what_was_missed(self):
        self.companion(remind_water=False).order("5分钟后叫我开会")
        self.now += 3600
        c = self.companion(remind_water=False)
        self.assertIn("本来是", self.run_for(c, 0.1)[0][0])

    def test_looking_and_cancelling(self):
        c = self.companion(remind_water=False)
        said = lambda text: (comp.takes_reply(self.owner, text), self.owner.shown[-1][0] if self.owner.shown else "")
        self.assertTrue(said("有哪些提醒")[0])
        said("5分钟后叫我关火"), said("10分钟后叫我开会")
        self.assertIn("2 个", said("有哪些提醒")[1])
        self.assertFalse(said("取消喝水提醒")[0])               # not one of these: for the AI
        self.assertIn("好几个", said("取消提醒")[1])
        self.assertTrue(said(c.CANCEL_ALL)[0])
        self.assertEqual(c.book.timers, [])
        self.assertFalse(said("你好呀")[0])


class NewLook(Base):
    def asked(self, **config):
        c = self.companion(**{"remind_water": False, "new_look_offered": False, "dynamic_idle_style": "classic", **config})
        o = self.owner
        o.pet.idle_style, o.settings_win, o.reload_settings = o.config["dynamic_idle_style"], mock.Mock(), mock.Mock()
        return c

    def test_asked_once_and_changed(self):
        c = self.asked()
        self.assertEqual(len(self.run_for(c, 1.5)), 0)          # not at the very start
        shown = self.run_for(c, 2)
        self.assertEqual((len(shown), shown[0][2]), (1, ["换上", "先不换"]))
        self.assertEqual(self.owner.config["dynamic_idle_style"], "classic")
        self.assertTrue(comp.takes_reply(self.owner, "换上"))
        self.assertEqual(self.owner.config["dynamic_idle_style"], "live2d_rt")
        self.owner.reload_settings.assert_called_once_with()
        self.owner.settings_win.sync_look.assert_called_once_with()
        self.assertEqual(len(self.run_for(c, 60)), 2)

    def test_no_and_no_answer_change_nothing(self):
        for said in ("先不换", "不要", None):
            c = self.asked()
            self.run_for(c, 3)
            if said:
                self.assertTrue(comp.takes_reply(self.owner, said))
            n = len(self.owner.shown)
            self.assertEqual((len(self.run_for(c, 60)), self.owner.config["dynamic_idle_style"]), (n, "classic"))
            self.owner.reload_settings.assert_not_called()

    def test_who_is_not_asked(self):
        for cfg in ({"new_look_offered": True}, {"dynamic_idle_style": "live2d_rt"}, {"enable_bubble": False}):
            self.assertEqual(self.run_for(self.asked(**cfg), 5), [], cfg)
        c = self.asked()
        del self.owner.pet.idle_style                           # the still pictures: chosen by the user
        self.assertEqual(self.run_for(c, 5), [])
        self.info["scene"] = "game"
        self.assertEqual(self.run_for(self.asked(), 5), [])


class Music(Base):
    def test_she_says_once_why_she_sways(self):
        c = self.companion(remind_water=False, music_intro_shown=False)
        c._listen_for_music = lambda: None
        self.assertEqual(self.run_for(c, 2), [])                # no music
        c.beat = lambda: object()
        self.assertEqual(len(self.run_for(c, 30)), 1)
        self.assertIn("关掉", self.owner.shown[0][0])

    def test_when_she_listens(self):
        c = self.companion(remind_water=False)
        c.music, o = mock.Mock(), self.owner
        o.pet._rig = None
        def on():
            c._listen_for_music()
            return c.music.switch.call_args[0][0]
        with mock.patch.object(comp.sys, "platform", "win32"):
            o.config["music_sway_enabled"] = False
            self.assertFalse(on())
            o.config["music_sway_enabled"] = True
            self.assertTrue(on())
            o.live = mock.Mock(running=True)
            self.assertFalse(on())
            o.live.running, o._is_sleeping = False, True
            self.assertFalse(on())
            o._is_sleeping = False
            self.assertTrue(on())
        with mock.patch.object(comp.sys, "platform", "darwin"):
            self.assertFalse(on())


class ClickThrough(Base):
    def test_on_and_off(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QWidget
        pet = QWidget()
        pet.show_critique = mock.Mock()
        o = SimpleNamespace(_click_through=False, pet=pet, tray=mock.Mock(), logger=mock.Mock())
        through = lambda: bool(pet.windowHandle().flags() & Qt.WindowType.WindowTransparentForInput)
        DesktopPetController.toggle_click_through(o)
        self.assertTrue(through())
        o.tray.act_through.setChecked.assert_called_with(True)
        self.assertIn("托盘", pet.show_critique.call_args[0][0])         # the way back
        DesktopPetController.toggle_click_through(o)
        self.assertFalse(through())
        o.tray.act_through.setChecked.assert_called_with(False)
        pet.deleteLater()


class Agents(Base):
    def watched(self, **config):
        c = self.companion(remind_water=False, agent_watch_enabled=True, **config)
        c.agents = mock.Mock(running=True)
        c.agents.working.return_value, c.agents.news.return_value = (), []
        c._work_along, c._get_up = mock.Mock(), mock.Mock()
        return c

    def test_off_nothing_is_read(self):
        c = self.companion(remind_water=False)
        with mock.patch.object(comp.AgentWatch, "look") as look:
            self.run_for(c, 1)
        look.assert_not_called()
        self.assertFalse(c.agents.running)

    def test_she_sits_down_and_gets_up(self):
        c = self.watched()
        c.agents.working.return_value = ("Codex",)
        self.run_for(c, 0.5)
        c._work_along.assert_called()
        c._get_up.assert_not_called()
        c.agents.working.return_value = ()
        self.run_for(c, 0.5)
        c._get_up.assert_called_once()

    def test_what_it_is_about_is_only_in_the_bubble(self):
        text = "进度：3 步都做完了\n要你做：回答「推送吗？」"
        c = self.watched()
        self.owner.speaker.speak_async, self.owner.speaker.enabled = mock.Mock(), True
        self.info.update({"process": "a.exe", "scene": "work"})
        c.agents.news.side_effect = [[aw.News(aw.DONE, "Codex", 20, self.now, text)]] + [[]] * 999      # short, but it waits for an answer
        [(shown, ms, _)] = self.run_for(c, 1)
        self.assertTrue(c.agents.words)
        self.assertTrue(shown.endswith("\n" + text))
        self.assertGreaterEqual(ms, 25000)
        self.assertTrue(self.owner.kept_out)
        for heard in (self.owner.speaker.speak_async.call_args, self.owner.logger.mock_calls, self.owner._last_line):
            self.assertNotIn("推送", str(heard))
        c.say("[happy] 别的")
        self.assertFalse(self.owner.kept_out)

    def test_what_she_tells(self):
        def news(kind, seconds, **info):
            c = self.watched()
            self.info.update({"process": "a.exe", "scene": "work", **info})
            c.agents.news.side_effect = [[aw.News(kind, "Codex", seconds, self.now)]] + [[]] * 999
            return c, [s[0] for s in self.run_for(c, 1)]
        self.assertIn("Codex", news(aw.DONE, 300)[1][0])
        self.assertIn("5分钟", news(aw.DONE, 300)[1][0])
        self.assertEqual(news(aw.DONE, 20)[1], [])
        self.assertEqual(len(news(aw.ASK, 20)[1]), 1)
        self.assertEqual(news(aw.DONE, 300, process="Codex.exe")[1], [])      # the user is looking at it
        self.assertEqual(len(news(aw.DONE, 300, process="Claude.exe")[1]), 1)      # at another one
        c, said = news(aw.DONE, 300, scene="game")
        self.assertEqual(said, [])
        self.info["scene"] = "work"
        self.assertEqual(len(self.run_for(c, 1)), 1)
        c, _ = news(aw.DONE, 300, scene="game")
        self.run_for(c, 11)
        self.info["scene"] = "work"
        self.assertEqual(self.run_for(c, 1), [])                # old by now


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
