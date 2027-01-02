import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from PyQt6.QtWidgets import QApplication, QCheckBox, QComboBox, QLineEdit, QSlider
except ImportError:
    QApplication = None

import config_manager as cm

# Values that this window does not show, or could not show exactly
ODD = {"api_timeout": 77, "bubble_duration": 41, "comment_on_games": False, "comment_on_work": False, "gravity_mode": "anti",
       "ai_intent_enabled": True, "ai_idle_think_minutes": 3, "auto_update_mode": "notify_only", "dynamic_fps": 30,
       "dynamic_low_memory_mode": False, "gemini_tts_model": "my-tts", "hachimic_url": "http://127.0.0.1:1234",
       "token_price_currency": "CNY", "token_custom_input_price": 0.123456, "cooldown_seconds": 600, "target_height": 700,
       "bubble_scale": 300, "bubble_font_size": 40, "tts_rate": "+80%", "tts_pitch": "-40Hz", "persona_style": "元气毒舌",
       "window_interaction_enabled": True, "window_carry_enabled": False, "dynamic_idle_style": "live2d_rt",
       "tts_voice": "ja-JP-SomeoneNeural", "hachimic_voice": "mine", "model": "some-model-9", "vertex_location": "mars-1",
       "asr_provider": "local_asr", "voice_hotkey": "Ctrl+Q", "capture_mode": "active_window", "made_up_by_hand": [1, 2],
       "dev_agent_disclaimer_accepted": True, "dev_desktop_agent_enabled": True, "dev_agent_permission_level": "trusted_auto"}


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Page(unittest.TestCase):
    def setUp(self):
        from ui.settings_window import SettingsWindow
        from log_manager import get_log_manager
        self.app = Page.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = os.path.join(tmp.name, "config.json")
        self.cfg = cm.ConfigManager()
        for p in (mock.patch.object(cm, "CONFIG_FILE", self.file), mock.patch.object(cm, "CYBER_WHALE_CONFIG", self.file + ".no"),
                  mock.patch.dict(self.cfg.config, clear=True), mock.patch.object(cm.ConfigManager, "set_autostart"),
                  mock.patch.object(SettingsWindow, "_refresh_models_async", lambda *a, **k: None),
                  mock.patch.object(SettingsWindow, "_look_up_price"),
                  mock.patch.object(type(get_log_manager()), "info"),        # not into the real log
                  mock.patch("ui.settings_window.QMessageBox"), mock.patch("antigravity_watch.set_enabled")):
            p.start()
            self.addCleanup(p.stop)

    def window(self, **values):
        from ui.settings_window import SettingsWindow
        self.cfg.config.clear()
        self.cfg.config.update(json.loads(json.dumps({**cm.DEFAULT_CONFIG, **values})))
        self.cfg.save()
        w = SettingsWindow()
        self.addCleanup(w.deleteLater)
        return w

    def test_the_speech_model(self):
        """Fetched by a click, seen when it is there, and only offered for the recognition on this computer."""
        import time
        from perception import voice_model
        with mock.patch.object(voice_model, "ready", return_value=False) as ready:
            w = self.window(asr_provider="local_asr")
            row = w.voice_model
            self.assertEqual((row.row.isHidden(), row.btn_download.isHidden(), row.btn_page.isHidden()), (False, False, False))

            def end():
                until = time.time() + 5
                while row._stop and time.time() < until:
                    self.app.processEvents()
                self.assertIsNone(row._stop)

            def until_stopped(progress, stop):
                progress(50_000_000)
                stop.wait(5)
                raise voice_model.Stopped
            with mock.patch.object(voice_model, "download", side_effect=until_stopped):
                row.btn_download.click()
                self.assertEqual(row.btn_download.text(), "取消")
                row.btn_download.click()
                end()
            self.assertIn("取消", row.row.hint.text())
            with mock.patch.object(voice_model, "download", side_effect=OSError("x")):
                row.btn_download.click()
                end()
            self.assertIn("没下载成功", row.row.hint.text())
            self.assertTrue(row.btn_download.isEnabled())
            with mock.patch.object(voice_model, "download", side_effect=lambda *_: setattr(ready, "return_value", True)):
                row.btn_download.click()
                end()
            self.assertEqual((row.btn_download.isHidden(), row.btn_page.isHidden(), row.btn_folder.isHidden()), (True, True, False))
            w._pick(w.combo_asr_provider, "gemini_audio")
            self.assertTrue(row.row.isHidden())

    def test_what_is_not_installed_is_offered(self):
        """A button to its own page, until it is there."""
        from brain import lm_studio
        from brain.gemini_client import AntigravityEngineHelper as Helper
        from ui.settings_window import AGY_PAGE, SettingsWindow
        from ui.lm_studio_rows import DOWNLOAD
        with mock.patch.object(Helper, "_find_agy_binary", return_value=None) as agy, mock.patch.object(lm_studio, "find", return_value="") as lms, \
                mock.patch.object(lm_studio, "state", return_value=lm_studio.State(False)), mock.patch.object(SettingsWindow, "_open_url") as opened:
            w = self.window(api_provider="antigravity")
            self.assertFalse(w.row_agy_path.isHidden())
            w.row_agy_path.findChildren(type(w.btn_show_key))[0].click()
            opened.assert_called_with(AGY_PAGE)
            agy.return_value = "C:/agy.exe"
            w._look_for_installed()
            self.assertTrue(w.row_agy_path.isHidden())
            w = self.window(api_provider="openai_compatible", custom_api_url="http://localhost:1234/v1", model="m")
            shown = lambda: [not b.isHidden() for b in (w.lms.btn_get, w.lms.btn_load, w.lms.btn_unload)]
            self.assertEqual(shown(), [True, False, False])
            w.lms.btn_get.click()
            opened.assert_called_with(DOWNLOAD)
            lms.return_value = "lms"
            w._look_for_installed()
            self.assertEqual(shown(), [False, True, True])

    def test_nothing_pops_up_while_the_window_is_built(self):
        """A widget shown before it has its place in the window is a little window of its own on the screen."""
        from PyQt6.QtCore import QEvent, QObject
        from PyQt6.QtWidgets import QWidget
        shown = []

        class Watch(QObject):
            def eventFilter(self, o, e):
                if e.type() == QEvent.Type.Show and isinstance(o, QWidget) and o.isWindow():
                    shown.append((type(o).__name__, o.text() if hasattr(o, "text") else ""))
                return False
        watch = Watch()
        self.app.installEventFilter(watch)
        self.addCleanup(self.app.removeEventFilter, watch)
        for provider, mode, engine in (("gemini", "dynamic", "hachimic"), ("vertex", "static", "edge_tts"),
                                       ("antigravity", "dynamic", "openai_tts"), ("openai_compatible", "static", "edge_tts")):
            w = self.window(api_provider=provider, pet_mode=mode, tts_engine=engine)
            self.assertEqual(shown, [], provider)
            w.show()
            self.app.processEvents()
            self.assertEqual([n for n, _ in shown], ["SettingsWindow"], provider)
            w.hide()
            shown.clear()

    def disk(self):
        with open(self.file, encoding="utf-8") as f:
            return json.load(f)

    def test_saving_without_a_change_changes_nothing(self):
        kinds = [{"api_provider": p, "pet_mode": m, "tts_engine": t, "enable_pet_sprite": s} for p, m, t, s in (
            ("gemini", "dynamic", "edge_tts", True), ("vertex", "static", "gemini_tts", True),
            ("antigravity", "dynamic", "hachimic", True), ("openai_compatible", "static", "openai_tts", False))]
        for odd in ({}, ODD):
            for kind in kinds:
                w = self.window(**{**odd, **kind})
                before = self.disk()
                w.save_and_apply()
                w.save_and_apply()
                self.assertEqual({k: v for k, v in self.disk().items() if before.get(k, "-") != v}, {}, kind)

    def test_every_control_saves_only_its_own_setting(self):
        w = self.window(**ODD)
        may_go_together = [{"walk_enabled", "wandering_enabled"}, {"jetpack_fly_enabled", "wandering_enabled"},
                           {"window_interaction_enabled", "window_carry_enabled"}, {"pet_mode", "dynamic_idle_style"},
                           {"persona_style", "catchphrases"}, {"api_provider", "model", "models_by_provider"}]
        # These have a file or nothing of their own behind them; a new language builds the window anew (test_languages)
        others = {"chk_autostart", "chk_with_antigravity", "combo_token_scope", "combo_language"}
        seen = set()
        for name, c in list(vars(w).items()):
            if name in others or not isinstance(c, (QCheckBox, QComboBox, QLineEdit, QSlider)):
                continue
            w.save_and_apply()
            before = self.disk()
            old = c.isChecked() if isinstance(c, QCheckBox) else c.value() if isinstance(c, QSlider) else \
                c.currentIndex() if isinstance(c, QComboBox) else c.text()
            if isinstance(c, QCheckBox):
                c.setChecked(not c.isChecked())
            elif isinstance(c, QSlider):
                c.setValue(c.minimum() + 3 if c.value() != c.minimum() + 3 else c.minimum() + 4)
            elif isinstance(c, QComboBox):
                c.setCurrentIndex(next(i for i in range(c.count()) if c.itemText(i) != c.currentText()))
            else:
                c.setText("7" if "price" in name or "budget" in name else "something else")
            w.save_and_apply()
            after = self.disk()
            changed = {k for k in after if after[k] != before.get(k)}
            for put in ("setChecked", "setValue", "setCurrentIndex", "setText"):
                if hasattr(c, put) and not (put == "setText" and isinstance(c, QCheckBox)):
                    getattr(c, put)(old)
                    break
            if name == "input_custom_voice":        # counts only while 自定义 is chosen
                continue
            self.assertTrue(changed, name)
            self.assertTrue(len(changed) == 1 or any(changed <= t for t in may_go_together), (name, changed))
            seen |= changed
        self.assertGreater(len(seen), 45)

    def test_what_was_saved_comes_back(self):
        from ui.settings_window import SettingsWindow
        w = self.window()
        for name, c in list(vars(w).items()):
            if isinstance(c, QCheckBox):
                c.setChecked(not c.isChecked())
            elif isinstance(c, QSlider):
                c.setValue((c.minimum() + c.maximum()) // 3)
        w._dev_disclaimer_accepted = True
        w.combo_look.setCurrentIndex(w.combo_look.findData("dynamic/live2d_rt"))
        w.combo_tts_engine.setCurrentIndex(0)
        w.combo_voice.setCurrentIndex(3)
        w.input_name.setText("小哈")
        w.save_and_apply()
        again = SettingsWindow()
        self.addCleanup(again.deleteLater)
        self.assertEqual(again._values(), w._values())
        self.assertEqual((self.disk()["pet_mode"], self.disk()["dynamic_idle_style"], self.disk()["pet_name"]), ("dynamic", "live2d_rt", "小哈"))

    def test_the_old_pre_rendered_choice_is_the_real_time_one_now(self):
        import config_manager
        from ui.dynamic_pet_widget import resolve_idle_style
        self.assertEqual((config_manager.DEFAULT_CONFIG["pet_mode"], config_manager.DEFAULT_CONFIG["dynamic_idle_style"]), ("dynamic", "live2d_rt"))
        self.assertEqual((resolve_idle_style(None), resolve_idle_style("classic")), ("live2d_rt", "classic"))    # a choice made stays
        w = self.window(dynamic_idle_style="live2d")
        self.assertEqual([w.combo_look.itemData(i) for i in range(w.combo_look.count())],
                         ["dynamic/classic", "dynamic/live2d_rt", "static"])
        self.assertEqual(w.combo_look.currentData(), "dynamic/live2d_rt")
        self.assertEqual(w._changed(), {})                      # nobody is asked about a change they did not make
        w.combo_look.setCurrentIndex(0)
        w.save_and_apply()
        self.assertEqual(self.disk()["dynamic_idle_style"], "classic")
        for style in ("classic", "live2d_rt"):
            self.assertEqual(self.window(dynamic_idle_style=style).combo_look.currentData(), f"dynamic/{style}")

    def test_edits_by_hand_are_kept(self):
        w = self.window()
        data = {**self.disk(), "api_timeout": 90, "bubble_duration": 3}
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.utime(self.file, ns=(1, 1))              # surely another time than ours
        w.slider_cooldown.setValue(99)
        w.save_and_apply()
        got = self.disk()
        self.assertEqual((got["api_timeout"], got["bubble_duration"], got["cooldown_seconds"]), (90, 3, 99))
        self.assertEqual(self.cfg.get("api_timeout"), 90)

    def test_a_broken_file_is_kept_aside(self):
        w = self.window(api_key="AIza" + "x" * 30)
        with open(self.file, "w", encoding="utf-8") as f:
            f.write('{"api_timeout": 90,,}')
        os.utime(self.file, ns=(1, 1))
        w.save_and_apply()
        self.assertEqual(self.disk()["api_key"], "AIza" + "x" * 30)
        with open(os.path.join(os.path.dirname(self.file), "config.broken.json"), encoding="utf-8") as f:
            self.assertIn("90,,", f.read())

    def more(self, w, act):
        """Opens 更多选项, lets `act` use it, and returns the settings announced as applied."""
        from ui.options_dialog import OptionsDialog
        applied = []
        w.settings_applied.connect(lambda: applied.append(1))

        def use(d):
            act(d)
            return d.result()
        with mock.patch.object(OptionsDialog, "exec", use):
            w._open_more_options()
        return len(applied)

    def test_more_options_are_real_and_listed(self):
        from ui.options_dialog import OptionsDialog
        d = OptionsDialog(self.window().config_mgr)
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.values(), {k: cm.DEFAULT_CONFIG[k] for k in d.controls})
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.assertEqual([k for k in d.controls if f"`{k}`" not in readme], [])

    def test_more_options_each_saves_itself(self):
        from ui.options_dialog import OptionsDialog
        for key in OptionsDialog(self.window().config_mgr).controls:
            w = self.window(api_timeout=500, bubble_duration=2.5)         # by hand, outside the sliders
            before = self.disk()

            def act(d):
                c = d.controls[key]
                if hasattr(c, "setChecked"):
                    c.setChecked(not c.isChecked())
                elif hasattr(c, "setCurrentIndex"):
                    c.setCurrentIndex(c.count() - 1)
                elif hasattr(c, "setValue"):
                    c.setValue(c.minimum() + 1)
                else:
                    c.setText(" 7 " if key == "token_budget_rmb" else " other ")
                d.save()
            self.assertEqual(self.more(w, act), 1, key)
            after = self.disk()
            self.assertEqual({k for k in after if after[k] != before[k]}, {key})
            w.save_and_apply()                          # the page behind it changes nothing back
            self.assertEqual(self.disk(), after, key)

    def test_more_options_show_what_fits(self):
        """What belongs to something switched off is not shown, and 恢复默认 leaves it alone."""
        from ui.options_dialog import OptionsDialog
        mine = {"live_watch_frame_seconds": 9, "hachimic_url": "http://x", "window_carry_enabled": True, "token_budget_rmb": 120.0, "gravity_mode": "anti"}
        w = self.window(**mine)
        d = OptionsDialog(w.config_mgr)
        self.addCleanup(d.deleteLater)
        self.assertEqual({k for k in mine if d.rows[k].isHidden()}, set(mine) - {"token_budget_rmb", "gravity_mode"})
        d._defaults()
        d.save()
        self.assertEqual({k: self.disk()[k] for k in mine}, {**mine, "token_budget_rmb": 50.0, "gravity_mode": "normal"})
        for wrong in ("abc", "-3", "0", "nan", "inf"):
            d.controls["token_budget_rmb"].setText(wrong)
            self.assertEqual(d.values()["token_budget_rmb"], 50.0, wrong)
        d = OptionsDialog(w.config_mgr, None, {"tts_engine": "hachimic", "dev_desktop_agent_enabled": True})   # chosen, not saved yet
        self.addCleanup(d.deleteLater)
        self.assertEqual([d.rows[k].isHidden() for k in ("hachimic_url", "window_carry_enabled", "gemini_tts_model")], [False, False, True])

    def test_rows_of_what_is_off_are_hidden(self):
        w = self.window()
        pairs = ((w.chk_auto, [w.row_cooldown]),
                 (w.chk_tts, [w.row_engine, w.row_voice, *w.rows_edge]),)
        before = w._values()
        for on in (False, True, False):
            for switch, rows in pairs:
                switch.setChecked(on)
                self.assertEqual({r.isHidden() for r in rows}, {not on})
        w.save_and_apply()
        again = self.window(**self.disk())              # and so when the window is opened anew
        for r in (again.row_cooldown, again.row_engine, again.row_voice):
            self.assertTrue(r.isHidden())
        off = {"auto_mode", "enable_tts"}
        self.assertEqual({k for k, v in again._values().items() if before[k] != v} - off, set())

    def test_more_options_cancel_defaults_and_unsaved_pages(self):
        w = self.window(gravity_mode="anti", api_timeout=90)
        w.input_name.setText("小哈")
        before = self.disk()
        self.assertEqual(self.more(w, lambda d: (d.controls["comment_on_games"].setChecked(False), d.reject())), 0)
        self.assertEqual(self.more(w, lambda d: d.save()), 0)
        self.assertEqual(self.disk(), before)
        from ui.options_dialog import DEFAULT_CONFIG
        self.more(w, lambda d: (d.show_values(DEFAULT_CONFIG), d.save()))
        self.assertEqual((self.disk()["gravity_mode"], self.disk()["api_timeout"]), ("normal", 35))
        self.assertEqual(w.input_name.text(), "小哈")      # typed on the page, not saved yet
        self.assertEqual(self.disk()["pet_name"], before["pet_name"])
        w.save_and_apply()
        self.assertEqual((self.disk()["pet_name"], self.disk()["gravity_mode"]), ("小哈", "normal"))

    def test_asks_before_changes_are_lost(self):
        import ui.settings_window as sw
        w = self.window()
        heard = []
        w.settings_applied.connect(lambda: heard.append(1))
        w.show()
        self.addCleanup(w.hide)
        self.app.processEvents()

        def close(answer):
            """answer: the button clicked: 0 save, 1 do not save, 2 go on; None: there must be no question."""
            sw.QMessageBox.reset_mock()
            box, buttons = sw.QMessageBox.return_value, [object() for _ in range(3)]
            box.addButton.side_effect = buttons
            box.clickedButton.return_value = buttons[answer or 0]
            w.close()
            self.assertEqual(box.exec.call_count, 0 if answer is None else 1)
            gone = not w.isVisible()
            w.show()
            return gone
        for i in range(w.combo_provider.count()):       # only looking at the pages changes nothing
            w.nav.setCurrentRow(i)
        self.assertTrue(close(None))
        w.input_name.setText("小哈")
        self.assertFalse(close(2))
        self.assertEqual((w.input_name.text(), self.disk()["pet_name"]), ("小哈", "哈Gemi"))
        self.assertTrue(close(1))
        self.assertEqual((w.input_name.text(), self.disk()["pet_name"], heard), ("哈Gemi", "哈Gemi", []))
        w.slider_bubble_font.setValue(w.slider_bubble_font.value() + 1)
        self.assertTrue(close(1))
        self.assertEqual(len(heard), 1)                 # the pet goes back to the size that is saved
        w.input_name.setText("小哈")
        self.assertTrue(close(0))
        self.assertEqual(self.disk()["pet_name"], "小哈")
        self.assertTrue(close(None))
        w.chk_autostart.setChecked(not w.chk_autostart.isChecked())
        self.assertFalse(close(2))
        w.hide()
        self.assertTrue(w.may_close())

    def test_each_provider_keeps_its_model(self):
        w = self.window(api_provider="antigravity", model="gemini-helium-low")
        go = lambda p: w.combo_provider.setCurrentIndex(w.combo_provider.findData(p))
        name = lambda: w.combo_model.currentText()
        self.assertEqual(name(), "gemini-helium-low")
        go("openai_compatible")
        self.assertEqual(name(), "google/gemini-3.8-flash")
        w._use_lm_studio()
        self.assertEqual(name(), "")
        w.combo_model.setCurrentText("gemma")
        w._use_openai()
        w._use_lm_studio()
        self.assertEqual(name(), "gemma")
        w.save_and_apply()
        w = self.window(**self.disk())                  # the pet is started again
        self.assertEqual(name(), "gemma")
        go("antigravity")
        self.assertEqual(name(), "gemini-helium-low")
        w.save_and_apply()
        self.assertEqual(self.disk()["model"], "gemini-helium-low")
        w = self.window(**self.disk())
        self.assertEqual(name(), "gemini-helium-low")
        go("gemini")
        self.assertEqual(name(), "gemini-3.8-flash")
        go("antigravity")
        self.assertEqual((name(), w._changed()), ("gemini-helium-low", {}))
        go("openai_compatible")
        self.assertEqual(name(), "gemma")

    def test_lm_studio_rows(self):
        from ui import lm_studio_rows as rows
        at_once = lambda target, daemon: mock.Mock(start=target)
        with mock.patch.object(rows.lm_studio, "load", return_value=(True, "好了。")) as load, \
                mock.patch.object(rows.lm_studio, "unload", side_effect=RuntimeError("x")), \
                mock.patch.object(rows.threading, "Thread", at_once):
            w = self.window(api_provider="openai_compatible", custom_api_url="http://localhost:1234/v1", model="big")
            self.assertFalse(w.lms.row.isHidden())
            w.lms.load()
            load.assert_called_with("big", "http://localhost:1234/v1", instead_of="big")
            self.assertEqual(w.lms.row.hint.text(), "好了。")
            w.combo_model.setCurrentText("small")
            w.lms.load()
            self.assertIn("保存", w.lms.row.hint.text())
            w.lms.unload()
            self.assertIn("出错", w.lms.row.hint.text())
            self.assertTrue(w.lms.btn_load.isEnabled())
            w.input_api_url.setText("http://localhost:11434/v1")
            self.assertTrue(w.lms.row.isHidden() and w.lms.row_auto.isHidden())

    def test_rows_fit_the_choice(self):
        w = self.window()
        shown = lambda r: not r.isHidden()
        for i in range(w.combo_provider.count()):
            w.combo_provider.setCurrentIndex(i)
            p = w.combo_provider.currentData()
            self.assertEqual((shown(w.row_api_url), shown(w.rows_vertex[0]), shown(w.row_agy_quick), shown(w.row_balance)),
                             (p == "openai_compatible", p == "vertex", p == "antigravity", p == "openai_compatible"))
        for i in range(w.combo_tts_engine.count()):
            w.combo_tts_engine.setCurrentIndex(i)
            e = w.combo_tts_engine.currentData()
            self.assertEqual((shown(w.row_voice), shown(w.rows_edge[0]), shown(w.rows_custom_tts[0]), shown(w.row_service)),
                             (e != "openai_tts", e == "edge_tts", e == "openai_tts", e in ("hachimic", "openai_tts")))
        w.combo_look.setCurrentIndex(w.combo_look.findData("static"))
        self.assertEqual((shown(w.card_outfits), shown(w.card_moves)), (True, False))
        self.assertTrue(w.row_code.isHidden())

    def test_full_control_is_only_offered_on_windows(self):
        w = self.window(dev_desktop_agent_enabled=True, dev_agent_disclaimer_accepted=True, full_control_enabled=True)
        for system, there in (("win32", True), ("darwin", False)):
            with mock.patch.object(sys, "platform", system):
                w._sync_dev_agent_controls()
            self.assertEqual([r.isVisibleTo(r.parentWidget()) for r in (w.row_full_control, *w.rows_full_control)],
                             [there] * (1 + len(w.rows_full_control)), system)
            self.assertTrue(w.row_permission.isVisibleTo(w.row_permission.parentWidget()))

    def test_voice_only_from_the_menus_is_not_undone(self):
        w = self.window(enable_tts=False)
        w.config_mgr.save({"enable_pet_sprite": False, "enable_bubble": False, "enable_tts": True})
        w.sync_voice()
        w.input_name.setText("小哈")
        w.save_and_apply()
        self.assertEqual([self.disk()[k] for k in ("enable_pet_sprite", "enable_bubble", "enable_tts", "pet_name")], [False, False, True, "小哈"])


if __name__ == "__main__":
    unittest.main()
