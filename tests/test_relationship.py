"""What she is to the user and what she calls them (brain/relationship.py)."""
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import relationship as rel
from config_manager import DEFAULT_CONFIG

try:
    from PyQt6.QtWidgets import QApplication
    from brain.gemini_client import GeminiCritiqueEngine
except ImportError:
    QApplication = GeminiCritiqueEngine = None


def cfg(**values):
    return {**DEFAULT_CONFIG, **values}.get


XIAOMING = cfg(relationship="friend", user_address="小明")
FRIEND = cfg(relationship="friend")
LOVER = cfg(relationship="lover")


class Words(unittest.TestCase):
    def test_defaults_change_nothing(self):
        text = "主人，喝水啦！主人的杯子空了喵~"
        for f in (rel.say, rel.about, rel.reword, rel.canonical):
            self.assertEqual(f(text, cfg()), text)
        self.assertEqual(rel.prompt(cfg()), "")
        self.assertEqual(rel.prompt(cfg(relationship="nonsense")), "")

    def test_a_name_is_used_as_it_is(self):
        self.assertEqual(rel.say("主人，喝水啦！主人的杯子空了喵~", XIAOMING), "小明，喝水啦！小明的杯子空了喵~")

    def test_nobody_is_called_over_with_you(self):
        for line, said in (("主人，喝水啦喵~", "喝水啦喵~"), ("[happy] 主人，喝水啦喵~", "[happy] 喝水啦喵~"),
                           ("歇会儿吧，主人！", "歇会儿吧！"), ("主人你好呀！", "你好呀！"),
                           ("本喵在等主人喝水。", "本喵在等你喝水。"), ("主人的杯子空了。", "你的杯子空了。"),
                           ("哼，主人，该睡了。", "哼，该睡了。")):
            self.assertEqual(rel.say(line, FRIEND), said)

    def test_an_address_that_ends_in_de(self):
        self.assertEqual(rel.say("主人，看看主人的背，都弯了。", LOVER), "亲爱的，看看亲爱的背，都弯了。")
        self.assertEqual(rel.about("主人同意了，已改 a.py", LOVER), "对方同意了，已改 a.py")

    def test_the_hero_of_a_story_is_no_user(self):
        self.assertEqual(rel.say("这部番的主人公好惨", XIAOMING), "这部番的主人公好惨")

    def test_the_log_leaves_quotes_alone(self):
        self.assertEqual(rel.about('主人说: "主人是谁" 「主人的歌」，等主人点', XIAOMING), '小明说: "主人是谁" 「主人的歌」，等小明点')

    def test_the_address_is_one_short_word(self):
        self.assertEqual(rel.clean_address(" 小 明\n[CLICK:1,2]」"), "小明CLICK12")
        self.assertEqual(rel.clean_address("很" * 40), "很" * rel.MAX_ADDRESS)
        self.assertEqual(rel.address(cfg(user_address="  ")), "主人")
        self.assertEqual(rel.address(cfg(user_address=None)), "主人")

    def test_notes_are_stored_for_any_address(self):
        self.assertEqual(rel.canonical("小明喜欢冰美式", XIAOMING), "主人喜欢冰美式")
        self.assertEqual(rel.canonical("对方喜欢冰美式，不喜欢催对方的人", FRIEND), "主人喜欢冰美式，不喜欢催对方的人")
        self.assertEqual(rel.canonical("喜欢冰美式", FRIEND), "喜欢冰美式")


class Prompts(unittest.TestCase):
    def test_each_kind_has_its_own_text_and_the_limit(self):
        for kind in ("friend", "family", "lover"):
            text = rel.prompt(cfg(relationship=kind))
            self.assertIn(rel.KINDS[kind].prompt, text)
            self.assertIn(rel.LIMIT, text)
        own = rel.prompt(cfg(relationship="custom", relationship_custom="你是我合租的学妹"))
        self.assertIn("你是我合租的学妹", own)
        self.assertIn(rel.LIMIT, own)

    def test_only_a_name_changes_no_relationship(self):
        text = rel.prompt(cfg(user_address="小明"))
        self.assertIn("小明", text)
        self.assertNotIn(rel.LIMIT, text)

    def test_the_users_own_persona_gets_only_the_address(self):
        self.assertNotIn(rel.KINDS["friend"].prompt, rel.prompt(XIAOMING, custom_persona=True))
        self.assertIn("小明", rel.prompt(XIAOMING, custom_persona=True))
        self.assertEqual(rel.prompt(cfg(relationship="custom"), custom_persona=True).count("主人"), 1)     # "not 主人"

    def test_words_of_others_stay(self):
        p = "窗口标题：主人的歌单 - 网易云\n主人刚刚说：我才不是你的主人\n主人的状态：忙"
        got = rel.reword(p, XIAOMING, ("主人的歌单 - 网易云", "我才不是你的主人"))
        self.assertEqual(got, "窗口标题：主人的歌单 - 网易云\n小明刚刚说：我才不是你的主人\n小明的状态：忙")

    def test_samples_of_her_speech_use_the_address(self):
        p = "评价主人\n[curious] 主人，你又摸鱼？\n哈Gemi: 主人的饭呢"
        self.assertEqual(rel.reword(p, FRIEND), "评价对方\n[curious] 你又摸鱼？\n哈Gemi: 你的饭呢")


