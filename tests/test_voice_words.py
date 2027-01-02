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
    def heard(self, sounds=1, **cfg):
        """(texts, the languages it was loaded for)"""
        model = mock.Mock()
        model.create_stream.return_value.result.text = " 一分鐘後。"
        with mock.patch.multiple(local_asr, _MODEL=None, _MODEL_LANGUAGE=""), mock.patch.object(local_asr, "_load", return_value=model) as load, \
                mock.patch.dict(sys.modules, sherpa_onnx=types.ModuleType("sherpa_onnx")), mock.patch.object(local_asr.voice_model, "ready", return_value=True), \
                mock.patch.object(local_asr, "_spoken", side_effect=lambda pcm: pcm.strip(b"\0")):
            hear = recogniser({"asr_provider": "local_asr", **cfg})
            texts = [hear(b"\x00\x05\x00\xfb" * 800) for _ in range(sounds)] + [hear(bytes(3200))]
        self.assertEqual(model.decode_stream.call_count, sounds)            # not for the silence at the end
        return texts, [c.args[0] for c in load.call_args_list]

    def test_chinese_only_unless_told_otherwise(self):
        for cfg in ({}, {"asr_language": "zh"}, {"asr_language": None}):
            self.assertEqual(self.heard(**cfg), (["一分钟后。", ""], ["zh"]))
        self.assertEqual(self.heard(asr_language="auto"), (["一分鐘後。", ""], ["auto"]))

    def test_it_is_loaded_once(self):
        self.assertEqual(self.heard(sounds=3)[1], ["zh"])

    def test_not_set_up(self):
        self.assertIsNone(recogniser({"asr_provider": "tencent"}))
        self.assertIsNone(recogniser({"asr_provider": "gemini_audio"}))


class Finder(unittest.TestCase):
    def test_from_the_first_word_to_the_last(self):
        from perception import voice_finder as f
        second = round(16000 / f.STEP)
        for chances, start, end in (([0.1] * 9, None, None), ([0.1] * 20 + [0.9] * 10 + [0.1] * 20, 20, 50),      # a short silence stays
                                    ([0.1] * 20 + [0.9] * 10 + [0.1] * second * 3, 20, 30),
                                    ([0.9] * 10 + [0.1] * second * 3 + [0.9] * 10 + [0.4] * second * 3 + [0.1] * 9, 0, 32 * 6 + 16)):
            sound = bytes(2 * f.STEP * len(chances))
            sound = numpy.frombuffer(sound, numpy.int16)
            with mock.patch.object(f, "_chances", return_value=chances):
                got = f.span(sound)
            if start is None:
                self.assertIsNone(got)
            else:
                want_end = len(sound) if end >= len(chances) else end * f.STEP + f.ROOM
                self.assertEqual(got[0], max(0, start * f.STEP - f.ROOM))
                if len(chances) < 200:
                    self.assertEqual(got[1], min(len(sound), want_end))
                else:
                    self.assertEqual(got[1], len(sound))

    def test_the_real_one_hears_no_voice_in_silence(self):
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            self.skipTest("needs onnxruntime")
        from perception.voice_finder import span
        self.assertIsNone(span(numpy.zeros(16000, numpy.int16)))
        self.assertIsNone(span(numpy.zeros(10, numpy.int16)))


class Gemini(unittest.TestCase):
    def test_gemini_does_not_hear_silence(self):
        """It would make something up."""
        from perception import voice_finder
        with mock.patch.object(voice_finder, "_chances", return_value=[0.1] * 4), mock.patch("requests.post") as post:
            self.assertEqual(local_asr.transcribe_pcm_gemini_audio(b"\0\0" * 1600, "key"), "")
        post.assert_not_called()

    def test_gemini_has_room_for_the_sentence_and_is_asked_once(self):
        """A model of another provider is not asked for, and the key stays out of the address."""
        try:
            from brain import gemini_client
        except ImportError:
            self.skipTest("needs PyQt6 (log_manager)")
        answer = mock.Mock(status_code=200, **{"json.return_value": {"candidates": [{"content": {"parts": [{"text": "一分鐘後"}]}}]}})
        for provider, model, asked in (("antigravity", "gemini-helium-low", "gemini-3.8-flash"), ("gemini", "gemini-4-flash", "gemini-4-flash")):
            with mock.patch.object(gemini_client.requests, "post", return_value=answer) as post, \
                    mock.patch.object(local_asr, "_spoken", side_effect=lambda pcm: pcm):
                hear = recogniser({"asr_provider": "gemini_audio", "api_key": "secret", "api_provider": provider, "model": model})
                self.assertEqual(hear(b"\1\0" * 1600), "一分钟后")
            post.assert_called_once()
            self.assertIn(f"/{asked}:", post.call_args.args[0])
            self.assertNotIn("secret", post.call_args.args[0])
            self.assertGreaterEqual(post.call_args.kwargs["json"]["generationConfig"]["maxOutputTokens"], 2048)


if __name__ == "__main__":
    unittest.main()
