"""python -m unittest tests.test_activity_log"""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain.activity_log import ActivityLog, clean_title, is_private, format_duration, period_start, shows_keys  # noqa: E402


def info(title, process="chrome.exe", scene="video", is_self=False):
    return {"title": title, "process": process, "scene": scene, "is_self": is_self}


class CleanTitle(unittest.TestCase):
    def test_sites(self):
        cases = [
            ("chrome.exe", "【猫猫】第一次见到雪_哔哩哔哩_bilibili - Google Chrome", ("哔哩哔哩", "【猫猫】第一次见到雪")),
            ("msedge.exe", "(3) Lofi beats - YouTube 和另外 2 个页面 - 个人 - Microsoft\u200b Edge", ("YouTube", "Lofi beats")),
            ("firefox.exe", "如何评价黑神话？ - 知乎 — Mozilla Firefox", ("知乎", "如何评价黑神话？")),
            ("chrome.exe", "LYW199911/DesktopGeminiGirl · GitHub - Google Chrome", ("GitHub", "LYW199911/DesktopGeminiGirl")),
            ("chrome.exe", "Some page - Google Chrome", ("Chrome", "Some page")),
            ("code.exe", "● main.py - gemini_desktop_pet - Visual Studio Code", ("VS Code", "gemini_desktop_pet")),
            ("antigravity.exe", "live2d_rig.py - amazing-mendel - Antigravity", ("Antigravity", "amazing-mendel")),
            ("pycharm64.exe", "myproj – app.py", ("PyCharm", "myproj")),
            ("potplayermini64.exe", "电影.mkv - PotPlayer", ("PotPlayer", "电影.mkv")),
            ("starrail.exe", "崩坏：星穹铁道", ("崩坏：星穹铁道", "崩坏：星穹铁道")),
            ("explorer.exe", "下载", ("文件资源管理器", "下载")),
        ]
        for proc, title, want in cases:
            self.assertEqual(clean_title(proc, title), want, title)

    def test_title_with_x_kept(self):
        self.assertEqual(clean_title("chrome.exe", "Windows X - Google Chrome")[1], "Windows X")


class Private(unittest.TestCase):
    def test_private(self):
        self.assertTrue(is_private("chrome.exe", "新标签页 - InPrivate - Microsoft Edge"))
        self.assertTrue(is_private("chrome.exe", "登录 - 支付宝"))
        self.assertTrue(is_private("KeePassXC.exe", "数据库"))
        self.assertTrue(is_private("chrome.exe", "我的秘密日记", ["秘密"]))
        self.assertTrue(is_private("wechat.exe", "聊天", ["WeChat"]))
        self.assertTrue(is_private("chrome.exe", "收件箱 (12) - someone@example.com - Gmail"))
        self.assertTrue(is_private("chrome.exe", "Updates about your Visa application - Google Chrome"))
        self.assertFalse(is_private("chrome.exe", "猫猫视频"))

    def test_latin_words_need_word_edges(self):
        for t in ("UI design inspiration - YouTube - Google Chrome", "Product catalog index - Mozilla Firefox",
                  "Weather outlook for Tokyo - Google Chrome", "Daily Mail - Latest news - Google Chrome",
                  "blogin tutorial - Google Chrome", "Python 密码学入门 - 知乎 - Google Chrome"):
            self.assertFalse(is_private("chrome.exe", t), t)
        for t in ("Sign in - Google Accounts", "用户login页面", "Log-in | Example", "Mail - Lin - Outlook",
                  "Outlook", "我的密码 - Google Chrome", "Reset your passwords"):
            self.assertTrue(is_private("chrome.exe", t), t)

    def test_address_of_a_sign_in_page(self):
        for t in ("example.com/auth?origin=file%253A%252F%252F&type=google - Google Chrome", "https://id.example.co.jp/oauth2/v2/authorize?x=1",
                  "www.example.com/user/login?next=/ - Mozilla Firefox", "app.example.com/#access_token=abc"):
            self.assertTrue(is_private("chrome.exe", t), t)
        for t in ("github.com/someone/authors-list - Google Chrome", "example.com/blog/tokenizer.html", "作者 author 介绍 - 知乎",
                  "auth.py - project - Visual Studio Code"):
            self.assertFalse(is_private("chrome.exe", t), t)

    def test_mac_private_apps(self):
        for proc in ("Keychain Access", "钥匙串访问", "Mail", "Microsoft Outlook", "loginwindow"):
            self.assertTrue(is_private(proc, "anything"), proc)


