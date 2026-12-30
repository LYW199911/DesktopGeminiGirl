"""The second pet's character: who is meant, what the AI is asked for and gives back, and her part in the talk (no AI is called)."""
import os
import random
import sys
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import desktop_want, pet_duo, speech_style
from brain.pet_chat import Together
from brain.pet_duo import Partner, called, read_talk, split

import tests.test_second_pet as sp_tests


class Words(unittest.TestCase):
    def test_who_is_meant(self):
        for said, who in (("小Gemi，你在干嘛", "b"), ("小gemi你好呀", "b"), ("喂，小 Gemi 过来", "b"), ("小杰米，今天吃什么", "b"), ("你觉得呢，小Gemi？", "b"), ("你说是不是呀？小Gemi。", "b"),
                          ("问问小Gemi 她饿不饿", "b"), ("你们两个别吵了", "both"), ("哈Gemi 和小Gemi 谁更聪明", "both"), ("我觉得小Gemi今天很安静", "both"),
                          ("小Gemi，别告诉哈Gemi，我偷吃了蛋糕", "b"), ("小Gemi别告诉哈Gemi我偷吃了", "b"), ("小Gemi，哈Gemi是不是很凶", "b"), ("悄悄跟小Gemi说，我想换皮肤", "b"),
                          ("小Gemi和哈Gemi谁更聪明", "both"), ("哈Gemi，别告诉小Gemi", "both"), ("小Gemi，你们别吵", "both"),
                          ("哈Gemi，你在干嘛", ""), ("你好呀", ""), ("Gemini 出新模型了", ""), ("", "")):
            self.assertEqual(called(said, "哈Gemi", "小Gemi"), who, said)
        self.assertEqual(called("小樱，早", "哈Gemi", "小樱"), "b")
        self.assertEqual(called("小樱，早", "小樱", "小樱"), "")          # both have that name: the main one, as before

    def test_the_tag(self):
        for raw, line, other in (
                ("[smirk] 又输了喵。[BUDDY: happy|没关系，下把一定赢！]", "[smirk] 又输了喵。", ((True, "happy", "没关系，下把一定赢！"),)),
                ("又输了喵。[BUDDY: 开心|下把赢] [REPLIES: 好|行]", "又输了喵。 [REPLIES: 好|行]", ((True, "happy", "下把赢"),)),
                ("【BUDDY：shy｜那、那个】又输了", "又输了", ((True, "shy", "那、那个"),)),
                ("[smirk] 又输了\n[BUDDY: sad|其实是队友掉线]\n[BACK: smirk|哼] [BUDDY: happy|你心虚啦] [BACK: sad|没有]", "[smirk] 又输了",
                 ((True, "sad", "其实是队友掉线"), (False, "smirk", "哼"), (True, "happy", "你心虚啦"))),
                ("又输了 [BACK: smirk|哼]", "又输了", ()), ("又输了 [BUDDY: sad|其实] [BUDDY: sad|再来]", "又输了", ((True, "sad", "其实"),)),
                ("又输了 [BUDDY: ]", "又输了", None), ("又输了 [BUDDY: happy|没说", "又输了", None), ("又输了", "又输了", None)):
            text, got = split(raw)
            self.assertEqual(text, line, raw)
            self.assertEqual(got, other or (), raw)
        self.assertNotIn("BUDDY", desktop_want.strip_tags("又输了 [BUDDY: happy|哈]"))
        self.assertEqual(desktop_want.strip_tags("又输了 [BUDDY: happy|哈] [BACK: sad|哼]").strip(), "又输了")

    def test_a_written_talk(self):
        got = read_talk("好的：\nA[smirk] 你又胖了。\nB[shocked]：那是{像素}变多了！\nA [happy] 噗。\n")
        self.assertEqual(got, (("a", "你又胖了。", "=smirk"), ("b", "那是变多了！", "=shocked"), ("a", "噗。", "=happy")))
        self.assertEqual(read_talk("我不会写"), ())
        self.assertEqual(read_talk("A[happy] 只有一句"), ())
        "".join(t.format(a="甲", b="乙") for _, t, _ in got)               # nothing in it upsets the names

    def test_characters_differ(self):
        for key, c in pet_duo.CHARACTERS.items():
            self.assertTrue(c.title)
            self.assertNotAlmostEqual(c.pace, 1.0, delta=0.05)
            self.assertNotIn("{", pet_duo.about({"second_pet_character": key}, "哈Gemi"))
        self.assertEqual(pet_duo.about({"second_pet_character": "custom", "second_pet_character_text": " 老 学究 "}, "x"), "老 学究")
        self.assertTrue(pet_duo.about({"second_pet_character": "custom"}, "x"))


