"""Full Control at its edges: agy that hangs, dies or talks nonsense, stops that come at a bad moment, windows that are
private, places that are not there. No real click, key, process of the user or microphone is touched."""
import io
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]
import numpy  # noqa: F401  (before sys.modules is patched: it can be loaded only once)
from PIL import Image
from PyQt6.QtWidgets import QApplication

import brain.acp_control as acp
import brain.full_control as fc
import brain.live_control as live
import main
from brain import pet_duo
from perception import smooth_input as si
from perception import uia_som

FAKE = os.path.join(ROOT, "tests", "fake_agy_acp.py")
WIN = {"hwnd": 1, "process": "chrome.exe", "title": "B站"}
REGION = {"left": 0, "top": 0, "width": 1000, "height": 800}


def jpg():
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), (40, 40, 40)).save(buf, format="JPEG")
    return buf.getvalue()


def wait(done, secs=6.0):
    until = time.monotonic() + secs
    while time.monotonic() < until:
        if done():
            return True
        time.sleep(0.02)
    return False


class Acp(unittest.TestCase):
    def setUp(self):
        self.said = []
        for name, value in (("get_foreground_window_info", dict(WIN)), ("last_capture_region", dict(REGION)),
                            ("capture_screen_jpeg", (jpg(), "")), ("extract_foreground_elements", []),
                            ("click_at", True), ("type_unicode", True), ("press_hotkey", True), ("list_open_windows", []),
                            ("try_focus_running_window", None)):
            p = mock.patch.object(acp, name, return_value=value)
            setattr(self, name, p.start())
            self.addCleanup(p.stop)
        p = mock.patch.object(si.HumanStopGuard, "check", lambda g: g.triggered)     # (not the user's own mouse and Esc)
        p.start()
        self.addCleanup(p.stop)

    def session(self, mode="fine"):
        ctl = acp.AcpControlSession(sys.executable, on_status=lambda m, r: self.said.append((m, r)))
        real = subprocess.Popen
        self.started = []

        def popen(cmd, **kw):
            if cmd[0] == sys.executable:
                cmd = [sys.executable, FAKE, mode]
                self.started.append(real(cmd, **kw))
                return self.started[-1]
            return real(cmd, **kw)
        p = mock.patch.object(acp.subprocess, "Popen", popen)
        p.start()
        self.addCleanup(p.stop)
        self.addCleanup(self.ended)
        self.addCleanup(ctl.close)
        return ctl

    def ended(self):
        self.assertTrue(wait(lambda: all(p.poll() is not None for p in self.started)), "agy is still running")

    def test_a_full_error_pipe_does_not_stop_it(self):
        ctl = self.session("noisy")
        ctl._run_turn_loop("做点什么", None)
        self.assertEqual(self.said[-1], ("ok s1", False))

    def test_odd_lines_and_other_sessions_are_passed_over(self):
        ctl = self.session("odd")
        for _ in range(2):
            ctl._run_turn_loop("做点什么", None)
            self.assertEqual(self.said[-1], ("ok s1", False))
        self.assertFalse(any("WRONG" in m for m, _ in self.said))

    def test_agys_own_tools_get_no_permission(self):
        ctl = self.session("asks")              # (its question has the id of our own request)
        ctl._run_turn_loop("做点什么", None)
        self.assertEqual(self.said[-1], ("N s1", False))

    def test_it_dies_and_comes_back(self):
        ctl = self.session("die")
        for n in (1, 2):
            t = time.monotonic()
            ctl._run_turn_loop("做点什么", None)
            self.assertLess(time.monotonic() - t, 8)
            self.assertFalse(self.said[-1][1])
            self.assertEqual(len(self.started), n)
            self.assertFalse(ctl.running or ctl._turn_lock.locked())

    def test_stop_while_it_hangs(self):
        ctl = self.session("hang")
        ctl.run_text("第一句")
        self.assertTrue(wait(lambda: ctl._pending and ctl._visual_turns))
        ctl.run_text("第二句")                   # waits for its turn
        time.sleep(0.1)
        t = time.monotonic()
        ctl.stop()
        self.assertLess(time.monotonic() - t, 0.2)
        self.assertTrue(wait(lambda: not ctl.running and not ctl._turn_lock.locked(), 3))
        time.sleep(0.2)
        self.assertFalse(ctl.running)           # the second one was stopped with it
        self.assertEqual(ctl._visual_turns, 1)
        self.assertEqual(self.said[-1], ("已手动停止", False))

    def test_a_timeout_starts_agy_afresh(self):
        ctl = self.session("hang")
        real = ctl._rpc
        with mock.patch.object(ctl, "_rpc", lambda m, p, timeout=45.0: real(m, p, 0.3 if m == "session/prompt" else timeout)):
            ctl._run_turn_loop("做点什么", None)
        self.assertFalse(self.said[-1][1])
        self.assertIsNone(ctl._proc)
        self.assertFalse(ctl._pending)

    def test_two_quick_ones_are_both_answered(self):
        ctl = self.session()
        ctl.run_voice_wav(b"RIFF1")
        ctl.run_voice_wav(b"RIFF2")
        self.assertTrue(wait(lambda: ctl._visual_turns == 2 and not ctl._turn_lock.locked()))
        self.assertEqual(len(self.started), 1)

    def test_eight_pictures_then_a_new_session(self):
        ctl = self.session()
        for _ in range(9):
            ctl._run_turn_loop("做点什么", None)
        self.assertEqual(self.said[-1], ("ok s2", False))
        self.assertEqual(ctl._visual_turns, 1)

    def test_closed_during_the_warm_up_nothing_is_left(self):
        ctl = self.session()
        ctl.start()
        ctl.close()
        self.assertTrue(wait(lambda: not ctl._warming))
        self.assertIsNone(ctl._proc)
        with self.assertRaises(RuntimeError):
            ctl._spawn_process()

    def batch(self, actions, **kw):
        ctl = self.session()
        return ctl, ctl._execute_batch({"actions": actions, **kw}, [], REGION, dict(WIN))

    def test_nothing_is_typed_when_the_place_was_not_found(self):
        for first in ({"action": "click", "som_id": 99}, {"action": "focus_window", "title_contains": "没有这个"},
                      {"action": "launch_app", "name": "x & calc"}, {"action": "open_url", "url": "file:///c:/x.exe"}):
            with self.subTest(first):
                ctl, (ok, _, _) = self.batch([first, {"action": "type_text", "text": "密语", "press_enter": True}])
                self.assertFalse(ok)
                self.assertTrue(ctl._missed)
        self.type_unicode.assert_not_called()

    def test_going_back_to_a_window_does_not_click(self):
        ctl = self.session()
        said = ('好的<skydive_plan>{"heard":"回到QQ的窗口","action_batch":{"actions":[{"action":"click","at":[500,990]}]}}</skydive_plan>')
        prompts = []

        def rpc(method, params, **kw):
            prompts.append(params["prompt"][0]["text"])
            ctl._active_chunks.append(said)
        self.list_open_windows.return_value = [(7, "qq", "QQ"), (8, "keepass", "x")]
        with mock.patch.object(ctl, "_rpc", rpc), mock.patch.object(ctl, "_ensure_session", return_value=True), \
                mock.patch("brain.full_control.list_open_windows", self.list_open_windows), \
                mock.patch.object(acp, "focus_window", return_value=True) as focus:
            ctl._run_turn_loop(None, b"wav")
            focus.assert_called_once_with(7)
            self.click_at.assert_not_called()
            self.assertIn("qq:QQ", prompts[0])
            self.assertNotIn("keepass", prompts[0])
            focus.return_value = False              # refused: the model's own way is tried
            ctl._run_turn_loop(None, b"wav")
            self.click_at.assert_called_once()

    def test_a_window_that_stays_behind_is_said_so(self):
        self.try_focus_running_window.return_value = (7, "QQ")
        with mock.patch.object(acp, "focus_window", return_value=False):
            ctl, (ok, _, _) = self.batch([{"action": "focus_window", "title_contains": "QQ"}, {"action": "type_text", "text": "a"}])
        self.assertFalse(ok)
        self.assertTrue(ctl._missed)
        self.type_unicode.assert_not_called()

    def test_each_step_looks_at_the_window_it_goes_to(self):
        self.get_foreground_window_info.return_value = {"process": "keepass.exe", "title": "x"}
        _, (ok, _, _) = self.batch([{"action": "click", "at": [500, 500]}, {"action": "type_text", "text": "a"}])
        self.assertFalse(ok)
        self.click_at.assert_called_once()
        self.type_unicode.assert_not_called()

    def test_private_windows_are_not_sent(self):
        ctl = self.session()
        with mock.patch.object(ctl, "_rpc") as rpc, mock.patch.object(ctl, "_ensure_session", return_value=True):
            self.get_foreground_window_info.return_value = {"hwnd": 1, "process": "keepass.exe", "title": "x"}
            ctl._run_turn_loop("看看", None)
            rpc.assert_not_called()
            self.get_foreground_window_info.return_value = {"hwnd": 1, "process": "chrome.exe", "title": "登录 - 某站"}
            ctl._run_turn_loop("看看", None)
            self.extract_foreground_elements.assert_not_called()
            self.capture_screen_jpeg.return_value = None
            rpc.reset_mock()
            ctl._run_turn_loop("看看", None)
            rpc.assert_not_called()
            self.assertFalse(self.said[-1][1])

    def test_the_area_is_that_of_this_picture(self):
        order = []
        self.capture_screen_jpeg.side_effect = lambda **kw: order.append("picture") or (jpg(), "")
        self.last_capture_region.side_effect = lambda: order.append("area") or dict(REGION)
        self.session()._run_turn_loop("做点什么", None)
        self.assertEqual(order, ["picture", "area"])

    def test_quick_local_commands_are_carried_out(self):
        ctl = self.session()
        ctl._run_turn_loop("全选", None)
        self.assertEqual(self.press_hotkey.call_args.args[0], ["ctrl", "a"])
        self.assertEqual(self.said[-1], ("全选", False))


