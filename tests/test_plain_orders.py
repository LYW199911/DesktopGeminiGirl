"""Opening websites and writing down the user's words: what is understood, and where it may go (nothing is opened or typed)."""
import os
import sys
import threading
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain.plain_orders import type_order, web_order
from perception import text_entry as te
from perception.text_entry import Box

try:
    from ui import helping_hands
except ImportError:
    helping_hands = None

WIN = (0, 0, 1000, 800)
MESSAGE = Box(50004, "消息", "ck-content", value="", rect=(200, 600, 1000, 780))
SEARCH = Box(50004, "搜索", "", value="", rect=(10, 10, 200, 40))
PASSWORD = Box(50004, "", "", secret=True, rect=(200, 600, 500, 640))


class Web(unittest.TestCase):
    def test_search_on_a_site(self):
        for said, site, what in (("在B站上搜原神", "哔哩哔哩", "原神"), ("打开B站搜一下原神", "哔哩哔哩", "原神"), ("用谷歌搜一下显卡价格", "谷歌", "显卡价格"),
                                 ("百度一下黑神话", "百度", "黑神话"), ("去网易云搜周杰伦。", "网易云音乐", "周杰伦"), ("搜一下B站上的原神攻略", "哔哩哔哩", "原神攻略"),
                                 ("你能在哔哩哔哩上帮我搜MJ宇宙吗", "哔哩哔哩", "MJ宇宙"), ("打开浏览器搜显卡", "谷歌", "显卡"), ("在网易云上搜一个周杰伦的歌", "网易云音乐", "周杰伦的歌")):
            o = web_order(said)
            self.assertIsNotNone(o, said)
            self.assertEqual((o.title, o.query), (site, what), said)
        self.assertEqual(web_order("在B站搜 a&b=c/d").url, "https://search.bilibili.com/all?keyword=a%26b%3Dc%2Fd")

    def test_open(self):
        for said, url in (("打开B站", "https://www.bilibili.com/"), ("开个新的标签，打开知乎", "https://www.zhihu.com/"), ("打开github.com", "https://github.com"),
                          ("帮我打开 github 点 com", "https://github.com"), ("打开 https://a.b.com/x?y=1", "https://a.b.com/x"), ("帮我打开一个新标签页", "https://www.google.com/"),
                          ("打开百度贴吧", "https://tieba.baidu.com/")):
            self.assertTrue((web_order(said) or types.SimpleNamespace(url="")).url.startswith(url), said)
        self.assertEqual(web_order("打开明日方舟官网").query, "明日方舟 官网")
        self.assertTrue(web_order("打开B站").plain)
        self.assertFalse(web_order("打开B站网页").plain)

    def test_talk_is_left_alone(self):
        for said in ("搜一下原神", "我在B站搜到一个视频", "谷歌搜不到", "谷歌搜索引擎好用吗", "B站怎么搜视频", "你知道B站吗", "打开微信", "打开这个网站",
                     "重新打开刚关的标签页", "我喜欢上B站", "打开音量", "找一下我的文件", "今天去淘宝买了东西", "打开 file:///C:/x", "打开a@b.com"):
            self.assertIsNone(web_order(said), said)


class Words(unittest.TestCase):
    def test_what_and_where(self):
        for said, text, app in (("帮我在QQ上输入我晚点到。", "我晚点到", "QQ"), ("我想在QQ上输入今晚一起打游戏吗？", "今晚一起打游戏吗？", "QQ"), ("请帮我输入：你好呀", "你好呀", ""),
                                ("在微信里打上收到", "收到", "微信"), ("把我马上到这句话打到微信里", "我马上到", "微信"), ("帮我打字说我在开会", "我在开会", ""),
                                ("请帮我在微信上输入“好的”。", "好的", "微信"), ("帮我输入", "", ""),
                                ("输入哈基米是一个大笨蛋。", "哈基米是一个大笨蛋", ""), ("输入：好的", "好的", ""), ("在这里输入你好", "你好", ""), ("打字 我在路上", "我在路上", ""),
                                ("在我QQ里面输入我想玩原神。", "我想玩原神", "QQ"), ("在我的微信里输入到家了", "到家了", "微信")):
            o = type_order(said)
            self.assertIsNotNone(o, said)
            self.assertEqual((o.text, o.app), (text, app), said)

    def test_never_a_line_break(self):
        self.assertEqual(type_order("帮我输入 一\r\n二\n三").text, "一 二 三")

    def test_asked_to_send(self):
        o = type_order("在QQ里输入我到了，然后发出去")
        self.assertEqual((o.text, o.send), ("我到了", True))

    def test_talk_is_left_alone(self):
        for said in ("输入法坏了", "帮我写一首诗", "我在QQ上聊天", "帮我打开QQ", "你输入错了", "怎么输入表情", "这里输入不了", "帮我打个分", "微信输入法好用吗", "输入太慢了", "输入功能怎么用", "输入了半天", "输入不了",
                     "打字好累啊", "在我QQ里输入了密码"):
            self.assertIsNone(type_order(said), said)


