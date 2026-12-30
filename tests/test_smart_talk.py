"""Varied lines (brain/speech_style.py), and commenting less while nothing is new (rate_limiter)."""
import sys
import time
import types
import unittest
from unittest import mock

from brain import speech_style as ss
from brain.prompts import build_interactive_prompt, build_scene_prompt, get_system_prompt
from brain.rate_limiter import CritiqueRateLimiter


def hist(*texts, ago=60):
    now = time.time()
    return [{"text": t if t.startswith("主人: ") else f"哈Gemi: {t}", "time": now - ago} for t in texts]


class Openers(unittest.TestCase):
    def test_opener_of(self):
        for text, want in (("[curious] 盯——居然在看这个喵", "盯"), ("哼~才不是呢", "哼"), ("哼哼，被我说中了", "哼"),
                           ("哇啊！金币没了", "哇啊"), ("居然是空门大礼包！", ""), ("AI又在画画喵", ""), ("", "")):
            self.assertEqual(ss.opener_of(text), want, text)

    def test_repeated_opener_dropped(self):
        recent = ["盯——又在看足球喵", "金币全没了喵"]
        self.assertEqual(ss.drop_repeated_opener("[curious] 盯——居然又打开了同一个视频喵", recent),
                         "[curious] 居然又打开了同一个视频喵")
        same = "[curious] 哼~居然又打开了同一个视频喵"
        self.assertEqual(ss.drop_repeated_opener(same, recent), same)
        self.assertEqual(ss.drop_repeated_opener("盯——哼~才没有一直看着你喵", ["盯——看足球喵", "哼~又输了喵"]), "才没有一直看着你喵")
        self.assertEqual(ss.drop_repeated_opener("盯——", recent), "盯——")
        self.assertEqual(ss.drop_repeated_opener("盯——好喵[INTENT: do=wave]", recent), "盯——好喵[INTENT: do=wave]")
        tagged = ss.drop_repeated_opener("[curious] 盯——这一行缩进错了，快看看喵 [INTENT: look=1,2; do=point]", recent)
        self.assertTrue(tagged.endswith("[INTENT: look=1,2; do=point]"))
        self.assertTrue(tagged.startswith("[curious] 这一行"))

    def test_opener_may_come_back(self):
        recent = ["盯——第一句话喵", "一句普通的话", "两句普通的话", "三句普通的话", "四句普通的话"]
        text = "盯——又打开了一个新的视频喵"
        self.assertEqual(ss.drop_repeated_opener(text, recent), text)

    def test_pet_lines(self):
        h = hist("旧的话", ago=3600) + hist("一", "主人: 你好", "二")
        self.assertEqual(ss.pet_lines(h), ["一", "二"])

    def test_hint(self):
        hint = ss.style_hint(["盯——看足球喵", "哼~又输了喵"], already_shown=["哈Gemi: 哼~又输了喵"])
        self.assertIn("盯、哼", hint)
        self.assertIn("看足球", hint)
        self.assertEqual(hint.count("又输了"), 0)           # already in the prompt's own history
        self.assertEqual(ss.style_hint([]), "")

    def test_prompts(self):
        self.assertNotIn("盯——", get_system_prompt(catchphrases=["喵~"]))
        for scene in ("video", "game", "work", "general"):
            self.assertIn("XX提示XX", build_scene_prompt(scene, "t", "p", extra="XX提示XX"))
        self.assertIn("XX提示XX", build_interactive_prompt("work", "t", "p", "你好", extra="XX提示XX"))


class Taught(unittest.TestCase):
    """Words the user asked her to say often may come back, but not in every line."""

    def test_taught_words(self):
        keep = "经常说冲鸭 少说教"
        self.assertNotIn("冲鸭”，这句", ss.style_hint(["今天也冲鸭", "天气真好"], keep=keep))
        self.assertIn("“冲鸭”，这句先不要说", ss.style_hint(["今天也冲鸭", "冲鸭冲鸭"], keep=keep))
        line = "[confident] 冲鸭！今天也要把这个报错全部修完喵"
        self.assertNotEqual(ss.drop_repeated_opener(line, ["冲鸭！快点起床吃饭喵"]), line)
        self.assertEqual(ss.drop_repeated_opener(line, ["冲鸭！快点起床吃饭喵"], keep), line)