class Names(unittest.TestCase):
    def test_only_plain_programs_and_web_pages(self):
        with mock.patch("os.startfile", create=True) as start, mock.patch.object(fc.sys, "platform", "win32"):
            for bad in ("", "x & del y", "shutdown /s", "cmd", "PowerShell.exe", "a|b", "..\\x", "run.bat", "http://x"):
                self.assertFalse(fc.launch_app(bad), bad)
            start.assert_not_called()
            with mock.patch.object(fc, "_front_door", return_value=""):
                self.assertTrue(fc.launch_app("chrome"))
            start.assert_called_once_with("chrome")
        with mock.patch.object(fc.webbrowser, "open") as browse:
            for bad in ("", "file:///c:/a", "ms-settings:", "javascript:1", "https://"):
                self.assertFalse(fc.open_web_page(bad), bad)
            browse.assert_not_called()
            self.assertTrue(fc.open_web_page("https://example.com"))

    @unittest.skipUnless(sys.platform == "win32", "Windows programs")
    def test_programs_of_the_store_start_by_their_front_door(self):
        """By its name alone Notepad started inside its package and missed a DLL."""
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, SystemRoot=os.path.join(d, "win"), LOCALAPPDATA=d), \
                mock.patch("os.startfile") as start, mock.patch.object(fc.subprocess, "Popen") as run:
            apps = os.path.join(d, "Microsoft", "WindowsApps")
            for where, name in ((os.path.join(d, "win", "System32"), "notepad.exe"), (apps, "notepad.exe"), (apps, "mspaint.exe"), (apps, "foo.exe")):
                os.makedirs(where, exist_ok=True)
                open(os.path.join(where, name), "w").close()
            for said, door in (("notepad", os.path.join(d, "win", "System32", "notepad.exe")), ("Notepad.exe", os.path.join(d, "win", "System32", "notepad.exe")),
                               ("mspaint", os.path.join(apps, "mspaint.exe")), ("foo", os.path.join(apps, "foo.exe"))):
                self.assertTrue(fc.launch_app(said))
                self.assertEqual(run.call_args.args[0], [door])
            start.assert_not_called()

    def test_the_regular_mode_never_clicks_the_middle_for_want_of_a_place(self):
        r = fc.FullControlRunner(mock.Mock())
        with mock.patch.object(fc, "click_at") as click:
            self.assertFalse(r._execute({"action": "click", "som_id": 5}, REGION, elements=[]))
            click.assert_not_called()

    @unittest.skipUnless(sys.platform == "win32", "Windows keys")
    def test_no_half_hotkeys(self):
        with mock.patch.object(si, "_user32") as u:
            self.assertFalse(si.press_hotkey(["ctrl", "不认识"]))
            u.SendInput.assert_not_called()
            self.assertTrue(si.press_hotkey(["shift", "end"]))
            arr = u.SendInput.call_args.args[1]
            self.assertEqual([a.union.ki.dwFlags for a in arr], [0, 1, 3, 2])