class KeyFile(unittest.TestCase):
    def test_config_file(self):
        for process, title in (("notepad.exe", "config.json - Notepad"), ("notepad.exe", "*config.json - 记事本"),
                               ("Notepad.exe", "config - Notepad"), ("Code.exe", "● config.json - Ha-Gemi - Visual Studio Code"),
                               ("notepad++.exe", "D:\\Ha-Gemi\\config.json - Notepad++"), ("TextEdit", "config.json"),
                               ("notepad.exe", "config.broken.json - Notepad")):
            self.assertTrue(shows_keys(process, title) and is_private(process, title), title)
        for process, title in (("Code.exe", "tsconfig.json - app - Visual Studio Code"), ("notepad.exe", "configuration notes - Notepad"),
                               ("chrome.exe", "config - Google Search"), ("notepad.exe", "todo.txt - Notepad"), ("", "")):
            self.assertFalse(shows_keys(process, title), title)


class Scenes(unittest.TestCase):
    def test_video_words(self):
        from perception.window_tracker import classify_scene
        for title in ("LIVE: finals", "Frieren EP12", "Frieren ep. 3", "Dark S01E02", "Lofi - YouTube", "葬送的芙莉莲 第12集", "第 3 话", "某剧 全24集",
                      "Season 2 trailer", "【直播】打游戏"):
            self.assertEqual(classify_scene("chrome.exe", title), "video", title)
        for process, title, scene in (("notepad.exe", "todo.txt - Notepad", "general"), ("claude.exe", "Live2D 待机动画集成 - Claude", "general"),
                                      ("winword.exe", "第二季度 report.docx", "general"), ("code.exe", "deploy.py - x", "work"),
                                      ("excel.exe", "数据集.xlsx", "general"), ("chrome.exe", "Delivery - step 3", "general")):
            self.assertEqual(classify_scene(process, title), scene, title)


class MacNames(unittest.TestCase):
    def test_mac_display_names(self):
        self.assertEqual(clean_title("Google Chrome", "【猫猫】第一次见到雪_哔哩哔哩_bilibili"), ("哔哩哔哩", "【猫猫】第一次见到雪"))
        self.assertEqual(clean_title("Safari", "Some page")[0], "Safari")
        self.assertEqual(clean_title("Code", "main.py — gemini_desktop_pet"), ("VS Code", "gemini_desktop_pet"))
        self.assertEqual(clean_title("Cursor", "gemini_desktop_pet"), ("Cursor", "gemini_desktop_pet"))
        self.assertEqual(clean_title("code.exe", "gemini_desktop_pet - Visual Studio Code"), ("VS Code", "gemini_desktop_pet"))

    def test_idle_on_mac_uses_core_graphics(self):
        import types
        from unittest import mock
        import brain.activity_log as al
        fake = types.SimpleNamespace(kCGEventSourceStateHIDSystemState=1, kCGAnyInputEventType=0xFFFFFFFF,
                                     CGEventSourceSecondsSinceLastEventType=lambda s, t: 42.0)
        with mock.patch.object(al.sys, "platform", "darwin"), mock.patch.dict(sys.modules, {"Quartz": fake}), \
                mock.patch.object(al, "_cg_idle", None):
            self.assertEqual(al.last_input_idle_seconds(), 42.0)
        with mock.patch.object(al.sys, "platform", "linux"):
            self.assertIsNone(al.last_input_idle_seconds())


