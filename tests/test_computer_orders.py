"""Small orders to the computer: which words are one (a table), and what is done then. Nothing real is switched."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import plain_orders
from brain.computer_orders import read, tell
from perception import system_actions as sa

try:
    import main
    from ui import helping_hands
except ImportError:
    main = helping_hands = None

ORDERS = {
    "volume_set": ("音量30", "声音调到 50%", "調音量到20", "把音量调到百分之三十", "能把音量调到30吗", "小Gemi，音量调到30", "音量调到三十。"),
    "volume_up": ("声音大一点", "声音调大", "调大音量", "声音再大一点", "音量调大20", "音量加10"),
    "volume_down": ("声音小点", "把声音调小一点", "帮我把音量调低一些", "你把声音调小点", "太吵了，声音小一点", "音量降低5"),
    "mute": ("静音", "帮我静音", "把声音关了", "关掉声音", "声音关掉", "我在开会，静音"),
    "unmute": ("取消静音", "别静音了", "打开声音", "把声音打开"),
    "media_next": ("下一首", "下一首歌", "切歌", "换首歌", "换一首", "播放下一首", "把歌切了", "下一首，哈Gemi"),
    "media_prev": ("上一首", "回到上一首"),
    "media_play_pause": ("暂停", "暂停一下", "暂停音乐", "音乐停一下", "把音乐停了", "视频暂停", "继续播放", "接着放", "播放", "播放音乐", "别放了"),
    "screenshot": ("截图", "截个图", "帮我截个图吧", "截一下屏", "截屏幕", "把屏幕截下来", "可以帮我截个图吗？"),
    "snip": ("框选截图", "区域截图"),
}
HOW_MUCH = (("音量调到30", 30), ("音量调到一半", 50), ("音量开到最大", 100), ("声音调到最小", 0), ("音量调到200", 100), ("音量调到百分之六十五", 65),
            ("音量调大20", 20), ("声音大一点", None))
TALK = ("他让我把声音调小", "他说：静音", "老师说，声音小一点", "昨天截图了", "我截图发你", "截图给我看看", "截图真好看", "怎么截图", "能截图吗", "截图？", "截图在哪", "截图软件", "帮我截图了吗", "别截图",
        "你说话小声点", "小声点", "大声点", "你声音小一点", "你的音量调到30", "把你的声音调小", "你静音吧", "能静音吗", "不要静音", "我静音了", "手机静音",
        "音量调到30了", "声音关了", "声音调小了", "声音太小了", "声音好大", "音量多少", "音量键坏了", "我昨天调低了音量", "他把声音关了", "大一点", "再大一点", "声音",
        "下一首是什么", "下一集", "换一个", "放首歌", "听歌", "音乐停了", "播放列表", "继续", "继续说", "停一下", "暂停专注", "20分钟后静音", "关掉视频", "",
        "悄悄把音量调到30", "小Gemi，偷偷静音", "嘘，小声点", "静音然后打开B站", "音量调到30，音量调到40")


class Words(unittest.TestCase):
    def test_orders(self):
        for key, said in ORDERS.items():
            for text in said:
                self.assertEqual([o.key for o in read(text)], [key], text)

    def test_how_much(self):
        for text, n in HOW_MUCH:
            self.assertEqual([o.number for o in read(text)], [n], text)

    def test_talk_is_left_alone(self):
        for text in TALK:
            self.assertEqual(read(text), (), text)

    def test_two_at_once(self):
        self.assertEqual([tuple(o) for o in read("音量调到30，然后下一首")], [("volume_set", 30), ("media_next", None)])

    def test_each_is_one_of_the_actions(self):
        for key, said in ORDERS.items():
            self.assertIn(key, sa.ACTIONS)
            self.assertEqual(sa.ACTIONS[key].care, sa.AT_ONCE)
            self.assertIn("喵", tell(read(said[0]), sa.STEP))

    def test_the_names_in_the_settings(self):
        with mock.patch.object(plain_orders, "names", lambda: ("团子", "小")):
            for text in ("团子，静音", "团子静音", "静音，团子", "小，静音", "小Gemi，静音"):
                self.assertEqual([o.key for o in read(text)], ["mute"], text)
            self.assertEqual(read("小白，静音"), ())
            self.assertEqual(plain_orders.web_order("团子，在B站搜原神").query, "原神")
            self.assertEqual(plain_orders.web_order("打开小红书").title, "小红书")
            self.assertEqual(plain_orders.type_order("嘿团子，帮我输入晚点到").text, "晚点到")
        self.assertIsNone(plain_orders.type_order("团子帮我输入晚点到"))
        self.assertEqual(plain_orders.web_order("小Gemi，打开B站").title, "哔哩哔哩")
        self.assertEqual(plain_orders.type_order("帮我输入你好，哈Gemi").text, "你好，哈Gemi")      # that is what is to be written
        self.assertEqual(plain_orders.web_order("在B站上搜小Gemi").query, "小Gemi")


@unittest.skipIf(main is None, "needs PyQt6")
class Done(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, plain_orders, "names", plain_orders.names)
        self.cfg = {"dev_desktop_agent_enabled": True, "dev_agent_disclaimer_accepted": True, "dev_agent_permission_level": "trusted_auto"}
        self.said, self.allowed = [], True
        o = self.o = mock.Mock()
        o.config_mgr = SimpleNamespace(get=lambda k, d=None: self.cfg.get(k, d))
        o.critique_ready.emit = self.said.append
        o.desktop_actor.stopped = o.live.running = False
        o.engine.may_click = lambda: self.allowed
        o.pet.geometry.return_value.center.return_value = main.QPoint(5, 5)
        for name in ("_ask_system", "_do_system", "_asks_by_setting"):
            setattr(o, name, getattr(main.DesktopPetController, name).__get__(o))
        self.window = {"hwnd": 7, "title": "t", "process": "p.exe", "scene": "general"}
        self.run = mock.Mock(return_value="")
        for p in (mock.patch.object(sa, "run", self.run), mock.patch.object(sa, "IS_WIN", True), mock.patch.object(main.time, "sleep"),
                  mock.patch.object(main.threading, "Thread", side_effect=lambda target, daemon: SimpleNamespace(start=target))):
            p.start()
            self.addCleanup(p.stop)
        self.h = helping_hands.HelpingHands(o)

    def takes(self, text):
        return self.h.takes(text, self.window)

    def test_at_once_and_said_afterwards(self):
        self.run.side_effect = lambda *a: self.assertEqual(self.said, []) or ""
        self.assertTrue(self.takes("音量调到30，然后下一首"))
        self.assertEqual([x.args for x in self.run.call_args_list], [("volume_set", 30, 7), ("media_next", None, 7)])
        self.assertEqual(len(self.said), 1)
        self.assertIn("30%", self.said[0])

    def test_a_failure_is_not_called_done(self):
        self.run.return_value = "没有找到能调的扬声器"
        self.takes("声音大一点")
        self.assertEqual(len(self.said), 1)
        self.assertIn("没有找到", self.said[0])

    def test_the_bubble_is_not_in_the_picture(self):
        self.run.side_effect = lambda *a: self.o.pet.bubble.hide_bubble.assert_called_once() or ""
        self.takes("截图")
        self.assertIn("屏幕截图", self.said[0])

    def test_the_switches_stay_in_charge(self):
        self.allowed = False
        self.assertTrue(self.takes("静音"))
        self.assertIn("帮你动手", self.said[-1])
        self.allowed, self.o.desktop_actor.stopped = True, True
        self.takes("静音")
        self.assertIn("紧急停止", self.said[-1])
        self.o.desktop_actor.stopped, self.window = False, {**self.window, "scene": "game"}
        self.takes("下一首")
        self.assertIn("游戏", self.said[-1])
        self.run.assert_not_called()

    def test_asked_every_time(self):
        self.cfg["dev_agent_permission_level"] = "confirm_each"
        self.takes("音量调到30")
        self.run.assert_not_called()
        names = [x[0] for x in self.o.click_consent.mock_calls]
        self.assertLess(names.index("cancel"), names.index("start"))        # her new question is not taken away again
        _, _, ask, answered = self.o.click_consent.start.call_args.args
        self.assertTrue(ask)
        answered(False)
        self.assertEqual((self.run.call_count, self.said), (0, []))
        answered(True)
        self.assertEqual((self.run.call_count, len(self.said)), (1, 1))

    def test_left_to_others(self):
        self.o.live.running = True                          # 陪看: the words go to the talk
        self.assertFalse(self.takes("静音"))
        self.o.live.running = False
        with mock.patch.object(sa, "IS_WIN", False):
            self.assertFalse(self.takes("静音"))
        self.assertFalse(self.takes("他让我把声音调小"))
        self.run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