class Silence(unittest.TestCase):
    def test_split(self):
        self.assertEqual(ss.split_silent("[SILENT]"), (True, ""))
        self.assertEqual(ss.split_silent("[curious] [silent] [INTENT: do=read]"), (True, "[INTENT: do=read]"))
        self.assertEqual(ss.split_silent("【SILENT】"), (True, ""))
        self.assertEqual(ss.split_silent("[curious] 看这里喵"), (False, "[curious] 看这里喵"))
        self.assertEqual(ss.split_silent("[SILENT] 其实有话要说喵"), (False, "其实有话要说喵"))


class Limiter(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        self.lim = CritiqueRateLimiter(60, clock=lambda: self.now)

    def gaps(self, scene, title, proc, seconds):
        out, last = [], None
        end = self.now + seconds
        while self.now < end:
            t = title() if callable(title) else title
            if self.lim.should_trigger_auto(scene, t, proc):
                if last is not None:
                    out.append(round(self.now - last))
                last = self.now
                self.lim.record_critique(scene, t, proc)
            self.now += 2.5
        return out

    def test_slows_down_on_the_same_thing(self):
        self.assertEqual(self.gaps("work", "a.py - proj - Visual Studio Code", "code.exe", 1300), [120, 180, 240, 300, 300])

    def test_video_and_phone_games_stay_lively(self):
        self.assertEqual(self.gaps("video", "足球_哔哩哔哩_bilibili - Google Chrome", "chrome.exe", 500), [75, 90, 120, 120])
        self.now += 5000
        self.assertEqual(self.gaps("general", "MuMu安卓设备", "mumunxdevice.exe", 300), [75, 90, 120])

    def test_changing_counters_are_the_same_thing(self):
        n = iter(range(100000))
        self.assertEqual(self.gaps("general", lambda: f"({next(n)}) 聊天 - Google Chrome", "chrome.exe", 400), [120, 180])

    def test_new_thing_gets_plain_cooldown(self):
        self.gaps("work", "a - proj - Visual Studio Code", "code.exe", 700)
        self.assertTrue(self.lim.should_trigger_auto("video", "新视频_哔哩哔哩_bilibili", "chrome.exe"))

    def test_switching_back_and_forth_is_not_new(self):
        n = 0
        for i in range(720):                                # 30 minutes, a different window every 2.5 s
            t = "Claude" if i % 2 else "Desktop Gemini Companion"
            if self.lim.should_trigger_auto("general", t, "x.exe"):
                self.lim.record_critique("general", t, "x.exe")
                n += 1
            self.now += 2.5
        self.assertLessEqual(n, 16)                         # was 30

    def test_user_reply_and_forget(self):
        self.gaps("work", "a - proj - Visual Studio Code", "code.exe", 1000)
        self.assertGreater(self.lim.wait_for("work", "a - proj - Visual Studio Code", "code.exe"), 60)
        self.lim.user_engaged()
        self.assertEqual(self.lim.wait_for("work", "a - proj - Visual Studio Code", "code.exe"), 60)
        self.lim.record_critique("work", "x", "")
        self.now += 1801
        self.assertEqual(self.lim.wait_for("work", "x", ""), 60)

    def test_off_behaves_as_before(self):
        self.lim.adaptive = False
        self.assertEqual(self.gaps("work", "x", "", 400), [90, 90, 90, 90])
        self.assertFalse(self.lim.may_stay_silent())

    def test_silence_is_limited(self):
        for _ in range(4):
            self.assertTrue(self.lim.may_stay_silent())
            self.lim.record_outcome(True)
        self.assertFalse(self.lim.may_stay_silent())
        self.lim.record_outcome(False)
        self.assertTrue(self.lim.may_stay_silent())


try:
    import PyQt6  # noqa: F401
    HAS_QT = True
except ImportError:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "needs PyQt6 (log_manager)")
class Engine(unittest.TestCase):
    """The real generate_* methods with a canned model answer; nothing is sent or saved."""
    def make(self, reply, history=(), custom=""):
        from brain.gemini_client import GeminiCritiqueEngine
        cfg = {"custom_system_prompt": custom, "ai_intent_enabled": False}
        eng = object.__new__(GeminiCritiqueEngine)
        eng.config_mgr = types.SimpleNamespace(get=lambda k, d=None: cfg.get(k, d), config=cfg)
        eng.logger = mock.Mock()
        eng.saved, eng.prompts = [], []
        eng.context_memory = types.SimpleNamespace(
            history=list(history), get_recent_context=lambda *a, **k: [], record_user_comment=lambda *a: None,
            record_critique=lambda scene, title, text, pet_name="": eng.saved.append(text))
        eng.user_profile = mock.Mock()
        eng.long_memory = mock.Mock(**{"nudge.return_value": ("", None), "reply_prompt.return_value": "",
                                       "take.side_effect": lambda text, persona=True: (text, [], []),
                                       "take_seen.side_effect": lambda text, *a: (text, []),
                                       "persona_prompt.return_value": "", "persona_words.return_value": ""})
        eng.user_profile.get_prompt_snippet.return_value = ""
        eng._append_dev_agent_prompt = lambda s, *a, **k: s
        eng._call_gemini_native = lambda sysp, userp, img, name: (eng.prompts.append(userp), reply)[1]
        p = mock.patch.multiple(GeminiCritiqueEngine, provider="gemini", api_key="test")
        p.start()
        self.addCleanup(p.stop)
        return eng

    def test_silent_is_not_remembered(self):
        eng = self.make("[SILENT]")
        self.assertEqual(eng.generate_critique("work", "t", "p", None, silence="allowed"), "[SILENT]")
        self.assertEqual(eng.saved, [])
        eng.user_profile.record_observation.assert_not_called()
        self.assertIn("[SILENT]", eng.prompts[0])

    def test_manual_call_never_offers_silence(self):
        eng = self.make("[curious] 有话说喵有话说喵")
        eng.generate_critique("work", "t", "p", None)
        self.assertNotIn("SILENT", eng.prompts[0])

    def test_opener_fixed_in_reply_and_memory(self):
        eng = self.make("[curious] 盯——又在改同一段代码了喵", hist("盯——今天也很努力喵"))
        self.assertEqual(eng.generate_critique("work", "t", "p", None), "[curious] 又在改同一段代码了喵")
        self.assertEqual(eng.saved, ["[curious] 又在改同一段代码了喵"])
        self.assertTrue(eng.generate_interactive_reply("work", "t", "p", "你好").startswith("[curious] 又在"))

    def test_custom_persona_keeps_its_opener(self):
        eng = self.make("盯——又在改同一段代码了喵", hist("盯——今天也很努力喵"), custom="每句话都用盯——开头")
        self.assertTrue(eng.generate_critique("work", "t", "p", None).startswith("盯——"))


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Controller(unittest.TestCase):
    """main.py's decisions, on a stand-in for the controller (no windows, no requests)."""
    def setUp(self):
        import main
        self.main = main
        self.C = main.DesktopPetController

    def make(self, reply="[curious] 新鲜事喵", **cfg):
        c = types.SimpleNamespace()
        c.config_mgr = types.SimpleNamespace(get=lambda k, d=None: cfg.get(k, d), move_modes=lambda: (False, False))
        c.activity = mock.Mock(enabled=lambda: False, blocklist=lambda: ["日记"])
        c.PRIVATE_AGAIN_SECONDS = self.C.PRIVATE_AGAIN_SECONDS
        c.click_consent = mock.Mock(pending=lambda: False)
        c._game_hwnd, c.speaker = 0, mock.Mock(enabled=False)
        c._is_sleeping = c._is_analyzing = c._voice_recording = c._voice_transcribing = False
        c.auto_mode, c.pet_mode, c.pet = True, "static", object()
        c.SCENE_SWITCHES, c.AWAY_SECONDS = self.C.SCENE_SWITCHES, self.C.AWAY_SECONDS
        c.rate_limiter = CritiqueRateLimiter(60)
        c.paused, c.said, c.tasks = [], [], []
        c._note_auto_pause = c.paused.append
        c.logger, c._analyze_watchdog = mock.Mock(), mock.Mock()
        c._set_pet_thinking = lambda on: None
        c._analyze_seq = 0
        c.critique_ready = types.SimpleNamespace(emit=c.said.append)
        c.answer_ready = types.SimpleNamespace(emit=lambda seq, text: seq == c._analyze_seq and (setattr(c, "_is_analyzing", False), c.said.append(text)))
        c.asked = []
        c.engine = types.SimpleNamespace(timeout=30, generate_critique=lambda *a, silence="never", **k:
                                         (c.asked.append(silence), reply)[1])
        c._start_critique_task = lambda *a, **k: c.tasks.append(k)
        return c

    def check(self, c, idle, scene="work"):
        info = {"scene": scene, "title": "t", "process": "p.exe", "rect": None, "is_self": False}
        with mock.patch.object(self.main, "get_foreground_window_info", lambda: info), \
                mock.patch.object(self.main, "last_input_idle_seconds", lambda: idle):
            self.C._check_desktop_state(c)

    def run_task(self, c, **kw):
        class Now:
            def __init__(self, target, daemon=None): self.start = target
        with mock.patch.object(self.main, "capture_screen_jpeg", lambda **k: None), \
                mock.patch.object(self.main.threading, "Thread", Now):
            self.C._start_critique_task(c, "work", "t", "p.exe", **kw)

    def test_away(self):
        c = self.make()
        self.check(c, 600)
        self.assertEqual(c.tasks, [])
        self.assertIn("离开", c.paused[-1])
        self.check(c, 600, scene="video")
        self.check(c, None)
        self.assertEqual(len(c.tasks), 2)
        self.assertTrue(all(k["auto"] for k in c.tasks))

    def test_no_picture_of_the_file_with_the_keys(self):
        c = self.make()
        info = {"scene": "general", "title": "config.json - Notepad", "process": "notepad.exe", "rect": None, "is_self": False}
        shots = []
        with mock.patch.object(self.main, "get_foreground_window_info", lambda: info), \
                mock.patch.object(self.main, "last_input_idle_seconds", lambda: 0), \
                mock.patch.object(self.main, "capture_screen_jpeg", lambda **k: shots.append(k)):
            self.C._check_desktop_state(c)
            self.assertIn("API Key", c.paused[-1])
            for auto in (True, False):
                self.C._start_critique_task(c, info["scene"], info["title"], info["process"], auto=auto)
        self.assertEqual((c.tasks, shots, c.asked, c._is_analyzing), ([], [], [], False))
        self.assertEqual(len(c.said), 1)            # only when the user asked does she say why

    def test_private_window_in_front(self):
        for title in ("登录 - 某网站 - Google Chrome", "我的日记 - Word"):
            c = self.make()
            info = {"scene": "general", "title": title, "process": "x.exe", "rect": None, "is_self": False}
            shots = []

            class Now:
                def __init__(self, target, daemon=None): self.start = target
            with mock.patch.object(self.main, "get_foreground_window_info", lambda: info), \
                    mock.patch.object(self.main, "last_input_idle_seconds", lambda: 0), \
                    mock.patch.object(self.main.threading, "Thread", Now), \
                    mock.patch.object(self.main, "capture_screen_jpeg", lambda **k: shots.append(k["allow"])):
                self.C._check_desktop_state(c)
                self.assertIn("隐私窗口", c.paused[-1])
                look = lambda auto=False: self.C._start_critique_task(c, "general", title, "x.exe", auto=auto)
                look(auto=True)
                self.assertEqual((c.tasks, shots, c.asked, c.said), ([], [], [], []))
                look()                                  # the user's hotkey: she asks back first
                self.assertEqual((shots, c.asked, len(c.said)), ([], [], 1))
                look()
                self.assertEqual((shots, len(c.asked)), ([("x.exe", title)], 1))
                look()                                  # and asks again the next time
                self.assertEqual(len(shots), 1)

    def test_silent_shows_nothing_but_releases_her(self):
        c = self.make("[SILENT] [INTENT: do=read]")
        self.run_task(c, auto=True)
        self.assertEqual(c.said, ["[INTENT: do=read]"])
        self.assertFalse(c._is_analyzing)
        self.assertEqual(c.rate_limiter.silent_runs, 1)
        for _ in range(4):
            self.run_task(c, auto=True)
        self.assertEqual(c.asked, ["allowed"] * 4 + ["over"])

    def test_manual_always_answers(self):
        c = self.make("")
        self.run_task(c, force=True)
        self.assertEqual(c.asked, ["never"])
        self.assertIn("没组织好语言", c.said[0])

    def test_switched_off(self):
        c = self.make()
        c.rate_limiter.adaptive = False
        self.check(c, 600)
        self.assertEqual(len(c.tasks), 1)
        self.run_task(c, auto=True)
        self.assertEqual(c.asked, ["never"])


if __name__ == "__main__":
    unittest.main()
