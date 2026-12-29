import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
try:
    from PyQt6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLabel, QLineEdit, QMenu
except ImportError:
    QApplication = None

import config_manager as cm
import lang
import translations

OTHERS = [c for c in lang.LANGUAGES if c != lang.ORIGINAL]


def speaking(code, **values):
    return mock.patch.dict(cm.ConfigManager().config, language=code, **values)


class Files(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shown, cls.every = translations.read()

    def test_they_fit_the_code(self):
        for code in OTHERS:
            self.assertEqual(translations.problems(code, self.every), [])

    def test_nothing_is_left_out(self):
        """What is not translated: python tools/translations.py"""
        for code in OTHERS:
            self.assertEqual(translations.missing(code, self.shown), {})

    def test_what_the_code_goes_by_stays(self):
        for code in OTHERS:
            words = lang._words(code)
            for key, text in words.items():
                tag = re.match(r"\[\w+\]", key)
                self.assertTrue(not tag or text.startswith(tag[0]), text)
                self.assertNotIn(" & ", text)               # a button or a menu would swallow it
                self.assertEqual(re.findall(r"https?://[\w./-]*\w", key, re.A), re.findall(r"https?://[\w./-]*\w", text, re.A), text)
                self.assertFalse(code == "en" and re.search(r"[\u4e00-\u9fff]", text), text)
            for start in ("[relieved] 喵呜", "[curious] 喵？"):
                for key in words:
                    if key.startswith(start):
                        self.assertTrue(words[key].startswith(words[start]), words[key])

    def test_a_failure_is_known_in_every_language(self):
        from brain import speech_style
        for code in OTHERS:
            for key, text in lang._words(code).items():
                self.assertEqual(speech_style.is_failure(key), speech_style.is_failure(text), text)
                self.assertEqual(speech_style.not_set_up(key), speech_style.not_set_up(text), text)


class Words(unittest.TestCase):
    def test_values(self):
        with mock.patch.dict(lang._words("en"), {"{who}有 {n} 个": "{n} {n:voice|voices} of {who}"}), speaking("en"):
            self.assertEqual(lang.tr("{who}有 {n} 个", who="A", n=1), "1 voice of A")
            self.assertEqual(lang.tr("{who}有 {n} 个", who="A", n=2), "2 voices of A")
            self.assertEqual(lang.tr("没有翻译的 {x}", x=3), "没有翻译的 3")
        with speaking("zh"):
            self.assertEqual(lang.tr("保存"), "保存")
        with speaking("xx"):
            self.assertEqual(lang.current(), "zh")

    def test_only_untouched_settings_follow(self):
        start = dict(cm.DEFAULT_CONFIG)
        en = lang.follow(start, "zh", "en")
        self.assertEqual((en["tts_voice"], en["pet_name"], en["asr_language"]), ("en-US-AnaNeural", "HaGemi", "en"))
        back = lang.follow({**start, **en}, "en", "zh")
        self.assertEqual({**start, **en, **back}, start)
        mine = lang.follow({**start, "tts_voice": "zh-CN-YunxiNeural", "pet_name": "Momo"}, "zh", "ja")
        self.assertFalse({"tts_voice", "pet_name"} & set(mine))
        self.assertEqual(mine["asr_language"], "ja")

    def test_first_start(self):
        class Cfg:
            config = dict(cm.DEFAULT_CONFIG)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cm, "CONFIG_FILE", os.path.join(d, "config.json")), \
                mock.patch.object(lang, "of_system", return_value="ja"):
            open(cm.CONFIG_FILE, "w").close()
            lang.first_start(Cfg)
            self.assertEqual(Cfg.config["language"], "zh")          # she was here before: nothing changes
            os.remove(cm.CONFIG_FILE)
            lang.first_start(Cfg)
            self.assertEqual((Cfg.config["language"], Cfg.config["tts_voice"]), ("ja", "ja-JP-NanamiNeural"))

    def test_the_prompt(self):
        from brain import prompts
        get = cm.ConfigManager().get
        with speaking("zh"):
            self.assertEqual(prompts.in_language("s", "u", get), ("s", "u"))
        with speaking("ja"):
            system, user = prompts.in_language("s", "u", get)
            self.assertTrue(system.startswith("s\n") and user.startswith("u"))
            self.assertIn("日语", system)
            self.assertIn("日语", user)

    def test_what_she_calls_the_user(self):
        from brain import relationship
        with mock.patch.dict(lang._words("en"), {"主人早": "Morning, Master"}):
            for values, said in (({}, "Morning, Master"), ({"user_address": "Kim"}, "Morning, Kim"), ({"relationship": "friend"}, "Morning")):
                with speaking("en", **{"relationship": "master", "user_address": "", **values}):
                    self.assertEqual(relationship.say("主人早"), said)

    def test_touch_lines(self):
        """Every character's lines are there in every language, short enough for a bubble, and none is said twice."""
        from brain import relationship
        from ui.touch import LINES
        lines = {t for parts in LINES.values() for kinds in parts.values() for told in kinds for t in told}
        for code, room in (("en", 60), ("ja", 30)):
            for kind in ("master", "friend"):
                with speaking(code, relationship=kind, user_address=""):
                    said = {t: relationship.say(t) for t in lines}
                self.assertEqual([t for t, s in said.items() if s == t or len(s) > room], [])
                self.assertEqual(len(set(said.values())), len(lines))
                if code == "en":
                    self.assertEqual([s for s in said.values() if re.search(r"[\u4e00-\u9fff]", s)], [])


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Windows(unittest.TestCase):
    def setUp(self):
        self.app = Windows.app = QApplication.instance() or QApplication([])

    def texts(self, w):
        for c in w.findChildren(QLabel) + w.findChildren(QAbstractButton):
            yield c.text()
        for c in w.findChildren(QLineEdit):
            yield c.placeholderText()
        for c in w.findChildren(QComboBox):
            yield from (c.itemText(i) for i in range(c.count()))

    def test_the_settings_change_with_a_save(self):
        from ui.settings_window import SettingsWindow
        cfg = cm.ConfigManager()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(cm, "CONFIG_FILE", os.path.join(d, "config.json")), \
                mock.patch.object(cm, "CYBER_WHALE_CONFIG", os.path.join(d, "no")), mock.patch.dict(cfg.config, clear=True), \
                mock.patch.object(cm.ConfigManager, "set_autostart"), mock.patch.object(SettingsWindow, "_refresh_models_async"), \
                mock.patch.object(SettingsWindow, "_look_up_price"), mock.patch("antigravity_watch.set_enabled"), \
                mock.patch("perception.other_pets.programs", return_value=[]), \
                mock.patch("ui.settings_window.QMessageBox"):
            cfg.config.update(json.loads(json.dumps(cm.DEFAULT_CONFIG)))
            cfg.save()
            w = SettingsWindow()
            self.addCleanup(w.deleteLater)
            before, chinese = dict(cfg.config), [w.nav.item(i).text() for i in range(w.nav.count())]
            for code in ("en", "ja", "zh"):
                w.nav.setCurrentRow(8)
                w.combo_language.setCurrentIndex(w.combo_language.findData(code))
                w.save_and_apply()
                self.app.processEvents()
                self.app.sendPostedEvents(None, 52)         # DeferredDelete: the old page is gone
                self.assertEqual((cfg.get("language"), w.nav.currentRow(), w._changed()), (code, 8, {}))
                titles = [w.nav.item(i).text() for i in range(w.nav.count())]
                self.assertEqual(titles, [lang.tr(t) for t in chinese])
                if code == "en":
                    left = {t for t in self.texts(w) if re.search(r"[\u4e00-\u9fff]", t)}
                    self.assertEqual(left, {"中文", "日本語"})
            self.assertEqual(cfg.config, before)            # back in Chinese everything is as it was

    def test_menus(self):
        from ui.dynamic_pet_widget import DynamicDesktopPetWidget
        cfg = cm.ConfigManager()
        seen = []

        def read(menu, *_):
            for a in menu.actions():
                seen.append(a.text())
                if a.menu():
                    read(a.menu())
        with speaking("en", pet_name="HaGemi", second_pet_name="Mini Gemi", dynamic_idle_style="live2d_rt", dev_desktop_agent_enabled=True), \
                mock.patch.object(QMenu, "exec", read):
            pet = DynamicDesktopPetWidget(config_mgr=cfg)
            self.addCleanup(pet.deleteLater)
            pet._show_context_menu(pet.pos())
        self.assertIn("Settings", seen)
        self.assertEqual([t for t in seen if re.search(r"[\u4e00-\u9fff]", t)], [])

    def test_feedback(self):
        """The window is in English; what is sent to the developer keeps its Chinese fields."""
        from ui.feedback_dialog import KINDS, FeedbackDialog
        with speaking("en"):
            d = FeedbackDialog()
            self.addCleanup(d.deleteLater)
            self.assertEqual([t for t in self.texts(d) if re.search(r"[\u4e00-\u9fff]", t)], [])
            d.combo_type.setCurrentIndex(1)
            self.assertIn(KINDS[1], d._build_report_text()[1])
            for ok, msg in ((False, "timeout"), (True, lang.tr("反馈已成功一键发送给作者！感谢您的宝贵意见喵~"))):
                d._on_submit_finished(ok, msg)
                self.assertNotRegex(d.lbl_status.text(), r"[\u4e00-\u9fff]")

    def test_update(self):
        """Checking, downloading, unpacking and what can go wrong with each."""
        from ui import update_dialog as u
        new = {"tag_name": "v9.9.9", "body": "- One", "published_at": "2026-12-30T00:00:00Z",
               "assets": [{"name": "Ha-Gemi_v9.9.9_Windows_x64.zip", "size": 5 << 20}]}
        asked = []

        def ask(_parent, title, text, *_):
            asked.extend((title, text))
            return u.QMessageBox.StandardButton.No
        with speaking("en"), mock.patch.object(u.UpdateChecker, "check_async"), mock.patch.object(u.UpdateChecker, "extract_asset_async"), \
                mock.patch.object(u.UpdateChecker, "download_asset_async"), mock.patch.object(u, "launch_auto_installer") as install, \
                mock.patch.object(u, "pick_platform_asset", lambda assets: (assets or [None])[0]), \
                mock.patch.object(u.QMessageBox, "information", ask), mock.patch.object(u.QMessageBox, "question", ask), \
                mock.patch.object(u.QMessageBox, "warning", ask):
            d = u.UpdateDialog()
            self.addCleanup(d.deleteLater)
            for step in (lambda: None, lambda: d._on_check_finished({}, False, "timeout"), lambda: d._on_check_finished({**new, "assets": []}, True, ""),
                         lambda: d._on_check_finished(new, False, ""), lambda: d._on_extract_ready("x"), lambda: d._on_check_finished(new, True, ""),
                         lambda: d._on_extract_ready("x"), d._start_direct_download, lambda: d._on_download_finished("a.zip"), d._start_auto_update,
                         lambda: d._on_download_finished("a.zip"), lambda: d._on_extract_error("broken"), lambda: d._on_download_error("timeout")):
                step()
                for t in (*self.texts(d), d.text_browser.toPlainText()):
                    self.assertNotRegex(t, r"[\u4e00-\u9fff]")
            install.assert_not_called()
        self.assertEqual(len(asked), 10)
        self.assertEqual([t for t in asked if re.search(r"[\u4e00-\u9fff]", t)], [])


if __name__ == "__main__":
    unittest.main()
