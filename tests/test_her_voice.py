"""Her mouth follows the loudness of her voice, she falls silent at once, and she makes way when the user wants to speak.
Nothing is played or recorded here."""
import math
import os
import struct
import sys
import tempfile
import threading
import time
import types
import unittest
import wave
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import edge_tts  # noqa: F401
except ImportError:                 # the cloud tests have no edge-tts
    sys.modules["edge_tts"] = types.ModuleType("edge_tts")
from tts import edge_speaker as es
from tts import loudness

try:
    import numpy  # noqa: F401  (loaded once: patch.dict would throw it out again)
except ImportError:
    numpy = None
try:
    from PyQt6.QtWidgets import QApplication
    from perception import local_asr, voice_controller
    from ui.dynamic_pet_widget import DynamicDesktopPetWidget
except ImportError:
    QApplication = None

FRAME = 0.024


def frame(gain=0, table=5, header=b"\xff\xf3\x64\xc4", size=144):
    """An MP3 frame as Edge-TTS sends them (24 kHz, 48 kbit/s, mono); silence without a gain."""
    bits = "0" * 9                                                      # main_data_begin, private
    bits += f"{700 if gain else 0:012b}" + "0" * 9 + f"{gain:08b}" + "0" * 9        # length, big values, gain, scale factors
    bits += "0" + f"{table:05b}" * 3                                    # an ordinary block, its tables
    side = int(bits.ljust(256, "0"), 2).to_bytes(32, "big")
    return (header + side).ljust(size, b"\x55")


WORDS = [frame(170)] * 20 + [frame(120)] * 10 + [frame(166)] * 20
LINE = [frame()] * 7 + WORDS + [frame()] * 38


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "a.mp3")

    def put(self, data):
        with open(self.path, "wb") as f:
            f.write(data)
        return self.path

    def data(self):
        with open(self.path, "rb") as f:
            return f.read()


