"""陪看 as a whole: the conductor (ui/live_watch.py) with a server on this computer, made-up pictures and no sound device.

Nothing is shown (offscreen), no real window is photographed, no microphone is opened and nothing goes to Google."""
import functools
import json
import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import aiohttp  # noqa: F401
    import numpy  # noqa: F401
    from PIL import Image
    from PyQt6.QtWidgets import QApplication, QDialog, QMenu, QWidget
except ImportError:
    QApplication = None

import config_manager as cm
from brain import live_watch as rules
from live_server import FakeLive, wait_for

KEY = "AIza" + "x" * 35
VOICE = b"\x00\x08" * 512


@unittest.skipIf(QApplication is None, "needs PyQt6, aiohttp, numpy and Pillow")
class Together(unittest.TestCase):
    def setUp(self):
        from perception import live_ears, live_eyes, system_audio
        from tts import live_voice
        from ui import live_watch
        self.app = Together.app = QApplication.instance() or QApplication([])
        self.lw, self.eyes_mod = live_watch, live_eyes
        test = self
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.view = live_eyes.View(live_eyes.CLEAR, 7, "一部电影", {"left": 0, "top": 0, "width": 320, "height": 200})
        self.shade, self.records, self.idle = 0, [], 0.0
        self.server = FakeLive(on_turn=self.answer)
        self.addCleanup(self.server.close)
        self.silent = False

        class Guard:
            def __init__(self, blocklist, own):
                test.blocklist, test.own = blocklist, own

            def look(self):
                return test.view

        def grab(rect):
            test.shade = (test.shade + 60) % 250
            return Image.new("RGB", (rect["width"], rect["height"]), (test.shade,) * 3)

        def stream():
            return types.SimpleNamespace(abort=lambda: None, close=lambda: None, active=True)

        class Voice(live_voice.LiveVoice):
            starts = 0

            def start(self):
                Voice.starts += 1
                self._stream = stream()
                return True

        class Ears(live_ears.Ears):
            opens = True

            def _open(self):
                self._stream = stream() if self.opens else None
                return self.opens

        class Sound(system_audio.SystemAudio):
            running = True

            def start(self, wait=0):
                self.excludes_self = True
                return True

            def stop(self):
                self.stopped = True

        self.Ears, self.Sound, self.Voice = Ears, Sound, Voice
        for p in (mock.patch("brain.live_session.LIVE_URL", self.server.url), mock.patch.object(rules, "DAY_FILE", os.path.join(tmp.name, "day.json")),
                  mock.patch.object(live_eyes, "HOLD_SECONDS", 0.02), mock.patch.object(live_eyes, "CHECK_SECONDS", 0.02),
                  mock.patch.object(live_eyes, "SOUND_HOLD_SECONDS", 0.05),
                  mock.patch.object(live_watch, "Guard", Guard), mock.patch.object(live_watch, "LiveVoice", Voice),
                  mock.patch.object(live_watch, "Eyes", functools.partial(live_eyes.Eyes, grab_picture=grab)),
                  mock.patch.object(live_watch, "Ears", Ears), mock.patch.object(live_watch, "SystemAudio", Sound),
                  mock.patch.object(live_watch.system_audio, "supported", lambda: True),
                  mock.patch.object(live_watch, "last_input_idle_seconds", lambda: self.idle),
                  mock.patch.object(live_watch, "TokenTracker", lambda: types.SimpleNamespace(record=lambda *a, **k: self.records.append((a, k))))):
            p.start()
            self.addCleanup(p.stop)

    async def answer(self, server, ws, n):
        if not self.silent:
            await server.answer(ws, f"第{n}句")

    def make(self, **cfg):
        values = {**cm.DEFAULT_CONFIG, "api_provider": "gemini", "api_key": KEY, "live_watch_enabled": True, "live_watch_frame_seconds": 1,
                  "asr_provider": "tencent", **cfg}       # (without its keys: nothing is recognised)

        class Pet(QWidget):
            def __init__(self):
                super().__init__()
                self.bubbles, self.mouth, self.listening = [], [], []

            def show_critique(self, text, duration_ms=0, replies=None):
                self.bubbles.append(text)

            def set_speaking(self, ms):
                self.mouth.append(ms)

            def stop_speaking(self):
                self.mouth.append(0)

            def set_voice_listening(self, on):
                self.listening.append(on)

        o = types.SimpleNamespace(cfg=values, pet=Pet(), said=[], memory=[], pages=[])
        o.config_mgr = types.SimpleNamespace(get=lambda k, d=None: values.get(k, d), save=values.update)
        o.speaker = mock.Mock(enabled=True)
        o.logger = mock.Mock()
        o.activity = types.SimpleNamespace(blocklist=lambda: ["工作群"])
        o.critique_ready = types.SimpleNamespace(emit=o.said.append)
        o.engine = types.SimpleNamespace(
            user_profile=types.SimpleNamespace(get_prompt_snippet=lambda: "喜欢猫"),
            context_memory=types.SimpleNamespace(record_critique=lambda *a, **k: o.memory.append(a), record_user_comment=lambda *a, **k: o.memory.append(a)))
        o.settings_win = QWidget()
        o.settings_win.nav = types.SimpleNamespace(count=lambda: 2, item=lambda i: types.SimpleNamespace(text=lambda: ("AI 模型", "陪看模式")[i]),
                                                   setCurrentRow=lambda i: o.pages.append(("AI 模型", "陪看模式")[i]))
        o.show_settings = lambda: None
        o.live = self.lw.LiveWatch(o)
        self.addCleanup(o.live.stop, "", False, True)
        return o

    def until(self, condition, seconds=5.0):
        self.assertTrue(wait_for(condition, seconds, self.app.processEvents))

    def running(self, **cfg):
        o = self.make(**cfg)
        self.assertTrue(o.live.start())
        self.until(lambda: o.live._ready)
        return o

    def test_start_see_talk_stop(self):
        o = self.running()
        live = o.live
        self.until(lambda: self.server.inputs("video") and o.pet.bubbles)
        self.assertTrue(live.badge.isVisible())
        self.assertIn("陪看中", live.badge.title.text())
        self.assertIn("喜欢猫", json.dumps(self.server.setups()[0], ensure_ascii=False))
        self.assertIn("招呼", self.server.inputs("text")[0])
        self.assertEqual(o.pet.bubbles, ["第1句"])
        self.assertEqual(o.memory[0][1:], ("一部电影", "第1句"))
        o.speaker.stop.assert_called()                          # the usual voice is quiet now
        self.until(lambda: self.records)
        self.assertGreater(live._usd, 0)
        self.assertAlmostEqual(self.records[0][1]["cost_usd"], live._usd)
        live._used = 90
        live.toggle()
        self.assertFalse(live.running)
        self.assertFalse(live.badge.isVisible())
        self.assertIn("陪看结束", o.said[-1])
        live._closing.join(4)
        frames = len(self.server.inputs("video"))
        time.sleep(0.1)
        self.assertEqual(len(self.server.inputs("video")), frames)
        self.assertGreater(rules.DayBook().usd, 0)              # the money of the day is written down

    def test_what_stands_in_the_way(self):
        for cfg, words, page in (({"live_watch_enabled": False}, "还没打开", "陪看模式"), ({"api_provider": "antigravity"}, "官方的 Gemini Key", "陪看模式"),
                                 ({"api_key": ""}, "先到设置", "AI 模型")):
            o = self.make(**cfg)
            self.assertFalse(o.live.start())
            self.assertFalse(o.live.running)
            self.assertIn(words, o.said[-1])
            self.assertEqual(o.pages, [page])
        o = self.make()
        o.live.book.add(seconds=3600)
        self.assertFalse(o.live.start())
        self.assertIn("今天的陪看时间", o.said[-1])
        self.assertEqual(self.server.connections, 0)

    def test_nothing_of_a_private_window(self):
        self.view = self.eyes_mod.View(self.eyes_mod.PRIVATE)
        o = self.running(live_watch_talk_seconds=1)
        self.until(lambda: "私密" in o.live.badge.state.text())
        self.assertFalse(o.live.badge.dot.sending)
        self.assertFalse(o.live._ears.allowed)
        for _ in range(20):
            o.live._on_system_audio(VOICE)
            o.live._ears.feed(VOICE)
        o.live._turn_at -= 100
        o.live._tick()
        end = time.monotonic() + 0.4
        while time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual((self.server.inputs("video"), self.server.inputs("audio")), ([], []))
        self.assertEqual(len(self.server.inputs("text")), 1)    # the greeting only
        self.assertTrue(o.live.look_now())
        self.until(lambda: any("私密" in b for b in o.pet.bubbles))
        self.assertEqual(self.blocklist(), ["工作群"])
        self.view = self.view._replace(state=self.eyes_mod.CLEAR, hwnd=7, rect={"left": 0, "top": 0, "width": 320, "height": 200})
        self.until(lambda: o.live._ears.allowed and self.server.inputs("video"))      # and it goes on by itself
        self.view = self.eyes_mod.View(self.eyes_mod.PRIVATE)
        self.until(lambda: not o.live._ears.allowed)

    def test_sound_of_the_computer(self):
        o = self.running()
        self.until(lambda: o.live._eyes.state == self.eyes_mod.CLEAR)
        o.live._on_system_audio(VOICE)
        self.until(lambda: self.server.inputs("audio"))
        o.live._ears.key_down()                                 # one voice at a time
        n = len(self.server.inputs("audio"))
        o.live._on_system_audio(VOICE)
        time.sleep(0.15)
        self.assertEqual(len(self.server.inputs("audio")), n)
        o.live._ears.key_up()
        for _ in range(60):
            o.live._on_sound(b"\0\0" * 640)                     # silence is not worth sending
        time.sleep(0.1)
        self.assertLessEqual(len(self.server.inputs("audio")) - n, 12)

    def test_she_does_not_hear_herself(self):
        o = self.running()
        self.until(lambda: o.pet.bubbles and not o.live._sound_starting)      # her greeting is over
        o.live._sound.excludes_self = False                     # an old Windows: the whole output
        heard = []
        o.live._eyes.hear = heard.append
        o.live._voice.feed(b"\1\1" * 24000)
        o.live._on_system_audio(VOICE)
        self.assertEqual(heard, [])
        o.live._voice.flush()
        o.live._on_system_audio(VOICE)
        self.assertEqual(heard, [VOICE])

    def test_the_voice_key(self):
        o = self.running(live_watch_mic_mode="key")
        self.until(lambda: o.pet.bubbles)
        o.live._voice.feed(b"\1\1" * 48000)
        self.assertTrue(o.live.key_talk())
        self.assertFalse(o.live._voice.playing)                 # she stops at once
        self.assertIn("听你说话", o.live.badge.state.text())
        o.live._ears.feed(VOICE)
        self.assertTrue(o.live.key_talk_end())
        self.assertFalse(o.live.key_talk_end())
        self.assertEqual(o.pet.listening, [True, False])
        self.until(lambda: len(o.pet.bubbles) == 2)
        kinds = [next(iter(m)) for m in self.server.inputs() if "video" not in m]
        self.assertEqual(kinds[-4:], ["activityStart", "text", "audio", "activityEnd"])

    def said_to_her(self, o, recognise, during=lambda: None):
        """The user says something with the voice key; what the server got after it, and the texts among that."""
        self.until(lambda: o.pet.bubbles and not o.live._session.answering)
        o.live._write = recognise
        n = len(self.server.inputs())
        self.assertTrue(o.live.key_talk())
        o.live._ears.feed(VOICE)
        during()
        o.live.key_talk_end()
        self.until(lambda: any("activityEnd" in m for m in self.server.inputs()[n:]))
        new = [m for m in self.server.inputs()[n:] if "video" not in m]
        return [next(iter(m)) for m in new], [m["text"] for m in new if "text" in m]

    def test_what_the_user_says_goes_along_in_writing(self):
        o, heard = self.running(live_watch_mic_mode="key"), []
        kinds, texts = self.said_to_her(o, lambda pcm: heard.append(pcm) or "这个人是谁")
        self.assertEqual(kinds, ["activityStart", "text", "audio", "text", "activityEnd"])
        self.assertEqual(texts[-1], "[主人说话] “这个人是谁”")
        self.assertEqual(len(heard[0]), len(VOICE))
        self.until(lambda: "听到你说：这个人是谁" in o.live.badge.state.text())
        self.assertTrue(any("这个人是谁" in str(c) for c in o.logger.info.call_args_list))
        self.assertIn("这个人是谁", o.memory[-1] if len(o.pet.bubbles) < 2 else str(o.memory))
        self.assertEqual(o.live._heard_times, 1)

    def test_speech_recognition_that_fails_or_takes_too_long(self):
        o = self.running(live_watch_mic_mode="key")
        _kinds, texts = self.said_to_her(o, mock.Mock(side_effect=RuntimeError))
        self.assertEqual(texts, [rules.SPEAKING])               # the sound alone, as before
        self.until(lambda: len(o.pet.bubbles) == 2)
        _kinds, texts = self.said_to_her(o, lambda pcm: "")
        self.assertIn("没听清", texts[-1])
        self.until(lambda: len(o.pet.bubbles) == 3)
        with mock.patch.object(self.lw, "WRITE_SECONDS", 0.1):
            _kinds, texts = self.said_to_her(o, lambda pcm: time.sleep(0.6) or "太晚了")
        self.assertEqual(texts, [rules.SPEAKING])
        time.sleep(0.7)
        self.assertFalse(any("太晚了" in t for t in self.server.inputs("text")))

    def test_she_waits_while_the_user_goes_on(self):
        o = self.running(live_watch_mic_mode="key")
        self.until(lambda: o.pet.bubbles and not o.live._session.answering)
        o.live._write = lambda pcm: time.sleep(0.2) or "一半"
        n = len(self.server.inputs())
        o.live.key_talk()
        o.live._ears.feed(VOICE)
        o.live.key_talk_end()
        o.live.key_talk()                                       # a pause for breath
        o.live._ears.feed(VOICE)
        time.sleep(0.4)
        self.assertFalse(any("activityEnd" in m for m in self.server.inputs()[n:]))
        o.live.key_talk_end()
        self.until(lambda: any("activityEnd" in m for m in self.server.inputs()[n:]))
        self.assertEqual(sum("activityStart" in m for m in self.server.inputs()[n:]), 1)

    def test_her_usual_voice(self):
        o = self.make(live_watch_voice=rules.OWN_VOICE)
        o.speaker.is_playing = lambda: False
        starts = self.Voice.starts
        self.assertTrue(o.live.start())
        self.until(lambda: o.pet.bubbles)
        o.speaker.speak_async.assert_called_once_with("第1句")
        self.assertEqual(self.Voice.starts, starts)             # the real-time voice is not played
        self.assertFalse(o.live._voice.playing)
        self.assertIn("Aoede", json.dumps(self.server.setups()[0]))
        o.speaker.is_playing = lambda: True
        self.assertTrue(o.live._speaking())
        o.speaker.stop.reset_mock()
        o.live._ears.key_down()                                 # the user speaks: she stops
        o.speaker.stop.assert_called_once()
        o.live._said, o.live._cut = "半句", True
        o.live._show_said()
        o.speaker.speak_async.assert_called_once()              # what was cut off is not read out
        self.assertEqual(o.pet.bubbles[-1], "半句")

    def test_the_voice_key_was_forgotten(self):
        o = self.running(live_watch_mic_mode="key")
        self.assertTrue(o.live.key_talk())
        o.live._ears._key_since -= 100
        o.live._ears.feed(VOICE)
        o.live._tick()
        self.assertIsNone(o.live._ears._stream)                 # the microphone is closed
        self.assertEqual(o.pet.listening, [True, False])
        self.assertTrue(o.live.key_talk())                      # and opens again for the next time

    def test_without_a_microphone(self):
        self.Ears.opens = False
        o = self.running()
        self.until(lambda: any("麦克风" in b for b in o.pet.bubbles))
        self.assertTrue(o.live.running)
        self.assertFalse(o.live.key_talk())                     # the usual voice input may try
        o.live._tick()
        self.assertIn("麦克风打不开", o.live.badge.state.text())

    def test_devices_that_go_away(self):
        o = self.running()
        self.until(lambda: not o.live._sound_starting)
        o.live._voice._stream.active = o.live._ears._stream.active = False
        ears, starts = o.live._ears, self.Voice.starts
        o.live._sound.running, o.live._sound.error = False, "没有播放设备"
        o.live._tick()
        self.assertEqual(self.Voice.starts, starts + 1)
        self.assertIsNot(o.live._ears, ears)
        self.assertTrue(o.live._ears.alive())
        self.assertIsNone(o.live._sound)
        o.live._tick()
        self.assertIn("听不到电脑的声音", o.live.badge.state.text())
        self.Ears.opens = False
        o.live._ears._stream.active = False
        o.live._tick()
        self.assertIn("麦克风打不开", o.live.badge.state.text())
        self.assertTrue(o.live.running)

    def test_the_hotkey_for_a_look_comes_from_another_thread(self):
        import threading
        o = self.running()
        self.until(lambda: o.pet.bubbles)
        t = threading.Thread(target=o.live.look_now)
        t.start()
        t.join()
        self.until(lambda: any("你看现在这里" in x for x in self.server.inputs("text")))

    def test_words_typed_before_the_connection_stands(self):
        o = self.make()
        o.live.start()
        o.live.say("快来")
        self.until(lambda: o.pet.bubbles)
        self.assertEqual(len(self.server.inputs("text")), 1)    # no greeting that would cut the answer short
        self.assertIn("快来", self.server.inputs("text")[0])

    def test_the_switches_count_at_once(self):
        o = self.running()
        self.until(lambda: not o.live._sound_starting)
        sound, ears = o.live._sound, o.live._ears
        o.cfg.update(live_watch_microphone=False, live_watch_system_audio=False)
        o.live._tick()
        self.assertIsNone(o.live._sound)
        self.assertIsNone(o.live._ears)
        self.until(lambda: getattr(sound, "stopped", False) and ears._stream is None)
        self.assertFalse(o.live.key_talk())
        o.cfg.update(live_watch_microphone=True)
        o.live._tick()
        self.assertIsNotNone(o.live._ears)
        o.cfg.update(live_watch_enabled=False)
        o.live._tick()
        self.assertFalse(o.live.running)

    def test_typed_words(self):
        o = self.make()
        self.assertFalse(o.live.say("你好"))                     # not running: the usual way
        self.assertTrue(o.live.start())
        self.until(lambda: o.live._ready)
        self.assertTrue(o.live.say("这个人是谁"))
        self.until(lambda: any("这个人是谁" in t for t in self.server.inputs("text")))
        self.assertIn(("video", "", "这个人是谁"), [(m[0], "", m[2]) for m in o.memory])

    def test_she_gets_a_turn_when_something_is_new(self):
        o = self.running(live_watch_talk_seconds=5)
        self.until(lambda: self.server.inputs("video") and o.pet.bubbles)
        o.live._voice.flush()
        self.silent, o.live._news = True, True
        turns = self.server.turns
        o.live._tick()
        time.sleep(0.05)
        self.assertEqual(self.server.turns, turns)              # too early
        o.live._turn_at -= 100
        o.live._tick()
        self.until(lambda: self.server.turns == turns + 1)
        self.assertIn("一部电影", self.server.inputs("text")[-1])
        o.live._news = False
        o.live._turn_at -= 100
        o.live._eyes.stop()
        o.live._tick()
        time.sleep(0.05)
        self.assertEqual(self.server.turns, turns + 1)          # nothing new: no turn, no cost
        o.cfg["live_watch_talk_seconds"] = 0
        o.live._news = True
        o.live._tick()
        time.sleep(0.05)
        self.assertEqual(self.server.turns, turns + 1)

    def test_the_time_is_up(self):
        for cfg, used, words in (({"live_watch_session_minutes": 5}, 300, "到时间了"), ({"live_watch_daily_minutes": 10}, 0, "今天的陪看时间")):
            o = self.running(**cfg)
            if used:
                o.live._used = used
            else:
                o.live.book.add(seconds=600)
            o.live._tick()
            self.assertFalse(o.live.running)
            self.assertIn(words, o.said[-1])

    def test_nobody_there(self):
        o = self.running(live_watch_away_minutes=10)
        self.idle = 700.0
        o.live._user_at -= 700
        o.live._tick()
        self.assertTrue(o.live.running)
        self.assertIn("还在看吗", o.pet.bubbles[-1])
        o.live._asked_at -= 30
        self.idle = 1.0                                         # the mouse moved
        o.live._tick()
        self.assertEqual(o.live._asked_at, 0)
        self.idle = 700.0
        o.live._tick()
        o.live._asked_at -= 61
        o.live._tick()
        self.assertFalse(o.live.running)
        self.assertIn("走开", o.said[-1])

    def test_the_computer_slept(self):
        o = self.running()
        o.live._ticked -= 600
        o.live._tick()
        self.assertFalse(o.live.running)
        self.assertLess(o.live.book.seconds, 60)

    def test_private_for_a_long_time(self):
        self.view = self.eyes_mod.View(self.eyes_mod.PRIVATE)
        o = self.running()
        self.until(lambda: o.live._eyes.state == self.eyes_mod.PRIVATE)
        o.live._tick()
        o.live._private_since -= 301
        o.live._tick()
        self.assertFalse(o.live.running)

    def test_the_connection_fails(self):
        o = self.running()
        self.server.hang_up(1011, b"You exceeded your current quota")
        self.until(lambda: not o.live.running)
        self.assertIn("额度", o.said[-1])
        self.assertFalse(o.live.badge.isVisible())
        self.assertTrue(o.live.start())                         # and it can start again
        self.until(lambda: o.live._ready)

    def test_a_short_break(self):
        with mock.patch.object(self.lw, "LiveSession", functools.partial(self.lw.LiveSession, pauses=(0.2,))):
            o = self.running()
        self.server.hang_up(1011, b"Internal error")
        self.until(lambda: "重连" in o.live.badge.state.text())
        self.until(lambda: self.server.connections == 2 and "重连" not in o.live.badge.state.text())
        self.assertTrue(o.live.running)

    def test_hush_mute_and_mouth(self):
        o = self.running()
        self.until(lambda: o.pet.bubbles)
        live, voice = o.live, o.live._voice
        live.hush()
        self.assertFalse(voice.playing)
        voice._level, voice._level_at = 3000.0, time.monotonic()
        o.pet.mouth.clear()
        live._on_beat()
        self.assertEqual(o.pet.mouth, [260])
        self.assertEqual(voice._volume(), 1.0)
        o.speaker.enabled = False
        live._on_beat()
        self.assertEqual(voice._volume(), 0.0)
        o.speaker.enabled = True
        live._on_beat()
        self.assertEqual(voice._volume(), 1.0)

    def test_no_pictures_while_the_settings_are_open(self):
        o = self.make()
        self.assertFalse(o.live._shows_own_window())
        o.settings_win.show()
        self.assertTrue(o.live._shows_own_window())
        o.settings_win.hide()
        dialog = QDialog()
        self.addCleanup(dialog.deleteLater)
        dialog.show()
        self.assertTrue(o.live._shows_own_window())
        dialog.hide()
        o.pet.show()
        self.assertFalse(o.live._shows_own_window())            # herself in the picture is fine
        o.pet.hide()


