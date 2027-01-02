"""禁止移动 / 恢复移动 in the pet's menu and walking / flying in the settings are one switch."""
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config_manager as cm  # noqa: E402

try:
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QApplication, QMenu
except ImportError:
    QApplication = None


class Stored(unittest.TestCase):
    """What is kept in the config file, over restarts."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = os.path.join(self.dir.name, "config.json")
        for p in (mock.patch.object(cm, "CONFIG_FILE", self.file), mock.patch.object(cm, "CYBER_WHALE_CONFIG", self.file + ".no")):
            p.start()
            self.addCleanup(p.stop)

    def start(self, **stored):
        if stored:
            with open(self.file, "w", encoding="utf-8") as f:
                json.dump(stored, f)
        c = object.__new__(cm.ConfigManager)
        c._init()
        return c

    def test_what_was_on_comes_back_after_a_restart(self):
        for was in ((True, False), (False, True), (True, True)):
            self.start(walk_enabled=was[0], jetpack_fly_enabled=was[1]).set_moving(False)
            c = self.start()
            self.assertEqual((c.move_settings(), c.get("move_locked")), ((False, False), True))
            c.set_moving(True)
            c = self.start()
            self.assertEqual((c.move_settings(), c.move_modes(), c.get("move_locked")), (was, was, False))

    def test_new_defaults_are_for_new_users(self):
        new = self.start()
        self.assertEqual([new.get(k) for k in ("dynamic_idle_style", "asr_provider", "walk_enabled", "music_sway_enabled", "new_look_offered")],
                         ["live2d_rt", "local_asr", True, True, True])
        old = self.start(pet_name="小哈")                       # says nothing about them
        self.assertEqual({k: old.get(k) for k in cm.OLD_DEFAULTS}, cm.OLD_DEFAULTS)
        old.load()
        self.assertEqual({k: old.get(k) for k in cm.OLD_DEFAULTS}, cm.OLD_DEFAULTS)
        chosen = self.start(walk_enabled=True, dynamic_idle_style="live2d_rt")
        self.assertEqual((chosen.get("walk_enabled"), chosen.get("dynamic_idle_style"), chosen.get("asr_provider")), (True, "live2d_rt", "tencent"))

    def test_a_new_user_stays_one_after_saving(self):
        c = self.start()
        c.save({"pet_name": "小哈"})
        c = self.start()
        self.assertTrue(c.get("walk_enabled") and c.get("music_sway_enabled") and c.get("new_look_offered"))
        c.set("music_intro_shown", True)
        c.load()                                # (the settings are read again after each save there)
        self.assertEqual(c.get("asr_provider"), "local_asr")

    def test_never_moved_before(self):
        c = self.start(walk_enabled=False, jetpack_fly_enabled=False)
        c.set_moving(True)
        self.assertEqual(c.move_settings(), (True, False))

    def test_old_config_locked_with_the_settings_still_ticked(self):
        c = self.start(walk_enabled=True, jetpack_fly_enabled=True, move_locked=True)
        self.assertEqual((c.move_settings(), c.get("move_locked")), ((False, False), True))
        c.set_moving(True)
        self.assertEqual(c.move_settings(), (True, True))


@unittest.skipIf(QApplication is None, "needs PyQt6")
class MenuAndSettings(unittest.TestCase):
    def setUp(self):
        import main
        from ui.dynamic_pet_widget import DynamicDesktopPetWidget
        from ui.settings_window import SettingsWindow
        self.app = MenuAndSettings.app = QApplication.instance() or QApplication([])
        self.cfg = cm.ConfigManager()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        file = os.path.join(tmp.name, "config.json")
        mine = {**cm.DEFAULT_CONFIG, "walk_enabled": True, "jetpack_fly_enabled": True, "pet_mode": "dynamic"}
        for p in (mock.patch.object(cm, "CONFIG_FILE", file), mock.patch.object(cm, "CYBER_WHALE_CONFIG", file + ".no"),
                  mock.patch.dict(self.cfg.config, mine, clear=True), mock.patch.object(cm.ConfigManager, "set_autostart"),
                  mock.patch.object(SettingsWindow, "_refresh_models_async", lambda *a, **k: None),
                  mock.patch("ui.settings_window.QMessageBox"), mock.patch("antigravity_watch.set_enabled")):
            p.start()
            self.addCleanup(p.stop)
        self.pet = DynamicDesktopPetWidget()
        self.pet.physics_timer.stop()
        self.win = SettingsWindow(is_dynamic=True)
        for w in (self.pet, self.win):
            self.addCleanup(w.deleteLater)
        self.said = []
        C = main.DesktopPetController
        self.ctl = mock.Mock(config_mgr=self.cfg, pet=self.pet, settings_win=self.win, pet_mode="dynamic",
                             _move_settings=self.cfg.move_settings())
        self.ctl.critique_ready.emit = self.said.append
        self.ctl._sync_move_lock = types.MethodType(C._sync_move_lock, self.ctl)
        self.pet.toggle_lock_move.connect(lambda: C.toggle_move_lock(self.ctl))
        self.win.settings_applied.connect(lambda: C.reload_settings(self.ctl))

    def menu(self, click=False):
        """The movement line in her context menu."""
        seen = []

        def shown(menu, *_):
            act = next(a for a in menu.actions() if "移动" in a.text())
            seen.append(act.text())
            if click:
                act.trigger()
        with mock.patch.object(QMenu, "exec", shown):
            self.pet._show_context_menu(QPoint(0, 0))
        return seen[0]

    def save(self, walk, fly):
        """Tick the boxes in the settings window and press save."""
        self.win.chk_walk_enabled.setChecked(walk)
        self.win.chk_jetpack_enabled.setChecked(fly)
        self.win.save_and_apply()

    def ticks(self):
        return self.win.chk_walk_enabled.isChecked(), self.win.chk_jetpack_enabled.isChecked()

    def test_seated_when_switched_off_she_stands_when_back(self):
        self.pet._sit_state, self.pet._is_peeking = {"hwnd": 0, "edge": "floor", "until": 1e18}, True
        self.pet.current_action_key = "sit_loop"
        self.pet.set_sprite_enabled(False)
        self.pet.set_sprite_enabled(True)
        self.pet.physics_timer.stop()
        self.assertEqual((self.pet._sit_state, self.pet._is_peeking, self.pet.current_action_key), (None, False, "idle"))
        self.pet.set_action("happy")
        self.assertEqual(self.pet.current_action_key, "happy")

    def test_out_of_sight_she_keeps_no_pictures(self):
        self.pet._ensure_action_loaded("idle")
        self.pet.set_sprite_enabled(False)
        self.assertEqual([k for k, act in self.pet.actions.items() if act["frames"] is not None], [])

    def test_one_switch(self):
        self.assertEqual((self.menu(click=True), self.ticks(), self.pet._move_locked), ("禁止移动", (False, False), True))
        self.assertEqual((self.menu(click=True), self.ticks(), self.pet._move_locked), ("恢复移动", (True, True), False))
        self.assertIn("漫步、飞行", self.said[-1])
        self.assertEqual(self.menu(), "禁止移动")

    def test_unticked_in_the_settings(self):
        self.cfg.config.update(walk_enabled=False, jetpack_fly_enabled=False)
        self.assertEqual(self.menu(click=True), "恢复移动")
        self.assertEqual((self.menu(), self.ticks()), ("禁止移动", (True, False)))

    def test_saved_in_the_settings(self):
        with mock.patch.object(self.pet, "set_sprite_enabled"):
            self.save(False, True)
            self.assertEqual(self.menu(), "禁止移动")
            self.save(False, False)                         # unticked there: the menu gives back what was on
            self.assertEqual((self.menu(click=True), self.cfg.move_settings()), ("恢复移动", (False, True)))
            self.menu(click=True)
            self.assertTrue(self.pet._move_locked)
            self.save(True, False)                          # ticked there: no longer locked
            self.assertEqual((self.menu(), self.pet._move_locked, self.cfg.move_modes()), ("禁止移动", False, (True, False)))


if __name__ == "__main__":
    unittest.main()