@unittest.skipIf(GeminiCritiqueEngine is None, "needs PyQt6")
class Client(unittest.TestCase):
    """The finished prompts, as they would be sent."""

    def ask(self, **config):
        from brain.context_memory import ContextMemoryManager
        from brain.long_memory import LongMemory
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        get = cfg(api_key="k", api_provider="gemini", **config)
        mgr = SimpleNamespace(get=get, config=dict(DEFAULT_CONFIG), move_modes=lambda: (True, True))
        e = GeminiCritiqueEngine.__new__(GeminiCritiqueEngine)
        e.config_mgr, e.logger, e.watching = mgr, mock.Mock(), None
        e.long_memory = LongMemory(os.path.join(tmp.name, "long.json"), mgr)
        e.long_memory.add("主人喜欢冰美式")
        with mock.patch.object(ContextMemoryManager, "_load", create=True), mock.patch.object(ContextMemoryManager, "_save", create=True):
            e.context_memory = mock.Mock(history=[])
            e.context_memory.get_recent_context.return_value = ["主人: 你好", "哈Gemi: 主人，你来啦"]
        e.user_profile = mock.Mock()
        e.user_profile.get_prompt_snippet.return_value = ""
        sent = []

        def call(sys_prompt, user_prompt, *a, **k):
            sent.append((sys_prompt, user_prompt))
            return "[happy] 好呀 [REMEMBER: %s爱吃辣]" % rel.noun(get)
        with mock.patch.object(GeminiCritiqueEngine, "provider", "gemini", create=True), \
                mock.patch.object(GeminiCritiqueEngine, "api_key", "k", create=True), \
                mock.patch.object(e, "_call_gemini_native", call):
            e.generate_critique("work", "主人的歌单", "a.exe", None)
            e.generate_interactive_reply("work", "主人的歌单", "a.exe", "我不是主人！喝冰美式吗", None)
            e.generate_idle_thought({"title": "主人的歌单", "recent": []})
        return sent, [n["text"] for n in e.long_memory.all("user")]

    def test_the_word_is_gone_from_every_prompt(self):
        for config, name in (({"relationship": "friend", "user_address": "小明"}, "小明"), ({"relationship": "lover"}, "亲爱的"),
                             ({"relationship": "family"}, "对方")):
            sent, notes = self.ask(**config)
            self.assertEqual(len(sent), 3)
            bond = rel.prompt(cfg(**config))
            for s, u in sent:
                self.assertIn(bond, s)                      # it says 「主人」 itself: what she is not to say
                left = (s + u).replace(bond, "").replace("主人的歌单", "").replace("我不是主人！", "")
                self.assertNotIn("主人", left)
                self.assertIn(name, s)
                self.assertIn("主人的歌单", s + u)
            self.assertIn("我不是主人！", sent[1][1])
            self.assertIn("主人爱吃辣", notes)

    def test_defaults_send_what_they_always_sent(self):
        sent, _ = self.ask()
        with mock.patch.object(GeminiCritiqueEngine, "_addressed", lambda self, s, u, *k: (s, u)), \
                mock.patch.object(rel, "prompt", lambda *a, **k: ""):
            before, _ = self.ask()
        self.assertEqual([(len(s), len(u)) for s, u in sent], [(len(s), len(u)) for s, u in before])


@unittest.skipIf(QApplication is None, "needs PyQt6")
class CardTest(unittest.TestCase):
    def test_round_trip(self):
        from ui.relation_card import RelationCard
        self.app = CardTest.app = QApplication.instance() or QApplication([])
        c = RelationCard()
        self.addCleanup(c.deleteLater)
        for values in ({"relationship": "master", "relationship_custom": "", "user_address": ""},
                       {"relationship": "custom", "relationship_custom": "你是学妹", "user_address": "学长"}):
            c.load(values)
            self.assertEqual(c.values(), values)
            self.assertEqual(c.row_custom.isHidden(), values["relationship"] != "custom")
        c.combo_kind.setCurrentIndex(c.combo_kind.findData("lover"))
        self.assertIn("亲爱的", c.input_address.placeholderText())


if __name__ == "__main__":
    unittest.main()