@unittest.skipIf(QApplication is None, "needs PyQt6, aiohttp, numpy and Pillow")
class Hooks(unittest.TestCase):
    """What the rest of the program does while she watches along."""

    def setUp(self):
        import main
        self.main, self.C = main, main.DesktopPetController
        self.app = Hooks.app = QApplication.instance() or QApplication([])

    def controller(self, running=True):
        c = mock.Mock()
        c._is_sleeping = c._is_analyzing = c._voice_recording = c._voice_transcribing = False
        c._danmu_said_yes.return_value = c._answered_about_code.return_value = False
        c._dispatch_dev_tags.side_effect = lambda text: (text, False)
        c.speaker.enabled, c.auto_mode, c.pet_mode, c._last_line, c._analyze_seq = True, True, "dynamic", ("", 0), 0
        c.config_mgr.get.side_effect = lambda k, d=None: {"ai_idle_think_enabled": True}.get(k, cm.DEFAULT_CONFIG.get(k, d))
        c.live.running = running
        c.companion.reply.return_value = c.companion.order.return_value = c.companion.quiet.return_value = False
        c._game_hwnd, c.web, c.hands = 0, None, None
        c.picture.takes_reply.return_value = c.picture.asking.return_value = False
        return c

    def test_the_usual_comments_pause(self):
        c = self.controller()
        self.C._check_desktop_state(c)
        c._start_critique_task.assert_not_called()
        c.activity.feed.assert_called()                         # the user's own log goes on
        self.C._start_critique_task(c, "video", "t", "p.exe")
        self.assertFalse(c._is_analyzing)
        self.C._maybe_idle_think(c)
        c.engine.generate_idle_thought.assert_not_called()
        self.C.trigger_manual_critique(c)
        c.live.look_now.assert_called_once()
        self.C.handle_user_reply(c, "你好")
        c.live.say.assert_called_once_with("你好")
        self.assertFalse(c._is_analyzing)

    def test_one_voice_at_a_time(self):
        for running, times in ((True, 0), (False, 1)):
            c = self.controller(running)
            self.C._on_critique_ready(c, "[happy] 你好喵")
            self.assertEqual(c.speaker.speak_async.call_count, times)
            c.pet.show_critique.assert_called_once()

    def test_sleep_and_quit_end_it(self):
        c = self.controller()
        with mock.patch.object(self.main.ctypes, "windll", mock.Mock(), create=True):
            self.C.set_sleep_mode(c, True)
        self.assertFalse(c.live.stop.call_args.kwargs["say"])
        c = self.controller()
        with mock.patch.object(self.main, "QApplication"):
            self.C.quit(c)
        self.assertTrue(c.live.stop.call_args.kwargs["wait"])

    def test_the_voice_key_goes_to_her(self):
        c = self.controller()
        c.live.key_talk_end.return_value, c.live.key_talk.return_value = False, True
        with mock.patch.dict(sys.modules, {"sounddevice": None}):
            c._start_voice_input = functools.partial(self.C._start_voice_input, c)
            self.C._toggle_voice_input(c)
        c.live.key_talk.assert_called_once()
        self.assertFalse(c._voice_recording)
        c.live.key_talk_end.return_value = True
        self.C._toggle_voice_input(c)
        c.live.key_talk.assert_called_once()                    # the second press ends it
        self.C._finish_voice_recording(c)

    def test_menu_in_both_drawing_modes(self):
        from ui.dynamic_pet_widget import DynamicDesktopPetWidget
        from ui.pet_widget import DesktopPetWidget
        cfg = cm.ConfigManager()
        with mock.patch.dict(cfg.config, json.loads(json.dumps(cm.DEFAULT_CONFIG)), clear=True), mock.patch.object(cm.ConfigManager, "save"):
            for cls in (DynamicDesktopPetWidget, DesktopPetWidget):
                pet = cls()
                self.addCleanup(pet.deleteLater)
                asked, texts = [], {}
                pet.toggle_live_watch.connect(lambda: asked.append(1))
                for on in (False, True):
                    pet.switch_states = lambda on=on: {"tts": True, "auto": True, "live": on}

                    def choose(menu, *_a):
                        act = next(a for a in menu.actions() if "陪看" in a.text())
                        texts[on] = act.text()
                        act.trigger()
                    with mock.patch.object(QMenu, "exec", choose):
                        pet._show_context_menu(pet.pos())
                self.assertEqual(asked, [1, 1], cls.__name__)
                self.assertTrue(texts[False].startswith("开始陪看"))
                self.assertEqual(texts[True], "结束陪看")
                pet.close()


