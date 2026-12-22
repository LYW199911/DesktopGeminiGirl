"""A model that thinks its whole output budget away must not leave her repeating a stock line."""
import unittest
from types import SimpleNamespace
from unittest import mock

from brain.speech_style import is_failure

try:
    from brain import gemini_client as g
except ImportError:
    g = None


def answer(data, status=200, text=""):
    return SimpleNamespace(status_code=status, json=lambda: data, text=text)


EMPTY = {"candidates": [{"content": {"role": "model"}, "finishReason": "MAX_TOKENS"}],
         "usageMetadata": {"promptTokenCount": 3000, "thoughtsTokenCount": 2048}}
SPOKEN = {"candidates": [{"content": {"parts": [{"text": "hmm", "thought": True}, {"text": "[smirk] 又在摸鱼喵"}]},
                          "finishReason": "STOP"}],
          "usageMetadata": {"promptTokenCount": 3000, "candidatesTokenCount": 40, "thoughtsTokenCount": 900}}


@unittest.skipUnless(g, "needs PyQt6 (log_manager)")
class EmptyAnswers(unittest.TestCase):
    def engine(self, provider="gemini", model="gemini-4-hydrogen"):
        eng = g.GeminiCritiqueEngine.__new__(g.GeminiCritiqueEngine)
        eng.config_mgr = SimpleNamespace(config={}, get=lambda k, d=None: d)
        eng.logger = mock.Mock()
        for p in (mock.patch.multiple(g.GeminiCritiqueEngine, provider=provider, api_key="test", model=model, timeout=5),
                  mock.patch("brain.token_tracker.TokenTracker")):
            made = p.start()
            self.addCleanup(p.stop)
        self.record = made.return_value.record
        return eng

    def test_thinking_leaves_room_for_the_line(self):
        with mock.patch.object(g.requests, "post", return_value=answer(SPOKEN)) as post:
            self.assertEqual(self.engine()._call_gemini_native("s", "u", None, "哈Gemi"), "[smirk] 又在摸鱼喵")
        config = post.call_args.kwargs["json"]["generationConfig"]
        self.assertEqual(config["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertGreaterEqual(config["maxOutputTokens"], 8192)
        self.assertEqual(self.record.call_args.args[:2], (3000, 940))       # thinking is billed too

    def test_flash_still_does_not_think(self):
        self.assertEqual(g._gemini_config("gemini-3.8-flash", 1.0)["thinkingConfig"], {"thinkingBudget": 0})

    def test_a_model_without_the_setting_is_asked_again(self):
        refused = answer({}, 400, "Thinking level LOW is not supported for this model.")
        with mock.patch.object(g.requests, "post", side_effect=[refused, answer(SPOKEN)]) as post:
            self.assertEqual(self.engine()._call_gemini_native("s", "u", None, "哈Gemi"), "[smirk] 又在摸鱼喵")
        self.assertNotIn("thinkingConfig", post.call_args.kwargs["json"]["generationConfig"])

    def test_an_empty_answer_is_a_failure_with_its_reason_logged(self):
        eng = self.engine()
        for data, why in ((EMPTY, "2048"), ({"promptFeedback": {"blockReason": "SAFETY"}}, "SAFETY"),
                          ({"candidates": [{"finishReason": "RECITATION"}]}, "RECITATION")):
            with mock.patch.object(g.requests, "post", return_value=answer(data)):
                self.assertTrue(is_failure(eng._call_gemini_native("s", "u", None, "哈Gemi")))
            self.assertIn(why, eng.logger.warning.call_args.args[0])

    def test_empty_openai_and_antigravity_answers(self):
        eng = self.engine("openai_compatible", "m")
        eng.antigravity_helper = SimpleNamespace(chat=lambda **k: "")
        data = {"choices": [{"message": {"content": None}, "finish_reason": "length"}]}
        with mock.patch.object(g.GeminiCritiqueEngine, "custom_url", "http://x"), \
                mock.patch.object(g.requests, "post", return_value=answer(data)):
            self.assertTrue(is_failure(eng._call_openai_compatible("s", "u", None, "哈Gemi")))
        self.assertIn("length", eng.logger.warning.call_args.args[0])
        self.assertTrue(is_failure(eng._call_antigravity("s", "u", None, "哈Gemi")))

    def test_failures_are_not_remembered_as_her_words(self):
        for line in ("[relieved] 喵呜！没说出来", "[relieved] 喵呜~连接超时了"):
            eng = self.engine()
            eng.context_memory = mock.Mock(history=[])
            eng.context_memory.get_recent_context.return_value = []
            eng.user_profile = mock.Mock()
            eng.user_profile.get_prompt_snippet.return_value = ""
            eng.long_memory = mock.Mock()
            eng.long_memory.configure_mock(**{
                "take.return_value": (line, [], []), "take_seen.return_value": (line, []),
                "nudge.return_value": ("", None), "seen_prompt.return_value": "", "reply_prompt.return_value": "",
                "persona_prompt.return_value": "", "persona_words.return_value": ""})
            eng._append_dev_agent_prompt = lambda s, *a, **k: s
            eng._append_intent_prompt = lambda s, seen: s
            eng._call_gemini_native = lambda *a: line
            self.assertEqual(eng.generate_critique("work", "t", "p"), line)
            self.assertEqual(eng.generate_interactive_reply("work", "t", "p", "hi"), line)
            eng.context_memory.record_critique.assert_not_called()
            eng.user_profile.record_observation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