class Pacing(unittest.TestCase):
    def setUp(self):
        self.t = 0.0
        self.cfg = {"second_pet_talk": "some"}
        self.p = Partner(self.cfg, lambda: self.t, random.Random(3))
        self.p.here = True

    def test_not_every_time(self):
        self.assertIn("BUDDY", self.p.prompt())
        self.p.spoke()
        self.assertEqual(self.p.prompt(), "")
        self.assertIn("BUDDY", self.p.prompt("你们俩评评理"))              # asked for
        self.t += pet_duo.TALK["some"].chatting
        self.assertFalse(self.p.due())
        self.assertTrue(self.p.due("今天好累"))                            # sooner while the user talks with them
        self.t += pet_duo.TALK["some"].every
        self.assertTrue(self.p.due())

    def test_the_main_pet_answers_back_now_and_then(self):
        got = ["[BACK:" in self.p.prompt() for _ in range(200)]
        self.assertAlmostEqual(sum(got) / 200, Partner.RETORTS, delta=0.12)
        self.assertNotIn("{", self.p.prompt())

    def test_whispers(self):
        for said, yes in (("小Gemi，跟你说个悄悄话", 1), ("别告诉哈Gemi，我买了新手办", 1), ("别让哈Gemi知道", 1), ("嘘，小声点", 1), ("今天好累", 0), ("告诉我几点了", 0)):
            self.assertEqual(pet_duo.whispers(said), bool(yes), said)
        self.p.spoke()
        got = [self.p.overhears("悄悄告诉你") for _ in range(200)]
        self.assertEqual(got[0], "caught")                                  # the first one always
        self.assertEqual(set(got), {"caught", "secret"})
        self.assertEqual(self.p.overhears("小Gemi，哈Gemi是不是很凶"), "gossip")
        self.assertEqual(self.p.overhears("在吗"), "")
        self.cfg["second_pet_talk"] = "local"
        self.assertEqual(self.p.overhears("悄悄告诉你"), "")
        for kind in pet_duo.OVERHEARD:
            self.assertNotIn("{", pet_duo.ask_answer(self.cfg, "甲", "嘴硬", "乙", kind))

    def test_never(self):
        self.p.here = False
        self.assertEqual(self.p.prompt("你们俩评评理"), "")
        self.p.here, self.cfg["second_pet_talk"] = True, "local"
        self.assertEqual(self.p.prompt("你们俩评评理"), "")

    def test_a_written_talk_is_used_once_and_only_while_fresh(self):
        lines = (("a", "一", "=happy"), ("b", "二", "=shy"))
        r = Together(lambda: self.t, random.Random(1), lambda: 15)
        r.script = lines, 100.0
        self.assertNotEqual(r._pick("meet"), lines)
        self.assertEqual(r._pick("chat"), lines)
        self.assertNotEqual(r._pick("chat"), lines)
        r.script, self.t = (lines, 100.0), 101.0
        self.assertNotEqual(r._pick("chat"), lines)

    def test_a_talk_is_only_written_shortly_before(self):
        r = Together(lambda: self.t, random.Random(1), lambda: 15)
        self.assertFalse(r.wants_script())
        self.t = r._idea_at - 20
        self.assertTrue(r.wants_script())
        r.script = (), 1e9
        self.assertFalse(r.wants_script())


class Memory(unittest.TestCase):
    def test_her_lines_are_not_taken_for_the_main_pets(self):
        now = time.time()
        h = [{"text": "哈Gemi: 甲", "time": now}, {"text": "小Gemi: 乙", "time": now, "who": "second"}]
        self.assertEqual(speech_style.pet_lines(h), ["甲"])


