import os
import py_compile
import sys
import tempfile
import unittest

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)


class TestCloudCore(unittest.TestCase):
    def test_py_compile_key_modules(self):
        rel_paths = [
            "app_paths.py",
            "config_manager.py",
            "main.py",
            "brain/activity_log.py",
            "brain/user_profile.py",
            "brain/context_memory.py",
            "brain/token_tracker.py",
            "tts/edge_speaker.py",
            "ui/settings_window.py",
        ]
        for rel in rel_paths:
            full = os.path.join(ROOT_DIR, rel)
            self.assertTrue(os.path.exists(full), f"Missing {rel}")
            py_compile.compile(full, doraise=True)

    def test_default_config_keys(self):
        from config_manager import DEFAULT_CONFIG

        for key in (
            "tts_engine",
            "hachimic_voice",
            "ronova_tts_dir",
            "hachimic_dir",
            "activity_log_enabled",
        ):
            self.assertIn(key, DEFAULT_CONFIG)

    def test_activity_log_cleaning_privacy_and_storage(self):
        from brain.activity_log import ActivityLog, clean_title, is_private

        source, content = clean_title("chrome.exe", "测试视频_哔哩哔哩_bilibili - Google Chrome")
        self.assertEqual(source, "哔哩哔哩")
        self.assertEqual(content, "测试视频")

        self.assertTrue(is_private("chrome.exe", "Sign in - Google Accounts"))
        self.assertTrue(is_private("keepassxc.exe", "Database"))
        self.assertTrue(is_private("chrome.exe", "My Secret Project", blocklist=["secret"]))
        self.assertFalse(is_private("code.exe", "main.py - project - Visual Studio Code"))

        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "activity.db")
            cfg = {"activity_log_enabled": True, "enable_persistent_memory": True}
            log = ActivityLog(db_path, lambda k, d=None: cfg.get(k, d), idle=lambda: 0.0)
            try:
                log.feed(
                    {"title": "main.py - project - Visual Studio Code", "process": "code.exe", "scene": "work"},
                    now=1000.0,
                )
                log.feed(
                    {"title": "main.py - project - Visual Studio Code", "process": "code.exe", "scene": "work"},
                    now=1045.0,
                )
                log.close()

                conn = log._conn()
                rows = conn.execute("SELECT scene, source, content FROM sessions").fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0], ("work", "VS Code", "project"))
            finally:
                log.close()

    def test_user_profile_sensitive_filter(self):
        from brain.user_profile import clean_items

        items = [
            "喜欢在B站看游戏视频",
            "信用卡尾号1234",
            "手机号13800138000",
            "常用 VS Code 写 Python",
        ]
        cleaned = clean_items(items)
        self.assertEqual(cleaned, ["喜欢在B站看游戏视频", "常用 VS Code 写 Python"])

    def test_token_tracker_record_and_summary(self):
        import brain.token_tracker as tt_mod

        in_p, out_p = tt_mod.get_reference_unit_price("gemini-3.8-flash", "gemini")
        self.assertGreater(in_p, 0.0)
        self.assertGreater(out_p, 0.0)
        self.assertEqual(tt_mod.get_reference_unit_price("gemini-4-neon", "antigravity"), (0.0, 0.0))

        with tempfile.TemporaryDirectory() as tmp:
            orig_dir = tt_mod.USAGE_DIR
            orig_inst = tt_mod.TokenTracker._instance
            try:
                tt_mod.USAGE_DIR = tmp
                tt_mod.TokenTracker._instance = None
                tracker = tt_mod.TokenTracker()
                tracker.record(1000, 250, "gemini-3.8-flash", "gemini", {})
                day_summary = tracker.get_summary("day")
                self.assertEqual(day_summary["prompt_tokens"], 1000)
                self.assertEqual(day_summary["completion_tokens"], 250)
                self.assertEqual(day_summary["total_tokens"], 1250)
                self.assertEqual(day_summary["requests"], 1)
                self.assertGreater(day_summary["estimated_cost_usd"], 0.0)
            finally:
                tt_mod.USAGE_DIR = orig_dir
                tt_mod.TokenTracker._instance = orig_inst


if __name__ == "__main__":
    unittest.main()
