"""She steps back while a full-screen game is in front (perception/fullscreen.py, main.py)."""
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perception import fullscreen as fs  # noqa: E402

PET, GAME, CHAT = 1, 2, 3


class InFront(unittest.TestCase):
    def ask(self, front, before=0, facts=None, process="game.exe", scene="general"):
        facts = {PET: (False, "A"), GAME: (True, "A"), CHAT: (False, "A"), **(facts or {})}
        with mock.patch.object(fs.sys, "platform", "win32"), mock.patch.object(fs, "_foreground", lambda: front), \
                mock.patch.object(fs, "_facts", facts.get), \
                mock.patch("perception.window_tracker.window_info", lambda h: {"process": process, "scene": scene, "is_self": False}):
            return fs.game_in_front(PET, before)

    def test_what_counts(self):
        self.assertEqual(self.ask(GAME), GAME)
        self.assertEqual(self.ask(GAME, scene="video"), 0)
        self.assertEqual(self.ask(GAME, process="chrome.exe"), 0)
        self.assertEqual(self.ask(GAME, process="explorer.exe"), 0)        # the desktop
        self.assertEqual(self.ask(CHAT), 0)
        self.assertEqual(self.ask(GAME, facts={GAME: (True, "B")}), 0)     # on the other screen
        with mock.patch.object(fs.sys, "platform", "darwin"):
            self.assertEqual(fs.game_in_front(PET), 0)

    def test_until_when(self):
        self.assertEqual(self.ask(0, before=GAME), GAME)
        self.assertEqual(self.ask(CHAT, before=GAME), 0)                   # another window over the game
        self.assertEqual(self.ask(CHAT, before=GAME, facts={CHAT: (False, "B")}), GAME)
        self.assertEqual(self.ask(CHAT, before=GAME, facts={CHAT: (False, "B"), GAME: (False, "A")}), 0)

    def test_the_start_menu_does_not_end_the_game(self):
        for name in ("searchhost.exe", "StartMenuExperienceHost.exe", "ShellExperienceHost.exe"):
            self.assertEqual(self.ask(CHAT, before=GAME, process=name), GAME, name)
            self.assertEqual(self.ask(CHAT, before=GAME, process=name, facts={GAME: (False, "A")}), 0, name)    # minimised
            self.assertEqual(self.ask(CHAT, process=name), 0, name)
        self.assertEqual(self.ask(CHAT, before=GAME, process="explorer.exe"), 0)       # a folder, the taskbar