class Log(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = {"activity_log_enabled": True, "enable_persistent_memory": True, "activity_retention_days": 90,
                    "activity_blocklist": []}
        self.idle = 0.0
        self.log = ActivityLog(os.path.join(self.dir, "a.db"), lambda k, d=None: self.cfg.get(k, d), lambda: self.idle)
        self.t = period_start("today") + 20 * 3600       # 20:00 today

    def tearDown(self):
        self.log.close()

    def run_for(self, inf, secs):
        n = int(secs / 2.5)
        for _ in range(n):
            self.log.feed(inf, self.t)
            self.t += 2.5

    def test_session_and_short_visit(self):
        self.run_for(info("猫猫_哔哩哔哩_bilibili - Google Chrome"), 120)
        self.run_for(info("别的 - Google Chrome", scene="general"), 10)       # too short: dropped
        st = self.log.stats("today", self.t)
        self.assertEqual([d["content"] for d in st["top"]["video"]], ["猫猫"])
        self.assertAlmostEqual(st["top"]["video"][0]["secs"], 120, delta=3)
        self.assertEqual(st["top"]["general"], [])

    def test_pet_window_does_not_split_and_quick_return_merges(self):
        v = info("猫猫_哔哩哔哩_bilibili - Google Chrome")
        self.run_for(v, 60)
        self.run_for(info("哈Gemi 设置", "python.exe", "general", is_self=True), 20)
        self.run_for(v, 60)
        self.run_for(info("x - Google Chrome", scene="general"), 15)
        self.run_for(v, 60)
        st = self.log.stats("today", self.t)
        self.assertEqual(len(st["top"]["video"]), 1)
        self.assertEqual(st["top"]["video"][0]["n"], 1)
        rows = self.log._conn().execute("SELECT count(*) FROM sessions").fetchone()[0]
        self.assertEqual(rows, 1)

    def test_disabled_private_idle(self):
        self.cfg["activity_log_enabled"] = False
        self.run_for(info("猫猫_哔哩哔哩_bilibili - Google Chrome"), 100)
        self.cfg["activity_log_enabled"] = True
        self.cfg["enable_persistent_memory"] = False
        self.run_for(info("猫猫_哔哩哔哩_bilibili - Google Chrome"), 100)
        self.cfg["enable_persistent_memory"] = True
        self.run_for(info("登录 - 网上银行 - Google Chrome", scene="general"), 100)
        self.idle = 600
        self.run_for(info("main.py - proj - Visual Studio Code", "code.exe", "work"), 100)
        self.run_for(info("猫猫_哔哩哔哩_bilibili - Google Chrome"), 100)      # watching a video while idle counts
        st = self.log.stats("today", self.t)
        self.assertEqual(st["top"]["work"], [])
        self.assertEqual(st["top"]["general"], [])
        self.assertAlmostEqual(st["total"], 100, delta=3)

    def test_hourly_across_midnight(self):
        self.t = period_start("today") - 1800              # 23:30 yesterday, one hour
        self.run_for(info("游戏", "starrail.exe", "game"), 3600)
        h = self.log.hourly("all", self.t)
        self.assertAlmostEqual(h[23], 1800, delta=5)
        self.assertAlmostEqual(h[0], 1800, delta=5)
        tags = [a for a, _ in self.log.local_tags("all", self.t)]
        self.assertIn("夜猫子", tags)
        self.assertIn("游戏玩家", tags)
        self.assertIn("最近在玩「游戏」", tags)

    def test_purge_keeps_totals_and_delete_clear(self):
        self.t -= 100 * 86400
        self.run_for(info("老视频_哔哩哔哩_bilibili - Google Chrome"), 120)
        self.log.flush()
        self.t += 100 * 86400
        self.assertEqual(self.log.purge(self.t), 1)
        all_ = self.log.stats("all", self.t)
        self.assertEqual(all_["top"]["video"][0]["content"], "老视频")
        self.assertEqual(self.log.stats("month", self.t)["top"]["video"], [])
        self.log.delete_item("video", "哔哩哔哩", "老视频")
        self.assertEqual(self.log.stats("all", self.t)["total"], 0)
        self.run_for(info("新_哔哩哔哩_bilibili - Google Chrome"), 60)
        self.log.clear()
        self.assertEqual(self.log.stats("all", self.t)["total"], 0)

    def test_export(self):
        self.run_for(info("猫猫_哔哩哔哩_bilibili - Google Chrome"), 4000)
        for ext in ("json", "md"):
            p = os.path.join(self.dir, "out." + ext)
            self.log.export(p)
            self.assertIn("猫猫", open(p, encoding="utf-8").read())

    def test_format(self):
        self.assertEqual(format_duration(20), "不到 1 分钟")
        self.assertEqual(format_duration(3720), "1 小时 2 分")


if __name__ == "__main__":
    unittest.main()