class Live(unittest.TestCase):
    def test_a_stop_by_the_user_holds_until_they_speak(self):
        said = []
        ctl = live.LiveControlSession("k", on_status=lambda m, r: said.append((m, r)))
        ctl._session = mock.Mock(is_open=True)
        calls = [{"id": "1", "name": "press_hotkey", "args": {}}, {"id": "2", "name": "press_hotkey", "args": {}}]

        def moved(call):
            ctl._guard.triggered, ctl._guard.reason = True, "mouse"
            return {"id": call["id"], "name": call["name"], "response": {"ok": False}}
        with mock.patch.object(ctl, "_execute_tool_call", side_effect=moved) as run:
            ctl._handle_tool_calls(calls)
            ctl._handle_tool_calls(calls)
            self.assertEqual(run.call_count, 1)
        self.assertEqual([len(c.args[0]) for c in ctl._session.send_tool_response.call_args_list], [2, 2])
        self.assertEqual(said, [("检测到鼠标移动，已停止", False)])
        with mock.patch.object(ctl, "_push_frame"):
            ctl.talk_start()
        self.assertFalse(ctl._halted or ctl._guard.triggered)
        ctl.stop()

    def test_odd_arguments_are_answered(self):
        ctl = live.LiveControlSession("k")
        ctl._session = mock.Mock(is_open=True)
        with mock.patch.object(live, "get_foreground_window_info", return_value=dict(WIN)), \
                mock.patch.object(live, "last_capture_region", return_value=dict(REGION)), \
                mock.patch.object(live, "click_at") as click, mock.patch.object(si.HumanStopGuard, "check", lambda g: g.triggered):
            ctl._handle_tool_calls([{"id": "1", "name": "click", "args": {"x": "abc", "y": 1}}, {"id": "2", "name": "click", "args": {}}])
            click.assert_not_called()
        answers = ctl._session.send_tool_response.call_args.args[0]
        self.assertEqual([a["response"]["ok"] for a in answers], [False, False])
        ctl.stop()
        self.assertIsNone(ctl._idle_watchdog)

    def test_the_microphone_does_not_wait_for_pictures(self):
        ctl = live.LiveControlSession("k")
        order, go = [], threading.Event()
        ctl._session = s = mock.Mock(is_open=True)
        s.talk_start.side_effect = lambda *a: order.append("start")
        s.send_frame.side_effect = lambda *a: order.append("frame")
        s.talk_end.side_effect = lambda: order.append("end")

        def picture(**kw):
            go.wait(3)
            return jpg(), ""
        with mock.patch.object(live, "capture_screen_jpeg", side_effect=picture):
            t = time.monotonic()
            ctl.talk_start()
            ctl.talk_end()
            self.assertLess(time.monotonic() - t, 0.3)
            self.assertEqual(order, ["start"])
            go.set()
            self.assertTrue(wait(lambda: "end" in order))
            self.assertIn("frame", order[:order.index("end")])
            # they speak again before the last picture is taken: that end must not cut them off
            go.clear(), order.clear()
            ctl.talk_start(), ctl.talk_end(), ctl.talk_start()
            go.set()
            self.assertTrue(wait(lambda: order.count("frame") == 3))
            time.sleep(0.1)
            self.assertNotIn("end", order)
            ctl.talk_end()
            self.assertTrue(wait(lambda: "end" in order))
        with mock.patch.object(live, "capture_screen_jpeg", side_effect=OSError("no screen")):
            order.clear()
            ctl.talk_end()
            self.assertTrue(wait(lambda: "end" in order))       # without a picture she still answers
        ctl.stop()


