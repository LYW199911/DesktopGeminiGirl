import os
import sys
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
    """With Antigravity the key field shows a status in clear text, never the saved key."""

    def test_key(self):
        from config_manager import ConfigManager
        from brain.gemini_client import AntigravityEngineHelper
        from ui.settings_window import SettingsWindow
        self.app = QApplication.instance() or QApplication([])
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
                    self.assertNotIn(KEY, w.input_key.text())
                    self.assertTrue(w.input_key.text())
                    self.assertFalse(w.chk_agy_quick.isHidden())
                    w.save_and_apply()
                    self.assertEqual([s["api_key"] for s in saved if "api_key" in s][-1:], [KEY])
                    w.combo_provider.setCurrentIndex(w.combo_provider.findData("gemini"))
                    self.assertEqual(w.input_key.text(), KEY)
                    self.assertEqual(w.input_key.echoMode(), QLineEdit.EchoMode.Password)
                    self.assertTrue(w.chk_agy_quick.isHidden())


if __name__ == "__main__":
    unittest.main()
