import contextlib
import io
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import edge_tts  # noqa: F401
except ImportError:                 # the cloud tests have no edge-tts
    sys.modules["edge_tts"] = types.ModuleType("edge_tts")
from tts import edge_speaker as es


class Reply:
    def __init__(self, status=200, data=None, content=b""):
        self.status_code, self._data, self.content, self.text, self.headers = status, data or {}, content, "oops", {}

    def json(self):
        return self._data


@unittest.skipUnless(es.requests, "needs requests")
class Fallback(unittest.TestCase):
    """A voice service that is not running costs one message, not one per line."""

    def setUp(self):
        self.now = 1000.0
        self.up = False
        self.posts = 0
        self.edge = []
        self.s = es.EdgeSpeaker(engine_type="hachimic")
        self.s._play_audio = lambda *a, **k: 1
        self.s._cleanup_old_files = lambda: None
        self.s._generate_edge_tts = lambda text, path: self.edge.append(text)
        for p in (mock.patch.object(es.time, "monotonic", lambda: self.now),
                  mock.patch.object(es.requests, "post", self.post),
                  mock.patch.object(es.requests, "get", lambda *a, **k: Reply(content=b"RIFF" + b"0" * 200)),
                  mock.patch.object(es.LocalVoice, "listening", staticmethod(lambda url: self.up))):
            p.start()
            self.addCleanup(p.stop)
        self.out = io.StringIO()

    def post(self, *a, **k):
        self.posts += 1
        if not self.up:
            raise es.requests.exceptions.ConnectionError("refused")
        return Reply(data={"id": "j", "state": "done"}, content=b"RIFF" + b"0" * 200)

    def say(self, n=1):
        with contextlib.redirect_stdout(self.out):
            for _ in range(n):
                self.s._run_tts_and_play("喵")
                until = time.time() + 2
                while (self.s._hachimic._checking or self.s._custom._checking) and time.time() < until:
                    time.sleep(0.005)

    def test_not_running(self):
        self.say(5)
        self.assertEqual((self.posts, len(self.edge)), (1, 5))
        for _ in range(3):
            self.now += 61
            self.say(2)
        self.assertEqual(self.posts, 1)
        self.assertEqual(self.out.getvalue().count("[TTS]"), 1)
        self.up = True                      # started meanwhile: found in the background, used from the next line
        self.now += 61
        self.say()                          # (this line may still be Edge-TTS)
        said = len(self.edge)
        self.say(2)
        self.assertEqual(len(self.edge), said)
        self.assertIn("恢复", self.out.getvalue())

    def test_settings_applied_tries_again(self):
        self.say()
        self.up = True
        self.s.update_config(hachimic_voice="kimi")
        self.say()
        self.assertEqual(len(self.edge), 1)

    def test_custom_endpoint(self):
        self.s.update_config(engine_type="openai_tts", api_url="http://127.0.0.1:9")
        self.say(4)
        self.assertEqual((self.posts, len(self.edge)), (1, 4))
        self.assertEqual(self.out.getvalue().count("[TTS]"), 1)

    def test_running_but_broken(self):
        self.up = True
        with mock.patch.object(es.requests, "post", lambda *a, **k: Reply(500)):
            self.say(6)
        self.assertEqual(len(self.edge), 6)
        self.assertEqual(self.out.getvalue().count("[TTS]"), 1)


if __name__ == "__main__":
    unittest.main()
