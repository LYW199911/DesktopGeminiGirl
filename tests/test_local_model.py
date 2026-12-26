"""A model on this computer (Ollama, LM Studio) needs no key; every other address still does."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import gemini_client as gc
from brain.gemini_client import is_local_url

HOME, AWAY = "http://localhost:11434/v1", "https://openrouter.ai/api/v1"


def answer(code, text="", end="stop"):
    return SimpleNamespace(status_code=code, text=text, json=lambda: {"choices": [{"message": {"content": text}, "finish_reason": end}]})


class Local(unittest.TestCase):
    def engine(self, url, key="", provider="openai_compatible"):
        config = {"api_provider": provider, "api_key": key, "custom_api_url": url, "model": "m"}
        e = gc.GeminiCritiqueEngine.__new__(gc.GeminiCritiqueEngine)
        e.config_mgr = SimpleNamespace(get=lambda k, d=None: config.get(k, d))
        return e

    def test_which_addresses(self):
        for url in (HOME, "http://127.0.0.1:1234/v1", "localhost:11434", "http://[::1]:80"):
            self.assertTrue(is_local_url(url), url)
        for url in (AWAY, "", "http://localhost.evil.com/v1", "http://evil.com/localhost", "http://[", "http://127.0.0.1@evil.com"):
            self.assertFalse(is_local_url(url), url)

    def test_the_key(self):
        self.assertTrue(self.engine(HOME).api_key)
        self.assertEqual(self.engine(HOME, "mine").api_key, "mine")
        self.assertEqual(self.engine(AWAY).api_key, "")
        self.assertEqual(self.engine(HOME, provider="gemini").api_key, "")

    def ask(self, url, *answers, image=None):
        with mock.patch.object(gc.requests, "post", side_effect=list(answers)) as post, \
                mock.patch("brain.token_tracker.TokenTracker", mock.Mock()):
            said = self.engine(url)._call_openai_compatible("s", "u", image, "哈Gemi")
        return said, [c.kwargs["json"]["messages"][1]["content"] for c in post.call_args_list]

    def test_a_model_that_cannot_see(self):
        said, sent = self.ask(HOME, answer(400, "no images"), answer(200, "好"), image="aGk=")
        self.assertEqual((said, sent[1]), ("好", "u"))
        self.assertEqual(len(self.ask(AWAY, answer(400, "no"), image="aGk=")[1]), 1)

    def payloads(self, url, *answers, image=None):
        kept = []
        def post(_url, json=None, **_):
            kept.append(({k: v for k, v in json.items() if k != "messages"}, json["messages"][1]["content"]))
            return answers[len(kept) - 1]
        with mock.patch.object(gc.requests, "post", side_effect=post), mock.patch("brain.token_tracker.TokenTracker", mock.Mock()):
            said = self.engine(url)._call_openai_compatible("s", "u", image, "哈Gemi")
        return said, kept

    def test_quick_replies_are_asked_for_by_themselves(self):
        e, tag = self.engine(HOME), "[REPLIES: 西北风零卡 | 这叫投资|你也得陪着喝]"
        with mock.patch.object(gc.requests, "post", return_value=answer(200, tag)) as post:
            self.assertEqual(e._reply_prompt(), "")
            self.assertEqual(e._with_replies("[smirk] 又充值喵？[INTENT: go=stay]", "我充了钱"),
                             "[smirk] 又充值喵？[INTENT: go=stay] [REPLIES: 西北风零卡|这叫投资|你也得陪着喝]")
            asked = post.call_args.kwargs["json"]["messages"][1]["content"]
            self.assertEqual(asked, "（主人刚才说：我充了钱）\n又充值喵？")
            for text in ("", "[SILENT]", "好" + tag):
                self.assertEqual(e._with_replies(text), text)
            self.assertEqual(post.call_count, 1)
            away = self.engine(AWAY)
            self.assertIn("REPLIES", away._reply_prompt())
            self.assertEqual(away._with_replies("好"), "好")
            self.assertEqual(post.call_count, 1)
        for bad in (answer(500, "x"), answer(200, "我不知道"), gc.requests.exceptions.ReadTimeout()):
            with mock.patch.object(gc.requests, "post", side_effect=[bad] * 3):
                self.assertEqual(e._with_replies("好"), "好")

    def test_orders_for_the_computer_are_settled_first(self):
        e, menu = self.engine(HOME), "volume_set 设置音量"
        with mock.patch.object(gc.requests, "post", return_value=answer(200, "[SYS: volume_set=30][SYS: lock][SYS: format_c]")) as post:
            tags, told = e._orders("音量调到30，再锁屏", menu, "音量 50%")
            self.assertEqual(tags, "[SYS: volume_set=30][SYS: lock]")
            self.assertIn("设置音量到 30%，", told)
            self.assertNotIn(menu, told)
            tags, told = e._orders("怎么锁屏", menu, "音量 50%")
            self.assertEqual((tags, "音量 50%" in told, post.call_count), ("", True, 1))
            away = self.engine(AWAY)._orders("锁屏", menu, "")
            self.assertEqual((away[0], menu in away[1], post.call_count), ("", True, 1))
        with mock.patch.object(gc.requests, "post", return_value=answer(200, "[NONE]")):
            self.assertEqual(e._orders("好卡啊", menu, "")[0], "")
        with mock.patch.object(gc.requests, "post", side_effect=gc.requests.exceptions.ReadTimeout()):
            self.assertIn(menu, e._orders("锁屏", menu, "")[1])          # then in the old way

    def test_a_model_that_thinks_first(self):
        """Gemma 4 used up all it may say with thinking, and said nothing."""
        self.assertEqual(self.payloads(HOME, answer(200, "好"))[1][0][0]["reasoning_effort"], "none")
        self.assertNotIn("reasoning_effort", self.payloads(AWAY, answer(200, "好"))[1][0][0])

    def test_a_server_that_does_not_know_that(self):
        no = answer(400, "reasoning_effort: unknown value")
        said, sent = self.payloads(HOME, no, answer(200, "好"), image="aGk=")
        self.assertEqual((said, len(sent)), ("好", 2))
        self.assertNotIn("reasoning_effort", sent[1][0])
        self.assertNotEqual(sent[1][1], "u")                    # the picture is still there
        said, sent = self.payloads(HOME, no, answer(400, "no images"), answer(200, "好"), image="aGk=")
        self.assertEqual((said, sent[2][1]), ("好", "u"))
        said, sent = self.payloads(HOME, answer(500, "broken"), answer(500, "broken"), answer(500, "broken"))
        self.assertEqual(len(sent), 2)

    def test_several_feelings_in_one_answer(self):
        self.assertEqual(self.ask(HOME, answer(200, "[shy] 本喵才没有！ [idea] 对了喵！ [angry] 哼！[REPLIES: 有|没有]"))[0],
                         "[shy] 本喵才没有！[REPLIES: 有|没有]")
        for fine in ("[shy] 哼！\n[INTENT: go=stay]\n[REPLIES: 有|没有]", "[shy][happy] 你好喵", "你好喵 [happy]"[:3]):
            self.assertEqual(self.ask(HOME, answer(200, fine))[0], fine)

    def test_thinking_aloud(self):
        for said in ("<think>嗯\n想想</think>\n你好", "这个\n</think>\n\n</think>\n\n你好", "</think>你好", "你好"):     # (the second: Qwen3 in LM Studio)
            self.assertEqual(self.ask(HOME, answer(200, said))[0], "你好", said)


    def test_going_round_in_circles(self):
        a, b = "[happy] 代码写累了？休息一下喵！", "本喵在旁边看着呢，快去喝水喵！"
        round_ = "\n".join([a, b, a.replace("[happy] ", ""), b] * 9)
        self.assertEqual(self.ask(HOME, answer(200, round_))[0], a + "\n" + b + "\n代码写累了？")
        self.assertEqual(self.ask(AWAY, answer(200, round_))[0], round_)
        for fine in ("好的喵！好的喵！", a, "[shy] 本喵叫哈Gemi！\n[REPLIES: 好听 | 不好听]"):
            self.assertEqual(self.ask(HOME, answer(200, fine))[0], fine)


    def test_going_on_and_on(self):
        on = "".join(f"第{i}句完全不同的话喵！" for i in range(40))
        self.assertEqual(self.ask(HOME, answer(200, on, "length"))[0], "第0句完全不同的话喵！第1句完全不同的话喵！")
        self.assertEqual(len(self.ask(HOME, answer(200, "喵" * 900, "length"))[0]), 120)
        self.assertEqual(self.ask(AWAY, answer(200, on, "length"))[0], on)


if __name__ == "__main__":
    unittest.main()