class Titles(unittest.TestCase):
    """No title of a private window goes to a model, whichever way she works."""
    SECRET = {"hwnd": 1, "process": "chrome.exe", "title": "登录 - 某站 someone"}

    def test_as_the_model_knows_it(self):
        self.assertEqual(fc.window_for_model("chrome", "B站"), "chrome | B站")
        self.assertEqual(fc.window_for_model("chrome", "123456", None, ":", 3), "chrome:123")
        for p, t, block in (("chrome", self.SECRET["title"], None), ("keepass", "x", None), ("chrome", "我的日记", ["日记"])):
            self.assertNotIn(t, fc.window_for_model(p, t, block))

    def test_agy(self):
        ctl = acp.AcpControlSession("agy")
        self.assertNotIn("someone", ctl._build_prompt_text("看看", dict(self.SECRET), REGION, [], False))
        self.assertIn("B站", ctl._build_prompt_text("看看", dict(WIN), REGION, [], False))

    def test_live(self):
        ctl = live.LiveControlSession("k")
        with mock.patch.object(live, "get_foreground_window_info", return_value=dict(self.SECRET)), \
                mock.patch.object(live, "list_open_windows", return_value=[(1, "chrome", self.SECRET["title"]), (2, "qq", "QQ")]), \
                mock.patch.object(live, "last_capture_region", return_value=dict(REGION)), \
                mock.patch.object(live, "capture_screen_jpeg", return_value=None), \
                mock.patch.object(live, "press_hotkey", return_value=True):
            r = ctl._execute_tool_call({"id": "1", "name": "press_hotkey", "args": {"keys": ["enter"], "label": "回车"}})
        self.assertNotIn("登录", str(r))
        self.assertIn("qq:QQ", r["response"]["open_windows"])

    def test_regular(self):
        engine = mock.Mock(provider="other")
        engine.ask_raw_vision.return_value = '{"action": "done", "message": "好了"}'
        r = fc.FullControlRunner(engine, max_steps=1)
        with mock.patch.object(fc, "get_foreground_window_info", return_value=dict(self.SECRET)), \
                mock.patch.object(fc, "list_open_windows", return_value=[(1, "chrome", self.SECRET["title"]), (2, "qq", "QQ")]), \
                mock.patch.object(fc, "last_capture_region", return_value=dict(REGION)), \
                mock.patch.object(fc, "capture_screen_jpeg", return_value=(jpg(), "")), \
                mock.patch.object(si.HumanStopGuard, "check", lambda g: g.triggered):
            self.assertTrue(r.start("看看这一页写了什么"))
            self.assertTrue(wait(lambda: engine.ask_raw_vision.called))
        said = str(engine.ask_raw_vision.call_args)
        self.assertNotIn("登录", said)
        self.assertIn("qq:QQ", said)


