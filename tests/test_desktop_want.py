"""What she may open on the desktop, when, and how the user stops her. Nothing here really clicks."""
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from brain import desktop_want as dw
from perception import desktop_actor as da
from perception import desktop_items as di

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
        text, tags = dw.parse_tags("就发「军哥加油，稳住」好不好喵？[DANMU:820,930, 「军哥加油，稳住」]")
        self.assertEqual((text, tags), ("就发「军哥加油，稳住」好不好喵？", {"danmu": (0.82, 0.93, "军哥加油，稳住")}))
        self.assertEqual(dw.parse_tags("[DANMU:1,1,%s]" % ("长" * 61))[1], {})
        self.assertEqual(dw.parse_tags("[DANMU:1,1,a\x08b]")[1], {})
        self.assertEqual(dw.parse_tags("去开啦~[OPEN: 「我的 游戏」]"), ("去开啦~", {"open": "我的 游戏"}))
        self.assertEqual(dw.strip_tags("去开啦 [OPEN: 我的"), "去开啦")

    def test_the_users_words(self):
        for s in ("那你看看", "点开吧", "帮我看下这个报错", "这关怎么打", "点下暂停", "点旁边的tab", "帮我发个弹幕"):
            self.assertTrue(dw.about_screen(s), s)
        for s in ("晚安", "我有点累", "你好可爱", "晚点再说", "差一点就赢了"):
            self.assertFalse(dw.about_screen(s), s)
        self.assertTrue(dw.about_player("点下暂停"))
        self.assertTrue(dw.asks_danmu("发一条主播加油") and dw.asks_danmu("换一句弹幕吧，刚才那句不太合适"))
        self.assertFalse(dw.asks_danmu("那你看看") or dw.about_player("那你看看"))
        for s in ("我桌面上有什么", "随便挑一个打开", "看看我的图标"):
            self.assertTrue(dw.about_desktop(s), s)
        self.assertTrue(dw.asks_open("打开微信") and dw.asks_open("启动原神"))
        self.assertFalse(dw.about_desktop("打开微信") or dw.asks_open("今天好累") or dw.about_desktop("今天好累"))
        for s in ("不要点", "不许看", "算了", "别"):
            self.assertTrue(dw.says_no(s), s)
        self.assertFalse(dw.says_no("好呀，那你看看"))
        for s in ("就发这句", "发吧", "好", "嗯嗯", "好的，发吧", "直接发吧"):
            self.assertTrue(dw.says_send(s), s)
        for s in ("算了不发了", "换一句再发", "先别发", "好菜啊", "发这个吗？", "可以换一句", "晚安"):
            self.assertFalse(dw.says_send(s), s)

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

    LIVE = {**CHROME, "title": "指挥gpt打卫 - 哔哩哔哩直播，二次元弹幕直播平台 - Google Chrome"}

    def test_where_bullet_comments_go(self):
        box = {"name": "发个弹幕呗~", "secret": False, "value": ""}
        why = lambda window=self.LIVE, level="trusted_auto", **c: da.judge_danmu(window, {**box, **c}, level)
        self.assertEqual(why(), "")
        self.assertEqual(why(name="", value=None), "")                      # a browser that does not tell
        self.assertTrue(why(level="observe_only"))
        for c in ({"secret": True}, {"name": "发一条友善的评论"}, {"name": "搜索"}, {"value": "写了一半"}):
            self.assertTrue(why(**c), c)
        for w in ({"title": "工作群 - 飞书 - Google Chrome"}, {"title": "我的消息 - 哔哩哔哩 - Google Chrome"}, {"process": "WeChat.exe"},
                  {"hwnd": 0}, {"is_self": True}):
            self.assertTrue(why({**self.LIVE, **w}), w)

    def send(self, *boxes, escape=False):
        actor, said = da.DesktopActor(), []
        boxes = [{"name": "发个弹幕呗~", "secret": False, "value": None, **b} for b in boxes]
        with mock.patch.object(actor, "click", return_value=(True, "")), mock.patch.object(actor, "control_under", side_effect=boxes), \
                mock.patch.object(actor, "_type", lambda h, t: said.append(t)), mock.patch.object(actor, "escape_pressed", return_value=escape), \
                mock.patch.object(actor, "_press_enter", lambda h: said.append("ENTER")):
            return actor.send_danmu(1, 1, 7, "加油", pause=0)[0], said

    def test_enter_only_after_reading_it_back(self):
        self.assertEqual(self.send({"value": ""}, {"value": "加油"}, {"value": ""}), ("sent", ["加油", "ENTER"]))
        self.assertEqual(self.send({"value": ""}, {"value": "加油"}, {"value": "加油"}), ("unsure", ["加油", "ENTER"]))
        self.assertEqual(self.send({"value": ""}, {"value": "加"}), ("no", ["加油"]))
        self.assertEqual(self.send({}, {}), ("typed", ["加油"]))
        self.assertEqual(self.send({"value": "写了一半"}), ("no", []))
        self.assertEqual(self.send({"name": "搜索", "value": ""}), ("no", []))
        self.assertEqual(self.send({"value": ""}, escape=True), ("no", []))

    def test_player_buttons(self):
        from contextlib import nullcontext
        actor = da.DesktopActor()
        for on, title, name, want in ((True, CHROME["title"], "暂停", True), (False, CHROME["title"], "暂停", False),
                                      (True, "别的页面", "暂停", False), (True, CHROME["title"], "投币", False)):
            with mock.patch.object(actor, "hovering", return_value=nullcontext(on)), mock.patch.object(actor, "escape_pressed", return_value=False), \
                    mock.patch("perception.window_tracker.window_at", return_value={**CHROME, "title": title}), \
                    mock.patch.object(actor, "control_under", return_value={"name": name}), \
                    mock.patch.object(actor, "click", return_value=(True, "")) as click:
                self.assertEqual(actor.click_player(5, 6, CHROME, (1, 2), "暂停")[0], want)
                self.assertEqual(click.called, want)

    @unittest.skipUnless(da.IS_WIN, "Windows only")
    def test_hovering_gives_the_mouse_back(self):
        actor = da.DesktopActor()
        for taken in (False, True):
            at = [900, 800]
            with mock.patch.object(da, "_user32") as u, mock.patch.object(actor, "_own_windows_at", return_value=[]), \
                    mock.patch("perception.window_tracker.window_at", return_value=CHROME):
                u.SetCursorPos.side_effect = lambda x, y: at.__setitem__(slice(None), [x, y])
                u.GetCursorPos.side_effect = lambda p: (setattr(p._obj, "x", at[0]), setattr(p._obj, "y", at[1]))
                with actor.hovering(100, 100, 8, pause=0) as on:
                    self.assertFalse(on)                                # another window
                with actor.hovering(100, 100, 7, pause=0) as on:
                    self.assertEqual((on, at), (True, [100, 100]))
                    if taken:
                        at[:] = [300, 300]
                self.assertEqual(at, [300, 300] if taken else [900, 800])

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


