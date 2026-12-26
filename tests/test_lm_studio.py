"""LM Studio is started, loaded and unloaded from the settings; she does not wake a model that was unloaded."""
import json
import os
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import requests

from brain import chat_api, lm_studio as lms, speech_style

URL = lms.URL


class Fake:
    """LM Studio: its server and its command line tool."""
    def __init__(self, running=True, loaded=(), full=False):
        self.running, self.loaded, self.full, self.calls = running, list(loaded), full, []

    def get(self, url, timeout=None):
        if not self.running:
            raise requests.exceptions.ConnectionError()
        kinds = {"big": "vlm", "small": "llm", "words": "embeddings"}
        data = [{"id": m, "type": t, "state": "loaded" if m in self.loaded else "not-loaded"} for m, t in kinds.items()]
        return types.SimpleNamespace(json=lambda: {"data": data})

    def run(self, args, **kw):
        self.calls.append(args[1:3])
        what, name = args[1], args[2]
        said = ""
        if what == "server":
            self.running = True
        elif what == "unload":
            self.loaded.remove(name)
        elif self.full:
            said = "\x1b[31mError: insufficient system resources"
        else:
            self.loaded.append(name)
        return types.SimpleNamespace(returncode=1 if said else 0, stdout="", stderr=said)


class LmStudio(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, lms, "_unloaded", False)

    def fake(self, **kw):
        f = Fake(**kw)
        for p in (mock.patch.object(lms.requests, "get", f.get), mock.patch.object(lms.subprocess, "run", f.run),
                  mock.patch.object(lms, "find", lambda: "lms"), mock.patch.object(lms.time, "sleep")):
            p.start()
            self.addCleanup(p.stop)
        return f

    def test_starts_the_server_and_loads(self):
        f = self.fake(running=False)
        ok, said = lms.load("big")
        self.assertTrue(ok, said)
        self.assertEqual(f.calls, [["server", "start"], ["load", "big"]])
        self.assertEqual(lms.state(), lms.State(True, ("big", "small"), ("big",)))
        self.assertTrue(lms.load("big")[0])
        self.assertEqual(len(f.calls), 2)               # nothing left to do
        self.assertTrue(lms.load("small", instead_of="big")[0])
        self.assertEqual(f.loaded, ["small"])

    def test_says_what_is_wrong(self):
        f = self.fake(full=True)
        self.assertIn("显存", lms.load("big")[1])
        self.assertIn("没有「nope」", lms.load("nope")[1])
        self.assertIn("选一个模型", lms.load("")[1])
        self.assertEqual(f.calls, [["load", "big"]])
        with mock.patch.object(lms, "find", lambda: ""):
            self.assertIn("没找到", lms.load("big")[1])

    def test_an_unloaded_model_is_left_alone(self):
        f = self.fake(loaded=["big", "small"])
        with mock.patch.object(chat_api.requests, "post") as post:
            self.assertTrue(lms.unload(("big", "big", "gone"))[0])
            self.assertEqual(f.loaded, ["small"])
            with self.assertRaises(requests.exceptions.ConnectionError):
                chat_api.post(URL + "/chat/completions", {"model": "big"}, {}, 5, local=True)
            post.assert_not_called()
            f.loaded.append("big")                      # loaded in LM Studio itself
            post.return_value.status_code = 200
            chat_api.post(URL + "/chat/completions", {"model": "big"}, {}, 5, local=True)
            f.loaded.remove("big")
            self.assertFalse(lms.off("big"))
            self.assertFalse(lms.off("big", "http://localhost:11434/v1"))

    def test_whose_address(self):
        settings = mock.mock_open(read_data=json.dumps({"port": 4321}))
        with mock.patch("builtins.open", settings):
            for url, yes in ((URL, True), ("127.0.0.1:4321/v1", True), ("http://localhost:11434/v1", False),
                             ("https://openrouter.ai/api/v1", False), ("http://localhost:x/v1", False), ("", False)):
                self.assertEqual(lms.is_here(url), yes, url)
        for url in (URL, "http://localhost:11434/v1"):
            self.assertTrue(speech_style.is_failure(lms.why_not(url)))

    def test_at_the_start(self):
        for on, provider, url, times in ((True, "openai_compatible", URL, 1), (False, "openai_compatible", URL, 0),
                                         (True, "gemini", URL, 0), (True, "openai_compatible", "https://openrouter.ai/api/v1", 0)):
            cfg = {"lm_studio_autoload": on, "api_provider": provider, "custom_api_url": url, "model": "big"}
            with mock.patch.object(lms, "load", return_value=(True, "")) as load, \
                    mock.patch.object(lms.threading, "Thread", lambda target, daemon: types.SimpleNamespace(start=target)):
                lms.load_at_start(cfg, mock.Mock())
            self.assertEqual(load.call_count, times, cfg)


if __name__ == "__main__":
    unittest.main()