class Bar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from ui.full_control_bar import FullControlBar
        self.pet = mock.Mock()
        self.pet.screen.return_value = None
        self.pet.operator_anchor.return_value = (400, 300, "above")
        self.cfg = {"asr_provider": "tencent", "full_control_use_acp": False}
        self.bar = FullControlBar(mock.Mock(), self.cfg, mock.Mock(), pet_getter=lambda: self.pet)
        self.bar.runner.start = mock.Mock(return_value=True)
        self.addCleanup(self.bar.deleteLater)
        self.addCleanup(self.bar.stop_and_close)
        self.stream = mock.Mock()
        self.sd = mock.Mock()
        self.sd.InputStream.return_value = self.stream
        p = mock.patch.dict(sys.modules, sounddevice=self.sd)
        p.start()
        self.addCleanup(p.stop)
        self.bar.open_bar()

    def test_what_was_heard_before_a_stop_is_not_done(self):
        go, heard = threading.Event(), threading.Event()

        def hear(pcm):
            go.wait(3)
            heard.set()
            return "关闭窗口"
        for end in (self.bar._on_stop, self.bar._toggle_voice, self.bar.stop_and_hide):
            go.clear(), heard.clear()
            self.bar.open_bar()
            self.bar._enable_mic()
            with mock.patch("perception.voice_controller.recogniser", return_value=hear):
                self.bar._on_utterance_ready(b"12")
            end()
            go.set()
            self.assertTrue(heard.wait(3))
            time.sleep(0.05)
            self.app.processEvents()
        self.bar._on_voice_done(True, "关闭窗口")
        self.bar.runner.start.assert_not_called()

    def test_the_microphone_is_let_go(self):
        self.bar._enable_mic()
        self.stream.stop.side_effect = OSError("unplugged")
        self.bar._disable_mic()
        self.stream.close.assert_called_once()
        self.stream.start.side_effect = OSError("busy")
        ctl = self.bar._acp_ctl = mock.Mock()
        self.bar._enable_mic()
        self.assertEqual(self.stream.close.call_count, 2)
        self.assertFalse(self.bar._mic_enabled)
        self.assertTrue(ctl.stop.called or ctl.close.called)

    # ---- held to talk, the engine that was chosen, memory ----
    def say(self, loud: bool, times: int = 12):
        import numpy as np
        wave = (np.sin(np.arange(1600) / 5.0) * (9000 if loud else 0)).astype(np.int16).reshape(-1, 1)
        for _ in range(times):
            self.bar._hear(wave)

    def key(self, down: bool):
        with mock.patch("ui.full_control_bar.hold_key_down", return_value=down), \
                mock.patch("ui.full_control_bar.keep_alt_from_the_menu") as kept:
            self.bar._look_at_the_key()
        return kept

    def acp(self, ready=True, warming=False):
        ctl = mock.Mock(is_ready=ready, warming=warming, running=False)
        p = mock.patch.object(self.bar, "_choose_engine", side_effect=lambda: setattr(self.bar, "_acp_ctl", ctl))
        p.start()
        self.addCleanup(p.stop)
        return ctl

    def test_held_to_talk(self):
        ctl = self.acp()
        self.key(False)
        self.say(True)
        self.assertFalse(self.bar._mic_enabled)
        self.key(True).assert_called_once()         # Alt alone would open the menu of the window in front
        self.assertTrue(self.bar._listening)
        self.say(True, 5)
        self.bar._last_loud_at -= 30                # a long pause does not end it
        self.say(False, 5)
        ctl.run_voice_wav.assert_not_called()
        self.key(False)
        self.bar._ptt_up_at -= 1
        self.say(False, 1)
        ctl.run_voice_wav.assert_called_once()
        self.assertGreater(len(ctl.run_voice_wav.call_args[0][0]), 11 * 3200)
        self.bar._after_the_key()
        self.assertIsNone(self.bar._voice_stream)   # the microphone is let go with the key
        self.assertFalse(self.bar._listening)
        self.say(True)
        self.assertFalse(self.bar._heard_speech)
        self.key(True)                              # and again
        self.say(True)
        self.key(False)
        self.bar._after_the_key()                   # no sound came in any more: sent all the same
        self.assertEqual(ctl.run_voice_wav.call_count, 2)

    def test_held_without_a_word_sends_nothing(self):
        ctl = self.acp()
        self.key(False)
        self.key(True)
        self.say(False)
        self.key(False)
        self.bar._after_the_key()
        ctl.run_voice_wav.assert_not_called()

    def test_the_key_can_be_changed_and_is_not_heard_while_she_is_busy(self):
        self.acp()
        for cfg, looked in (("f8", "f8"), ("nonsense", None), ("", None)):
            self.cfg["full_control_ptt_key"] = cfg
            with mock.patch("ui.full_control_bar.hold_key_down", return_value=False) as down:
                self.bar._look_at_the_key()
            self.assertEqual([c.args[0] for c in down.call_args_list], [looked] if looked else [])
        self.cfg["full_control_ptt_key"] = "f8"
        self.bar._transcribing = True
        self.key(True)
        self.assertFalse(self.bar._mic_enabled)
        self.bar._transcribing = False

    def test_what_is_said_while_it_connects_waits_for_it(self):
        ctl = self.acp(ready=False, warming=True)
        self.key(False)
        self.key(True)
        self.say(True)
        self.key(False)
        self.bar._after_the_key()
        self.assertTrue(self.bar._transcribing)
        ctl.is_ready, ctl.warming = True, False
        for _ in range(40):
            if ctl.run_voice_wav.called:
                break
            time.sleep(0.05)
        ctl.run_voice_wav.assert_called_once()

    def test_the_engine_that_was_chosen(self):
        self.cfg.pop("full_control_use_acp")
        for want, agy, key, started in (("auto", "agy", "k", "acp"), ("auto", "", "k", "live"), ("auto", "", "", ""),
                                        ("hydrogen", "agy", "k", "acp"), ("hydrogen", "", "k", ""),
                                        ("live", "agy", "k", "live"), ("live", "agy", "", ""), ("regular", "agy", "k", "")):
            self.cfg["full_control_engine"], self.bar.engine.api_key = want, key
            with mock.patch("brain.acp_control.discover_agy_binary", return_value=agy), \
                    mock.patch.object(self.bar, "_start_acp_control") as acp, \
                    mock.patch.object(self.bar, "_start_live_control") as live:
                self.bar._choose_engine()
            self.assertEqual((acp.called, live.called), (started == "acp", started == "live"), (want, agy, key))
            self.assertEqual(bool(self.bar._engine_note), want in ("hydrogen", "live") and not started, (want, agy, key))

    def test_live_does_not_click_again_what_has_just_worked(self):
        from brain import live_control
        ctl = live_control.LiveControlSession("k", on_status=mock.Mock())
        ctl._session = mock.Mock(is_open=True)
        done = {"response": {"ok": True, "screen_changed": True}}

        def call(name, **args):
            ctl._handle_tool_calls([{"id": "1", "name": name, "args": args}])
        with mock.patch.object(ctl, "_execute_tool_call", return_value=done) as run, \
                mock.patch.object(ctl._guard, "check", return_value=False), \
                mock.patch.object(ctl, "_arm_idle_watchdog"), \
                mock.patch.object(live_control, "last_capture_region", return_value=None):
            call("click", x=150, y=200)
            call("click", x=0.15, y=0.2)            # the same place, written the other way
            self.assertEqual(run.call_count, 1)
            self.assertTrue(ctl._session.send_tool_response.call_args[0][0][0]["response"]["already_done"])
            call("click", x=150, y=200)             # it insists: the user may have asked for two
            call("click", x=600, y=200)
            self.assertEqual(run.call_count, 3)
            done["response"]["screen_changed"] = False
            call("type_text", text="a")
            call("type_text", text="a")             # nothing had happened: it may try again
            call("scroll", x=500, y=500, delta=-5)
            call("scroll", x=500, y=500, delta=-5)
            self.assertEqual(run.call_count, 7)
            for _ in range(20):
                call("scroll", x=500, y=500, delta=-5)
            self.assertEqual(run.call_count, live_control.MAX_CALLS - 1)
            ctl._calls = 0                          # (talk_start)
            call("scroll", x=500, y=500, delta=-5)
            self.assertEqual(run.call_count, live_control.MAX_CALLS)

    def test_the_key_of_another_provider_does_not_go_to_google(self):
        self.cfg["full_control_engine"] = "auto"
        for provider, key, live in (("openai_compatible", "sk-or-v1-x", False), ("openai_compatible", "local", False),
                                    ("antigravity", "sk-left-over", False), ("gemini", "AIzaX", True), ("antigravity", "AIzaX", True)):
            self.bar.engine.provider, self.bar.engine.api_key = provider, key
            with mock.patch.object(self.bar, "_start_live_control") as start:
                self.bar._choose_engine()
            self.assertEqual(start.called, live, (provider, key))

    def test_memory_only_when_wanted(self):
        from brain.control_memory import memory_block
        engine = mock.Mock()
        engine.long_memory.known_facts.return_value = ["喜欢猫"]
        engine.context_memory.visible_history.return_value = [{"text": "主人: 明天看电影"}]
        for want, fact, line in (("none", 0, 0), ("recent", 0, 1), ("long", 1, 0), ("both", 1, 1), ("odd", 0, 0)):
            text = memory_block(engine, {"full_control_memory": want})
            self.assertEqual(("喜欢猫" in text, "明天看电影" in text), (bool(fact), bool(line)), want)
        self.assertEqual(memory_block(engine, {}), "")
        self.assertEqual(memory_block(engine, {"full_control_memory": "both", "enable_persistent_memory": False}), "")

    def test_a_long_answer_can_be_read_to_its_end(self):
        pill = self.bar.transcript_pill
        pill.set_text("短句", active=False)
        self.assertEqual(pill.height(), 26)
        pill.set_text("这是一个比较长的回答，" * 6, active=False)
        self.assertGreater(pill.height(), 40)
        pill.set_text("这是一个比较长的回答，" * 6, active=True)
        self.assertEqual(pill.height(), 26)

    def test_she_talks_by_herself_again_after_it(self):
        C = main.DesktopPetController
        c = mock.Mock(auto_mode=True, _auto_paused=False, full_control_bar=self.bar)
        self.bar.left.connect(lambda: C._full_control_left(c))
        for end in (self.bar.stop_and_hide, self.bar.close):
            C._open_full_control(c)
            C._open_full_control(c)                         # asked for twice
            self.assertFalse(c.auto_mode)
            self.bar._on_stop()                             # only the task is stopped
            self.assertFalse(c.auto_mode)
            end()
            self.assertTrue(c.auto_mode)
        c.auto_mode = False                                 # switched off by the user before
        C._open_full_control(c)
        self.bar.stop_and_hide()
        self.assertFalse(c.auto_mode)
        c.auto_mode = True
        C._open_full_control(c)
        C.toggle_auto(c)                                    # on and off again meanwhile
        self.assertTrue(c.auto_mode)
        C.toggle_auto(c)
        self.bar.stop_and_hide()
        self.assertFalse(c.auto_mode)

    def test_saved_settings_do_not_wake_her_while_it_is_open(self):
        C = main.DesktopPetController
        for saved, after in ((True, True), (False, False)):
            c = mock.MagicMock(auto_mode=True, _auto_paused=False, full_control_bar=self.bar)
            c.config_mgr.config = {"auto_mode": saved}
            C._open_full_control(c)
            try:
                C.reload_settings(c)
            except Exception:                               # (the rest of it needs the whole program)
                pass
            self.assertFalse(c.auto_mode)
            C._full_control_left(c)
            self.assertEqual(c.auto_mode, after)
            self.bar.stop_and_hide()

    def test_late_news_does_not_light_it_up_again(self):
        self.bar._enable_mic()
        self.bar._on_status_update("点击", True)
        self.bar._on_stop()
        self.bar._on_status_update("点击", True)
        self.assertTrue(self.bar.btn_stop.isHidden())
        self.assertEqual(self.bar.mic_orb._state, "idle")
        self.bar.stop_and_hide()
        self.pet.reset_mock()
        self.bar._on_status_update("完成", False)
        self.pet.set_operator_state.assert_not_called()

    def test_closed_by_the_system(self):
        self.bar._enable_mic()
        ctl = self.bar._acp_ctl = mock.Mock()
        self.bar.close()
        ctl.close.assert_called_once()
        self.stream.close.assert_called_once()
        self.pet.set_operator_mode.assert_called_with(False, "idle")

    def test_a_lost_live_connection(self):
        self.bar._enable_mic()
        self.bar._on_status_update("实时响应中…", True)
        self.bar._on_live_closed("network", "")
        self.assertTrue(self.bar.btn_stop.isHidden())
        self.assertEqual(self.bar.mic_orb._state, "listening")

    def test_another_drawing_gets_the_headphones_too(self):
        new = mock.Mock()
        new.screen.return_value = None
        new.operator_anchor.return_value = (400, 300, "above")
        self.pet = new
        self.bar._sync_to_pet()
        self.bar._sync_to_pet()
        new.set_operator_mode.assert_called_once_with(True, "idle")

    def test_it_never_takes_the_keyboard(self):
        from PyQt6.QtCore import Qt
        self.assertTrue(self.bar.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus)