class Where(unittest.TestCase):
    def choose(self, focus, others=(), chat=True, search_box=False):
        return te.choose(focus, list(others), WIN, chat, search_box)

    def test_caret_in_the_message_box(self):
        self.assertEqual(self.choose(MESSAGE, [SEARCH, MESSAGE]), ("here", None))

    def test_never_a_password(self):
        self.assertNotIn(self.choose(PASSWORD, [MESSAGE])[0], ("here", "move", "blind"))
        self.assertNotIn(self.choose(None, [PASSWORD], chat=True)[0], ("here", "move", "blind"))

    def test_search_box_only_when_asked_for(self):
        self.assertEqual(self.choose(SEARCH, [SEARCH, MESSAGE]), ("move", 1))
        self.assertNotIn(self.choose(SEARCH, [SEARCH])[0], ("here", "move", "blind"))
        self.assertEqual(self.choose(SEARCH, [SEARCH], search_box=True), ("here", None))

    def test_other_programs_need_the_caret(self):
        self.assertNotIn(self.choose(None, [MESSAGE], chat=False)[0], ("here", "move", "blind"))
        self.assertNotIn(self.choose(Box(50000, "发送"), [], chat=True)[0], ("here", "move", "blind"))
        self.assertNotIn(self.choose(Box(50030, "网页", value="x", read_only=True), [], chat=False)[0], ("here", "move", "blind"))

    def test_a_chat_that_tells_nothing(self):
        self.assertEqual(self.choose(None), ("blind", None))
        self.assertNotIn(self.choose(None, chat=False)[0], ("here", "move", "blind"))

    def test_windows_she_keeps_out_of(self):
        ok = {"hwnd": 5, "process": "QQ.exe", "title": "QQ"}
        self.assertEqual(te.judge(ok, "trusted_auto"), "")
        for w, level in ((ok, "observe_only"), ({**ok, "is_self": True}, "trusted_auto"), ({}, "trusted_auto"), ({**ok, "scene": "game"}, "trusted_auto"),
                         ({**ok, "process": "KeePass.exe"}, "trusted_auto")):
            self.assertTrue(te.judge(w, level), w)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_no_enter_reaches_the_window(self):
        with mock.patch.object(te, "_write", return_value=("typed", "")) as w:
            te.write(1, "一\r\n二")
        self.assertEqual(w.call_args.args[1], "一 二")


@unittest.skipIf(helping_hands is None, "needs PyQt6")
class Hands(unittest.TestCase):
    def setUp(self):
        self.said = []
        o = self.o = mock.Mock()
        o.critique_ready.emit = self.said.append
        o.config_mgr.get = lambda k, d=None: {"dev_agent_permission_level": "trusted_auto"}.get(k, d)
        o.activity.blocklist.return_value = []
        o.desktop_actor.stopped = False
        self.h = helping_hands.HelpingHands(o)
        for p in (mock.patch.object(helping_hands.QDesktopServices, "openUrl", return_value=True), mock.patch.object(helping_hands.time, "sleep"),
                  mock.patch.object(helping_hands.text_entry, "write", return_value=("typed", "")),
                  mock.patch.object(helping_hands.text_entry, "find_window", return_value={"hwnd": 7, "process": "QQ.exe", "title": "QQ"})):
            p.start()
            self.addCleanup(p.stop)

    def takes(self, text, context=None):
        got = self.h.takes(text, context)
        for t in threading.enumerate():
            if t.name == "write-down":
                t.join(5)
        return got

    def test_website(self):
        with mock.patch.object(self.h, "_on_desktop", return_value=False):
            self.assertTrue(self.takes("打开B站"))
        self.assertEqual(helping_hands.QDesktopServices.openUrl.call_args.args[0].toString(), "https://www.bilibili.com/")
        with mock.patch.object(self.h, "_on_desktop", return_value=True):
            self.assertFalse(self.takes("打开B站"))         # the program on the desktop, as before
            self.assertTrue(self.takes("在B站上搜原神"))

    def test_words_go_to_the_window_and_nowhere_else(self):
        self.assertTrue(self.takes("帮我在QQ上输入我晚点到"))
        self.assertEqual(helping_hands.text_entry.write.call_args.args[:3], (7, "我晚点到", True))
        self.assertNotIn("我晚点到", str(self.o.logger.mock_calls) + str(self.said))
        self.o.engine.generate_interactive_reply.assert_not_called()

    def test_where_the_user_is(self):
        self.takes("帮我输入 你好", {"hwnd": 9, "process": "notepad.exe", "title": "x"})
        self.assertEqual(helping_hands.text_entry.write.call_args.args[:3], (9, "你好", False))

    def test_not_allowed(self):
        self.o.engine.may_click.return_value = False
        self.assertTrue(self.takes("帮我在QQ上输入我晚点到"))
        self.o.engine.may_click.return_value, self.o.desktop_actor.stopped = True, True
        self.assertTrue(self.takes("帮我在QQ上输入我晚点到"))
        self.o.desktop_actor.stopped = False
        helping_hands.text_entry.find_window.return_value = {}
        self.assertTrue(self.takes("帮我在QQ上输入我晚点到"))
        helping_hands.text_entry.write.assert_not_called()
        self.assertEqual(len(self.said), 3)

    def test_ordinary_talk(self):
        self.assertFalse(self.takes("今天好累啊"))


if __name__ == "__main__":
    unittest.main()
