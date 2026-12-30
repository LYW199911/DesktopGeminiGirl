"""Quick replies: the tag in her answer, the buttons in both bubbles, and what a click does."""
import os
import sys
import time
import types
import unittest
from unittest import mock

from brain.prompts import build_interactive_prompt
from brain.quick_reply import parse_replies, strip_replies

try:
    import PyQt6  # noqa: F401
    HAS_QT = True
    if sys.platform.startswith("linux") or "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
except ImportError:
    HAS_QT = False


class Tag(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_replies("又输啦喵 [INTENT: do=cry] [REPLIES: 才没有|展开说说|帮我看看]"),
                         ("又输啦喵 [INTENT: do=cry]", ["才没有", "展开说说", "帮我看看"]))
        self.assertEqual(parse_replies("喵【REPLIES：“哈哈”｜「继续说」｜哈哈】"), ("喵", ["哈哈", "继续说"]))
        self.assertEqual(parse_replies("喵\n[REPLIES: a|b|c|d]")[1], ["a", "b", "c"])

    def test_unusable(self):
        self.assertEqual(parse_replies("没有标签喵"), ("没有标签喵", []))
        self.assertEqual(parse_replies("喵 [REPLIES: 只有一个]"), ("喵", []))
        self.assertEqual(parse_replies("喵 [REPLIES: 这一句实在是太长太长太长太长了|好]"), ("喵", []))
        self.assertEqual(strip_replies("说到一半喵 [REPLIES: 才没"), "说到一半喵")

    def test_reply_to_in_prompt(self):
        self.assertIn("金币全没了", build_interactive_prompt("game", "t", "p", "才没有", reply_to="金币全没了喵"))


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Bubbles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def bubbles(self):
        from ui.bubble_widget import SpeechBubble
        from ui.dynamic_bubble_widget import DynamicSpeechBubble
        for cls in (DynamicSpeechBubble, SpeechBubble):
            for scale, font in ((100, 11), (50, 7), (250, 28)):
                b = cls()
                b.apply_style_settings(scale, font)
                self.addCleanup(b.deleteLater)
                yield b

    def test_layout_fits(self):
        text = "写个加法都能报类型错，本喵看着都替你的键盘捏把汗喵！"
        for b in self.bubbles():
            plain = b.calculate_size(text)
            b.set_replies(["才没有", "哪里错了呀", "帮我看看这行"])
            size = b.calculate_size(text)
            self.assertGreater(size[1], plain[1])
            b.show_text(text, 5000)
            self.app.processEvents()
            btns = b.reply_bar._buttons
            self.assertTrue(all(x.isVisible() for x in btns))
            for x in btns:
                self.assertTrue(b.reply_bar.rect().contains(x.geometry()))
            for i, x in enumerate(btns):
                self.assertFalse(any(x.geometry().intersects(y.geometry()) for y in btns[i + 1:]))
            bottom = b.reply_bar.mapTo(b, b.reply_bar.rect().bottomLeft()).y()
            self.assertLessEqual(bottom, b.card.geometry().bottom())
            self.assertGreaterEqual(b.reply_bar.y(), b.label.geometry().top() + b.label.heightForWidth(b.label.width()) - 14)
            b.set_replies([])                                   # the next line has none
            self.assertEqual(b.calculate_size(text), plain)
            self.assertFalse(b.reply_bar.isVisible())
            b.hide_bubble()

    def test_click(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        for b in self.bubbles():
            got, opened = [], []
            b.quick_reply.connect(got.append)
            b.clicked.connect(lambda: opened.append(1))
            b.set_replies(["才没有", "A & B"])
            b.calculate_size("喵")
            b.show_text("喵", 5000)
            self.app.processEvents()
            QTest.mouseClick(b.reply_bar._buttons[1], Qt.MouseButton.LeftButton)
            self.assertEqual(got, ["A & B"])
            self.assertEqual(opened, [])                        # not the click that opens the dialog
            QTest.mouseClick(b.reply_bar._buttons[1], Qt.MouseButton.LeftButton)
            self.assertEqual(got, ["A & B"])                    # once only
            self.assertFalse(b.reply_bar._buttons[0].isVisible())
            self.assertGreater(b.hide_timer.remainingTime(), 60000)
            b.hide_bubble()

    def test_stays_under_the_mouse(self):
        b = next(self.bubbles())
        b.set_replies(["好", "不好"])
        b.calculate_size("喵")
        b.show_text("喵", 5000)
        with mock.patch.object(b, "underMouse", lambda: True):
            b._on_hide_timeout()
            self.assertTrue(b.isVisible())
        b._on_hide_timeout()
        self.assertFalse(b.isVisible())


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Controller(unittest.TestCase):
    def make(self, **cfg):
        import main
        self.C = main.DesktopPetController
        self.main = main
        c = types.SimpleNamespace(logger=mock.Mock(), _analyze_watchdog=mock.Mock(), rate_limiter=mock.Mock(),
                                  speaker=mock.Mock(enabled=False), pet=mock.Mock(), _last_line=("", 0.0),
                                  _is_analyzing=False, _unanswered="", _reviewing=0, _analyze_seq=0, asked=[], said=[],
                                  QUICK_REPLY_MS=self.C.QUICK_REPLY_MS, REPLY_TO_SECONDS=self.C.REPLY_TO_SECONDS)
        c.config_mgr = types.SimpleNamespace(get=lambda k, d=None: cfg.get(k, d))
        c._set_pet_thinking = lambda on: None
        c._dispatch_dev_tags = lambda t: (t, False)
        c._want, c.click_consent, c.desktop_actor = None, mock.Mock(), mock.Mock(stopped=False)
        c._reply_needs_screen = lambda *a: False
        c._danmu_said_yes = lambda t: False
        c.activity = mock.Mock(blocklist=lambda: [])
        c._sprite_on = lambda: True
        c._opened_turn = 0
        c._answered_about_code, c._wants_code_review = (lambda t: False), (lambda t, i: False)
        c._apply_intent = mock.Mock()
        c._keep_out_of_pictures = lambda on: None
        c.critique_ready = types.SimpleNamespace(emit=c.said.append)
        c.answer_ready = types.SimpleNamespace(emit=lambda seq, text: seq == c._analyze_seq and (setattr(c, "_is_analyzing", False), c.said.append(text)))
        c.make_way_for_user = lambda: True      # (tests/test_interrupting.py)
        c.engine = types.SimpleNamespace(timeout=30, generate_interactive_reply=lambda *a, **k: (c.asked.append((a, k)), "嗯")[1])
        return c

    def reply(self, c, text):
        class Now:
            def __init__(self, target, daemon=None): self.start = target
        with mock.patch.object(self.main.threading, "Thread", Now), \
                mock.patch.object(self.main, "get_foreground_window_info", lambda: {"scene": "work", "title": "t", "process": "p"}):
            self.C.handle_user_reply(c, text)

    def test_line_with_replies(self):
        c = self.make()
        self.C._on_critique_ready(c, "[shocked] 又输啦喵 [INTENT: do=cry] [REPLIES: 才没有|展开说说]")
        args, kw = c.pet.show_critique.call_args
        self.assertEqual((args[0], kw["replies"]), ("又输啦喵", ["才没有", "展开说说"]))
        self.assertGreaterEqual(kw["duration_ms"], 14000)
        c.speaker.speak_async.assert_called_with("又输啦喵")
        self.assertEqual(c._apply_intent.call_args[0][0], {"do": "cry"})
        self.reply(c, "才没有")
        self.assertEqual(c.asked[0][0][3], "才没有")
        self.assertEqual(c.asked[0][1]["reply_to"], "又输啦喵")

    def test_switched_off(self):
        c = self.make(quick_replies_enabled=False)
        self.C._on_critique_ready(c, "[shocked] 又输啦喵 [REPLIES: 才没有|展开说说]")
        self.assertEqual(c.pet.show_critique.call_args[1]["replies"], [])

    def test_old_line_is_not_quoted(self):
        c = self.make()
        c._last_line = ("很久以前的话", time.time() - 3600)
        self.reply(c, "你好")
        self.assertEqual(c.asked[0][1]["reply_to"], "")

    def test_title_of_a_private_window_is_not_sent(self):
        c = self.make()
        with mock.patch.object(self.main.threading, "Thread", lambda target, daemon=None: types.SimpleNamespace(start=target)):
            self.C.handle_user_reply(c, "你好", {"title": "收件箱 (3) - someone - Gmail", "process": "chrome.exe", "scene": "general", "is_self": False})
        self.assertNotIn("收件箱", repr(c.asked))
        self.assertEqual(c.asked[0][0][2:4], ("", "你好"))

    def test_reply_beats_her_own_look(self):
        c = self.make()
        c._is_analyzing, c._analyze_seq = True, 5
        self.reply(c, "你好")
        self.assertEqual((len(c.asked), c._analyze_seq, c._is_analyzing), (1, 6, False))


if __name__ == "__main__":
    unittest.main()