class Seat(unittest.TestCase):
    """The real pet, offscreen: what else could make her get up while she operates."""
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        import config_manager
        from ui.dynamic_pet_widget import DynamicDesktopPetWidget
        cfg = config_manager.ConfigManager()
        p = mock.patch.dict(cfg.config, dynamic_idle_style="live2d_rt", pet_headwear="", gravity_mode="normal", move_locked=False)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(config_manager.ConfigManager, "load", lambda s: s.config)     # (never the user's own file)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(config_manager.ConfigManager, "save", lambda s, new=None: s.config.update(new or {}))
        p.start()
        self.addCleanup(p.stop)
        self.pet = pet = DynamicDesktopPetWidget()
        self.addCleanup(pet.deleteLater)
        self.addCleanup(pet.close)
        if not pet._rig_handles("sit_loop"):
            self.skipTest("no drawings")
        pet.show()
        pet.move(300, pet._ground_y())
        pet._air = None
        pet._nav_state = None
        pet.set_action("idle")

    def run_for(self, n=40):
        for _ in range(n):
            self.pet._step_60fps()

    def test_she_stays_seated(self):
        pet = self.pet
        pet.set_operator_mode(True, "listening")
        self.assertEqual(pet._sit_state["edge"], "floor")
        for name, nudge in (("companion", lambda: pet._sit_state.update(until=0.0)),
                            ("pose", lambda: pet.request_pose("floor_hug")),
                            ("gesture", lambda: pet.trigger_gesture("cheer")),
                            ("click", pet.trigger_happy_reaction),
                            ("devs", pet.abort_dev_actions)):
            with self.subTest(name):
                nudge()
                self.run_for()
                self.assertIsNotNone(pet._sit_state)
                self.assertNotEqual(pet.current_action_key, "sit_exit")
        pet.set_operator_mode(False)
        self.assertEqual(pet._sit_state["until"], 0.0)

    def test_no_painter_stays_open(self):
        kept = []                               # as a mock keeps what it is called with
        with mock.patch.object(self.pet, "_paint_now", kept.append):
            self.pet.grab()
        self.assertTrue(kept)
        self.assertFalse(any(p.isActive() for p in kept))

    def test_headphones_survive_new_settings(self):
        pet = self.pet
        pet.set_operator_mode(True, "running")
        pet.config_mgr.config["pet_headwear"] = "crown"
        pet._apply_outfit()
        self.assertEqual((pet._rig.headwear, pet._rig.operator_mode), ("headphones", True))
        pet.set_operator_mode(False)
        self.assertEqual(pet._rig.headwear, "crown")

    def test_picked_up_and_put_down(self):
        pet = self.pet
        pet.set_operator_mode(True)
        pet._sit_state = None                   # as mousePressEvent does
        pet._moved_while_pressed = False
        pet.is_dragging = True
        self.run_for(10)
        self.assertIsNone(pet._sit_state)
        pet.is_dragging = False
        pet.set_action("idle")
        self.run_for(10)
        self.assertEqual(pet._sit_state["edge"], "floor")

    def test_falling_she_lands_first(self):
        pet = self.pet
        pet._air = "fall"
        pet.set_operator_mode(True)
        self.assertEqual(pet._air, "fall")
        self.assertIsNone(pet._sit_state)


