"""OpenAI's own interface refuses parameters that others want; a stand-in for it checks what is sent."""
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import chat_api as api
from brain import gemini_client as gc

URL = "https://api.openai.com/v1"


def answer(code, said):
    body = {"choices": [{"message": {"content": said}, "finish_reason": "stop"}]} if code == 200 else {"error": {"message": said}}
    return SimpleNamespace(status_code=code, text=json.dumps(body), json=lambda: body)


class OpenAI:
    """effort: the reasoning efforts it knows; one complaint at a time, as the real one does."""

    def __init__(self, effort=("none", "low", "medium"), old=False):
        self.effort, self.old, self.asked = effort, old, []

    def __call__(self, url, json=None, **_):
        self.asked.append({"url": url, **json})
        if self.old:                            # gpt-4o-mini
            return answer(400, "Unrecognized request argument supplied: reasoning_effort") if "reasoning_effort" in json else answer(200, "好")
        if "max_tokens" in json:
            return answer(400, "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead.")
        effort = json.get("reasoning_effort", "medium")
        if effort not in self.effort:
            return answer(400, f"Unsupported value: 'reasoning_effort' does not support '{effort}' with this model.")
        if effort != "none" and "temperature" in json:
            return answer(400, "Unsupported parameter: 'temperature' is not supported with this model.")
        return answer(200, "好" if effort == "none" or json["max_completion_tokens"] > 5000 else "")


class Asking(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(api._fits, clear=True)
        p.start()
        self.addCleanup(p.stop)

    def engine(self, url=URL, model="gpt-6-luna", key="sk-proj-abcdefgh"):
        config = {"api_provider": "openai_compatible", "api_key": key, "custom_api_url": url, "model": model}
        e = gc.GeminiCritiqueEngine.__new__(gc.GeminiCritiqueEngine)
        e.config_mgr = SimpleNamespace(get=lambda k, d=None: config.get(k, d))
        e.logger = mock.Mock()
        return e

    def talk(self, server, image="aGk=", **kw):
        e = self.engine(**kw)
        with mock.patch.object(api.requests, "post", side_effect=server), mock.patch("brain.token_tracker.TokenTracker", mock.Mock()):
            return e.test_connection(), [e._call_openai_compatible("s", "u", image, "哈Gemi") for _ in range(2)]

    def test_new_models(self):
        for effort in (("none", "low", "medium"), ("low", "medium"), ("medium",)):
            server = OpenAI(effort)
            (ok, _), said = self.talk(server)
            self.assertEqual((ok, said), (True, ["好", "好"]), effort)
            self.assertLessEqual(len(server.asked), 7)
            self.assertEqual(server.asked[-1]["messages"][1]["content"][0]["type"], "image_url")
            before = len(server.asked)
            self.talk(server)                   # it has learned what this model wants
            self.assertEqual(len(server.asked) - before, 3)

    def test_old_ones_are_asked_as_ever(self):
        server = OpenAI(old=True)
        self.assertEqual(self.talk(server, model="gpt-4o-mini")[1], ["好", "好"])
        self.assertEqual(len(server.asked), 3)
        self.assertEqual((server.asked[1]["max_tokens"], server.asked[1]["temperature"]), (1500, 0.88))

    def test_a_real_error_is_not_asked_again_for_ever(self):
        for code, said in ((400, "max_completion_tokens temperature reasoning_effort: all wrong"), (401, "no"), (500, "broken"), (429, "slow")):
            server = mock.Mock(side_effect=lambda *a, **k: answer(code, said))
            self.assertFalse(self.talk(server)[0][0])
            self.assertLessEqual(server.call_count, 15)
            self.assertEqual(api._fits, {})

    def test_addresses_and_names(self):
        for url in ("https://api.openai.com", "https://api.openai.com/", "https://api.openai.com/v1/", URL + "/chat/completions", "api.openai.com"):
            self.assertEqual(api.base(url), URL)
        self.assertEqual(api.base("https://openrouter.ai/api/v1/"), "https://openrouter.ai/api/v1")
        self.assertEqual(api.base("http://localhost:1234/v1/chat/completions"), "http://localhost:1234/v1")
        self.assertFalse(api.is_openai("https://api.openai.com.evil.com/v1"))
        server = OpenAI()
        self.talk(server, model="openai/gpt-6-luna", url="https://api.openai.com")
        self.assertEqual({(a["url"], a["model"]) for a in server.asked}, {(URL + "/chat/completions", "gpt-6-luna")})
        self.assertEqual(api.model_name("openai/gpt-4o", "https://openrouter.ai/api/v1"), "openai/gpt-4o")

    def test_models_to_choose_from(self):
        for name in ("gpt-6-luna", "gpt-4o-mini", "gpt-6.2-astra", "o3"):
            self.assertTrue(api.can_chat(name), name)
        for name in ("text-embedding-3-small", "gpt-image-2", "gpt-4o-mini-tts", "whisper-1", "gpt-realtime-2.1-mini", "omni-moderation-latest"):
            self.assertFalse(api.can_chat(name), name)

    def test_what_went_wrong(self):
        router, key = "https://openrouter.ai/api/v1", "sk-proj-abcdefgh"
        said = json.dumps({"error": {"message": f"Invalid API key {key}: this is not an OpenRouter API key. " + "x" * 200 + " end"}})
        text = api.trouble(401, said, router, key)
        self.assertIn("api.openai.com", text)
        self.assertIn("end", text)
        self.assertNotIn(key, text)
        self.assertNotIn("abc***gh", api.trouble(401, '{"error": "Incorrect key: sk-abc***gh"}', URL, "x"))
        self.assertIn("openrouter.ai", api.trouble(401, "{}", URL, "sk-or-v1-abc"))
        self.assertIn("充值", api.trouble(429, '{"error": {"message": "You exceeded your current quota"}}', URL, key))
        self.assertIn(api.OPENAI_MODEL, api.trouble(400, "{}", URL, key, "google/gemini-3.8-flash"))
        for odd in ("", "<html>", "[]", "null", "3", '{"error": null}', '[{"error": {"message": "a"}}]'):
            self.assertIn("(500)", api.trouble(500, odd), odd)


if __name__ == "__main__":
    unittest.main()