@unittest.skipIf(QApplication is None, "needs PyQt6, aiohttp, numpy and Pillow")
class Settings(unittest.TestCase):
    def setUp(self):
        from ui import live_watch_tab
        self.tab_mod = live_watch_tab
        self.app = Settings.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(rules, "DAY_FILE", os.path.join(tmp.name, "day.json"))
        p.start()
        self.addCleanup(p.stop)

    def tab(self, **cfg):
        self.values = {**cm.DEFAULT_CONFIG, "api_provider": "gemini", "api_key": KEY, **cfg}
        self.saved = []

        def save(changed):
            self.saved.append(dict(changed))
            self.values.update(changed)
        tab = self.tab_mod.LiveWatchTab(types.SimpleNamespace(get=lambda k, d=None: self.values.get(k, d), save=save))
        self.addCleanup(tab.deleteLater)
        return tab

    def test_opening_it_saves_nothing(self):
        tab = self.tab(live_watch_session_minutes=170, live_watch_talk_seconds=33, live_watch_voice="Unknown")
        tab.show()
        self.app.processEvents()
        tab.hide()
        self.assertEqual(self.saved, [])

    def test_the_price_comes_before_the_switch(self):
        tab = self.tab()
        asked = []

        def question(_parent, _title, text, *_a):
            asked.append(text)
            return answer
        box = self.tab_mod.QMessageBox
        with mock.patch.object(box, "question", question):
            answer = box.StandardButton.No
            tab.chk_enabled.setChecked(True)
            self.assertFalse(tab.chk_enabled.isChecked())
            self.assertEqual(self.saved, [])
            answer = box.StandardButton.Yes
            tab.chk_enabled.setChecked(True)
        self.assertEqual(self.saved, [{"live_watch_enabled": True}])
        for part in ("美元", "免费的 Key", "一天只有 20 次", "麦克风", "画面"):
            self.assertIn(part, asked[0])
        tab.chk_enabled.setChecked(False)                       # off needs no question
        self.assertEqual(self.saved[-1], {"live_watch_enabled": False})

    def test_each_control_saves_its_own(self):
        tab = self.tab()
        for act, want in ((lambda: tab.sld_session.setValue(45), {"live_watch_session_minutes": 45}), (lambda: tab.sld_day.setValue(90), {"live_watch_daily_minutes": 90}),
                          (lambda: tab.chk_mic.setChecked(False), {"live_watch_microphone": False}),
                          (lambda: tab.combo_mic.setCurrentIndex(1), {"live_watch_mic_mode": "key"}),
                          (lambda: tab.combo_talk.setCurrentIndex(0), {"live_watch_talk_seconds": 0}),
                          (lambda: tab.combo_voice.setCurrentIndex(2), {"live_watch_voice": rules.VOICES[2][1]})):
            self.saved.clear()
            act()
            self.assertEqual(self.saved, [want])
        self.assertIn("45 分钟", tab.lbl_cost.text())

    def test_another_provider_is_explained(self):
        for provider in ("vertex", "antigravity", "openai_compatible"):
            self.assertIn("官方的 Gemini Key", self.tab(api_provider=provider).row_enabled.hint.text())
        self.assertIn("填一个", self.tab(api_key="").row_enabled.hint.text())
        self.assertIn("什么都不会发送", self.tab().row_enabled.hint.text())


if __name__ == "__main__":
    unittest.main()