class Loudness(Files):
    def test_mp3(self):
        for before in (b"", b"ID3\4\0\0\0\0\0\5hello"):
            clip = loudness.of(self.put(before + b"".join(LINE)))
            self.assertAlmostEqual(clip.step, FRAME)
            self.assertAlmostEqual(clip.end, 57 * FRAME)
            level = [clip.level((i + 0.5) * FRAME) for i in range(len(LINE))]
            self.assertGreater(min(level[7:27] + level[37:57]), 0.6)
            self.assertEqual(max(level[:7] + level[27:37] + level[57:]), 0.0)       # also in the middle of the line
            self.assertGreater(level[10], level[40])
        self.assertEqual((clip.level(-0.1), clip.level(99)), (0.0, 0.0))

    def test_the_tables_count(self):
        clip = loudness.of(self.put(b"".join([frame(160, 13)] * 9 + [frame(160, 5)] * 9)))
        self.assertGreater(clip.level(0.1), clip.level(0.3))

    def test_mpeg_1_stereo(self):
        clip = loudness.of(self.put(b"".join([bytes([255, 0xFB, 0x90, 0x44]).ljust(417, b"\x55")] * 5)))
        self.assertAlmostEqual(clip.step, 1152 / 44100)
        self.assertEqual(len(clip.db), 5)

    def test_not_readable(self):
        for data in (b"", b"OggS" + bytes(500), b"RIFF" + bytes(200), b"\xff\xf3", frame() * 9, b"x" * 999):
            self.assertIsNone(loudness.of(self.put(data)), data[:4])
        self.assertIsNone(loudness.of(self.path + "none"))

    @unittest.skipIf(numpy is None, "needs numpy")
    def test_wav(self):
        for channels in (1, 2):
            with wave.open(self.path, "wb") as w:
                w.setnchannels(channels)
                w.setsampwidth(2)
                w.setframerate(16000)
                for loud, seconds in ((0, 0.2), (9000, 0.5), (0, 0.3), (6000, 0.5), (0, 0.6)):
                    w.writeframes(b"".join(struct.pack("<h", round(loud * math.sin(i / 5))) * channels for i in range(round(16000 * seconds))))
            clip = loudness.of(self.path)
            self.assertAlmostEqual(clip.end, 1.5, delta=0.021)
            self.assertGreater(min(clip.level(0.45), clip.level(1.2)), 0.6)
            self.assertEqual([clip.level(t) for t in (0.1, 0.85, 1.7)], [0, 0, 0])

    def test_silence_is_cut_off_and_the_words_stay(self):
        loudness.trim(self.put(b"".join(LINE)))
        left = self.data()
        self.assertIn(b"".join(WORDS), left)
        self.assertEqual(len(left) // 144, len(WORDS) + 6)      # 3 frames before, 3 after
        self.assertEqual(left[:4], LINE[0][:4])
        loudness.trim(self.path)
        self.assertEqual(self.data(), left)

    def test_what_is_not_understood_stays(self):
        for data in (b"", b"OggS" + bytes(500), b"RIFF" + bytes(200), frame() * 9, b"".join(LINE) + b"oops!"):
            loudness.trim(self.put(data))
            self.assertEqual(self.data(), data)


class Player:
    """Stands for Windows' player or a program that plays: no sound comes out."""

    def __init__(self):
        self.log, self.plays, self.lock = [], False, threading.Lock()

    def mciSendStringW(self, command, buf, _size, _):
        word = command.split()[0]
        with self.lock:
            if word in ("play", "close"):
                self.log.append((word, time.monotonic()))
                self.plays = word == "play"
        if buf is not None:
            buf.value = "playing" if "mode" in command else "5000"
        return 0

    def program(self, args, **_):
        self.mciSendStringW("play", None, 0, None)
        return SimpleNamespace(poll=lambda: None if self.plays else 0, terminate=lambda: self.mciSendStringW("close", None, 0, None))

    def count(self):
        return sum(word == "play" for word, _ in self.log)


class Speaking(unittest.TestCase):
    """On the way Windows plays, where there is one, and on the Mac's."""
    windows = False

    def setUp(self):
        self.player, self.making, self.go, self.starts = Player(), threading.Event(), threading.Event(), []
        patches = [mock.patch.object(es, "IS_WIN", self.windows), mock.patch.object(es, "IS_MAC", not self.windows),
                   mock.patch.object(es, "winmm", self.player if self.windows else None),
                   mock.patch.object(es.subprocess, "Popen", self.player.program)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.s = es.EdgeSpeaker()
        self.addCleanup(self.s.cut_off)
        self.s.on_start = self.starts.append
        self.go.set()

        def generate(_text, path):
            self.making.set()
            self.go.wait(5)
            with open(path, "wb") as f:
                f.write(b"".join(LINE) * 3)
        self.s._generate_edge_tts = generate

    def until(self, true, seconds=3):
        end = time.monotonic() + seconds
        while not true() and time.monotonic() < end:
            time.sleep(0.002)
        self.assertTrue(true())

    def idle(self):
        self.until(lambda: not self.s._speech_queue.unfinished_tasks)

    def test_while_she_speaks(self):
        self.s.speak_async("一")
        self.until(self.s.is_playing)
        self.s.speak_async("二")
        self.s.speak_async("三")
        began = time.monotonic()
        self.s.cut_off()
        self.assertFalse(self.s.is_playing())
        self.assertIsNone(self.s.mouth_level())
        self.until(lambda: not self.player.plays)
        self.assertLess(time.monotonic() - began, 0.3)
        self.idle()
        self.assertEqual((self.player.count(), len(self.starts)), (1, 1))

    def test_while_a_line_is_generated(self):
        for silence in (self.s.cut_off, self.s.stop):
            self.making.clear()
            self.go.clear()
            self.s.speak_async("一")
            self.assertTrue(self.making.wait(3))
            silence()
            self.go.set()
            self.idle()
            self.assertEqual((self.player.count(), self.starts), (0, []))

    def test_what_is_said_afterwards_is_heard(self):
        self.go.clear()
        self.s.speak_async("一")
        self.assertTrue(self.making.wait(3))
        self.s.cut_off()
        self.s.speak_async("二")
        self.go.set()
        self.until(self.s.is_playing)
        self.assertEqual(self.player.count(), 1)

    def test_at_any_moment(self):
        for i in range(40):
            self.s.speak_async("一")
            self.s.speak_async("二")
            time.sleep(i * 0.002)
            self.s.cut_off()
            self.idle()
            self.assertFalse(self.player.plays or self.s.is_playing(), i)
            played = self.player.count()
        time.sleep(0.1)
        self.assertEqual(self.player.count(), played)

    def test_her_mouth(self):
        self.assertIsNone(self.s.mouth_level())
        self.s.speak_async("一")
        self.until(self.s.is_playing)
        with mock.patch.object(es.time, "monotonic", lambda: self.s._clip_began + self.at):
            for self.at, is_open in ((0.05, False), (0.4, True), (0.75, False), (1.1, True), (1.6, False)):
                self.assertEqual(self.s.mouth_level() > 0.5, is_open, self.at)
        self.assertEqual(self.s.last_speech_active_ms, min(self.starts[0], 6008))        # the third time she has said it
        self.s._clip = None                                     # a format that cannot be read
        self.assertIsNone(self.s.mouth_level())


@unittest.skipUnless(es.IS_WIN, "Windows only")
class SpeakingOnWindows(Speaking):
    windows = True


class Generating(Files):
    def test_it_ends_early_and_without_silence(self):
        s, came = es.EdgeSpeaker(), []

        class Communicate:
            def __init__(self, **_):
                pass

            async def stream(self):
                for piece in LINE:
                    came.append(1)
                    if len(came) == stop_at:
                        s.stop()
                    yield {"type": "audio", "data": piece}
                    yield {"type": "WordBoundary"}
        for stop_at, pieces in ((0, len(LINE)), (30, 30)):
            came.clear()
            with mock.patch.object(sys.modules["edge_tts"], "Communicate", Communicate, create=True):
                s._generate_edge_tts("喵", self.path)
            self.assertEqual(len(came), pieces)
            if not stop_at:
                self.assertEqual(len(self.data()) // 144, len(WORDS) + 6)


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Mouth(unittest.TestCase):
    def setUp(self):
        self.level, self.playing = None, True
        test = self

        class Speaker:
            def is_playing(self):
                return test.playing

            def mouth_level(self):
                return test.level if test.playing else None
        self.pet = mock.Mock(_speak_until=0.0, _speak_started_at=0.0, _mood_until=0.0, _syllable_t=0.0, _rig_last_pos=None, _rig_x_hist=[],
                             _carry_state=None, scale_factor=1.0, _is_audio_playing_fn=None, _mouth_level_fn=None)
        self.pet._gaze_point.return_value = None
        self.pet.pos.return_value.x.return_value = self.pet.pos.return_value.y.return_value = 0
        self.speaker = Speaker()

    def step(self, times=1):
        out = []
        for _ in range(times):
            DynamicDesktopPetWidget._step_rig(self.pet, 0.05)
            out.append(self.pet._rig.talk_level)
        return out

    def listen(self):
        DynamicDesktopPetWidget.set_audio_playing_checker(self.pet, self.speaker.is_playing)

    def test_as_loud_as_her_voice(self):
        self.listen()
        DynamicDesktopPetWidget.set_speaking(self.pet, 5000)
        for self.level in (0.0, 0.4, 0.93, 0.0):
            self.assertEqual(self.step(), [self.level])
        self.level, self.playing = 0.8, False
        self.pet._speak_started_at -= 1
        self.assertEqual(self.step(), [0.0])
        self.assertEqual(self.pet._speak_until, 0.0)

    def test_by_chance_where_nothing_is_known(self):
        """An unknown format, the voice of the watching mode (260 ms at a time), the second pet (no checker)."""
        self.listen()
        for _ in range(2):
            DynamicDesktopPetWidget.set_speaking(self.pet, 5000)
            self.assertGreater(len(set(self.step(80))), 2)
            self.playing = False
            seen = set()
            for _ in range(60):
                DynamicDesktopPetWidget.set_speaking(self.pet, 260)
                seen.update(self.step())
            self.assertGreater(len(seen), 2)
            DynamicDesktopPetWidget.set_audio_playing_checker(self.pet, None)


@unittest.skipIf(QApplication is None or numpy is None, "needs PyQt6 and numpy")
class TheKey(unittest.TestCase):
    def press(self, analyzing=False, make_way=None, **cfg):
        """(recording, what her bubble says)"""
        class Owner(voice_controller.VoiceInputMixin):
            pass
        o = Owner()
        cfg = {"asr_provider": "local_asr", **cfg}
        o.config_mgr, o.pet, o.logger, o.show_settings, o.voice_timeout_timer = mock.Mock(get=lambda k, d=None: cfg.get(k, d)), mock.Mock(), mock.Mock(), mock.Mock(), mock.Mock()
        o._voice_recording = o._voice_transcribing = False
        o._is_analyzing, o._voice_stream = analyzing, None
        if make_way:
            o.make_way_for_user = make_way
        self.sound = mock.Mock()
        with mock.patch.dict(sys.modules, sounddevice=self.sound), mock.patch.object(local_asr.voice_model, "ready", return_value=self.there), \
                mock.patch.object(voice_controller, "get_foreground_window_info", return_value={}), mock.patch.object(local_asr, "warm_up") as self.warm_up:
            o._start_voice_input()
        self.assertEqual(self.sound.InputStream.called, o._voice_recording)
        return o._voice_recording, o.pet.show_critique.call_args.args[0]

    there = True

    def test_she_makes_way(self):
        make_way = mock.Mock(return_value=True)
        self.assertTrue(self.press(analyzing=True, make_way=make_way)[0])
        make_way.assert_called_once_with()
        recording, words = self.press(make_way=lambda: False)
        self.assertFalse(recording)
        self.assertIn("等一下", words)

    def test_as_before_without_it(self):
        self.assertTrue(self.press()[0])
        recording, words = self.press(analyzing=True)
        self.assertFalse(recording)
        self.assertIn("等一下", words)

    def test_her_answer_is_not_dropped_for_nothing(self):
        make_way, self.there = mock.Mock(return_value=True), False
        self.assertFalse(self.press(make_way=make_way)[0])
        self.assertFalse(self.press(make_way=make_way, asr_provider="tencent")[0])
        make_way.assert_not_called()

    def test_the_model_is_loaded_meanwhile(self):
        self.press()
        self.warm_up.assert_called_once_with("zh")
        self.press(asr_language="auto")
        self.warm_up.assert_called_once_with("auto")
        for way in ({"asr_provider": "gemini_audio", "api_key": "x"}, {"asr_provider": "tencent", "tencent_secret_id": "x", "tencent_secret_key": "x"}):
            self.assertTrue(self.press(**way)[0])
            self.warm_up.assert_not_called()
        self.press(make_way=lambda: False)
        self.warm_up.assert_not_called()

    def test_loading(self):
        done, loads = threading.Event(), []

        def spoken(_):
            done.set()
            return b""
        with mock.patch.multiple(local_asr, _MODEL=None, _MODEL_LANGUAGE="", _load=lambda language: loads.append(language) or object(), _spoken=spoken), \
                mock.patch.object(local_asr.voice_model, "ready", side_effect=[False, True, True]):
            for times in (0, 1, 1):
                done.clear()
                local_asr.warm_up("zh")
                self.assertEqual(done.wait(1 if times else 0.1), bool(times))
                self.assertEqual(loads, ["zh"] * times)


if __name__ == "__main__":
    unittest.main()
