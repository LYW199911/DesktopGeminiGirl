import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain.long_memory import MAX_NOTES, LongMemory, strip_tags

try:
    from PyQt6.QtWidgets import QApplication
    HAS_QT = True
except ImportError:
    HAS_QT = False


def at(day, hour=12):
    return datetime.fromisoformat(day).replace(hour=hour).timestamp()


TUE = at("2026-12-22")


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = os.path.join(d.name, "long_memory.json")
        self.cfg = {"enable_persistent_memory": True}
        self.m = LongMemory(self.path, self.cfg)

    def texts(self):
        return [n["text"] for n in self.m.all()]


class Notes(Base):
    def test_take(self):
        said, kept, gone = self.m.take("[happy] 记下啦喵 [INTENT: do=hips] [REMEMBER: 主人喜欢喝冰美式] [REPLIES: 好|嗯]")
        self.assertEqual((kept, gone), (["主人喜欢喝冰美式"], []))
        self.assertNotIn("REMEMBER", said)
        self.assertIn("[REPLIES: 好|嗯]", said)
        n = self.m.all()[0]["id"]
        self.assertEqual(self.m.take(f"好吧 [FORGET: #{n}]"), ("好吧", [], ["主人喜欢喝冰美式"]))
        self.assertEqual(self.texts(), [])
        self.assertEqual(strip_tags("说到一半喵 [REMEMBER: 主人周"), "说到一半喵")

    def test_kept_across_restarts(self):
        self.m.add("主人在学日语", "2026-12-25", now=TUE)
        again = LongMemory(self.path, self.cfg)
        self.assertEqual([(n["text"], n["due"]) for n in again.all()], [("主人在学日语", "2026-12-25")])

    def test_private_things_are_refused(self):
        for text in ("主人的银行卡尾号是1234", "主人的密码是喵喵喵", "主人住院了", "主人的手机号换了", "主人月收入很高", "喵"):
            self.assertIsNone(self.m.add(text), text)
        self.assertEqual(self.texts(), [])

    def test_newer_wording_replaces(self):
        self.m.add("主人12月25日考日语", "2026-12-25", now=TUE)
        self.assertIsNone(self.m.add("主人12月25日考日语", "2026-12-25", now=TUE))
        self.m.add("主人12月26日考日语", "2026-12-26", now=TUE)
        self.assertEqual(self.texts(), ["主人12月26日考日语"])
        self.m.add("主人喜欢喝冰美式", now=TUE)
        self.assertEqual(len(self.texts()), 2)

    def test_strange_dates_are_dropped(self):
        for due in ("周五", "2026-13-40", "2019-01-01", "2090-01-01"):
            self.m.clear()
            self.assertEqual(self.m.add("主人要去看展", due, now=TUE)["due"], "")

    def test_limit(self):
        with mock.patch.object(self.m, "_save"):
            for i in range(MAX_NOTES + 5):
                self.m.add(f"note{i:03d} word{i:03d} x{i:03d}yz", now=TUE + i)
        self.assertEqual(len(self.m.all()), MAX_NOTES)
        self.assertNotIn("note000 word000 x000yz", self.texts())

    def test_broken_file_is_kept(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{oops")
        m = LongMemory(self.path, self.cfg)
        m.add("主人喜欢猫")
        self.assertTrue(os.path.exists(self.path + ".bad"))

    def test_switched_off(self):
        self.m.add("主人今天考试", "2026-12-23", now=TUE)
        self.cfg["enable_persistent_memory"] = False
        self.assertEqual(self.m.reply_prompt("考试"), "")
        self.assertEqual(self.m.nudge("考试", now=at("2026-12-23")), ("", None))
        self.assertEqual(self.m.take("好 [REMEMBER: 主人喜欢狗]"), ("好", [], []))


class ShortMemory(unittest.TestCase):
    def test_private_line_is_not_written_down(self):
        from brain.context_memory import ContextMemoryManager
        m = object.__new__(ContextMemoryManager)
        m.history, m.max_total, m.save = [], 40, lambda: None
        m.record_user_comment("general", "t", "我的银行卡密码是123456")
        m.record_user_comment("general", "t", "好困啊")
        self.assertNotIn("123456", str(m.history))
        self.assertIn("好困啊", m.history[1]["text"])


class Recall(Base):
    def test_fitting_notes_come_first(self):
        self.m.add("主人喜欢喝冰美式", now=TUE)
        for i, x in enumerate("甲乙丙丁戊己庚辛壬"):
            self.m.add(f"{x * 6}", now=TUE + 1 + i)
        text = self.m.reply_prompt("来杯美式提提神", now=TUE)
        self.assertIn("冰美式", text)
        self.assertIn("今天是 2026-12-22 周二", text)
        self.assertIn("周五 2026-12-25", text)

    def test_date_is_brought_up_before_and_after(self):
        self.m.add("主人12月25日考日语", "2026-12-25", now=TUE)
        self.assertIsNone(self.m.nudge("", now=TUE)[1])
        text, note = self.m.nudge("", now=at("2026-12-24"))
        self.assertIn("就是明天", text)
        self.m.mentioned(note, "明天考日语，加油喵", now=at("2026-12-24"))
        self.assertIsNone(self.m.nudge("", now=at("2026-12-25"))[1])
        text, note = self.m.nudge("", now=at("2026-12-26"))
        self.assertIn("结果", text)
        self.m.mentioned(note, "日语考得怎么样喵", now=at("2026-12-26"))
        self.assertIsNone(self.m.nudge("", now=at("2026-12-27"))[1])

    def test_offered_again_until_she_says_it(self):
        self.m.add("主人12月25日考日语", "2026-12-25", now=TUE)
        for i in range(3):
            now = at("2026-12-26", 10 + 2 * i)
            note = self.m.nudge("", now=now)[1]
            self.assertTrue(note, i)
            self.m.mentioned(note, "这段代码好短喵", now=now)
        self.assertIsNone(self.m.nudge("", now=at("2026-12-26", 20))[1])

    def test_same_subject_on_screen(self):
        self.m.add("主人想学会弹吉他", now=TUE)
        later = at("2026-12-28")
        self.assertIsNone(self.m.nudge("天气预报", now=later)[1])
        note = self.m.nudge("零基础弹吉他第一课 - 哔哩哔哩", now=later)[1]
        self.assertTrue(note)
        self.m.mentioned(note, "", now=later)
        self.assertIsNone(self.m.nudge("零基础弹吉他第二课", now=later + 7200)[1])


@unittest.skipUnless(HAS_QT, "needs PyQt6 (log_manager)")
class Engine(Base):
    """Only the user's own words can store something."""

    def engine(self, answer):
        from brain.gemini_client import GeminiCritiqueEngine as G
        e = G()
        e.long_memory = self.m
        e.context_memory = mock.Mock(history=[], get_recent_context=lambda *a, **k: [])
        e.user_profile = mock.Mock(get_prompt_snippet=lambda: "")
        self.prompts = []
        for name in ("_call_antigravity", "_call_gemini_native", "_call_vertex_ai", "_call_openai_compatible"):
            setattr(e, name, lambda s, u, *a, **k: self.prompts.append(u) or answer)
        return e

    def test_reply_and_critique(self):
        answer = "[happy] 知道啦喵 [REMEMBER: 主人喜欢喝冰美式]"
        e = self.engine(answer)
        with mock.patch.object(type(e), "api_key", "k"):
            self.assertNotIn("REMEMBER", e.generate_critique("work", "t", "p.exe"))
            self.assertEqual(self.texts(), [])
            self.assertNotIn("REMEMBER", self.prompts[0])
            self.assertNotIn("REMEMBER", e.generate_interactive_reply("work", "t", "p.exe", "我喜欢冰美式"))
            self.assertEqual(self.texts(), ["主人喜欢喝冰美式"])
            e.generate_interactive_reply("work", "t", "p.exe", "来杯美式")
        self.assertIn("主人喜欢喝冰美式", self.prompts[-1])


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Dialog(Base):
    def test_dialog(self):
        from ui.memory_dialog import MemoryDialog
        self.app = QApplication.instance() or QApplication([])
        d = MemoryDialog(memory=self.m)
        self.addCleanup(d.deleteLater)
        self.assertFalse(d.btn_clear.isEnabled())
        for text in ("主人喜欢喝冰美式", "主人的密码是喵喵喵"):
            d.input.setText(text)
            d._add()
        self.assertEqual(self.texts(), ["主人喜欢喝冰美式"])
        d.list.topLevelItem(0).setSelected(True)
        d._delete()
        self.assertEqual((self.texts(), d.list.topLevelItemCount()), ([], 0))


if __name__ == "__main__":
    unittest.main()
