"""What she may open on the desktop, when, and how the user stops her. Nothing here really clicks."""
import os
import sys
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from brain import desktop_want as dw
from perception import desktop_actor as da

try:
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QApplication
    import main
    from brain.gemini_client import GeminiCritiqueEngine
    from ui import click_consent
    HAS_QT = True
except ImportError:
    HAS_QT = False

CHROME = {"hwnd": 7, "title": "哔哩哔哩 (゜-゜)つロ 干杯~-bilibili - Google Chrome", "process": "chrome.exe", "scene": "video", "is_self": False}


class Tags(unittest.TestCase):
    def test_tags_are_read_and_removed(self):
        text, tags = dw.parse_tags("[curious] 那只猫好圆！[WANT: 橘猫  打滚] [CLICK:250, 500, 橘猫打滚][POINT:1000,0]")
        self.assertEqual(text, "[curious] 那只猫好圆！")
        self.assertEqual(tags, {"want": "橘猫 打滚", "click": (0.25, 0.5, "橘猫打滚"), "point": (1.0, 0.0, "")})
        self.assertEqual(dw.parse_tags("看[CLICK:1200,5,x]")[1], {})            # not on the screenshot
        self.assertEqual(dw.strip_tags("去看啦 [CLICK:12,5"), "去看啦")          # cut off

    def test_the_users_words(self):
        for s in ("那你看看", "点开吧", "帮我看下这个报错", "这关怎么打"):
            self.assertTrue(dw.about_screen(s), s)
        for s in ("晚安", "我有点累", "你好可爱"):
            self.assertFalse(dw.about_screen(s), s)
        for s in ("不要点", "不许看", "算了", "别"):
            self.assertTrue(dw.says_no(s), s)
        self.assertFalse(dw.says_no("好呀，那你看看"))

    def test_wish_and_watching_end(self):
        self.assertTrue(dw.Want("x", now=0).fresh(now=599))
        self.assertFalse(dw.Want("x", now=0).fresh(now=601))
        w = dw.Watching("橘猫", "(3) 橘猫打滚_哔哩哔哩", now=0)
        self.assertTrue(w.going_on("橘猫打滚_哔哩哔哩", now=100))
        self.assertFalse(w.going_on("记事本", now=150))
        self.assertTrue(w.going_on("橘猫打滚_哔哩哔哩", now=200))                 # back in time
        self.assertIn("3 分钟", w.prompt(now=200))
        self.assertFalse(w.over(now=300))
        self.assertTrue(w.over(now=330))


