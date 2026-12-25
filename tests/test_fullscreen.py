"""She steps back while a full-screen game is in front (perception/fullscreen.py, main.py)."""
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


class Controller(unittest.TestCase):
    def setUp(self):
        import main
        self.main, self.C = main, main.DesktopPetController
        self.cfg = {"fullscreen_step_back": True}
        c = self.c = types.SimpleNamespace(_game_hwnd=0, _game_seen=(0, 0), _game_shown=0, _is_sleeping=False, pet_mode="dynamic",
                                           logger=mock.Mock(), pet=mock.Mock())
        c.config_mgr = types.SimpleNamespace(get=lambda k, d=None: self.cfg.get(k, d), save=self.cfg.update)
        c.pet.winId.return_value = PET
        for n in ("_sprite_on", "_step_back"):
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
        self.C.toggle_visibility(self.c)
        self.assertEqual(self.see(0, GAME, GAME, GAME), [False, True])     # stays for this game
        self.assertEqual(self.see(9, 9), [False, True, False])             # not for the next one

    def test_drawing_switched_off_or_asleep(self):
        self.cfg["enable_pet_sprite"] = False
        self.assertEqual(self.see(GAME, GAME, 0, 0), [False])
        self.cfg["enable_pet_sprite"] = self.c._is_sleeping = True
        self.see(GAME, GAME, 0, 0)
        self.c.pet.enter_sleep_animation.assert_called_once()


if __name__ == "__main__":
    unittest.main()
