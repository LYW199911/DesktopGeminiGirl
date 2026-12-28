"""The user comes first: what she says and thinks when the user speaks or writes in between."""
import os
import sys
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import main
except ImportError:
    main = None

INFO = {"scene": "work", "title": "t", "process": "p.exe", "is_self": False}


@unittest.skipIf(main is None, "needs PyQt6")
class First(unittest.TestCase):
    def setUp(self):
        self.C = C = main.DesktopPetController
        c = self.c = types.SimpleNamespace(
            logger=mock.Mock(), _analyze_watchdog=mock.Mock(), rate_limiter=mock.Mock(adaptive=False), pet=mock.Mock(), activity=mock.Mock(blocklist=lambda: []),
            speaker=mock.Mock(spec=["clear_queue", "stop", "speak_async", "enabled"]), second_pet=mock.Mock(**{"takes_reply.return_value": False}),
            click_consent=mock.Mock(), desktop_actor=mock.Mock(stopped=False), config_mgr=types.SimpleNamespace(get=lambda k, d=None: d),
            live=mock.Mock(running=False), _last_line=("", 0.0), _want=None, _opened_turn=0, _is_analyzing=False, _unanswered="", _reviewing=0,
            _analyze_seq=0, _pending_focus_ctx=("work", "t", "p"), _idle_thinking=True, _is_sleeping=False, _voice_recording=False, _voice_transcribing=False,
            REPLY_TO_SECONDS=C.REPLY_TO_SECONDS, QUICK_REPLY_MS=C.QUICK_REPLY_MS, MORE_MS=C.MORE_MS)
        c._set_pet_thinking, c._apply_intent, c._keep_out_of_pictures = mock.Mock(), mock.Mock(), mock.Mock()
        c._dispatch_dev_tags, c._sprite_on, c._reply_needs_screen = (lambda t: (t, False)), (lambda: False), (lambda *a: False)
        c._danmu_said_yes = c._answered_about_code = lambda t: False
        c._wants_code_review = lambda t, i: False
        for name in ("_stop_thinking", "make_way_for_user", "_on_answer", "_on_critique_ready", "handle_user_reply", "_start_critique_task"):
            setattr(c, name, getattr(C, name).__get__(c))
        c.queue = []                                # what the threads have sent to the window's thread
        c.answer_ready = types.SimpleNamespace(emit=lambda *a: c.queue.append(a))
        c.critique_ready = types.SimpleNamespace(emit=lambda t: c._on_critique_ready(t))
        self.asked, self.wanted, self.threads = [], [], []

        def answer(*a, wanted=None, **k):
            self.asked.append(a[3])
            self.wanted.append(wanted)
            return "[happy] 回答：" + a[3].replace("\n", "＋")
        c.engine = types.SimpleNamespace(timeout=30, may_click=lambda: False, at_home=lambda: False, generate_interactive_reply=answer,
                                         generate_critique=lambda *a, wanted=None, **k: self.wanted.append(wanted) or "[happy] 我自己看到的")
        for p in (mock.patch.object(main.threading, "Thread", lambda target, daemon=None: types.SimpleNamespace(start=lambda: self.threads.append(target))),
                  mock.patch.object(main, "front_window_info", lambda: dict(INFO)), mock.patch.object(main, "capture_screen_jpeg", lambda **k: None)):
            p.start()
            self.addCleanup(p.stop)

    def work(self):
        """The oldest request is done."""
        self.threads.pop(0)()

    def deliver(self):
        while self.c.queue:
            self.c._on_answer(*self.c.queue.pop(0))

    @property
    def shown(self):
        return [x.args[0] for x in self.c.pet.show_critique.call_args_list]

    def look(self, **k):
        self.c._start_critique_task("work", "t", "p.exe", force=True, **k)

    def test_her_own_look_gives_way(self):
        for sent in (False, True):                  # also when her words are already on their way to the window
            for auto in (True, False):
                self.look(auto=auto)
                if sent:
                    self.work()
                self.assertTrue(self.c.make_way_for_user())
                self.assertFalse(self.c._is_analyzing)
                if not sent:
                    self.work()
                self.deliver()
                self.assertEqual(self.shown, [])
                self.assertFalse(self.wanted[-1]())         # so it is not remembered as said either
        self.assertEqual((self.c._pending_focus_ctx, self.c._idle_thinking), (None, False))

    def test_a_look_nobody_disturbs(self):
        self.look(auto=True)
        self.assertTrue(self.c._is_analyzing)
        self.work()
        self.assertTrue(self.c._is_analyzing)               # until she says it
        self.deliver()
        self.assertEqual((self.shown, self.c._is_analyzing), (["我自己看到的"], False))

    def test_every_voice_stops(self):
        self.c.make_way_for_user()
        self.c.speaker.clear_queue.assert_called_once()
        self.c.speaker.stop.assert_called_once()
        self.c.pet.stop_speaking.assert_called_once()
        self.c.second_pet.hush.assert_called_once()
        self.c.speaker = mock.Mock(spec=["cut_off", "clear_queue", "stop"])
        self.c.make_way_for_user()
        self.c.speaker.cut_off.assert_called_once()
        self.c.speaker.stop.assert_not_called()

    def test_written_words_stop_them_before_the_answer(self):
        self.c.handle_user_reply("你好")
        self.c.speaker.clear_queue.assert_called_once()
        self.c.speaker.speak_async.assert_not_called()
        self.work()
        self.deliver()
        self.c.speaker.speak_async.assert_called_once_with("回答：你好")
        self.c.speaker.clear_queue.assert_called_once()      # not the new one

    def test_an_answer_the_user_waits_for_still_comes(self):
        self.c.handle_user_reply("今天几号")
        self.assertTrue(self.c.make_way_for_user())
        self.c._voice_recording = True
        self.work()
        self.deliver()
        self.assertEqual(self.shown, ["回答：今天几号"])
        self.c.speaker.speak_async.assert_not_called()       # not into the microphone

    def test_a_second_message_is_answered_with_the_first(self):
        for sent in (False, True):
            self.asked.clear()
            self.c.pet.show_critique.reset_mock()
            self.c.handle_user_reply("今天几号")
            if sent:
                self.work()
            self.c.handle_user_reply("还有，星期几")
            while self.threads:
                self.work()
            self.deliver()
            self.assertEqual(self.asked, ["今天几号", "今天几号\n还有，星期几"])
            self.assertEqual(self.shown, ["回答：今天几号＋还有，星期几"])
            self.assertEqual((self.wanted[-2](), self.wanted[-1]()), (False, True))
            self.c.handle_user_reply("好的")
            self.work()
            self.assertEqual(self.asked[-1], "好的")
            self.deliver()

    def test_the_web_gets_both(self):
        self.c.web = mock.Mock(**{"opens.return_value": False, "takes.return_value": False})
        self.c.handle_user_reply("帮我想个晚饭")
        self.c.web.takes.return_value = True
        self.c.handle_user_reply("搜一下附近的")
        self.assertEqual(self.c.web.takes.call_args.args[0::3], ("搜一下附近的", "帮我想个晚饭"))
        self.c.web.takes.return_value = False
        self.c.handle_user_reply("算了")
        self.threads[-1]()
        self.assertEqual(self.asked, ["帮我想个晚饭\n搜一下附近的\n算了"])

    def test_a_look_at_the_code_is_put_off_and_she_says_so(self):
        self.c._wants_code_review = lambda t, i: "代码" in t
        self.c._review_code = lambda comment, info, seq: setattr(self.c, "_reviewing", seq)
        self.c.handle_user_reply("锐评我的代码")
        self.assertTrue(self.c.make_way_for_user())
        self.assertTrue(self.c._is_analyzing)
        self.c.handle_user_reply("今天几号")
        self.work()
        self.assertEqual(self.asked, ["今天几号"])
        self.assertIn("代码先放一放", self.shown[0])

    def test_a_line_in_between_does_not_end_her_thinking(self):
        self.c.handle_user_reply("今天几号")
        self.c._analyze_watchdog.stop.reset_mock()
        self.c._on_critique_ready("[happy] 到点啦")
        self.c._analyze_watchdog.stop.assert_not_called()
        self.assertTrue(self.c._is_analyzing)

    def test_watching_along_is_as_before(self):
        self.c.live.running = True
        self.assertTrue(self.c.make_way_for_user())
        self.c.handle_user_reply("你好")
        self.c.live.say.assert_called_once_with("你好")
        self.c.speaker.stop.assert_not_called()
        self.c.second_pet.hush.assert_not_called()

    def test_ideas_of_her_own_that_come_later(self):
        c = self.c
        c.engine.context_memory = mock.Mock()
        c.make_way_for_user()
        self.C._on_idle_thought_ready(c, "[happy] 我想说话")
        self.assertEqual(self.shown, [])
        c._idle_thinking = True
        self.C._on_idle_thought_ready(c, "[happy] 我想说话")
        self.assertEqual(self.shown, ["我想说话"])
        self.c._start_critique_task = mock.Mock()
        self.C._on_focus_arrived(c, {"left": 0})             # on her way to look when the user spoke
        c._start_critique_task.assert_not_called()


if __name__ == "__main__":
    unittest.main()