class Asked(unittest.TestCase):
    """GeminiCritiqueEngine with the call to the AI replaced."""

    def engine(self, answer, **cfg):
        from brain.gemini_client import GeminiCritiqueEngine
        e = GeminiCritiqueEngine.__new__(GeminiCritiqueEngine)
        values = {"api_provider": "antigravity", "pet_name": "哈Gemi", "second_pet_name": "小Gemi", **cfg}
        e.config_mgr = SimpleNamespace(get=lambda k, d=None: values.get(k, d), config=values)
        e.context_memory = mock.Mock(history=[{"text": "哈Gemi: 又输了", "time": time.time()}])
        e.logger, e.asked = mock.Mock(), []
        e._call_antigravity = lambda s, u, *a, **k: (e.asked.append((s, u)), answer)[1]
        e.partner = Partner(e.config_mgr)
        e.partner.here = True
        return e

    def test_her_answer(self):
        e = self.engine("[happy] 你超棒的！")
        self.assertEqual(e.second_reply("小Gemi，我厉害吗"), "[happy] 你超棒的！")
        system, user = e.asked[0]
        self.assertIn(pet_duo.CHARACTERS["sunny"].about[:12], system)
        self.assertIn("小Gemi，我厉害吗", user)
        self.assertIn("又输了", user)
        self.assertNotIn("{", system)
        self.assertEqual(self.engine("[relieved] 喵呜~连不上").second_reply("x"), "")

    def test_a_whisper(self):
        e = self.engine("[shy] （小声）好[BUDDY: smirk|我听见了][BACK: guilty|没有]")
        self.assertEqual(len(split(e.second_reply("悄悄告诉你，我买了手办"))[1]), 2)
        self.assertIn("当场抓包", e.asked[0][0])
        self.assertIn("被哈Gemi听见了", e.context_memory.record_user_comment.call_args.args[2])

    def test_a_small_model_is_asked_line_by_line(self):
        e = self.engine("", api_provider="openai_compatible")
        e.at_home, e.asked = lambda: True, []
        e._words = lambda s, u: (e.asked.append(s), "[shy] （小声）好")[1]
        e._ask_small = lambda s, u, t: (e.asked.append(s), "[smirk] 本喵全听见了\n第二行")[1]
        self.assertEqual(split(e.second_reply("悄悄告诉你，我买了手办"))[1], ((True, "smirk", "本喵全听见了"),))
        self.assertNotIn("BUDDY", "".join(e.asked))
        self.assertEqual(split(e._with_partner("[smirk] 又输了", "唉"))[1], ((True, "smirk", "本喵全听见了"),))

    def test_a_talk(self):
        e = self.engine("A[smirk] 你又胖了。\nB[shy] 才没有！")
        self.assertEqual(len(e.pet_talk("原神", "深夜")), 2)
        self.assertIn("原神", e.asked[0][1])
        self.assertEqual(self.engine("").pet_talk(""), ())


