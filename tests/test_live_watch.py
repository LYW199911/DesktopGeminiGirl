"""陪看 without a window: prices, limits, what may be seen and heard, when the user speaks (no microphone, no network)."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import live_watch as lw

try:
    import numpy as np
except ImportError:
    np = None
try:
    import mss  # noqa: F401
    from PIL import Image
except ImportError:
    Image = None

KEY = "AIza" + "x" * 35
GEMINI = {"api_provider": "gemini", "api_key": KEY, "live_watch_enabled": True}


class Rules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "live_watch.json")

    def test_who_can_use_it(self):
        self.assertEqual(lw.provider_problem(GEMINI), "")
        self.assertEqual(lw.provider_problem({**GEMINI, "api_provider": ""}), "")
        for route in ("vertex", "antigravity", "openai_compatible", "openrouter"):
            self.assertEqual(lw.provider_problem({**GEMINI, "api_provider": route}), lw.NOT_GEMINI)
        self.assertEqual(lw.provider_problem({"api_provider": "", "api_key": "sk-abc"}), lw.NOT_GEMINI)
        for key in ("", "   ", None):
            self.assertEqual(lw.provider_problem({"api_provider": "gemini", "api_key": key}), lw.NO_KEY)

    def test_off_until_switched_on(self):
        import config_manager
        self.assertFalse(config_manager.DEFAULT_CONFIG["live_watch_enabled"])
        book = lw.DayBook(self.path)
        self.assertEqual(lw.blocked_reasons({**GEMINI, "live_watch_enabled": False}, book), [lw.NOT_ENABLED])
        self.assertEqual(lw.blocked_reasons(GEMINI, book), [])
        self.assertEqual(lw.blocked_reasons({"api_provider": "vertex"}, book)[0], lw.NOT_GEMINI)

    def test_cost_of_an_answer(self):
        usage = {"promptTokenCount": 10000, "cachedContentTokenCount": 5000, "responseTokenCount": 200, "thoughtsTokenCount": 10,
                 "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 1000}, {"modality": "AUDIO", "tokenCount": 4000},
                                         {"modality": "VIDEO", "tokenCount": 5000}],
                 "cacheTokensDetails": [{"modality": "AUDIO", "tokenCount": 2000}, {"modality": "VIDEO", "tokenCount": 3000}],
                 "responseTokensDetails": [{"modality": "AUDIO", "tokenCount": 160}, {"modality": "TEXT", "tokenCount": 40}]}
        usd, tokens_in, tokens_out = lw.cost(usage)
        want = 1000 * .75 + 2000 * 3 + 2000 * .15 + 2000 * 1 + 3000 * .05 + 160 * 12 + 40 * 4.5 + 10 * 4.5
        self.assertAlmostEqual(usd, want / 1e6)
        self.assertEqual((tokens_in, tokens_out), (10000, 210))
        self.assertAlmostEqual(lw.cost({"promptTokenCount": 100, "responseTokenCount": 10})[0], (100 * 3 + 10 * 12) / 1e6)   # the dearest
        self.assertEqual(lw.cost({}), (0.0, 0, 0))

    def test_estimate(self):
        low, high = lw.estimate({})
        self.assertTrue(0.3 < low < high < 5, (low, high))
        self.assertGreater(lw.estimate({"live_watch_talk_seconds": 25})[1], high)
        self.assertLess(lw.estimate({"live_watch_talk_seconds": 0})[1], high)

    def test_limits_hold_with_any_config(self):
        for bad in ("viel", None, float("inf"), -5, 1e9):
            cfg = {"live_watch_session_minutes": bad, "live_watch_daily_minutes": bad, "live_watch_away_minutes": bad}
            limits = lw.Limits(cfg)
            self.assertLessEqual(limits.session, 180 * 60, bad)
            self.assertLessEqual(limits.day, 720 * 60, bad)
            self.assertGreaterEqual(min(limits.session, limits.day, limits.away), 60, bad)
        limits = lw.Limits({"live_watch_session_minutes": 20, "live_watch_daily_minutes": 60})
        self.assertEqual(limits.reached(100, 100), "")
        self.assertIn("这次", limits.reached(1200, 1200))
        self.assertIn("今天", limits.reached(100, 3600))
        self.assertEqual(limits.left(600, 3500), 100)

    def test_the_day_is_remembered(self):
        book = lw.DayBook(self.path)
        book.add(seconds=90, usd=0.25)
        book.save()
        again = lw.DayBook(self.path)
        self.assertEqual((again.seconds, again.usd), (90, 0.25))
        with mock.patch.object(lw.DayBook, "_today", return_value="2099-01-01"):
            self.assertEqual(again.seconds, 0)                  # past midnight, while it is running
            self.assertEqual(lw.DayBook(self.path).seconds, 0)
        for broken in ("", "[]", '{"date": 3}', '{"date": "%s", "seconds": "x"}' % lw.DayBook._today()):
            with open(self.path, "w", encoding="utf-8") as f:
                f.write(broken)
            self.assertEqual(lw.DayBook(self.path).seconds, 0)

    def test_two_threads_save_the_day(self):
        import io
        import threading
        from contextlib import redirect_stdout
        book, out = lw.DayBook(self.path), io.StringIO()

        def work():
            for _ in range(25):
                book.add(seconds=1)
                book.save()
        with redirect_stdout(out):
            threads = [threading.Thread(target=work) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual((out.getvalue(), lw.DayBook(self.path).seconds), ("", 100))

    def test_what_she_is_told(self):
        text = lw.instruction({"pet_name": "小G", "persona_style": "软萌治愈猫娘", "catchphrases": ["喵~"], "custom_system_prompt": "叫我老大"}, "喜欢足球")
        for part in ("小G", "软萌治愈猫娘", "喵~", "叫我老大", "喜欢足球", lw.SPEAKING, "[轮到你]", "[主人打字]"):
            self.assertIn(part, text)
        self.assertIn("元气毒舌", lw.instruction({"persona_style": "没有这个"}))
        usual = lw.instruction({})
        self.assertNotIn("你和", usual)
        text = lw.instruction({"relationship": "friend", "user_address": "阿明", "custom_system_prompt": "把主人当老大"})
        self.assertIn("住在阿明电脑桌面上", text)
        for kept in (lw.SPEAKING, lw.TYPED, "把主人当老大"):     # what is sent and what the user wrote stays
            self.assertIn(kept, text)
        self.assertTrue(lw.typed("  你 \n好 ").endswith("你 好"))
        self.assertNotIn("（", lw.your_turn(""))
        self.assertLess(len(lw.your_turn("长" * 500)), 120)

    def test_model_and_prices_belong_together(self):
        import config_manager
        self.assertEqual(config_manager.DEFAULT_CONFIG["live_watch_model"], lw.MODEL)
        self.assertIn(lw.MODEL, lw.PRICE_PAGE)


class FakeGuard:
    def __init__(self, *views):
        self.views = list(views)

    def look(self):
        return self.views.pop(0) if len(self.views) > 1 else self.views[0]


@unittest.skipIf(Image is None, "needs Pillow and mss")
class Seeing(unittest.TestCase):
    RECT = {"left": 0, "top": 0, "width": 800, "height": 600}

    def setUp(self):
        from perception import live_eyes
        self.le = live_eyes
        self.clear = live_eyes.View(live_eyes.CLEAR, 7, "电影", self.RECT)
        self.private = live_eyes.View(live_eyes.PRIVATE)
        self.now, self.frames, self.sound, self.states, self.grabs, self.shade = 100.0, [], [], [], 0, 0

    def eyes(self, *views, every=5):
        def grab(rect):
            self.grabs += 1
            self.shade = (self.shade + 60) % 250
            return Image.new("RGB", (rect["width"], rect["height"]), (self.shade,) * 3)
        self.guard = FakeGuard(*views)
        return self.le.Eyes(self.guard, lambda j, t: self.frames.append((j, t)), self.states.append, self.sound.append,
                            every=every, grab_picture=grab, clock=lambda: self.now)

    def run_for(self, eyes, seconds):
        for _ in range(round(seconds / 0.2)):
            eyes.step()
            self.now += 0.2

    def test_pictures_of_a_normal_window(self):
        e = self.eyes(self.clear)
        self.run_for(e, 11)
        self.assertEqual(len(self.frames), 3)
        self.assertEqual(self.frames[0][1], "电影")
        self.assertTrue(self.frames[0][0].startswith(b"\xff\xd8"))
        self.assertEqual(self.states, [self.le.CLEAR])

    def test_never_a_private_window(self):
        e = self.eyes(self.private)
        e.hear(b"x")
        self.run_for(e, 20)
        self.assertEqual((self.grabs, self.frames, self.sound), (0, [], []))

    def test_private_while_the_picture_is_taken(self):
        e = self.eyes(self.clear, self.private, self.private)
        self.run_for(e, 3)
        self.assertEqual((self.grabs, self.frames), (1, []))

    def test_private_just_after_the_picture(self):
        """The title of a browser may change a moment after its page."""
        e = self.eyes(self.clear, self.clear, self.clear, self.private)
        self.run_for(e, 3)
        self.assertEqual((self.grabs, self.frames), (1, []))

    def test_another_window_came_to_the_front(self):
        other = self.le.View(self.le.CLEAR, 8, "别的", self.RECT)
        e = self.eyes(self.clear, other)
        self.run_for(e, 3)
        self.assertEqual([t for _, t in self.frames], ["别的"])       # not the picture that was taken in between

    def test_sound_waits_and_is_dropped_with_a_private_window(self):
        e = self.eyes(self.clear)
        e.hear(b"before the first look")
        self.run_for(e, 0.2)
        e.hear(b"early")
        self.run_for(e, 0.6)
        self.assertEqual(self.sound, [])                        # not yet: something private may come up
        self.run_for(e, 1)
        self.assertEqual(self.sound, [b"early"])
        e.hear(b"dropped")
        self.guard.views = [self.private]
        self.run_for(e, 0.4)
        e.hear(b"inside")
        self.guard.views = [self.clear]                         # what came in before this look still belongs to the private time
        self.run_for(e, 3)
        self.assertEqual(self.sound, [b"early"])
        e.hear(b"later")
        self.run_for(e, 1.4)
        self.assertEqual(self.sound, [b"early", b"later"])

    def test_no_picture_of_her_own_windows_but_the_film_goes_on(self):
        e = self.eyes(self.le.View(self.le.OWN))
        self.run_for(e, 0.2)
        e.hear(b"film")
        self.run_for(e, 3)
        self.assertEqual((self.frames, self.sound), ([], [b"film"]))

    def test_an_unchanged_picture_is_not_sent_again_and_again(self):
        e = self.eyes(self.clear, every=2)
        e._grab = lambda rect: Image.new("RGB", (400, 300), (90, 90, 90))
        self.run_for(e, 20)
        self.assertEqual(len(self.frames), 1)
        self.run_for(e, 10)
        self.assertEqual(len(self.frames), 2)
        e.look_now()
        self.run_for(e, 1)
        self.assertEqual(len(self.frames), 3)

    def test_large_pictures_are_made_smaller(self):
        jpeg = self.le.to_jpeg(Image.new("RGB", (3840, 2160)))
        import io
        self.assertEqual(max(Image.open(io.BytesIO(jpeg)).size), self.le.MAX_EDGE)

    def look(self, front, behind=None, above=(), own=False, blocklist=()):
        base = {"hwnd": 5, "title": "影片", "process": "player.exe", "rect": self.RECT, "is_self": False}
        front = {**base, **front}
        with mock.patch.object(self.le.window_tracker, "get_foreground_window_info", return_value=front), \
                mock.patch.object(self.le.window_tracker, "front_window_info", return_value={**base, **behind} if behind else front), \
                mock.patch.object(self.le, "windows_above", return_value=[{"process": "a.exe", "title": "b", **w} for w in above]), \
                mock.patch.object(self.le, "_inner_rect", side_effect=lambda h, r: r):
            return self.le.Guard(lambda: list(blocklist), lambda: own).look()

    def test_guard(self):
        le, me = self.le, {"is_self": True, "title": "桌宠", "process": "python.exe"}
        for want, args in (
                (le.CLEAR, ({},)),
                (le.PRIVATE, ({"title": "登录 - 某银行"},)),
                (le.PRIVATE, ({"process": "keepassxc.exe"},)),
                (le.PRIVATE, ({"process": "lockapp.exe", "title": "", "rect": None},)),
                (le.PRIVATE, ({"title": "config.json - Visual Studio Code"},)),
                (le.CLEAR, (me, {"title": "影片"})),                  # her own small window has the focus: the film behind it
                (le.PRIVATE, (me, {"title": "收件箱 - 邮件"})),
                (le.PRIVATE, ({}, None, [{"title": "KeePass", "process": "keepass.exe"}])),       # lies over the film
                (le.CLEAR, ({}, None, [{"title": "聊天"}])),
                (le.NOTHING, ({"rect": {"left": 0, "top": 0, "width": 90, "height": 40}},)),
                (le.NOTHING, ({"hwnd": 0, "title": "", "process": "", "rect": None},))):
            self.assertEqual(self.look(*args).state, want, args)
        self.assertEqual(self.look({}, own=True).state, le.OWN)
        self.assertEqual(self.look({"title": "登录"}, own=True).state, le.PRIVATE)
        self.assertEqual(self.look({"title": "周报 第三季度"}, blocklist=["周报"]).state, le.PRIVATE)

    def test_guard_in_doubt(self):
        with mock.patch.object(self.le.window_tracker, "get_foreground_window_info", side_effect=OSError("x")):
            self.assertEqual(self.le.Guard(lambda: []).look().state, self.le.UNKNOWN)
        e = self.eyes(self.le.View(self.le.UNKNOWN))
        e.hear(b"x")
        self.run_for(e, 3)
        self.assertEqual((self.frames, self.sound), ([], []))


@unittest.skipIf(np is None, "needs numpy")
class Listening(unittest.TestCase):
    def setUp(self):
        from perception import live_ears
        self.ears = live_ears
        self.rng = np.random.default_rng(3)

    def voice(self, seconds, pitch=140, loud=3000, seed=0):
        """Syllables with overtones and a moving pitch."""
        rate = self.ears.RATE
        t = np.arange(int(seconds * rate)) / rate
        phase = 2 * np.pi * np.cumsum(pitch * (1 + 0.1 * np.sin(4.4 * t + seed))) / rate
        beat = np.clip(np.sin(22 * t + seed), 0, 1) ** 0.5
        return loud * beat * sum(np.sin(k * phase) / k for k in range(1, 12)) / 1.2

    def noise(self, seconds, loud):
        return self.rng.normal(0, loud, int(seconds * self.ears.RATE))

    def blocks(self, x):
        n = self.ears.BLOCK
        x = np.clip(x, -32000, 32000).astype("<i2")
        return [x[i:i + n].tobytes() for i in range(0, len(x) - n + 1, n)]

    def hear(self, microphone, speakers=None):
        detector, out = self.ears.TalkDetector(), []
        played = [self.ears.level(b) for b in self.blocks(speakers)] if speakers is not None else None
        for i, b in enumerate(self.blocks(microphone)):
            what = detector.feed(b, played[i] if played else 0.0)
            if what in ("start", "end"):
                out.append((what, round(i * self.ears.BLOCK_SECONDS, 1)))
        return out

    def at(self, x, seconds, part):
        start = int(seconds * self.ears.RATE)
        x[start:start + len(part)] += part
        return x

    def test_a_soft_voice_with_headphones_on(self):
        x = np.concatenate((self.noise(4, 25), self.voice(2, loud=250), self.noise(2, 25))).astype(np.float32)
        d, film = self.ears.TalkDetector(), 2500.0              # the film never stops, the microphone does not hear it
        said = [w for b in self.blocks(x) if (w := d.feed(b, film)) in ("start", "end")]
        self.assertEqual(said, ["start", "end"])

    def test_soft_becomes_louder(self):
        up = self.ears.Louder()
        soft, loud = (np.full(512, v, "<i2").tobytes() for v in (500, 6000))
        self.assertAlmostEqual(self.ears.level(up(soft)), 3000, delta=20)
        self.assertEqual(up(loud), loud)
        self.assertEqual(self.ears.level(self.ears.Louder()(np.full(512, 10, "<i2").tobytes())), 80)

    def test_nobody_speaks(self):
        clicks = self.noise(8, 40)
        for k in range(35):
            self.at(clicks, 0.5 + k * 0.2, self.rng.normal(0, 4000, 160) * np.exp(-np.arange(160) / 40))
        for name, x in (("quiet", self.noise(8, 40)), ("fan", np.concatenate([self.noise(2, 40), self.noise(10, 600)])), ("typing", clicks)):
            self.assertEqual(self.hear(x), [], name)

    def test_the_user_speaks(self):
        (start, a), (end, b) = self.hear(self.at(self.noise(8, 40), 3, self.voice(2.5)))
        self.assertEqual((start, end), ("start", "end"))
        self.assertTrue(3 <= a <= 3.8 and 5.8 <= b <= 6.8, (a, b))

    def test_the_film_from_the_speakers_is_not_the_user(self):
        film = self.voice(16, 110, 4000, 1) + self.voice(16, 220, 2500, 2) + self.noise(16, 300)
        room = np.zeros(4000)
        room[[960, 1260, 1860, 2960]] = 1, .5, .3, .2
        heard = np.convolve(film, room)[:len(film)]
        for loud in (0.0, 0.05, 0.3, 0.8):
            self.assertEqual(self.hear(loud * heard + self.noise(16, 40), film), [], loud)
        for loud, user in ((0.0, 3000), (0.05, 3000), (0.3, 7000)):
            got = self.hear(self.at(loud * heard + self.noise(16, 40), 10, self.voice(3, 180, user, 5)), film)
            self.assertEqual([w for w, _ in got], ["start", "end"], loud)
            self.assertTrue(10 <= got[0][1] <= 11.2, got)

    def ears_with_log(self, **kw):
        log = []
        e = self.ears.Ears(lambda: log.append("start"), log.append, lambda: log.append("end"), **kw)
        return e, log

    def test_only_what_the_user_says_leaves(self):
        e, log = self.ears_with_log()
        for b in self.blocks(self.noise(2, 40)):
            e.feed(b)
        self.assertEqual(log, [])
        for b in self.blocks(np.concatenate([self.voice(1.5), self.noise(1.5, 40)])):
            e.feed(b)
        self.assertEqual((log[0], log[-1], log.count("start"), log.count("end")), ("start", "end", 1, 1))
        self.assertGreater(len(log), 40)                        # with the moment before he was noticed

    def test_no_listening_beside_a_private_window(self):
        e, log = self.ears_with_log()
        e.allowed = False
        for b in self.blocks(self.voice(3)):
            e.feed(b)
        self.assertEqual(log, [])
        e.allowed = True
        for b in self.blocks(self.voice(1.5)):
            e.feed(b)
        self.assertEqual(log[0], "start")
        e.allowed = False
        e.feed(self.blocks(self.voice(1))[0])
        self.assertEqual(log[-1], "end")

    def test_with_the_key(self):
        e, log = self.ears_with_log(auto=False)
        with mock.patch.object(e, "_open", return_value=True) as opened, mock.patch.object(e, "_close") as closed:
            self.assertTrue(e.start())
            opened.assert_not_called()                          # the microphone stays closed until then
            e.feed(b"\0\0" * 512)
            self.assertTrue(e.key_down())
            e.feed(b"\1\0" * 512)
            self.assertTrue(e.talking)
            e.key_up()
            e.key_up()
            closed.assert_called_once()
        self.assertEqual(log, ["start", b"\1\0" * 512, "end"])

    def test_no_microphone(self):
        e, log = self.ears_with_log()
        with mock.patch.dict(sys.modules, {"sounddevice": None}):
            self.assertFalse(e.start())
            self.assertFalse(e.key_down())
        self.assertEqual(log, [])


class Speaking(unittest.TestCase):
    def voice(self):
        from tts.live_voice import LiveVoice
        v = LiveVoice()
        v._stream = object()                                    # as if a device were open
        self.addCleanup(setattr, v, "_stream", None)
        return v

    def test_waits_for_a_little_sound_first(self):
        from tts.live_voice import FIRST
        v = self.voice()
        v.feed(b"\1\1" * 100)
        self.assertEqual(v.take(20), b"\0" * 20)
        v.finish()                                              # a very short answer
        self.assertEqual(v.take(20), b"\1" * 20)
        v.flush()
        v.feed(b"\2\2" * (FIRST // 2))
        self.assertEqual(v.take(10), b"\2" * 10)

    def test_flush_and_order(self):
        v = self.voice()
        v.feed(b"\1\1" * 3)
        v.feed(b"\2\2" * 3)
        v.finish()
        self.assertEqual(v.take(8), b"\1" * 6 + b"\2" * 2)
        self.assertTrue(v.playing)
        v.flush()
        self.assertFalse(v.playing)
        self.assertEqual(v.take(4), b"\0" * 4)

    def test_no_device(self):
        from tts.live_voice import LiveVoice
        v = LiveVoice()
        with mock.patch.dict(sys.modules, {"sounddevice": None}):
            self.assertFalse(v.start())
        self.assertTrue(v.error)
        v.feed(b"\1\1")
        self.assertFalse(v.playing)


class SystemSound(unittest.TestCase):
    def test_other_systems_say_so(self):
        from perception import system_audio
        with mock.patch.object(system_audio, "IS_WIN", False):
            s = system_audio.SystemAudio(lambda pcm: None)
            self.assertFalse(s.start())
            self.assertIn("Windows", s.error)
            s.stop()

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_falls_back_to_the_whole_output(self):
        from perception import system_audio as sa
        with mock.patch.object(sa, "_client_without_self", side_effect=OSError("old Windows")), \
                mock.patch.object(sa, "_client_of_device", return_value=None), mock.patch.object(sa, "_open", return_value="capture"):
            s = sa.SystemAudio(lambda pcm: None)
            self.assertEqual(s._connect(), (None, "capture"))
            self.assertFalse(s.excludes_self)

    @unittest.skipUnless(sys.platform == "win32", "Windows only")
    def test_silence_goes_on_when_nothing_is_played(self):
        from perception import system_audio as sa
        got = []
        with mock.patch.object(sa.SystemAudio, "_connect", return_value=(None, None)), mock.patch.object(sa, "_read", return_value=b""), \
                mock.patch.object(sa, "_call"):
            s = sa.SystemAudio(got.append)
            self.assertTrue(s.start())
            import time
            time.sleep(0.5)
            s.stop()
        self.assertTrue(5 <= len(got) <= 14, len(got))
        self.assertEqual(set(map(len, got)), {sa.CHUNK_BYTES})


if __name__ == "__main__":
    unittest.main()
