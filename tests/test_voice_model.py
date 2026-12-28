"""The download of the speech model: goes on where it ended, tries the other site, and takes nothing but the right file."""
import hashlib
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perception import voice_model as v

DATA = {"tokens.txt": b"abc" * 10, "model.int8.onnx": bytes(range(256)) * 40}


class Site:
    """requests.get of a site that knows ranges, or does not."""
    def __init__(self, down=(), ranges=True, data=DATA):
        self.down, self.ranges, self.data, self.asked = down, ranges, data, []

    def __call__(self, url, headers, **_):
        start = int(headers.get("Range", "bytes=0-")[6:-1])
        self.asked.append((url.split("/")[2], url.rsplit("/", 1)[1], start))
        if any(d in url for d in self.down):
            raise requests.ConnectionError("no way")
        start = start if self.ranges else 0
        body = self.data[url.rsplit("/", 1)[1]][start:]
        r = mock.MagicMock(status_code=206 if start else 200)
        r.__enter__.return_value = r
        r.iter_content = lambda _n: (body[i:i + 1000] for i in range(0, len(body), 1000))
        return r


class Download(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        files = {n: (len(d), hashlib.sha256(d).hexdigest()) for n, d in DATA.items()}
        for p in (mock.patch.multiple(v, FOLDER=os.path.join(tmp.name, "哈基米", "m"), FILES=files, TOTAL=sum(map(len, DATA.values()))),
                  mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def get(self, site, progress=lambda n: None, stop=None):
        with mock.patch.object(v.requests, "get", site):
            v.download(progress, stop or threading.Event())

    def test_whole(self):
        told = []
        self.assertFalse(v.ready())
        self.get(Site(), told.append)
        self.assertTrue(v.ready())
        self.assertEqual((told, told[-1]), (sorted(told), v.TOTAL))
        self.assertEqual(sorted(os.listdir(v.FOLDER)), sorted(DATA))
        again = Site()
        self.get(again)
        self.assertEqual(again.asked, [])

    def test_stopped_and_gone_on(self):
        for ranges in (True, False):
            with self.subTest(ranges=ranges):
                stop = threading.Event()
                with self.assertRaises(v.Stopped):
                    self.get(Site(), lambda n: n > 5000 and stop.set(), stop)
                self.assertFalse(v.ready())
                site = Site(ranges=ranges)
                self.get(site)
                self.assertGreater(site.asked[-1][2], 4000)
                self.assertTrue(v.ready())
                with open(v.path("model.int8.onnx"), "rb") as f:
                    self.assertEqual(f.read(), DATA["model.int8.onnx"])
                os.remove(v.path("model.int8.onnx"))

    def test_the_other_site(self):
        site = Site(down=("huggingface.co",))
        self.get(site)
        self.assertTrue(v.ready())
        self.assertIn("hf-mirror.com", site.asked[-1][0])

    def test_a_wrong_file_is_not_taken(self):
        with self.assertRaises(OSError):
            self.get(Site(data={n: bytes(len(d)) for n, d in DATA.items()}))
        self.assertFalse(v.ready())
        self.assertEqual(os.listdir(v.FOLDER), [])

    def test_without_it_there_is_no_recognition(self):
        try:
            from perception.voice_controller import recogniser
        except ImportError:
            self.skipTest("needs PyQt6")
        self.assertIsNone(recogniser({"asr_provider": "local_asr"}))


if __name__ == "__main__":
    unittest.main()