class DesktopItems(unittest.TestCase):
    def item(self, name, kind=di.PROGRAM, days=3, exists=True):
        return di.Item(name, "C:/x/" + name, kind, days, exists)

    def test_scan(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, "照片"))
            for name, text in (("a.txt", ""), ("run.bat", ""), ("setup.exe", ""), ("cat.png", ""), ("x.docm", ""), (".hidden", ""),
                               ("护照扫描.pdf", ""), ("秘密计划.txt", ""), ("[OPEN] b.md", ""),
                               ("Game.url", "[InternetShortcut]\nURL=steam://rungameid/1\n"),
                               ("Site.url", "[InternetShortcut]\nURL=https://example.com/\n"),
                               ("Odd.url", "[InternetShortcut]\nURL=file:///C:/x.exe\n")):
                with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                    f.write(text)
            old = time.time() - 40.5 * 86400
            os.utime(os.path.join(d, "a.txt"), (old, old))
            items = {i.name: i for i in di.scan(["秘密"], dirs=[d, os.path.join(d, "none")])}
        self.assertEqual({n: i.kind for n, i in items.items()},
                         {"照片": di.FOLDER, "a.txt": di.DOCUMENT, "run.bat": di.SCRIPT, "setup.exe": di.SCRIPT, "cat.png": di.PICTURE,
                          "x.docm": di.OTHER, "OPEN  b.md": di.DOCUMENT, "Game": di.GAME, "Site": di.LINK, "Odd": di.OTHER})
        self.assertEqual((items["a.txt"].days, items["run.bat"].days), (40, 0))

    def test_found_by_name_or_not_at_all(self):
        items = [self.item(n) for n in ("微信", "Steam", "Steam 工具", "报告.pdf", "报告2.pdf")]
        for said, name in (("微信", "微信"), ("steam", "Steam"), ("报告", "报告.pdf"), ("工具", "Steam 工具"), ("QQ", None), ("", None),
                           ("C:/Windows/System32/cmd.exe", None), ("告", None), ("pdf", None)):
            got = di.find(items, said)
            self.assertEqual(got and got.name, name, said)

    def test_only_what_the_words_are_about(self):
        items = [self.item("微信"), self.item("旅行计划.pdf", di.DOCUMENT), self.item("收入.xlsx", di.DOCUMENT)]
        names = lambda words, everything=False: [i.name for i in di.worth_telling(items, words, everything)]
        self.assertEqual(names("打开微信"), ["微信"])
        self.assertEqual(names("打开那个旅行计划"), ["微信", "旅行计划.pdf"])
        self.assertEqual(len(names("我桌面上有什么", True)), 3)

    def test_who_decides(self):
        v = lambda item, level="trusted_auto", **k: di.judge_open(item, level, **k)[0]
        self.assertEqual(v(self.item("微信")), "auto")
        self.assertEqual(v(self.item("微信"), "observe_only"), "no")
        self.assertEqual(v(self.item("微信"), "confirm_each"), "ask")
        self.assertEqual(v(self.item("微信"), refused=True), "ask")
        self.assertEqual(v(self.item("旧游戏", exists=False)), "no")
        for i in (self.item("x.bat", di.SCRIPT), self.item("x", di.OTHER), self.item("卸载游戏")):
            self.assertEqual(v(i), "ask", i)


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
        self.assertTrue(self.bar.other.isHidden())
        self.bar.start("t", QPoint(50, 50), True, self.got.append, yes="发送", other="换一句")
        self.assertEqual((self.bar.go.text(), self.bar.other.isHidden()), ("发送", False))
        self.bar.other.click()
        self.assertEqual(self.got[-1], click_consent.OTHER)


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
        c._want = c._click_shot = c._intent_region = c._desktop_shot = c._system_for = None
        c._opened_turn = 1
        c.OPEN_WAIT_MS, c.DANMU_ASK_SECONDS = 10 ** 6, 40.0
        for name in ("_dispatch_dev_tags", "_ask_click", "_screen_changed", "_click_now", "_reply_needs_screen", "_ask_danmu", "_danmu_said_yes", "_ask_open", "_open_now", "_asks_by_setting",
                     "_always_count_down", "_wait_for_opened", "_ask_system"):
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

    def test_from_now_on_by_itself(self):
        self.CFG = {**self.CFG, "dev_agent_permission_level": "confirm_each"}
        c, self.c._click_shot = self.c, self.SHOT
        c._dispatch_dev_tags("去啦[CLICK:500,500,橘猫]")
        args, kw = c.click_consent.start.call_args
        self.assertEqual((args[2], kw["other"]), (True, "以后自动点"))
        c.config_mgr.save = mock.Mock()
        with mock.patch.object(main.QTimer, "singleShot") as later:
            args[3](True)
            c.config_mgr.save.assert_not_called()
            args[3](click_consent.OTHER)
            c.config_mgr.save.assert_called_once_with({"dev_agent_permission_level": "trusted_auto"})
            self.assertEqual(later.call_count, 2)

    def test_player_button_is_clicked_with_the_mouse_over_the_video(self):
        self.changed = True                                         # (the picture moves, the buttons are hidden again)
        self.c._click_shot = {**self.SHOT, "over": (520, 410)}
        self.c._aim_at_button.return_value = None
        self.assertEqual(self.c._dispatch_dev_tags("好~[CLICK:20,950,暂停]"), ("好~", True))
        with mock.patch.object(main.QTimer, "singleShot", side_effect=lambda ms, f: f()):
            self.c.click_consent.start.call_args.args[3](True)
        self.assertEqual(self.c._click_player.call_args.args[:2], (120, 675))
        self.c.desktop_actor.click.assert_not_called()
        r = {"left": 0, "top": 0, "width": 1000, "height": 1000}
        self.assertEqual(self.cls._over_video({**CHROME, "rect": r}), (420, 420))
        self.assertIsNone(self.cls._over_video({**CHROME, "process": "WeChat.exe", "rect": r}))

    def test_small_player_buttons_are_looked_at_twice(self):
        c = self.c
        c.AIM_SECONDS, c._opened_turn = 5.0, 1
        aim, click = (getattr(self.cls, n).__get__(c) for n in ("_aim_at_button", "_click_player"))
        live = {**CHROME, "title": "唱歌 - 哔哩哔哩直播 - Google Chrome"}
        shot = {**self.SHOT, "over": (520, 410), "comment": "暂停一下"}
        part = {"left": 100, "top": 600, "width": 200, "height": 100}
        with mock.patch.object(main, "enlarge", return_value=("", part)):
            self.assertIsNone(aim(600, 450, "暂停", CHROME, shot))                       # the middle of the picture
            for window, y in ((live, 450), (CHROME, 675)):
                c.engine.locate_button.return_value = (0.1, 0.9)
                self.assertEqual(aim(120, y, "暂停", window, shot)(), (120, 690))
            self.assertIsNotNone(aim(600, 450, "全屏", CHROME, {**shot, "comment": "全屏"}))
            c.engine.locate_button.return_value = None
            lost = aim(120, 675, "暂停", live, shot)
        c.desktop_actor.click_player.return_value = (True, "")
        with mock.patch.object(main.threading, "Thread", side_effect=lambda target, daemon: SimpleNamespace(start=target)):
            click(120, 675, live, "暂停", {**shot, "aim": lost})
            c.desktop_actor.click_player.assert_not_called()                             # not found: not clicked
            click(120, 675, live, "暂停", {**shot, "aim": lambda: (120, 690)})
            self.assertEqual(c.desktop_actor.click_player.call_args.args[:2], (120, 690))
            click(300, 300, CHROME, "暂停", shot)
            self.assertEqual(c.desktop_actor.click_player.call_args.args[:2], (300, 300))

    def test_nothing_is_said_during_a_countdown(self):
        c = self.c
        c._is_analyzing = c._voice_recording = c._voice_transcribing = c._is_sleeping = False
        c.auto_mode, c._opened_turn = True, 3
        c.activity.enabled.return_value = False
        c.click_consent.pending.return_value = True
        check, look = (getattr(self.cls, n).__get__(c) for n in ("_check_desktop_state", "_look_at_opened"))
        with mock.patch.object(main, "get_foreground_window_info", return_value=CHROME), mock.patch.object(main, "front_window_info", return_value=CHROME), \
                mock.patch.object(main.QTimer, "singleShot") as later:
            check()
            c.rate_limiter.should_trigger_auto.assert_not_called()
            look("小游戏", 3)
            self.assertEqual(later.call_count, 1)                                       # later, when it is over
            c.click_consent.pending.return_value = False
            look("上一个", 2)                                                           # the user has asked for another one since
            c._start_critique_task.assert_not_called()
            look("小游戏", 3)
            c._start_critique_task.assert_called_once()

    def test_enlarged_piece(self):
        import io
        from PIL import Image
        from perception.screen_capture import enlarge
        buf = io.BytesIO()
        Image.new("RGB", (1000, 500)).save(buf, "JPEG")
        _, p = enlarge(buf.getvalue(), {"left": 100, "top": 50, "width": 2000, "height": 1000}, 120, 1040)
        self.assertEqual(p, {"left": 100, "top": 850, "width": 480, "height": 200})      # kept inside the screenshot

    def test_bullet_comment_waits_for_the_users_yes(self):
        c, live = self.c, Judge.LIVE
        c.desktop_actor.look_under.return_value = live
        c.desktop_actor.control_under.return_value = {"name": "发个弹幕呗~", "secret": False, "value": ""}
        line = "就发「稳住」好不好？[DANMU:800,900,稳住]"
        c._click_shot = {**self.SHOT, "danmu": False}               # nobody asked for one
        self.assertEqual(c._dispatch_dev_tags(line), ("就发「稳住」好不好？", False))
        c.click_consent.start.assert_not_called()
        c._click_shot = {**self.SHOT, "danmu": True}
        self.assertEqual(c._dispatch_dev_tags(line), ("就发「稳住」好不好？", True))
        args, kw = c.click_consent.start.call_args
        self.assertIn("「稳住」", args[0])
        self.assertTrue(args[2])                                    # asked, also with trusted_auto
        with mock.patch.object(main.QTimer, "singleShot", side_effect=lambda ms, f: f()):
            args[3](False)
            c._send_danmu.assert_not_called()
            args[3](click_consent.OTHER)
            c._send_danmu.assert_not_called()
            self.assertTrue(dw.asks_danmu(c.handle_user_reply.call_args.args[0]))
            args[3](True)
            c._send_danmu.assert_called_once_with(900, 650, 7, "稳住")
            self.assertFalse(c._danmu_said_yes("就发这句"))          # sent already
            for words, sent in (("今天好热", 1), ("就发这句", 2)):
                c._click_shot = {**self.SHOT, "danmu": True}
                c._dispatch_dev_tags(line)
                self.assertEqual(c._danmu_said_yes(words), sent == 2)
                self.assertFalse(c._danmu_said_yes("发吧"))         # the answer after that is about something else
                self.assertEqual(c._send_danmu.call_count, sent)
        c.desktop_actor.control_under.return_value = {"name": "发一条友善的评论", "secret": False, "value": ""}
        c._click_shot = {**self.SHOT, "danmu": True}
        self.assertIn("这次没发", c._dispatch_dev_tags(line)[0])

    def test_opens_from_the_desktop_by_name(self):
        c = self.c
        game, script = di.Item("小游戏", "C:/d/g.lnk", di.GAME, 9), di.Item("清理.bat", "C:/d/c.bat", di.SCRIPT, 9)
        desk = {"items": [game, script], "spots": {}, "comment": "桌面上随便挑一个玩"}
        self.assertEqual(c._dispatch_dev_tags("开！[OPEN:小游戏]"), ("开！", False))         # looking around by herself
        c._desktop_shot = desk
        self.assertIn("没有找到", c._dispatch_dev_tags("开！[OPEN:C:/Windows/System32/cmd.exe]")[0])
        c.click_consent.start.assert_not_called()
        c.pet.geometry.return_value.center.return_value = QPoint(5, 5)
        c._desktop_shot = desk
        self.assertEqual(c._dispatch_dev_tags("就它！[OPEN:清理.bat]"), ("就它！", True))
        self.assertTrue(c.click_consent.start.call_args.args[2])                             # a script is always asked about
        c._desktop_shot = desk
        with mock.patch.object(di, "spot_of", return_value=(100, 200)):
            self.assertEqual(c._dispatch_dev_tags("就它！[OPEN:小游戏]"), ("就它！", True))
        c.pointer_overlay.point_at.assert_called_once()
        _, _, ask, answered = c.click_consent.start.call_args.args
        self.assertFalse(ask)
        with mock.patch.object(di, "open_item", return_value="") as opened, mock.patch.object(main, "front_window_info", return_value=CHROME), \
                mock.patch.object(main.threading, "Thread", side_effect=lambda target, daemon: SimpleNamespace(start=target)):
            answered(False)
            opened.assert_not_called()
            answered(True)
            opened.assert_called_once_with(game)
            c.opened_on_desktop.emit.assert_called_once_with("小游戏", (7, CHROME["title"], 2))
            c.auto_mode = False
            c._open_now(di.Item("报告.pdf", "C:/d/r.pdf", di.DOCUMENT, 1))
            self.assertEqual((opened.call_count, c.opened_on_desktop.emit.call_count), (2, 1))   # opened, not looked at
        c.desktop_actor.stopped, c._desktop_shot = True, desk
        self.assertIn("紧急停止", c._dispatch_dev_tags("开！[OPEN:小游戏]")[0])

    def test_waits_for_the_new_window(self):
        with mock.patch.object(main.QTimer, "singleShot", side_effect=lambda ms, f: f()), \
                mock.patch.object(di, "is_desktop", side_effect=lambda i: i["hwnd"] == 1), \
                mock.patch.object(main, "front_window_info", side_effect=[CHROME, {"hwnd": 1, "title": "Program Manager"}, {"hwnd": 9, "title": "小游戏"}]):
            self.c._wait_for_opened("小游戏", (7, CHROME["title"], 1))
        self.c._look_at_opened.assert_called_once_with("小游戏", 1)
        self.c._look_at_opened.reset_mock()
        with mock.patch.object(main.QTimer, "singleShot", side_effect=lambda ms, f: f()), \
                mock.patch.object(main, "front_window_info", return_value=CHROME):
            self.c._wait_for_opened("小游戏", (7, CHROME["title"], 1))
        self.c._look_at_opened.assert_not_called()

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
        self.assertNotIn("DANMU", dw.reply_prompt(None, True))
        self.assertIn("DANMU", dw.reply_prompt(None, True, True))
        listed = dw.desktop_prompt([di.Item("小游戏", "C:/d/g.lnk", di.GAME, 95, False)], dw.Want("小游戏"))
        self.assertIn("小游戏｜游戏（失效的快捷方式）｜95", listed)
        self.assertIn("想看看「小游戏」", listed)
        self.assertNotIn("C:/d", listed)                            # names only
        self.assertEqual(dw.desktop_prompt([], dw.Want("x")), "")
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
