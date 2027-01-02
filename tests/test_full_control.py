import unittest
from unittest import mock

from PyQt6.QtGui import QImage, QPainter, QTransform
from PyQt6.QtWidgets import QApplication

from brain.full_control import (
    FullControlRunner,
    check_action_safety,
    clean_display_text,
    parse_action,
    try_fast_local_action,
    try_focus_running_window,
)
from ui.full_control_bar import AppleTranscriptPill, FullControlBar, VoiceMicOrb


class TestFullControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
    def test_parse_action_plain_and_fenced(self):
        self.assertEqual(parse_action('{"action": "click", "x": 0.5, "y": 0.4}'), {"action": "click", "x": 0.5, "y": 0.4})
        fenced = '好的\n```json\n{"action": "type", "text": "hello"}\n```'
        self.assertEqual(parse_action(fenced), {"action": "type", "text": "hello"})
        self.assertEqual(parse_action("not json")["action"], "ask_user")

    def test_safety_gate_blocks_private_games_and_risky_actions(self):
        ok, _ = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "播放视频"}, {"process": "chrome.exe", "title": "哔哩哔哩", "scene": "video"})
        self.assertTrue(ok)

        ok, _ = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "启动游戏"}, {"process": "launcher.exe", "title": "明日方舟", "scene": "game"})
        self.assertTrue(ok)

        ok, _ = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "发送消息"}, {"process": "WeChat.exe", "title": "微信", "scene": "general"})
        self.assertTrue(ok)

        ok, _ = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "关闭标签页"}, {"process": "chrome.exe", "title": "首页", "scene": "general"})
        self.assertTrue(ok)

        ok, why = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "点一下"}, {"process": "chrome.exe", "title": "网上银行 - 登录", "scene": "general"})
        self.assertFalse(ok)
        self.assertIn("银行", why)

        ok, _ = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "确认付款"}, {"process": "chrome.exe", "title": "商城", "scene": "general"})
        self.assertFalse(ok)

        ok, _ = check_action_safety({"action": "click", "x": 0.5, "y": 0.5, "label": "全部删除"}, {"process": "explorer.exe", "title": "文档", "scene": "general"})
        self.assertFalse(ok)

        ok, _ = check_action_safety({"action": "hotkey", "keys": ["ctrl", "c"], "label": "rm -rf /"}, {"process": "cmd.exe", "title": "终端", "scene": "work"})
        self.assertFalse(ok)

    def test_runner_multi_step_loop_and_manual_stop(self):
        answers = iter([
            '{"action": "click", "x": 0.3, "y": 0.4, "label": "打开输入框"}',
            '{"action": "done", "message": "搞定啦喵"}',
        ])
        engine = mock.Mock()
        engine.ask_raw_vision.side_effect = lambda *a, **kw: next(answers)

        statuses = []
        highlights = []
        runner = FullControlRunner(
            engine=engine,
            max_steps=5,
            on_status=lambda m, r: statuses.append((m, r)),
            on_highlight=lambda *args: highlights.append(args),
        )
        with mock.patch("brain.full_control.capture_screen_jpeg", return_value=(b"jpg", "b64")), \
                mock.patch("brain.full_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                mock.patch("brain.full_control.get_foreground_window_info", return_value={"process": "notepad.exe", "title": "记事本", "scene": "work"}), \
                mock.patch("brain.full_control.click_at", return_value=True) as mock_click, \
                mock.patch("brain.full_control.time.sleep"):
            self.assertTrue(runner.start("写日记"))
            runner._thread.join(timeout=3)

        self.assertFalse(runner.running)
        mock_click.assert_called_once()
        self.assertEqual(len(highlights), 1)
        self.assertIn("搞定啦喵", statuses[-1][0])
        self.assertFalse(statuses[-1][1])

    def test_voice_mic_orb_states_and_paint(self):
        orb = VoiceMicOrb()
        self.addCleanup(orb.deleteLater)
        for st, lvl in (("idle", 0.0), ("listening", 0.75), ("running", 0.3)):
            orb.set_state(st)
            orb.set_level(lvl)
            orb.repaint()
            self.app.processEvents()
        self.assertEqual(orb._state, "running")

    def test_clean_display_text_and_fast_local_action(self):
        self.assertEqual(clean_display_text('{"action": "done", "message": "打开好啦"}'), "打开好啦")
        self.assertEqual(clean_display_text('{"action": "click", "x": 0.5}', fallback="正在处理"), "正在处理")
        self.assertEqual(
            clean_display_text('{steps: [{action: click, x: 0.065, y: 0.975, label: 点击任务栏搜索框}]}'),
            "点击任务栏搜索框",
        )
        self.assertEqual(clean_display_text('{steps: [{action: wait', fallback="正在处理"), "正在处理")
        parsed = parse_action('{"action": "click", "x": 0.5')
        self.assertEqual(parsed["action"], "ask_user")
        self.assertNotIn("action", parsed["message"])

        self.assertIsNotNone(try_fast_local_action("返回桌面"))
        self.assertIsNotNone(try_fast_local_action("刷新！"))
        self.assertIsNotNone(try_fast_local_action("暂停视频。"))
        self.assertIsNotNone(try_fast_local_action("打开浏览器"))
        self.assertIn("google.com/search", try_fast_local_action("谷歌搜索 明日方舟")[1])
        self.assertIn("search.bilibili.com", try_fast_local_action("B站搜索 哈Gemi")[1])
        self.assertIsNone(try_fast_local_action("打开记事本写一段日记"))

    def test_partner_has_prompt_and_try_focus_running_window(self):
        from brain.pet_duo import Partner

        p = Partner({"pet_name": "哈Gemi", "second_pet_name": "小Gemi"})
        self.assertTrue(callable(getattr(p, "prompt", None)))
        self.assertTrue(callable(getattr(p, "spoke", None)))
        self.assertTrue(callable(getattr(p, "overhears", None)))

        with mock.patch("brain.full_control.list_open_windows", return_value=[(12345, "wechat", "微信")]):
            hit = try_focus_running_window("能打开微信吗？")
        self.assertEqual(hit, (12345, "微信"))

    def test_human_stop_guard_tolerates_prev_expected_lag(self):
        from perception.smooth_input import HumanStopGuard

        pos = [100, 100]
        g = HumanStopGuard(tolerance_px=20, cursor_fn=lambda: tuple(pos), esc_fn=lambda: False)
        g.expect(100, 100)
        g.expect(140, 100)
        # Cursor still at prev_expected (100, 100): 1-frame lag should NOT false-trigger
        self.assertFalse(g.check())
        # Real jump away from both expected & prev_expected triggers immediately
        pos[0] = 240
        self.assertTrue(g.check())
        self.assertEqual(g.reason, "mouse")

    def test_ask_raw_vision_preserves_json_quotes(self):
        from brain.gemini_client import _tidy, _verbatim

        class _DummyEngine:
            pass

        self.assertEqual(_tidy('{"action": "click"}'), "{action: click}")
        _verbatim.on = True
        try:
            self.assertEqual(_tidy('{"action": "click"}'), '{"action": "click"}')
        finally:
            _verbatim.on = False

    def test_runner_batched_steps(self):
        answers = iter([
            '{"steps": [{"action": "click", "x": 0.3, "y": 0.4, "label": "点输入框"}, {"action": "type", "text": "hi", "label": "输入问候"}, {"action": "done", "message": "全部写完啦"}]}',
        ])
        engine = mock.Mock()
        engine.ask_raw_vision.side_effect = lambda *a, **kw: next(answers)
        statuses = []
        runner = FullControlRunner(engine=engine, max_steps=5, on_status=lambda m, r: statuses.append((m, r)))
        with mock.patch("brain.full_control.capture_screen_jpeg", return_value=(b"jpg", "b64")), \
                mock.patch("brain.full_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                mock.patch("brain.full_control.get_foreground_window_info", return_value={"process": "notepad.exe", "title": "记事本", "scene": "work"}), \
                mock.patch("brain.full_control.click_at", return_value=True) as mock_click, \
                mock.patch("brain.full_control.type_unicode", return_value=True) as mock_type, \
                mock.patch("brain.full_control.time.sleep"):
            self.assertTrue(runner.start("写问候"))
            runner._thread.join(timeout=3)

        mock_click.assert_called_once()
        mock_type.assert_called_once()
        self.assertEqual(statuses[-1][0], "全部写完啦")
        self.assertFalse(statuses[-1][1])
        for msg, _ in statuses:
            for ch in ("💬", "🛡️", "🛑", "⏹️", "⚠️", "✅", "✓"):
                self.assertNotIn(ch, msg)

    def test_apple_transcript_pill_paint_and_clear(self):
        pill = AppleTranscriptPill()
        self.addCleanup(pill.deleteLater)
        self.assertTrue(pill.isHidden())
        pill.set_text("1/15 · 点击输入框", active=True, persist=True)
        self.assertFalse(pill.isHidden())
        self.assertEqual(pill.text(), "1/15 · 点击输入框")
        pill.repaint()
        self.app.processEvents()
        pill.clear_text()
        self.assertTrue(pill.isHidden())

    def test_full_control_bar_operator_pet_sync(self):
        engine = mock.Mock()
        config_mgr = mock.Mock()
        guide = mock.Mock()
        pet = mock.Mock()
        pet.isVisible.return_value = True
        pet.screen.return_value = None
        pet.operator_anchor.return_value = (400, 300, "above")
        pet.operator_head_anchor.return_value = (400, 300)

        bar = FullControlBar(engine, config_mgr, guide, pet_getter=lambda: pet)
        self.addCleanup(bar.deleteLater)
        self.assertFalse(hasattr(bar, "input_goal"))
        self.assertTrue(bar.btn_stop.isHidden())
        self.assertEqual(bar.mic_orb._state, "idle")

        bar.open_bar()
        pet.set_operator_mode.assert_called_with(True, "idle")

        bar._on_status_update("第 1/15 步 · 点击输入框", True)
        self.assertFalse(bar.btn_stop.isHidden())
        self.assertFalse(bar.transcript_pill.isHidden())
        self.assertEqual(bar.mic_orb._state, "running")
        pet.set_operator_state.assert_called_with("running")

        bar._on_status_update("搞定啦喵", False)
        self.assertTrue(bar.btn_stop.isHidden())
        self.assertEqual(bar.mic_orb._state, "idle")
        pet.set_operator_state.assert_called_with("idle")

        bar.stop_and_close()
        pet.set_operator_mode.assert_called_with(False, "idle")

    def test_live2d_rig_operator_headset_paint(self):
        from ui.live2d_rig import HagemiRig

        rig = HagemiRig()
        rig.headwear = "headphones"
        rig.operator_mode = True
        img = QImage(160, 160, QImage.Format.Format_ARGB32_Premultiplied)
        for st in ("idle", "listening", "running"):
            rig.operator_state = st
            rig.step(0.016)
            p = QPainter(img)
            rig._draw_operator_headset(p, 1, QTransform.fromScale(0.15, 0.15), 1.0)
            rig._draw_operator_headset(p, 0, QTransform.fromScale(0.15, 0.15), 1.0)
            p.end()


    def test_runner_logs_realtime_output_and_menu_gating(self):
        from PyQt6.QtWidgets import QMenu
        from ui.pet_menu import begin

        logger = mock.Mock()
        engine = mock.Mock()
        engine.ask_raw_vision.return_value = '{"action": "done", "message": "已完成"}'
        runner = FullControlRunner(engine=engine, max_steps=3, logger=logger)
        with mock.patch("brain.full_control.capture_screen_jpeg", return_value=(b"jpg", "b64")), \
                mock.patch("brain.full_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                mock.patch("brain.full_control.get_foreground_window_info", return_value={"process": "notepad.exe", "title": "记事本", "scene": "work"}):
            self.assertTrue(runner.start("测试日志"))
            runner._thread.join(timeout=3)

        logged = [c.args[0] for c in logger.info.call_args_list]
        self.assertTrue(any("开始任务：测试日志" in m for m in logged))
        self.assertTrue(any("任务完成：已完成" in m for m in logged))

        # Menu entry only appears when full_control_enabled is True
        from PyQt6.QtWidgets import QWidget

        class _DummyPet(QWidget):
            def __init__(self, enabled):
                super().__init__()
                self.request_critique = mock.Mock()
                self.toggle_live_watch = mock.Mock()
                self.open_full_control = mock.Mock()
                self.ask_picture = mock.Mock()
                self.see_picture = mock.Mock()
                self.reopen_last_bubble = mock.Mock()
                self.companion = mock.Mock()
                self.config_mgr = mock.Mock()
                self.config_mgr.get.side_effect = lambda k, d=None: enabled if k == "full_control_enabled" else d

            def switch_states(self):
                return {"live": False, "seen": ""}

        pet_off = _DummyPet(False)
        self.addCleanup(pet_off.deleteLater)
        m_off = QMenu()
        with mock.patch("ui.pet_menu.companion.add_menu"):
            begin(m_off, pet_off)
        self.assertNotIn("全程操控（语音/任务）", [a.text() for a in m_off.actions()])

        pet_on = _DummyPet(True)
        self.addCleanup(pet_on.deleteLater)
        m_on = QMenu()
        with mock.patch("ui.pet_menu.companion.add_menu"):
            begin(m_on, pet_on)
        self.assertIn("全程操控（语音/任务）", [a.text() for a in m_on.actions()])


    def test_screen_diff_percent_detects_static_vs_changed(self):
        import io
        from PIL import Image
        from brain.full_control import _screen_diff_percent

        def _make_jpg(color):
            buf = io.BytesIO()
            Image.new("RGB", (64, 36), color).save(buf, format="JPEG")
            return buf.getvalue()

        a = _make_jpg((10, 10, 10))
        b = _make_jpg((10, 10, 10))
        c = _make_jpg((240, 240, 240))
        self.assertLess(_screen_diff_percent(a, b), 0.5)
        self.assertGreater(_screen_diff_percent(a, c), 50.0)

        from brain.full_control import annotate_grid_jpeg
        gridded = annotate_grid_jpeg(a)
        self.assertTrue(len(gridded) > 100)
        self.assertNotEqual(gridded, a)

    def test_live_session_tools_and_live_control_tool_execution(self):
        from brain.live_session import LiveSession, make_setup
        from brain.live_control import CONTROL_TOOLS, LiveControlSession

        setup = make_setup("gemini-live-1", "hi", tools=[{"functionDeclarations": CONTROL_TOOLS}], input_transcription=True)
        self.assertIn("tools", setup)
        self.assertIn("inputAudioTranscription", setup)

        events = []
        sess = LiveSession("k", setup, lambda k, d: events.append((k, d)))
        sess._handle_message({"toolCall": {"functionCalls": [{"id": "c1", "name": "click", "args": {"x": 0.5, "y": 0.5, "label": "点一下"}}]}})
        sess._handle_message({"serverContent": {"inputTranscription": {"text": "帮我点一下"}}})
        self.assertEqual(events[0][0], "tool_call")
        self.assertEqual(events[1], ("input_text", "帮我点一下"))

        ctl = LiveControlSession("k")
        with mock.patch("brain.live_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "首页"}), \
                mock.patch("brain.live_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                mock.patch("brain.live_control.click_at", return_value=True) as mock_click, \
                mock.patch("brain.live_control.capture_screen_jpeg", return_value=None), \
                mock.patch("brain.live_control.time.sleep"):
            resp = ctl._execute_tool_call({"id": "c1", "name": "click", "args": {"x": 0.4, "y": 0.5, "label": "点按钮"}})
        mock_click.assert_called_once()
        self.assertTrue(resp["response"]["ok"])

        # Gemini 0..1000 normalized coordinates (e.g. 250, 80 -> 0.25, 0.08)
        with mock.patch("brain.live_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "首页"}), \
                mock.patch("brain.live_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 2000, "height": 1000}), \
                mock.patch("brain.live_control.click_at", return_value=True) as mock_click_1k, \
                mock.patch("brain.live_control.capture_screen_jpeg", return_value=None), \
                mock.patch("brain.live_control.time.sleep"):
            ctl._execute_tool_call({"id": "c2", "name": "click", "args": {"x": 250, "y": 80, "label": "点地址栏"}})
        # Mixed-scale coordinates (e.g. x=0.75, y=758 -> 0.750, 0.758, NOT 0.001)
        with mock.patch("brain.live_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "首页"}), \
                mock.patch("brain.live_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 1000}), \
                mock.patch("brain.live_control.click_at", return_value=True) as mock_click_mix, \
                mock.patch("brain.live_control.capture_screen_jpeg", return_value=None), \
                mock.patch("brain.live_control.time.sleep"):
            ctl._execute_tool_call({"id": "c3", "name": "click", "args": {"x": 0.75, "y": 758, "label": "点弹幕框"}})
        self.assertEqual(mock_click_mix.call_args.args[:2], (750, 758))

        # Silent turn_end after tool completion must reset running=False
        st_ev = []
        ctl2 = LiveControlSession("k", on_status=lambda m, r: st_ev.append((m, r)))
        ctl2._tool_in_flight = True
        ctl2._on_event("turn_end", None)
        self.assertEqual(st_ev, [])  # ignored while tool in flight
        ctl2._tool_in_flight = False
        ctl2._executing = False
        ctl2._on_event("turn_end", None)
        self.assertEqual(st_ev[-1], ("已完成", False))

        # long_press tool call dispatches long_press_at with normalized coords
        with mock.patch("brain.live_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "B站"}), \
                mock.patch("brain.live_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 1000}), \
                mock.patch("brain.live_control.long_press_at", return_value=True) as mock_lp, \
                mock.patch("brain.live_control.capture_screen_jpeg", return_value=None), \
                mock.patch("brain.live_control.time.sleep"):
            r_lp = ctl._execute_tool_call({"id": "lp1", "name": "long_press", "args": {"x": 0.25, "y": 720, "seconds": 3.0, "label": "长按三连"}})
        self.assertTrue(r_lp["response"]["ok"])
        self.assertEqual(mock_lp.call_args.args[:2], (250, 720))
        self.assertEqual(mock_lp.call_args.kwargs["hold_seconds"], 3.0)

        # Duplicate open_url within 4s should only open once
        with mock.patch("brain.live_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "首页"}), \
                mock.patch("brain.full_control.webbrowser.open") as mock_open, \
                mock.patch("brain.live_control.capture_screen_jpeg", return_value=None), \
                mock.patch("brain.live_control.time.sleep"):
            r1 = ctl._execute_tool_call({"id": "u1", "name": "open_url", "args": {"url": "https://mail.google.com/", "label": "打开邮箱"}})
            r2 = ctl._execute_tool_call({"id": "u2", "name": "open_url", "args": {"url": "https://mail.google.com", "label": "打开邮箱"}})
        mock_open.assert_called_once_with("https://mail.google.com/")
        self.assertTrue(r1["response"]["screen_changed"])
        self.assertTrue(r2["response"].get("already_opened"))

    def test_annotate_grid_jpeg_with_last_click(self):
        import io
        from PIL import Image
        from brain.full_control import annotate_grid_jpeg

        buf = io.BytesIO()
        Image.new("RGB", (200, 100), (20, 20, 20)).save(buf, format="JPEG")
        base_jpg = buf.getvalue()

        plain = annotate_grid_jpeg(base_jpg)
        marked = annotate_grid_jpeg(base_jpg, last_click=(0.67, 0.18))
        self.assertTrue(len(marked) > 100)
        im_plain = Image.open(io.BytesIO(plain)).convert("RGB")
        im_marked = Image.open(io.BytesIO(marked)).convert("RGB")
        cx, cy = int(round(200 * 0.67)), int(round(100 * 0.18))
        # Cyan crosshair near (cx, cy) should noticeably brighten green/blue channels vs plain grid
        px_plain = im_plain.getpixel((cx + 5, cy))
        px_marked = im_marked.getpixel((cx + 5, cy))
        self.assertGreater(px_marked[1] + px_marked[2], px_plain[1] + px_plain[2] + 100)

    def test_live_control_defers_chained_coord_after_click(self):
        from brain.live_control import LiveControlSession

        ctl = LiveControlSession("k")
        sent_batches = []
        ctl._session = mock.Mock()
        ctl._session.is_open = True
        ctl._session.send_tool_response.side_effect = lambda resps: sent_batches.append(resps)

        # 1) [click, long_press] -> click executes, long_press is deferred for re-grounding
        with mock.patch.object(
            ctl,
            "_execute_tool_call",
            side_effect=lambda c: {"id": c["id"], "name": c["name"], "response": {"ok": True}},
        ) as mock_exec:
            ctl._handle_tool_calls([
                {"id": "1", "name": "click", "args": {"x": 0.2, "y": 0.4, "label": "点视频"}},
                {"id": "2", "name": "long_press", "args": {"x": 0.25, "y": 0.5, "seconds": 3.0, "label": "长按点赞"}},
            ])
        self.assertEqual(mock_exec.call_count, 1)
        self.assertEqual(len(sent_batches[-1]), 2)
        self.assertTrue(sent_batches[-1][0]["response"]["ok"])
        self.assertFalse(sent_batches[-1][1]["response"]["ok"])
        self.assertTrue(sent_batches[-1][1]["response"]["deferred"])

        # 2) [click, type_text, press_hotkey] -> all 3 execute on the same page
        with mock.patch.object(
            ctl,
            "_execute_tool_call",
            side_effect=lambda c: {"id": c["id"], "name": c["name"], "response": {"ok": True}},
        ) as mock_exec2:
            ctl._handle_tool_calls([
                {"id": "a", "name": "click", "args": {"x": 0.5, "y": 0.1, "label": "点搜索框"}},
                {"id": "b", "name": "type_text", "args": {"text": "哈Gemi", "label": "输入关键词"}},
                {"id": "c", "name": "press_hotkey", "args": {"keys": ["enter"], "label": "回车搜索"}},
            ])
        self.assertEqual(mock_exec2.call_count, 3)


if __name__ == "__main__":
    unittest.main()