class SeatOnAWindow(unittest.TestCase):
    def test_from_the_edge_she_gets_up_and_sits_down_at_her_laptop(self):
        import test_gravity                     # its pet on a window, with a clock of its own
        g = test_gravity.Gravity()
        self.addCleanup(g.doCleanups)
        p = g.on_a_window(1.0)
        if not p._rig_handles("sit_loop"):
            self.skipTest("no drawings")
        g.steps(p, 200)
        p._sit_state = {"hwnd": 77, "edge": "top", "rel": p.x() + p.width() / 2 - g.rect["left"], "dpr": 1.0,
                        "until": g.clock.t + 500, "tick": 0, "detached": False}
        p._perched_hwnd = 0
        p._sit_edge_clear = lambda *a: True
        p._rig.sit_style = "floor"
        p.set_action("sit_enter")
        g.steps(p, 200)
        self.assertEqual((p._sit_state["edge"], p.current_action_key), ("top", "sit_loop"))
        p.set_operator_mode(True, "listening")
        g.steps(p, 200)
        self.assertEqual((p._sit_state["edge"], p._rig.sit_style, p.current_action_key), ("floor", "floor_laptop", "sit_loop"))
        self.assertTrue(p._perched_hwnd)        # still on the window, and riding along


class SecondPet(unittest.TestCase):
    def test_a_name_inside_the_main_name(self):
        cfg = {"pet_name": "哈Gemi", "second_pet_name": "Gemi"}
        self.assertFalse(pet_duo.mentions_second_pet("哈Gemi: 主人喝水啦", cfg))
        self.assertTrue(pet_duo.mentions_second_pet("哈Gemi: Gemi 又睡了", cfg))
        self.assertTrue(pet_duo.mentions_second_pet("和小Gemi一起", cfg))

    def test_one_character(self):
        cfg = {"pet_name": "哈Gemi", "second_pet_name": "喵"}
        self.assertFalse(pet_duo.mentions_second_pet("哈Gemi: 好的喵~", cfg))
        self.assertTrue(pet_duo.mentions_second_pet("喵: 我也要", cfg))


