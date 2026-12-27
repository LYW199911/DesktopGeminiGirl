"""What she may do to the computer itself. Nothing here changes it: the calls to Windows are replaced."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from brain import desktop_want as dw
from perception import system_actions as sa

try:
    from PyQt6.QtCore import QPoint
    import main
    HAS_QT = True
except ImportError:
    HAS_QT = False

WINDOW = {"hwnd": 7, "title": "记事本", "process": "notepad.exe", "scene": "general", "is_self": False}


class List(unittest.TestCase):
    def test_nothing_dangerous_is_on_it(self):
        everything = " ".join(f"{k} {a.title} {a.what}" for k, a in sa.ACTIONS.items()).lower()
        for word in ("shutdown", "restart", "reboot", "logoff", "sign_out", "hibernate", "关机", "重启", "注销", "清空", "卸载", "删除", "cmd", "powershell", "regedit"):
            self.assertNotIn(word, everything)
        for a in sa.ACTIONS.values():
            self.assertIn(a.how, ("keys", "open", "window", "volume", "mic", "brightness", "radio", "theme", "lock", "output"))
            if a.how == "keys":
                self.assertFalse(sa.ALT in a.what, a)               # Alt+F4 and the like
        self.assertEqual(len(sa.ACTIONS), sum(len(g) for g in sa.GROUPS.values()))

    def test_only_what_is_on_the_list(self):
        self.assertEqual(sa.pick([("volume_set", "30"), ("format_c", ""), ("MUTE", "")]), [("volume_set", 30), ("mute", None)])
        self.assertEqual(sa.pick([("volume_set", ""), ("volume_set", "很大"), ("lock", "5")]), [("lock", None)])
        self.assertEqual(sa.pick([("volume_set", "900%")]), [("volume_set", 100)])
        self.assertEqual(len(sa.pick([(k, "") for k in ("mute", "lock", "snip", "search", "emoji")])), 3)
        self.assertEqual(sa.title("volume_set", 30), "设置音量到 30%")

    def test_who_decides(self):
        self.assertEqual(sa.judge("volume_up", "observe_only")[0], "no")
        self.assertEqual(sa.judge("volume_up", "nonsense")[0], "no")
        self.assertEqual(sa.judge("volume_up", "confirm_each")[0], "ask")
        for key, want in (("volume_up", "now"), ("bluetooth_on", "now"), ("start_menu", "now"), ("bluetooth_off", "count"),
                          ("window_close", "count"), ("lock", "count"), ("mic_on", "count"), ("wifi_off", "ask")):
            self.assertEqual(sa.judge(key, "trusted_auto")[0], want, key)
        self.assertEqual(sa.judge("window_close", "trusted_auto", refused=True)[0], "ask")
        self.assertEqual(sa.judge("start_menu", "trusted_auto", in_game=True)[0], "no")
        self.assertEqual(sa.judge("volume_up", "trusted_auto", in_game=True)[0], "now")
        self.assertNotIn("start_menu", sa.menu(in_game=True))
        self.assertIn("start_menu", sa.menu())


class Words(unittest.TestCase):
    def test_about_the_computer(self):
        for s in ("帮我打开开始窗口", "帮我调高音量", "声音小一点", "帮我打开蓝牙", "屏幕太亮了", "切到下一首", "帮我截个图", "把窗口放左边", "关机", "帮我录个屏", "屏幕亮一点", "放首歌听听", "这个网页关掉吧", "turn on bluetooth"):
            self.assertTrue(dw.about_system(s), s)
        for s in ("晚安", "你好可爱", "今天好累", "那你看看"):
            self.assertFalse(dw.about_system(s), s)
        self.assertTrue(dw.only_system("帮我调高音量") and dw.only_system("打开蓝牙"))
        self.assertFalse(dw.only_system("把这个视频全屏") or dw.only_system("点一下设置") or dw.only_system("那你看看"))

    def test_device_names_are_only_sent_when_asked_about(self):
        for s in ("声音切到耳机", "用显示器放声音", "把输出换成扬声器", "声音从屏幕出来"):
            self.assertTrue(dw.about_output(s) and dw.about_system(s), s)
        for s in ("音量大一点", "打开蓝牙", "屏幕亮一点", "晚安"):
            self.assertFalse(dw.about_output(s), s)

    def test_plain_orders_for_the_sound(self):
        for words, to in {
                "到我把声音的处处挑为醒时期。": "显示器", "声音输出书条危险时期。": "显示器", "声音的输出调整危险时期。": "显示器",
                "使用电脑显示器作为声音出书。": "显示器", "音量输出调为显示器": "显示器", "把声音切到耳机": "耳机", "声音换回音箱": "扬声器",
                "使用电脑解释器作为声音输出": "显示器", "把声音切到几。": "耳机", "声音换到音效。": "扬声器", "声音输出掉为显示器": "显示器",
                "能不能把声音输出换成电视": "电视", "用耳机播放声音": "耳机", "声音从耳机切到显示器": "显示器",
                "不要把声音切到显示器": "", "怎么把声音切到显示器": "", "声音切到显示器了吗": "", "用耳机声音太小了": "",
                "声音调到和耳机一样大": "", "把音量调到30": "", "换到显示器那个窗口": "", "显示器的声音好小": "", "把耳机声音调到50": ""}.items():
            with self.subTest(words):
                self.assertEqual(dw.output_order(dw.heard(words)), to)
        self.assertEqual(dw.heard("现在是危险时期，挑到出处了"), "现在是危险时期，挑到出处了")

    def test_tags(self):
        text, tags = dw.parse_tags("去啦喵！[SYS: volume_set=30] 【SYS：bluetooth_on】")
        self.assertEqual((text, sa.pick(tags["sys"])), ("去啦喵！", [("volume_set", 30), ("bluetooth_on", None)]))
        self.assertEqual(dw.strip_tags("去啦 [SYS: vol"), "去啦")
        self.assertEqual(dw.system_prompt("", "x"), "")
        self.assertIn("mute 电脑静音", dw.system_prompt(sa.menu(), "音量 40%。"))


class Doing(unittest.TestCase):
    def run_it(self, *a, **k):
        with mock.patch.object(sa, "IS_WIN", True):
            return sa.run(*a, **k)

    def test_volume_and_brightness(self):
        with mock.patch.object(sa, "get_volume", return_value=(40, True)), mock.patch.object(sa, "set_volume") as put:
            self.run_it("volume_up", 20)
            self.run_it("volume_down")
            self.run_it("volume_set", 5)
            self.run_it("mute")
        self.assertEqual(put.call_args_list, [mock.call(60, muted=False), mock.call(30, muted=None), mock.call(5, muted=False), mock.call(muted=True)])
        with mock.patch.object(sa, "_monitors", side_effect=lambda change: [change(76)]) as m:
            self.assertEqual(self.run_it("brightness_down"), "")
            self.assertEqual(m.call_args.args[0](76), 66)
        with mock.patch.object(sa, "_monitors", return_value=[]), mock.patch.object(sa, "_powershell", return_value="") as shell:
            self.assertIn("按钮", self.run_it("brightness_set", 30))
            self.assertIn("30", shell.call_args.args[0])

    def test_sound_output(self):
        def out(now):
            return [sa.Output(n, k, n[:3], n[:3] == now) for n, k in (("CABLE Input (Virtual Cable)", "虚拟声卡"), ("G435 (Gaming Headset)", "耳机"),
                                                                     ("DELL S2721DS (HD Audio)", "显示器或电视"), ("扬声器 (Realtek)", "扬声器"),
                                                                     ("DELL U2720Q (HD Audio)", "显示器或电视"))]
        find = lambda name: getattr(sa.find_output(out("G43"), name), "name", None)
        self.assertEqual([find(n) for n in ("g435", "耳机", "扬声器")], ["G435 (Gaming Headset)", "G435 (Gaming Headset)", "扬声器 (Realtek)"])
        self.assertEqual([find(n) for n in ("DELL", "显示器", "", "索尼")], [None] * 4)            # which one is not clear
        self.assertEqual(sa.pick([("audio_output", " 「G435」"), ("audio_output", "x"), ("audio_output", "")]), [("audio_output", "G435")])
        self.assertEqual(sa.title("audio_output", "G435"), "把声音切到「G435」")
        self.assertEqual(sa.judge("audio_output", "trusted_auto")[0], "now")
        with mock.patch.object(sa, "_use_output") as use:
            with mock.patch.object(sa, "outputs", side_effect=[out("DEL"), out("G43")]):
                self.assertEqual(self.run_it("audio_output", "耳机"), "")
            use.assert_called_once_with("G43")
            with mock.patch.object(sa, "outputs", return_value=out("DEL")):
                self.assertIn("没有切过去", self.run_it("audio_output", "耳机"))
                self.assertIn("没有找到", self.run_it("audio_output", "索尼"))
            use.reset_mock()
            with mock.patch.object(sa, "outputs", return_value=out("G43")):
                self.assertEqual(self.run_it("audio_output", "耳机"), "")
            use.assert_not_called()                                 # it is in use already

    def test_answers_a_plain_order_for_the_sound(self):
        phones, screen = sa.Output("G435 (Wireless)", "耳机", "a", True), sa.Output("DELL (NVIDIA)", "显示器或电视", "b", False)
        cable, second = sa.Output("CABLE (VB)", "虚拟声卡", "d", False), sa.Output("LG (NVIDIA)", "显示器或电视", "c", False)
        for found, kind, want in (([phones, screen, cable], "显示器", "[SYS: audio_output=DELL (NVIDIA)]"), ([phones, screen], "耳机", "现在就是"),
                                  ([phones, cable], "显示器", "没看到"), ([phones, screen, second], "显示器", "2 个")):
            with mock.patch.object(sa, "outputs", return_value=found):
                text = sa.answer_output(kind)
            self.assertIn(want, text)
            self.assertEqual("[SYS" in want, "[SYS" in text)
        self.assertEqual(sa.pick(dw.parse_tags("[SYS: audio_output=DELL (NVIDIA)]")[1]["sys"]), [("audio_output", "DELL (NVIDIA)")])

    def test_radio_says_what_happened(self):
        for got, said in (("On", ""), ("none", "没有找到"), ("Off", "没有切换成功")):
            with mock.patch.object(sa, "_powershell", return_value=got):
                self.assertIn(said, self.run_it("bluetooth_on"))

    def test_failures_are_told(self):
        with mock.patch.object(sa, "get_volume", side_effect=OSError):
            self.assertIn("扬声器", self.run_it("volume_up"))
        with mock.patch.object(sa, "IS_WIN", False):
            self.assertIn("不支持", sa.run("volume_up"))

    @unittest.skipUnless(sa.IS_WIN, "Windows only")
    def test_never_closes_the_desktop(self):
        user = mock.Mock()
        user.IsWindow.return_value = 1
        for name, posts in (("Progman", 0), ("WorkerW", 0), ("Shell_TrayWnd", 0), ("Notepad", 1)):
            user.GetClassNameW.side_effect = lambda h, buf, n, name=name: setattr(buf, "value", name)
            user.PostMessageW.reset_mock()
            with mock.patch.object(sa.ctypes, "windll", SimpleNamespace(user32=user)):
                sa.run("window_close", hwnd=7)
            self.assertEqual(user.PostMessageW.call_count, posts, name)
        with mock.patch.object(sa.ctypes, "windll", SimpleNamespace(user32=user)):
            self.assertIn("没有找到", sa.run("window_close", hwnd=0))


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Controller(unittest.TestCase):
    CFG = {"dev_desktop_agent_enabled": True, "dev_agent_disclaimer_accepted": True, "dev_agent_permission_level": "trusted_auto"}

    def setUp(self):
        cls = next(c for c in vars(main).values() if isinstance(c, type) and hasattr(c, "_ask_system"))
        c = self.c = mock.Mock()
        c.config_mgr = SimpleNamespace(get=lambda k, d=None: self.CFG.get(k, d))
        c.desktop_actor = mock.Mock(stopped=False)
        c._want = c._click_shot = c._intent_region = c._desktop_shot = c._system_for = None
        c.pet.geometry.return_value.center.return_value = QPoint(5, 5)
        c.click_consent.pending.return_value = False
        for name in ("_dispatch_dev_tags", "_ask_system", "_do_system", "_asks_by_setting"):
            setattr(c, name, getattr(cls, name).__get__(c))
        for p in (mock.patch.object(sa, "run", return_value=""), mock.patch.object(main.time, "sleep"),
                  mock.patch.object(main.threading, "Thread", side_effect=lambda target, daemon: SimpleNamespace(start=target))):
            started = p.start()
            self.addCleanup(p.stop)
            self.ran = self.ran if hasattr(self, "ran") else started

    def say(self, text, comment="帮我弄一下", window=WINDOW):
        self.c._system_for = {"comment": comment, "window": window}
        return self.c._dispatch_dev_tags(text)

    def test_only_in_answer_to_the_user(self):
        self.assertEqual(self.c._dispatch_dev_tags("嘿[SYS: volume_up]"), ("嘿", False))
        self.ran.assert_not_called()
        self.say("好[SYS: volume_up=20][SYS: bluetooth_on]")
        self.assertEqual([x.args for x in self.ran.call_args_list], [("volume_up", 20, 7), ("bluetooth_on", None, 7)])
        self.c._dispatch_dev_tags("嘿[SYS: volume_up]")                      # good for one answer only
        self.assertEqual(self.ran.call_count, 2)

    def test_countdown_and_question(self):
        self.say("好[SYS: volume_up][SYS: window_close]")
        text, _, ask, answered = self.c.click_consent.start.call_args.args
        self.assertFalse(ask)
        self.assertIn("记事本", text)
        self.ran.assert_not_called()                                         # nothing before the strictest is settled
        answered(False)
        self.ran.assert_not_called()
        answered(True)
        self.assertEqual(self.ran.call_count, 2)
        self.say("好[SYS: wifi_off]")
        self.assertTrue(self.c.click_consent.start.call_args.args[2])

    def test_refusals(self):
        self.assertIn("不会", self.say("好[SYS: shutdown]")[0])
        self.assertIn("哪个窗口", self.say("好[SYS: window_close]", window={**WINDOW, "is_self": True})[0])
        self.assertIn("不是浏览器", self.say("好[SYS: tab_close]")[0])
        self.say("好[SYS: tab_close]", window={**WINDOW, "process": "chrome.exe"})
        self.assertFalse(self.c.click_consent.start.call_args.args[2])
        self.c.desktop_actor.stopped = True
        self.assertIn("紧急停止", self.say("好[SYS: volume_up]")[0])
        self.ran.assert_not_called()

    def test_a_failure_is_said(self):
        self.ran.return_value = "没有找到这台电脑的蓝牙"
        self.say("好[SYS: bluetooth_on][SYS: volume_up]")
        self.assertIn("没有找到", self.c.critique_ready.emit.call_args.args[0])
        self.assertEqual(self.ran.call_count, 1)


if __name__ == "__main__":
    unittest.main()