@unittest.skipUnless(importlib.util.find_spec("PyQt6"), "needs PyQt6")
class OutOfSight(unittest.TestCase):
    """What she would have done while hidden must not come all at once when she is back."""

    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from config_manager import ConfigManager
        import ui.dynamic_pet_widget as dpw
        self.app = OutOfSight.app = QApplication.instance() or QApplication([])
        self.dpw = dpw
        base = {"dynamic_idle_style": "live2d_rt", "walk_enabled": False, "jetpack_fly_enabled": False,
                "dev_desktop_agent_enabled": False, "pet_pos_x": None, "pet_pos_y": None, "target_height": 240}
        for p in (mock.patch.object(ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(ConfigManager, "load", lambda s: s.config),      # (never the user's own file)
                  mock.patch.dict(ConfigManager().config, base)):
            p.start()
            self.addCleanup(p.stop)
        self.pet = dpw.DynamicDesktopPetWidget()
        self.pet.physics_timer.stop()
        self.addCleanup(self.pet.deleteLater)
        self.addCleanup(lambda: self.pet.set_sprite_enabled(False))                    # (stops its timers)

    def test_no_pile_of_hearts(self):
        p = self.pet
        p.trigger_happy_reaction()
        self.assertEqual(len(p.particles), 7)
        p._enqueue_action("emotion", "love")
        p.set_sprite_enabled(False)
        self.assertEqual((p.particles, p._action_queue), ([], []))
        with mock.patch.object(self.dpw.random, "random", lambda: 0.99):               # always the hop with hearts
            for em in ("excited", "happy", "love", "confident") * 5:
                p.set_emotion(em)
        self.assertFalse(p.trigger_gesture("heart"))
        p.trigger_happy_reaction()
        self.assertEqual(p.particles, [])
        p.set_sprite_enabled(True)
        p.physics_timer.stop()
        self.assertEqual((p.particles, p._action_queue, p.current_action_key), ([], [], "idle"))
        p.trigger_happy_reaction()                                                     # and she still can
        self.assertEqual((len(p.particles), p.current_action_key), (7, "happy"))

    def test_a_heart_is_written_once(self):
        from PyQt6.QtGui import QImage, QPainter
        P = self.dpw.FloatingParticle
        heart = P(60, 60)
        img = QImage(120, 120, QImage.Format.Format_ARGB32_Premultiplied)
        with mock.patch.dict(P._drawn, clear=True):
            for alpha in (255.0, 130.0, 20.0):
                heart.alpha = alpha
                heart.x += 3
                painter = QPainter(img)
                heart.paint(painter)
                self.assertEqual(painter.opacity(), 1.0)
                painter.end()
            self.assertEqual(len(P._drawn), 1)


class Controller(unittest.TestCase):
    def setUp(self):
        import main
        self.main, self.C = main, main.DesktopPetController
        self.cfg = {"fullscreen_step_back": True}
        c = self.c = types.SimpleNamespace(_game_hwnd=0, _game_seen=(0, 0), _game_shown=0, _is_sleeping=False, pet_mode="dynamic",
                                           logger=mock.Mock(), pet=mock.Mock())
        c.config_mgr = types.SimpleNamespace(get=lambda k, d=None: self.cfg.get(k, d), save=self.cfg.update)
        c.pet.winId.return_value = PET
        for n in ("_sprite_on", "_step_back", "_show_her", "_voice_only"):
            setattr(c, n, types.MethodType(getattr(self.C, n), c))

    def see(self, *games):
        for g in games:
            with mock.patch.object(self.main, "game_in_front", lambda pet, before: g):
                self.C._watch_fullscreen_game(self.c)
        return [a[0][0] for a in self.c.pet.set_sprite_enabled.call_args_list]

    def test_back_and_forth(self):
        self.assertEqual(self.see(GAME, 0, GAME), [])                      # only for a moment
        self.assertEqual(self.see(GAME), [False])
        self.assertFalse(self.c._sprite_on())
        self.assertEqual(self.see(GAME, 0, GAME, GAME), [False])
        self.assertEqual(self.see(0, 0), [False, True])
        self.assertTrue(self.c._sprite_on())

    def test_off_and_switched_off_meanwhile(self):
        self.cfg["fullscreen_step_back"] = False
        self.assertEqual(self.see(GAME, GAME, GAME), [])
        self.C.toggle_step_back(self.c)
        self.assertEqual(self.see(GAME, GAME), [False])
        self.C.toggle_step_back(self.c)
        self.assertEqual(self.see(GAME, GAME), [False, True])

    def test_called_back_from_the_tray(self):
        self.see(GAME, GAME)
        self.C.call_back(self.c)
        self.assertEqual(self.see(0, GAME, GAME, GAME), [False, True])     # stays for this game
        self.assertEqual(self.see(9, 9), [False, True, False])             # not for the next one

    def test_voice_only(self):
        c, shown = self.c, self.c.pet.set_sprite_enabled
        c.speaker, c.settings_win, c.critique_ready = mock.Mock(enabled=False), mock.Mock(), mock.Mock()
        self.C.toggle_voice_only(c)
        self.assertEqual([self.cfg[k] for k in ("enable_pet_sprite", "enable_bubble", "enable_tts")], [False, False, True])
        self.assertTrue(c.speaker.enabled and c._voice_only())
        shown.assert_called_once_with(False)
        self.see(GAME, GAME, 0, 0)                                          # a game changes nothing about it
        self.assertNotIn(mock.call(True), shown.call_args_list)
        self.C.toggle_voice_only(c)
        self.assertEqual([self.cfg[k] for k in ("enable_pet_sprite", "enable_bubble", "enable_tts")], [True, True, True])
        shown.assert_called_with(True)
        self.assertEqual(c.critique_ready.emit.call_count, 2)
        self.C.toggle_voice_only(c)                                         # switched off during a game: after it
        self.see(GAME, GAME)
        shown.reset_mock()
        self.C.toggle_voice_only(c)
        shown.assert_not_called()
        self.see(0, 0)
        shown.assert_called_once_with(True)

    def test_drawing_switched_off_or_asleep(self):
        self.cfg["enable_pet_sprite"] = False
        self.assertEqual(self.see(GAME, GAME, 0, 0), [False])
        self.cfg["enable_pet_sprite"] = self.c._is_sleeping = True
        self.see(GAME, GAME, 0, 0)
        self.c.pet.enter_sleep_animation.assert_called_once()


if __name__ == "__main__":
    unittest.main()