if sp_tests.QApplication is not None:
    class Both(sp_tests.Both):
        """The widgets, set up as in tests/test_second_pet.py."""

        def begin(self, **cfg):
            main, p = self.start(second_pet_talk="often", **cfg)
            c, self.lines = self.c, []
            c.logger, c._is_analyzing = mock.Mock(), False
            c.critique_ready = SimpleNamespace(emit=self.lines.append)
            c.engine = mock.Mock()
            c.activity = SimpleNamespace(blocklist=lambda: [])
            self.k.partner.here = True
            main.bubble.hide()
            return main, p

        def later(self, seconds):
            self.clock.t += seconds
            self.tick()

        def wait(self):
            for t in threading.enumerate():
                if t.name in ("second-reply", "pet-talk"):
                    t.join(5)
            self.app.processEvents()

        def test_she_answers_the_main_pet_after_her(self):
            main, p = self.begin()
            self.k.answers(((True, "happy", "没关系嘛"),), "又输了喵，这把打得真下饭")
            self.assertNotEqual(p.bubble._full_text, "没关系嘛")
            self.speaking = self.c.speaking = True
            self.later(5)
            self.assertNotEqual(p.bubble._full_text, "没关系嘛")            # the main one is still speaking
            self.c.speaking = False
            self.later(1)
            self.assertEqual(p.bubble._full_text, "没关系嘛")
            self.assertTrue(self.k._state(main)[0])                         # nothing else begins meanwhile
            self.c.engine.context_memory.record_second.assert_called_once_with("没关系嘛", "小Gemi")
            self.assertFalse(self.k.partner.due())

        CHAIN = ((True, "sad", "其实是队友掉线"), (False, "smirk", "哼，就你会说"), (True, "happy", "你心虚啦"))

        def test_back_and_forth(self):
            main, p = self.begin()
            self.c.click_consent = mock.Mock(pending=lambda: False)
            self.k.answers(self.CHAIN, "又输了", ["是队友坑", "再来"])
            self.later(4)
            self.assertEqual((p.bubble._full_text, self.lines), ("其实是队友掉线", []))
            self.later(4)
            self.assertEqual(self.lines, ["[smirk] 哼，就你会说 [REPLIES: 是队友坑|再来]"])        # the user can still choose
            self.c.engine.context_memory.record_second.assert_called_with("哼，就你会说", "哈Gemi", second=False)
            self.later(4)
            self.assertEqual(p.bubble._full_text, "你心虚啦")
            self.assertEqual((self.k._next, len(self.lines)), ([], 1))

        def test_the_user_comes_first(self):
            for what in ("reply", "voice", "busy", "asks"):
                _, p = self.begin()
                self.c.click_consent = mock.Mock(pending=lambda: what == "asks")
                self.k.answers(self.CHAIN, "又输了")
                self.later(4)
                if what == "reply":
                    self.k.takes_reply("别吵了")
                self.c._voice_recording, self.c._is_analyzing = what == "voice", what == "busy"
                self.later(4)
                self.later(4)
                self.assertEqual((self.lines, p.bubble._full_text), ([], "其实是队友掉线"), what)
                self.c._voice_recording = False
                self.k.close()

        def test_caught_whispering(self):
            main, p = self.begin()
            self.c.click_consent = mock.Mock(pending=lambda: False)
            self.c.engine.second_reply.return_value = "[shy] （小声）我不说。[BUDDY: smirk|本喵全听见了][BACK: guilty|啊，没、没有！]"
            hides = []
            p.greet = lambda what="wave": hides.append(what)
            self.assertTrue(self.k.takes_reply("小Gemi，别告诉哈Gemi，我买了手办"))
            self.wait()
            self.assertEqual((p.bubble._full_text, hides), ("（小声）我不说。", []))
            self.later(4)
            self.assertEqual(self.lines, ["[smirk] 本喵全听见了"])
            self.later(4)
            self.assertEqual((p.bubble._full_text, hides), ("啊，没、没有！", ["hide"]))

        def test_neither_bubble_covers_the_other(self):
            main, p = self.begin(target_height=250)
            g = main.screen().availableGeometry()
            for gap in (-150, 150, -260, 260):
                main.move(g.center().x() - main.width() // 2, main._ground_y())
                p.move(main.x() + gap, p._ground_y())
                p.bubble.hide()
                main.show_critique("五连跪还敢来找本喵告状？看你这操作，连对面的防御塔都笑出声了，快歇歇吧喵~", replies=["都是队友坑我！", "你来替我打？"])
                self.k._speak("happy", "哇，连着五次都一样，主人好有毅力呀！")
                self.assertFalse(main.bubble.geometry().intersects(p.bubble.geometry()), gap)

        def test_too_late_is_not_said(self):
            _, p = self.begin()
            self.k.answers(((True, "happy", "没关系嘛"),), "又输了")
            self.clock.t += 60
            self.k._say_next()
            self.assertNotEqual(p.bubble._full_text, "没关系嘛")

        def test_the_user_speaks_to_her(self):
            _, p = self.begin()
            self.c.engine.second_reply.return_value = "[happy] 在呢！[BUDDY: smirk|她在发呆喵]"
            self.assertFalse(self.k.takes_reply("今天好累"))
            self.assertTrue(self.k.takes_reply("小Gemi，在吗"))
            self.wait()
            self.assertEqual(p.bubble._full_text, "在呢！")
            self.assertEqual(self.lines, [])
            self.later(6)
            self.assertEqual(self.lines, ["[smirk] 她在发呆喵"])

        def test_two_questions_to_her_are_answered_in_one_go(self):
            _, p = self.begin()
            first, asked = threading.Event(), []

            def reply(comment):
                asked.append(comment)
                if len(asked) == 1:
                    first.wait(5)
                    return "[happy] 旧的"
                return "[happy] 新的"
            self.c.engine.second_reply.side_effect = reply
            self.k.takes_reply("小Gemi，在吗")
            self.k.takes_reply("小Gemi，几点了")
            said = []
            self.k._speak = lambda emotion, words: said.append(words)
            first.set()
            self.wait()
            self.assertEqual((sorted(asked), said), (["小Gemi，在吗", "小Gemi，在吗\n小Gemi，几点了"], ["新的"]))

        def test_both_stop_when_the_user_speaks(self):
            _, p = self.begin()
            self.k.answers(self.CHAIN, "又输了")
            p.set_speaking(5000)
            self.k.hush()
            self.assertEqual((self.k._next, p._speak_until), ([], 0.0))
            self.later(4)
            self.assertNotEqual(p.bubble._full_text, "其实是队友掉线")

        def test_no_answer(self):
            _, p = self.begin()
            self.c.engine.second_reply.side_effect = OSError("x")
            self.assertTrue(self.k.takes_reply("在吗", to_her=True))
            self.wait()
            self.assertIn("再跟我说一遍", p.bubble._full_text)
            self.assertFalse(self.k._asking)

        def test_without_the_ai(self):
            _, p = self.begin()
            self.cfg.config["second_pet_talk"] = "local"
            self.assertFalse(self.k.takes_reply("小Gemi，在吗"))            # the main pet answers
            self.assertTrue(self.k.takes_reply("在吗", to_her=True))
            self.c.engine.second_reply.assert_not_called()

        def test_a_talk_is_written_for_them(self):
            self.begin()
            r = self.k.rules
            lines = (("a", "一二三四", "=happy"), ("b", "五六七八", "=shy"))
            self.c.engine.pet_talk.return_value = lines
            self.k._have_a_talk_written()
            self.c.engine.pet_talk.assert_not_called()                      # long before
            r._idea_at, r._talk_at = self.clock.t + 10, 0
            with mock.patch.object(self.sp, "front_window_info", lambda: {"title": "我的密码 - KeePass", "process": "KeePass.exe"}):
                self.k._have_a_talk_written()
                self.wait()
            self.assertEqual(self.c.engine.pet_talk.call_args.args[0], "")  # a private window is not told
            self.assertEqual(r.script[0], lines)
            self.k._have_a_talk_written()
            self.assertEqual(self.c.engine.pet_talk.call_count, 1)

        def test_her_own_size_and_breath(self):
            main, p = self.begin(second_pet_size=70, target_height=250)
            self.assertAlmostEqual(p.scale_factor, 0.7 * main.scale_factor, delta=0.01)
            self.assertEqual(p.y(), p._ground_y())
            both = []
            for _ in range(1200):
                for r in (main._rig, p._rig):
                    r.step(1 / 60)
                both.append((main._rig.breath, p._rig.breath))
            ups = [sum(a[i] < 0.5 <= b[i] for a, b in zip(both, both[1:])) for i in (0, 1)]
            self.assertGreater(ups[0], ups[1])                              # the calmer one breathes slower
            self.assertGreater(max(b for _, b in both) - min(b for _, b in both), max(a for a, _ in both) - min(a for a, _ in both))
            self.assertEqual((main._rig.pace, main._rig.phase, main._rig.depth), (1.0, 0.0, 1.0))
            self.cfg.config["second_pet_character"] = "tease"
            self.tick()
            self.assertEqual(p._rig.pace, pet_duo.CHARACTERS["tease"].pace)

    # (only the tests written here, not those of the class they are set up with)
    for _name in [n for n in dir(sp_tests.Both) if n.startswith("test_") and n not in vars(Both)]:
        setattr(Both, _name, None)


if __name__ == "__main__":
    unittest.main()
