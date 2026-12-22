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
    from PyQt6.QtWidgets import QApplication, QMessageBox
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
        m.history, m.max_total, m.save, m.config_mgr = [], 40, lambda: None, {}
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


class Self(Base):
    """What the user wants her to be like."""

    def test_learned_and_corrected(self):
        self.assertEqual(self.m.persona_prompt(), "")
        said, kept, _ = self.m.take("[shy] 知道啦 [SELF: 多撒娇，少说教]")
        self.assertEqual((said, kept), ("[shy] 知道啦", ["多撒娇，少说教"]))
        self.m.take("好 [SELF: 经常说“冲鸭”]")
        n = self.m.all("self")[-1]
        self.assertIn(f"#{n['id']} 多撒娇，少说教", self.m.persona_prompt())
        self.m.take(f"好 [SELF: 偶尔撒娇就行 | #{n['id']}]")
        self.assertEqual(sorted(self.texts()), sorted(["经常说“冲鸭”", "偶尔撒娇就行"]))
        self.assertEqual(self.m.nudge("冲鸭 撒娇", now=TUE + 9e6), ("", None))      # not a thing to bring up
        self.assertNotIn("撒娇", self.m.reply_prompt("撒娇", persona=False))
        n = self.m.all("self")[0]["id"]
        self.m.take(f"好 [FORGET: {n}]")
        self.assertEqual(len(self.m.all("self")), 1)

    def test_only_her_own_notes_are_replaced(self):
        n = self.m.add("主人喜欢猫")
        self.m.take(f"好 [SELF: 说话简短一点 | {n['id']}]")
        self.assertEqual(len(self.texts()), 2)

    def test_rests_while_the_user_wrote_the_prompt(self):
        self.assertEqual(self.m.take("好 [SELF: 多撒娇]", persona=False), ("好", [], []))
        self.assertNotIn("SELF", self.m.reply_prompt("x", persona=False))


class Seen(Base):
    GAME = ("YuanShen.exe", "原神")
    TEAM = "[happy] 出发喵 [SEEN: 原神 | 队伍 | {}]"

    def setUp(self):
        super().setUp()
        self.cfg["memory_everything_enabled"] = True

    def test_team_change(self):
        said, kept = self.m.take_seen(self.TEAM.format("胡桃、夜兰、行秋、钟离"), *self.GAME)
        self.assertEqual((said, kept), ("[happy] 出发喵", ["原神 · 队伍：胡桃、夜兰、行秋、钟离"]))
        self.assertEqual(self.m.take_seen(self.TEAM.format("钟离, 胡桃, 行秋, 夜兰"), *self.GAME)[1], [])
        self.assertIn("胡桃、夜兰、行秋、钟离", self.m.seen_prompt(*self.GAME))
        self.m.take_seen(self.TEAM.format("胡桃、夜兰、行秋、芙宁娜"), *self.GAME)
        self.assertEqual(len(self.m.all("seen")), 1)
        text = LongMemory(self.path, self.cfg).seen_prompt(*self.GAME)
        self.assertRegex(text, "芙宁娜（.*看到；之前是 胡桃、夜兰、行秋、钟离")
        self.assertNotIn("芙宁娜", self.m.seen_prompt("Code.exe", "a.py - pet - Visual Studio Code"))
        self.assertIn("芙宁娜", self.m.reply_prompt("我原神上次用的什么队伍", process="Code.exe", title="a.py"))

    def test_videos_pile_up(self):
        page = ("chrome.exe", "【原神】深渊满星_哔哩哔哩_bilibili - Google Chrome")
        said, kept = self.m.take_seen("[SILENT] [SEEN: 哔哩哔哩 | 看过 | 【原神】深渊满星（UP主：小明）]"
                                      "[SEEN: 哔哩哔哩 | 关注 | 小明] [SEEN: 哔哩哔哩 | 看过 | 做饭教程]", *page)
        self.assertEqual((said, len(kept)), ("[SILENT]", 3))
        self.assertIn("【原神】深渊满星（UP主：小明）", self.m.seen_prompt(*page))
        self.assertEqual(strip_tags("好耶 [SEEN: 哔哩哔哩 | 看过 | 【原神】深渊"), "好耶")

    def test_off_and_private_places(self):
        line = self.TEAM.format("胡桃")
        for where in (("WeChat.exe", "小明"), ("chrome.exe", "收件箱 - Google Chrome"), ("KeePass.exe", "x")):
            self.assertEqual(self.m.seen_prompt(*where), "")
            self.assertEqual(self.m.take_seen(line, *where), ("[happy] 出发喵", []))
        self.assertEqual(self.m.take_seen("嗯 [SEEN: 某站 | 账号 | 密码是123]", *self.GAME)[1], [])
        self.cfg["memory_everything_enabled"] = False
        self.assertEqual(self.m.seen_prompt(*self.GAME), "")
        self.assertEqual(self.m.take_seen(line, *self.GAME), ("[happy] 出发喵", []))
        self.assertEqual(self.m.all(), [])

    def test_personal_things_but_no_secrets(self):
        self.assertTrue(self.m.add("主人姓林，生日是3月1日"))
        self.assertTrue(self.m.add("主人最近在吃药，要早睡"))
        for text in ("主人的密码是喵喵喵", "主人的银行卡号是1234", "主人的卡 6222 0212 3456 7890", "验证码 482913"):
            self.assertIsNone(self.m.add(text), text)
        self.cfg["memory_everything_enabled"] = False
        self.assertIsNone(self.m.add("主人的工资涨了"))