class Judge(unittest.TestCase):
    def verdict(self, window=CHROME, **k):
        return da.judge({**CHROME, **window}, level=k.pop("level", "trusted_auto"), **k)[0]

    def test_only_looking_at_things_goes_by_itself(self):
        self.assertEqual(self.verdict(element="橘猫打滚一分钟", what="橘猫视频"), "auto")
        self.assertEqual(self.verdict(level="confirm_each"), "ask")
        for k in ({"element": "立即购买"}, {"what": "删除"}, {"element": "Sign in"}, {"element": "一键三连 投币"}, {"refused": True}):
            self.assertEqual(self.verdict(**k), "ask", k)
        self.assertEqual(self.verdict({"process": "explorer.exe", "title": "桌面"}), "ask")

    def test_never(self):
        self.assertEqual(self.verdict(level="observe_only"), "no")
        self.assertEqual(self.verdict(level="something else"), "no")
        self.assertEqual(self.verdict(secret=True), "no")
        for w in ({"hwnd": 0}, {"is_self": True}, {"title": "登录 - Google Chrome"}, {"process": "bitwarden.exe"},
                  {"process": "starrail.exe", "scene": "game"}, {"process": "MuMuNxDevice.exe", "scene": "general"}):
            self.assertEqual(self.verdict(w), "no", w)
        self.assertEqual(self.verdict({"title": "秘密 - Google Chrome"}, blocklist=["秘密"]), "no")

    def test_stop_holds_until_resumed(self):
        actor = da.DesktopActor()
        actor.stop()
        with mock.patch.object(da, "_user32") as u:
            self.assertFalse(actor.click(1, 1, 7)[0])
            u.mouse_event.assert_not_called()
        actor.resume()
        self.assertFalse(actor.stopped)

    @unittest.skipUnless(da.IS_WIN, "Windows only")
    def test_click_needs_the_same_window(self):
        actor = da.DesktopActor()
        with mock.patch.object(da, "_user32") as u, mock.patch.object(actor, "_own_windows_at", return_value=[]), \
                mock.patch("perception.window_tracker.window_at", return_value=CHROME):
            self.assertFalse(actor.click(1, 1, 8)[0])
            u.mouse_event.assert_not_called()
            self.assertTrue(actor.click(1, 1, 7)[0])
            self.assertEqual(u.mouse_event.call_count, 2)
            self.assertFalse(actor.click(1, 1, 7)[0])               # not twice in a row
            self.assertEqual(u.mouse_event.call_count, 2)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Consent(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.escape, self.got = False, []
        self.bar = click_consent.ClickConsent(lambda: self.escape)
        self.addCleanup(self.bar.deleteLater)

    def wait(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)

    def test_countdown(self):
        with mock.patch.object(click_consent, "COUNTDOWN", 0.2):
            self.bar.start("t", QPoint(50, 50), False, self.got.append)
            self.wait(0.4)
            self.bar.start("t", QPoint(50, 50), False, self.got.append)
            self.bar.no.click()
            self.bar.start("t", QPoint(50, 50), False, self.got.append)
            self.escape = True
            self.wait(0.4)
        self.assertEqual(self.got, [True, False, False])
        self.assertFalse(self.bar.pending() or self.bar.isVisible())

    def test_no_answer_is_a_no(self):
        with mock.patch.object(click_consent, "ASK_SECONDS", 0.2):
            self.bar.start("t", QPoint(50, 50), True, self.got.append)
            self.wait(0.4)
        self.bar.start("t", QPoint(50, 50), True, self.got.append)
        self.bar.go.click()
        self.assertEqual(self.got, [False, True])


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Controller(unittest.TestCase):
    """main.py's part on a stand-in: no windows, no requests, no clicks."""
    CFG = {"dev_desktop_agent_enabled": True, "dev_agent_disclaimer_accepted": True, "dev_agent_permission_level": "trusted_auto"}
    SHOT = {"jpeg": b"", "region": {"left": 100, "top": 200, "width": 1000, "height": 500}, "comment": "那你看看"}

    def setUp(self):
        self.cls = next(c for c in vars(main).values() if isinstance(c, type) and hasattr(c, "_ask_click"))
        self.app = QApplication.instance() or QApplication([])
        c = self.c = mock.Mock()
        c.config_mgr = SimpleNamespace(get=lambda k, d=None: self.CFG.get(k, d))
        c.engine.may_click.return_value = c.engine._dev_agent_on.return_value = True
        c.desktop_actor = mock.Mock(stopped=False)
        c.desktop_actor.look_under.return_value = CHROME
        c.activity.blocklist.return_value = []
        c._want, c._click_shot, c._intent_region = None, None, None
        c.OPEN_WAIT_MS = 10 ** 6
        for name in ("_dispatch_dev_tags", "_ask_click", "_screen_changed", "_click_now", "_reply_needs_screen"):
            setattr(c, name, getattr(self.cls, name).__get__(c))
        c._on_screenshot, c._to_logical = self.cls._on_screenshot, self.cls._to_logical
        for p in (mock.patch.object(main, "window_at", lambda x, y: CHROME), mock.patch.object(main, "element_at", lambda x, y: ("", False)),
                  mock.patch.object(main, "looks_changed", lambda *a: self.changed)):
            p.start()
            self.addCleanup(p.stop)
        self.changed = False

    def test_looking_around_she_can_only_wish(self):
        text, clicking = self.c._dispatch_dev_tags("好圆的猫！[WANT: 橘猫][CLICK:500,500,橘猫]")
        self.assertEqual((text, clicking, self.c._want.what), ("好圆的猫！", False, "橘猫"))
        self.c.click_consent.start.assert_not_called()

    def test_an_answer_to_the_user_clicks_where_the_screenshot_was(self):
        self.c._click_shot = self.SHOT
        self.assertEqual(self.c._dispatch_dev_tags("我去看啦[CLICK:500,500,橘猫]"), ("我去看啦", True))
        text, spot, ask, answered = self.c.click_consent.start.call_args.args
        self.assertFalse(ask)
        self.c.desktop_actor.click.return_value = (True, "")
        self.c._click_now(600, 450, 7, "橘猫", self.SHOT)
        self.assertEqual(self.c.desktop_actor.click.call_args.args[:3], (600, 450, 7))
        self.assertIsNone(self.c._click_shot)                       # good for one answer only
        answered(False)
        self.assertEqual(self.c.desktop_actor.click.call_count, 1)

    def test_a_no_in_the_users_words_is_asked_about(self):
        self.c._click_shot = {**self.SHOT, "comment": "不要点"}
        self.c._dispatch_dev_tags("嘿嘿[CLICK:500,500,橘猫]")
        self.assertTrue(self.c.click_consent.start.call_args.args[2])

    def test_changed_screen_or_stop(self):
        self.changed = True
        self.c._click_shot = self.SHOT
        text, clicking = self.c._dispatch_dev_tags("去啦[CLICK:500,500,橘猫]")
        self.assertIn("画面已经变了", text)
        self.assertFalse(clicking)
        self.c._click_now(600, 450, 7, "橘猫", self.SHOT)
        self.c.desktop_actor.click.assert_not_called()
        self.changed, self.c.desktop_actor.stopped, self.c._click_shot = False, True, self.SHOT
        self.assertIn("紧急停止", self.c._dispatch_dev_tags("去啦[CLICK:500,500,橘猫]")[0])
        self.c.click_consent.start.assert_not_called()

    def test_which_answers_get_a_screenshot(self):
        need = self.c._reply_needs_screen
        self.assertTrue(need("那你看看", CHROME, None))
        self.assertTrue(need("好呀", CHROME, dw.Want("橘猫")))
        self.assertFalse(need("晚安", CHROME, None))
        self.assertFalse(need("那你看看", {**CHROME, "title": "收件箱 - Gmail"}, None))
        self.c.engine._dev_agent_on.return_value = False
        self.assertFalse(need("那你看看", CHROME, None))

    def test_prompts(self):
        eng = GeminiCritiqueEngine.__new__(GeminiCritiqueEngine)
        eng.config_mgr = SimpleNamespace(get=lambda k, d=None: self.CFG.get(k, d))
        if da.IS_WIN:
            self.assertIn("[WANT:", eng._append_dev_agent_prompt("s", "video", True, wish=True))
        game = eng._append_dev_agent_prompt("s", "game", True, wish=True)
        self.assertNotIn("[WANT:", game)
        self.assertIn("不能替主人操作", game)
        self.assertNotIn("CLICK", eng._append_dev_agent_prompt("s", "video", True, wish=True).replace("[WANT", ""))
        self.assertNotIn("CLICK", dw.reply_prompt(dw.Want("橘猫"), False))
        self.assertIn("CLICK", dw.reply_prompt(None, True))
        eng.watching = dw.Watching("橘猫", "橘猫打滚")
        self.assertIn("橘猫", eng._watching_prompt("橘猫打滚"))
        self.assertEqual(eng._watching_prompt("别的"), "")


@unittest.skipUnless(HAS_QT, "needs Pillow and mss")
class Changed(unittest.TestCase):
    def test_compares_the_place_only(self):
        import io
        from PIL import Image, ImageDraw
        from perception import screen_capture as sc
        screen = Image.new("RGB", (1000, 600), "white")
        ImageDraw.Draw(screen).rectangle((400, 250, 600, 350), fill="black")
        buf = io.BytesIO()
        screen.resize((500, 300)).save(buf, "JPEG")
        region = {"left": 50, "top": 20, "width": 1000, "height": 600}

        def grab(r):
            x, y = r["left"] - 50, r["top"] - 20
            part = screen.crop((x, y, x + r["width"], y + r["height"]))
            return SimpleNamespace(size=part.size, bgra=part.convert("RGBA").tobytes("raw", "BGRA"))
        with mock.patch.object(sc.mss, "mss") as m:
            m.return_value.__enter__.return_value.grab = grab
            self.assertFalse(sc.looks_changed(buf.getvalue(), region, 550, 320))
            self.assertFalse(sc.looks_changed(buf.getvalue(), region, 1049, 619))       # at the edge
            screen.paste(Image.new("RGB", (1000, 600), "white"))                        # scrolled away
            self.assertTrue(sc.looks_changed(buf.getvalue(), region, 550, 320))
            self.assertFalse(sc.looks_changed(buf.getvalue(), region, 150, 100))


if __name__ == "__main__":
    unittest.main()
