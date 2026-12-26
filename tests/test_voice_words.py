"""What the speech recognition hears: Chinese only, in simplified characters, unless the settings say otherwise."""
import os
import sys
import types
import unittest
from unittest import mock

import numpy  # noqa: F401  (loaded once: patch.dict would throw it out again)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perception import local_asr
from perception.simplified import _FROM, _TO, simplified
from perception.voice_controller import recogniser


class Simplified(unittest.TestCase):
    def test_words(self):
        for old, new in {"一分鐘後,提醒我喝水": "一分钟后,提醒我喝水", "幫我暫停一下視頻": "帮我暂停一下视频", "把音量調小一點": "把音量调小一点",
                         "看著裡面甚麼": "看着里面甚么", "弄乾淨": "弄干净", "妳聽": "你听"}.items():
            self.assertEqual(simplified(old), new)

    def test_simplified_texts_stay(self):
        for text in ("", "一分钟后提醒我喝水", "著名的皇后", "名著", "乾隆", "看着", "volume up", "コーヒー", "😀 只有一只"):
            self.assertEqual(simplified(text), text)

    def test_the_table(self):
        self.assertEqual(len(_FROM), len(_TO))
        self.assertEqual(len(set(_FROM)), len(_FROM))
        self.assertEqual(simplified(_TO), _TO)          # nothing is changed twice


class Language(unittest.TestCase):
    def heard(self, **cfg):
        """(text, how Whisper was asked)"""
        model = mock.Mock()
        model.transcribe.return_value = ([types.SimpleNamespace(text="一分鐘後")], None)
        library = types.ModuleType("faster_whisper")
        library.WhisperModel = None
        with mock.patch.object(local_asr, "_WHISPER_MODEL", model), mock.patch.dict(sys.modules, faster_whisper=library):
            text = recogniser({"asr_provider": "local_asr", **cfg})(b"\1\0" * 1600)
        return text, model.transcribe.call_args.kwargs

    def test_chinese_only_unless_told_otherwise(self):
        for cfg in ({}, {"asr_language": "zh"}, {"asr_language": None}):
            text, asked = self.heard(**cfg)
            self.assertEqual((text, asked["language"]), ("一分钟后", "zh"))
        text, asked = self.heard(asr_language="auto")
        self.assertEqual(text, "一分鐘後")
        self.assertNotIn("language", asked)

    def test_not_set_up(self):
        self.assertIsNone(recogniser({"asr_provider": "tencent"}))
        self.assertIsNone(recogniser({"asr_provider": "gemini_audio"}))


if __name__ == "__main__":
    unittest.main()