@unittest.skipUnless(HAS_QT, "needs PyQt6 (log_manager)")
class Engine(Base):
    """Only the user's own words can store something."""

    def engine(self, answer):
        from brain.gemini_client import GeminiCritiqueEngine as G
        e = G()
        e.long_memory = self.m
        e.context_memory = mock.Mock(history=[], get_recent_context=lambda *a, **k: [])
        e.user_profile = mock.Mock(get_prompt_snippet=lambda: "")
        self.prompts, self.systems = [], []
        for name in ("_call_antigravity", "_call_gemini_native", "_call_vertex_ai", "_call_openai_compatible"):
            setattr(e, name, lambda s, u, *a, **k: self.prompts.append(u) or self.systems.append(s) or answer)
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

    def test_her_own_character(self):
        e = self.engine("[happy] 好 [SELF: 多撒娇] [SEEN: 原神 | 队伍 | 胡桃]")
        self.cfg["memory_everything_enabled"] = True
        with mock.patch.object(type(e), "api_key", "k"), \
                mock.patch.dict(e.config_mgr.config, {"custom_system_prompt": ""}):
            e.generate_critique("game", "原神", "YuanShen.exe", "img")
            self.assertEqual([n["kind"] for n in self.m.all()], ["seen"])   # the screen cannot change her
            self.assertIn("SEEN", self.prompts[0])
            e.generate_interactive_reply("work", "t", "p.exe", "多撒娇嘛")
            e.generate_critique("work", "t", "p.exe")
            self.assertIn("多撒娇", self.systems[-1])
            e.config_mgr.config["custom_system_prompt"] = "你是一只狗"
            e.generate_critique("work", "t", "p.exe")
            self.assertTrue(self.systems[-1].startswith("你是一只狗"))
            self.assertNotIn("多撒娇", self.systems[-1])
            e.generate_interactive_reply("work", "t", "p.exe", "多撒娇嘛")
            self.assertNotIn("SELF", self.prompts[-1])
            self.assertNotIn("多撒娇", self.systems[-1])
            e.config_mgr.config["custom_system_prompt"] = ""
            e.generate_idle_thought({})
            self.assertIn("多撒娇", self.systems[-1])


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
        self.m.add_seen("原神", "队伍", "胡桃")
        self.m.add_seen("原神", "队伍", "甘雨")
        self.m.add("主人喜欢猫")
        d.tabs.setCurrentIndex(2)
        self.assertEqual(d.list.topLevelItem(0).text(0), "原神 · 队伍：甘雨")
        self.assertIn("胡桃", d.list.topLevelItem(0).toolTip(0))
        with mock.patch("ui.memory_dialog.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            d._clear()
        self.assertEqual(self.texts(), ["主人喜欢猫"])
        d.tabs.setCurrentIndex(1)
        d.input.setText("多撒娇")
        d._add()
        self.assertEqual([n["text"] for n in self.m.all("self")], ["多撒娇"])


if __name__ == "__main__":
    unittest.main()
