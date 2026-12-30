import os
import sys
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from PyQt6.QtWidgets import QApplication, QLineEdit
    HAS_QT = True
except ImportError:
    HAS_QT = False

KEY = "AIza" + "x" * 30


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class KeyField(unittest.TestCase):
    """With Antigravity the key field is not there; the saved key stays, and is never in clear text."""

    def test_key(self):
        from config_manager import ConfigManager
        from brain.gemini_client import AntigravityEngineHelper
        from ui.settings_window import SettingsWindow
        KeyField.app = QApplication.instance() or QApplication([])      # kept: the log manager goes with it
        cfg = ConfigManager()
        saved = []
        with mock.patch.dict(cfg.config, {"api_provider": "antigravity", "api_key": KEY}), \
                mock.patch.object(ConfigManager, "save", lambda s, new=None: saved.append(new or {})), \
                mock.patch.object(SettingsWindow, "_refresh_models_async", lambda *a, **k: None), \
                mock.patch.object(ConfigManager, "set_autostart"), \
                mock.patch("ui.settings_window.QMessageBox"), \
                mock.patch("antigravity_watch.set_enabled"):
            for found in ("C:/agy.exe", None):
                with mock.patch.object(AntigravityEngineHelper, "_find_agy_binary", lambda *a, **k: found):
                    w = SettingsWindow()
                    self.addCleanup(w.deleteLater)
                    self.assertTrue(w.row_key.isHidden())
                    self.assertEqual(w.input_key.echoMode(), QLineEdit.EchoMode.Password)
                    self.assertEqual("agy.exe" in w.row_provider.hint.text(), bool(found))
                    self.assertFalse(w.row_agy_quick.isHidden())
                    self.assertEqual(w.row_agy_path.isHidden(), bool(found))
                    w.save_and_apply()
                    self.assertTrue(all(s.get("api_key", KEY) == KEY for s in saved))
                    w.combo_provider.setCurrentIndex(w.combo_provider.findData("gemini"))
                    self.assertEqual(w.input_key.text(), KEY)
                    self.assertEqual(w.input_key.echoMode(), QLineEdit.EchoMode.Password)
                    self.assertTrue(w.row_agy_quick.isHidden())
                    w.btn_show_key.click()
                    w.combo_provider.setCurrentIndex(w.combo_provider.findData("antigravity"))
                    self.assertEqual(w.input_key.echoMode(), QLineEdit.EchoMode.Password)

    def test_agy_model_list(self):
        """The list comes from agy, and never changes the model that the user picked."""
        from config_manager import ConfigManager
        from brain.gemini_client import AntigravityEngineHelper
        from ui.settings_window import SettingsWindow
        KeyField.app = QApplication.instance() or QApplication([])      # kept: the log manager goes with it
        real = ["new-1", "new-1-high", "new-2"]
        names = lambda w: [w.combo_model.itemText(i) for i in range(w.combo_model.count())]
        with mock.patch.dict(ConfigManager().config, {"api_provider": "antigravity", "api_key": KEY, "model": "new-1-high"}), \
                mock.patch.object(ConfigManager, "take_edits", return_value=False), \
                mock.patch.object(AntigravityEngineHelper, "_find_agy_binary", lambda *a, **k: "C:/agy.exe"), \
                mock.patch.object(AntigravityEngineHelper, "list_models", return_value=real) as ask, \
                mock.patch("requests.get", side_effect=OSError("no network in tests")), \
                mock.patch("ui.settings_window.QMessageBox") as box:
            w = SettingsWindow()
            self.addCleanup(w.deleteLater)
            self.assertEqual(w.combo_model.currentText(), "new-1-high")
            ask.assert_not_called()                     # not at every start of the pet
            w.show()
            end = time.time() + 5
            while names(w) != real and time.time() < end:
                self.app.processEvents()
                time.sleep(0.01)
            self.assertEqual(names(w), real)
            self.assertEqual((w.combo_model.currentText(), w.combo_model.currentIndex()), ("new-1-high", 1))
            box.information.assert_not_called()
            w.combo_model.setCurrentText("gone")
            w._on_models_fetched(real, "", False, "antigravity")
            self.assertEqual(w.combo_model.currentText(), "gone")
            self.assertIn("gone", box.information.call_args[0][2])
            w.combo_provider.setCurrentIndex(w.combo_provider.findData("vertex"))
            before = names(w)
            w._on_models_fetched(real, "", True, "antigravity")     # an answer that comes too late
            self.assertEqual(names(w), before)
            w.combo_provider.setCurrentIndex(w.combo_provider.findData("antigravity"))
            self.assertEqual(names(w), real)
            self.assertEqual(ask.call_count, 1)
            w.hide()

    def test_memory_and_gravity(self):
        from config_manager import ConfigManager
        from ui.settings_window import SettingsWindow
        KeyField.app = QApplication.instance() or QApplication([])      # kept: the log manager goes with it
        cfg = ConfigManager()
        saved = {}
        with mock.patch.dict(cfg.config, {"memory_everything_enabled": False, "gravity_mode": "anti",
                                          "enable_persistent_memory": True}), \
                mock.patch.object(ConfigManager, "save", lambda s, new=None: saved.update(new or {})), \
                mock.patch.object(SettingsWindow, "_refresh_models_async", lambda *a, **k: None), \
                mock.patch.object(ConfigManager, "set_autostart"), \
                mock.patch("ui.settings_window.QMessageBox") as box, \
                mock.patch("antigravity_watch.set_enabled"):
            w = SettingsWindow()
            self.addCleanup(w.deleteLater)
            only_chats = w.row_memory.hint.text()
            self.assertTrue(w.chk_memory.isChecked())
            self.assertFalse(w._explain_memory())       # looks at the terms and closes them: as before
            self.assertTrue(w.chk_memory.isChecked())
            w.chk_memory.click()
            self.assertEqual(box.return_value.exec.call_count, 1)       # nothing to agree to for switching off
            w.chk_memory.click()
            self.assertFalse(w.chk_memory.isChecked() or w._values()["memory_everything_enabled"])
            self.assertIn("免责声明", box.return_value.setText.call_args[0][0])
            box.return_value.clickedButton.return_value = box.return_value.addButton.return_value
            w.chk_memory.click()
            self.assertTrue(w.chk_memory.isChecked())
            self.assertNotEqual(w.row_memory.hint.text(), only_chats)
            asked = box.return_value.exec.call_count
            w.chk_memory.click()
            w.chk_memory.click()                        # agreed once is enough
            self.assertEqual(box.return_value.exec.call_count, asked)
            w.save_and_apply()
        self.assertIs(saved["memory_everything_enabled"], True)
        self.assertNotIn("gravity_mode", saved)                 # not on the page any more: left as it is


if __name__ == "__main__":
    unittest.main()