class Uia(unittest.TestCase):
    def test_other_systems(self):
        with mock.patch.object(uia_som, "_UIA_QUEUE", None), mock.patch.object(uia_som.sys, "platform", "darwin"):
            self.assertEqual(uia_som.extract_foreground_elements(), [])

    def test_places_on_a_screen_left_of_the_main_one(self):
        el = uia_som.UiElement(1, "a", "Button", -1900, 100, 101, 41)
        self.assertEqual(el.center, (-1850, 120))
        shot = Image.new("RGB", (960, 540))
        buf = io.BytesIO()
        shot.save(buf, format="JPEG")
        out = uia_som.render_som_jpeg(buf.getvalue(), [el], {"left": -1920, "top": 0, "width": 1920, "height": 1080}, quality=95)
        img = Image.open(io.BytesIO(out)).convert("RGB")
        box = [x for x in range(960) if img.getpixel((x, 65))[0] > 110]         # the button's edges: 10 and 10 + 50
        self.assertTrue(box and 8 <= min(box) and max(box) <= 63, box)

    def test_a_busy_worker_does_not_hold_anyone_up(self):
        q = queue.Queue(maxsize=1)
        with mock.patch.object(uia_som, "_start_uia_worker", return_value=q):
            t = time.monotonic()
            self.assertEqual(uia_som.extract_foreground_elements(timeout_ms=50), [])
            self.assertEqual(uia_som.extract_foreground_elements(timeout_ms=50), [])
            self.assertLess(time.monotonic() - t, 0.5)
            self.assertTrue(q.get_nowait()["cancel"].is_set())


if __name__ == "__main__":
    unittest.main()
