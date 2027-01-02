import io
import json
import unittest
from unittest import mock

from PIL import Image
from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QApplication

import perception.smooth_input as si
from brain.full_control import (
    FullControlRunner,
    _screen_diff_percent,
    _to_px,
    annotate_grid_jpeg,
    check_action_safety,
    clean_display_text,
    parse_action,
    try_fast_local_action,
    try_focus_running_window,
)
from brain.live_control import LiveControlSession
from brain.pet_duo import mentions_second_pet, second_pet_names
from ui.full_control_bar import FullControlBar


def _make_jpg(w: int, h: int, color=(40, 80, 120)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="JPEG")
    return buf.getvalue()


class TestCoordinatesAndGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
    def test_to_px_multi_monitor_and_absolute(self):
        cases = [
            (0.0, 0, 1920, 0),
            (1.0, 0, 1920, 1920),
            (0.5, -1920, 1920, -960),
            (0.25, 100, 2000, 600),
            (640, 0, 1920, 640),
            (1440.4, 0, 2560, 1440),
        ]
        for val, origin, span, expected in cases:
            with self.subTest(val=val, origin=origin, span=span):
                self.assertEqual(_to_px(val, origin, span), expected)

    def test_annotate_grid_jpeg_dimensions_and_resilience(self):
        for w, h in ((1280, 720), (960, 540), (640, 360)):
            with self.subTest(w=w, h=h):
                raw = _make_jpg(w, h)
                out = annotate_grid_jpeg(raw)
                im = Image.open(io.BytesIO(out))
                self.assertEqual(im.size, (w, h))
        self.assertEqual(annotate_grid_jpeg(b""), b"")
        self.assertEqual(annotate_grid_jpeg(b"not-a-jpeg"), b"not-a-jpeg")

    def test_phys_to_logical_dpr_scaling(self):
        from ui.screens import Scr
        for k, px, py, ex, ey in ((1.25, 1250, 1000, 1000, 800), (1.5, 1500, 900, 1000, 600), (2.0, 1600, 1000, 800, 500)):
            one = [Scr("a", (0, 0, 2000, 1200), (0, 0, 2000, 1160), k, True)]
            with self.subTest(k=k), mock.patch("ui.screens.now", return_value=one):
                self.assertEqual(FullControlBar._phys_to_logical(px, py), (ex, ey))

    def test_phys_to_logical_second_screen_has_its_own_scaling(self):
        from ui.screens import Scr
        two = [Scr("a", (0, 0, 1707, 960), (0, 0, 1707, 920), 1.5, True),
               Scr("b", (2560, 0, 1920, 1080), (2560, 0, 1920, 1040), 1.0),
               Scr("c", (-1920, 0, 1536, 864), (-1920, 0, 1536, 824), 1.25)]
        with mock.patch("ui.screens.now", return_value=two):
            self.assertEqual(FullControlBar._phys_to_logical(1500, 900), (1000, 600))
            self.assertEqual(FullControlBar._phys_to_logical(3000, 500), (3000, 500))
            self.assertEqual(FullControlBar._phys_to_logical(-1920 + 1250, 500), (-920, 400))


class TestParseAndCleanFuzz(unittest.TestCase):
    def test_parse_action_variants(self):
        good_cases = [
            ('{"action": "click", "x": 0.2, "y": 0.8}', "click"),
            ('好的马上\n```json\n{"action": "scroll", "x": 0.5, "y": 0.5, "delta": -12}\n```', "scroll"),
            ('思考：{"steps": [{"action": "click", "x": 0.1, "y": 0.1}, {"action": "type", "text": "abc"}]}', None),
        ]
        for raw, act in good_cases:
            with self.subTest(raw=raw[:30]):
                parsed = parse_action(raw)
                if act:
                    self.assertEqual(parsed.get("action"), act)
                else:
                    self.assertEqual(len(parsed.get("steps", [])), 2)

        bad_cases = [
            "",
            "   ",
            "[1, 2, 3]",
            '{"action": "click", "x": 0.5',
            '{steps: [{action: click, x: 0.065, y: 0.975, label: 点击搜索框}]}',
            '{action: wait, seconds: 1',
            "```json\n{bad json\n```",
        ]
        for raw in bad_cases:
            with self.subTest(bad=raw[:30]):
                parsed = parse_action(raw)
                self.assertEqual(parsed["action"], "ask_user")
                msg = parsed["message"]
                self.assertNotIn('"action"', msg)
                self.assertNotIn("action:", msg)
                self.assertNotIn("steps:", msg)

    def test_clean_display_text_never_leaks_json(self):
        self.assertEqual(clean_display_text('{"message": "完成啦"}'), "完成啦")
        self.assertEqual(clean_display_text('{label: 点开微信}'), "点开微信")
        self.assertEqual(clean_display_text('{"steps": [{"x": 0.1}]}', fallback="执行中"), "执行中")
        self.assertEqual(len(clean_display_text("哈" * 200)), 120)


class TestFastLocalAndWindowFocus(unittest.TestCase):
    def test_fast_local_commands_and_non_matches(self):
        should_hit = [
            ("暂停视频", "hotkey"),
            ("继续播放！", "hotkey"),
            ("静音", "hotkey"),
            ("调大音量", "hotkey"),
            ("调小音量", "hotkey"),
            ("下一首", "hotkey"),
            ("上一首", "hotkey"),
            ("返回桌面", "hotkey"),
            ("复制", "hotkey"),
            ("粘贴", "hotkey"),
            ("刷新", "hotkey"),
            ("保存", "hotkey"),
            ("撤销", "hotkey"),
            ("全选", "hotkey"),
            ("关闭窗口", "hotkey"),
            ("打开记事本", "app"),
            ("打开计算器", "app"),
            ("打开画图", "app"),
            ("打开浏览器", "url"),
            ("打开谷歌", "url"),
            ("打开百度", "url"),
            ("打开B站", "url"),
            ("谷歌搜索 Gemini", "url"),
            ("百度搜索 天气", "url"),
            ("B站搜索 猫猫", "url"),
            ("帮我搜 明日方舟", "url"),
        ]
        for cmd, expected_kind in should_hit:
            with self.subTest(cmd=cmd):
                hit = try_fast_local_action(cmd)
                self.assertIsNotNone(hit, f"Expected fast hit for {cmd}")
                self.assertEqual(hit[0], expected_kind)

        should_miss = [
            "",
            "打开微信然后发消息",
            "打开记事本写一段日记",
            "帮我在当前页面点开垃圾邮件",
            "把通讯录拉到 X 开头",
        ]
        for cmd in should_miss:
            with self.subTest(miss=cmd):
                self.assertIsNone(try_fast_local_action(cmd))

    def test_the_main_window_of_the_program_goes_first(self):
        wins = [(1, "chrome", "QQ空间 - Google Chrome"), (2, "explorer", "QQ 下载"), (3, "qq", "某个群"), (4, "qq", "QQ")]
        with mock.patch("brain.full_control.list_open_windows", return_value=wins):
            self.assertEqual(try_focus_running_window("回到QQ的窗口")[0], 4)
        with mock.patch("brain.full_control.list_open_windows", return_value=wins[:3]):
            self.assertEqual(try_focus_running_window("回到QQ的窗口")[0], 3)

    def test_try_focus_running_window_aliases(self):
        fake_wins = [
            (101, "weixin", "微信"),
            (102, "qq", "QQ"),
            (103, "chrome", "Inbox - Gmail - Google Chrome"),
            (104, "code", "main.py - Visual Studio Code"),
            (105, "cloudmusic", "网易云音乐"),
            (106, "mumunxdevice", "MuMu安卓设备"),
        ]
        with mock.patch("brain.full_control.list_open_windows", return_value=fake_wins):
            self.assertEqual(try_focus_running_window("能打开微信吗？")[0], 101)
            self.assertEqual(try_focus_running_window("帮我切到QQ")[0], 102)
            self.assertEqual(try_focus_running_window("打开浏览器")[0], 103)
            self.assertEqual(try_focus_running_window("打开VSCode")[0], 104)
            self.assertEqual(try_focus_running_window("打开网易云")[0], 105)
            self.assertEqual(try_focus_running_window("打开明日方舟")[0], 106)
            for said in ("回到QQ的窗口", "帮我回到QQ", "回到 QQ。", "切回QQ", "返回QQ界面", "你再切换到QQ吧", "跳到qq窗口里"):
                self.assertEqual((try_focus_running_window(said) or (0,))[0], 102, said)
            for said in ("回到桌面", "回到首页", "回到上一页", "返回", "回到顶部", "回到QQ然后发一句话", "我昨天回到家里"):
                self.assertIsNone(try_focus_running_window(said), said)
            self.assertIsNone(try_focus_running_window("打开不存在的软件"))
            self.assertIsNone(try_focus_running_window("帮我搜索外卖"))


class TestSafetyGateMatrix(unittest.TestCase):
    def test_allowed_and_blocked_matrix(self):
        win_ok = {"process": "WeChat.exe", "title": "微信", "scene": "chat"}
        for lbl in ("发送消息", "关闭标签页", "保存文件", "点击确定", "打开设置", "启动游戏"):
            with self.subTest(allow=lbl):
                ok, _ = check_action_safety({"action": "click", "label": lbl}, win_ok)
                self.assertTrue(ok)

        # done / ask_user / wait always allowed even on banking windows
        win_bank = {"process": "chrome.exe", "title": "网上银行", "scene": "general"}
        for act in ("done", "ask_user", "wait"):
            ok, _ = check_action_safety({"action": act, "message": "需要确认"}, win_bank)
            self.assertTrue(ok)

        blocked_actions = [
            {"action": "click", "label": "确认付款"},
            {"action": "click", "label": "立即转账"},
            {"action": "click", "label": "发红包"},
            {"action": "click", "label": "点击关机"},
            {"action": "click", "label": "重启电脑"},
            {"action": "click", "label": "全部删除"},
            {"action": "click", "label": "清空回收站"},
            {"action": "hotkey", "keys": ["ctrl", "c"], "label": "rm -rf /"},
            {"action": "type", "text": "git push --force", "label": "推送"},
            {"steps": [{"action": "click", "label": "点一下"}, {"action": "click", "label": "确认支付"}]},
        ]
        for act_obj in blocked_actions:
            with self.subTest(block=act_obj):
                ok, _ = check_action_safety(act_obj, win_ok)
                self.assertFalse(ok)

        for proc, title in (
            ("keepassxc.exe", "KeePassXC"),
            ("1password.exe", "1Password"),
            ("chrome.exe", "支付宝 - 付款"),
            ("chrome.exe", "PayPal Checkout"),
        ):
            with self.subTest(win=title):
                ok, _ = check_action_safety({"action": "click", "label": "点一下"}, {"process": proc, "title": title})
                self.assertFalse(ok)

        ok, _ = check_action_safety({"action": "click", "label": "点一下"}, {"process": "app.exe", "title": "我的秘密笔记"}, blocklist=("秘密",))
        self.assertFalse(ok)


class TestSmoothInputAndGuard(unittest.TestCase):
    def test_cubic_bezier_edge_cases(self):
        self.assertEqual(si.cubic_bezier_points((10, 20), (10, 20)), [(10, 20)])
        pts = si.cubic_bezier_points((-500, -200), (800, 600), steps=25, arc=0.14)
        self.assertEqual(len(pts), 26)
        self.assertEqual(pts[0], (-500, -200))
        self.assertEqual(pts[-1], (800, 600))

    def test_human_stop_guard_lifecycle(self):
        pos = [300, 300]
        esc = [False]
        g = si.HumanStopGuard(tolerance_px=20, cursor_fn=lambda: tuple(pos), esc_fn=lambda: esc[0])
        g.expect(300, 300)
        g.expect(330, 300)
        # Lagging at prev_expected does not false-trigger
        self.assertFalse(g.check())
        # Slight jitter within tolerance does not trigger
        pos[0] = 340
        self.assertFalse(g.check())
        # Real jump triggers
        pos[0] = 400
        self.assertTrue(g.check())
        self.assertEqual(g.reason, "mouse")
        # Reset clears everything
        g.reset()
        self.assertFalse(g.triggered)
        self.assertEqual(g.reason, "")
        esc[0] = True
        self.assertTrue(g.check())
        self.assertEqual(g.reason, "esc")

    @unittest.skipUnless(si.IS_WIN, "Windows only")
    def test_scroll_at_chunking_and_clamping(self):
        sent = []
        with mock.patch("perception.smooth_input.glide_to", return_value=True), \
                mock.patch("perception.smooth_input._send_mouse_flag", side_effect=lambda f, d=0: sent.append((f, d))), \
                mock.patch("perception.smooth_input.time.sleep"):
            self.assertTrue(si.scroll_at(100, 100, delta=-12))
            self.assertEqual(len(sent), 4)  # 12 split into 4 chunks of 3

            sent.clear()
            self.assertTrue(si.scroll_at(100, 100, delta=-100))
            self.assertEqual(len(sent), 8)  # clamped to -24 -> 8 chunks of 3

            sent.clear()
            self.assertTrue(si.scroll_at(100, 100, delta=0))
            self.assertEqual(len(sent), 0)

    @unittest.skipUnless(si.IS_WIN, "Windows only")
    def test_press_hotkey_variants(self):
        with mock.patch.object(si, "_user32") as u:
            self.assertTrue(si.press_hotkey("ctrl+shift+esc"))
            self.assertEqual(u.SendInput.call_count, 1)
            self.assertTrue(si.press_hotkey(["media_play_pause"]))
            self.assertEqual(u.SendInput.call_count, 2)
            self.assertFalse(si.press_hotkey(["nonexistent_key"]))


class TestLiveControlTools(unittest.TestCase):
    def test_all_live_tools_and_visual_diff(self):
        logs = []
        logger = mock.Mock()
        logger.info.side_effect = lambda m: logs.append(m)
        logger.warning.side_effect = lambda m: logs.append(m)
        ctl = LiveControlSession("key", logger=logger)

        img_a = _make_jpg(64, 36, (20, 20, 20))
        img_b = _make_jpg(64, 36, (220, 220, 220))

        with mock.patch("brain.live_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "Gmail"}), \
                mock.patch("brain.live_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                mock.patch("brain.live_control.click_at", return_value=True) as m_click, \
                mock.patch("brain.live_control.type_unicode", return_value=True) as m_type, \
                mock.patch("brain.live_control.press_hotkey", return_value=True) as m_key, \
                mock.patch("brain.live_control.scroll_at", return_value=True) as m_scroll, \
                mock.patch("brain.live_control.drag_to", return_value=True) as m_drag, \
                mock.patch("brain.live_control.try_focus_running_window", return_value=(77, "微信")), \
                mock.patch("brain.live_control.focus_window", return_value=True) as m_focus, \
                mock.patch("brain.full_control.webbrowser.open") as m_url, \
                mock.patch("brain.live_control.capture_screen_jpeg", return_value=(img_a, "")), \
                mock.patch("brain.live_control.time.sleep"):
            ctl._prev_jpeg = img_a
            r_click = ctl._execute_tool_call({"id": "1", "name": "click", "args": {"x": 0.2, "y": 0.3, "label": "点一下"}})
            self.assertFalse(r_click["response"]["screen_changed"])
            ctl._prev_jpeg = img_b
            r_dbl = ctl._execute_tool_call({"id": "2", "name": "double_click", "args": {"x": 0.2, "y": 0.3, "label": "双击"}})
            self.assertTrue(r_dbl["response"]["screen_changed"])
            ctl._execute_tool_call({"id": "3", "name": "right_click", "args": {"x": 0.2, "y": 0.3, "label": "右键"}})
            ctl._execute_tool_call({"id": "4", "name": "type_text", "args": {"text": "你好", "label": "输入"}})
            ctl._execute_tool_call({"id": "5", "name": "press_hotkey", "args": {"keys": ["enter"], "label": "回车"}})
            ctl._execute_tool_call({"id": "6", "name": "scroll", "args": {"x": 0.5, "y": 0.5, "delta": -10, "label": "向下滚"}})
            ctl._execute_tool_call({"id": "7", "name": "drag", "args": {"x1": 0.1, "y1": 0.1, "x2": 0.5, "y2": 0.5, "label": "拖拽"}})
            ctl._execute_tool_call({"id": "8", "name": "focus_app", "args": {"app_name": "微信", "label": "切微信"}})
            ctl._execute_tool_call({"id": "9", "name": "open_url", "args": {"url": "https://example.com", "label": "开网页"}})
            r_blocked = ctl._execute_tool_call({"id": "10", "name": "click", "args": {"x": 0.5, "y": 0.5, "label": "确认付款"}})

        self.assertEqual(m_click.call_count, 3)
        m_type.assert_called_once()
        m_key.assert_called_once()
        m_scroll.assert_called_once()
        m_drag.assert_called_once()
        m_focus.assert_called_once_with(77)
        m_url.assert_called_once_with("https://example.com")
        self.assertFalse(r_blocked["response"]["ok"])
        self.assertIn("blocked", r_blocked["response"])
        self.assertTrue(any("0.200, 0.300" in m for m in logs))


class TestRunnerSelfCorrection(unittest.TestCase):
    def test_runner_injects_visual_feedback_and_loop_warning(self):
        prompts = []
        answers = iter([
            '{"action": "scroll", "x": 0.5, "y": 0.5, "delta": -5, "label": "向下滚"}',
            '{"action": "scroll", "x": 0.5, "y": 0.5, "delta": -5, "label": "继续滚"}',
            '{"action": "done", "message": "换方法搞定了"}',
        ])
        engine = mock.Mock()
        engine.config_mgr = None
        engine.api_key = ""

        def _fake_vision(sys_p, user_p, image_b64=None, wanted=None):
            prompts.append(user_p)
            return next(answers)

        engine.ask_raw_vision.side_effect = _fake_vision
        same_jpg = _make_jpg(64, 36, (50, 50, 50))
        runner = FullControlRunner(engine=engine, max_steps=5)
        with mock.patch("brain.full_control.capture_screen_jpeg", return_value=(same_jpg, "b64")), \
                mock.patch("brain.full_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1000, "height": 800}), \
                mock.patch("brain.full_control.get_foreground_window_info", return_value={"process": "weixin.exe", "title": "微信"}), \
                mock.patch("brain.full_control.list_open_windows", return_value=[]), \
                mock.patch("brain.full_control.scroll_at", return_value=True), \
                mock.patch("brain.full_control.time.sleep"):
            self.assertTrue(runner.start("找一下联系人"))
            runner._thread.join(timeout=3)

        self.assertEqual(len(prompts), 3)
        self.assertIn("视觉反馈", prompts[1])
        self.assertIn("连续两次执行几乎相同的动作", prompts[2])

    def test_runner_fast_paths_bypass_vision(self):
        engine = mock.Mock()
        runner = FullControlRunner(engine=engine, max_steps=3)
        with mock.patch("brain.full_control.get_foreground_window_info", return_value={"process": "chrome.exe", "title": "B站"}), \
                mock.patch("brain.full_control.press_hotkey", return_value=True) as m_hk:
            self.assertTrue(runner.start("暂停视频"))
            runner._thread.join(timeout=2)
        m_hk.assert_called_once_with(["media_play_pause"], guard=runner._guard)
        engine.ask_raw_vision.assert_not_called()

        with mock.patch("brain.full_control.try_focus_running_window", return_value=(99, "微信")), \
                mock.patch("brain.full_control.focus_window", return_value=True) as m_fw:
            self.assertTrue(runner.start("打开微信"))
            runner._thread.join(timeout=2)
        m_fw.assert_called_once_with(99)
        engine.ask_raw_vision.assert_not_called()


class TestUIAndMemoryEdges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_full_control_bar_clamping_all_edges(self):
        pet = mock.Mock()
        pet.isVisible.return_value = True
        pet.screen.return_value = None
        bar = FullControlBar(mock.Mock(), mock.Mock(), mock.Mock(), pet_getter=lambda: pet)
        self.addCleanup(bar.deleteLater)
        bar.show()

        geo = self.app.primaryScreen().availableGeometry()
        # Far right peeking
        pet.operator_anchor.return_value = (geo.right() + 50, geo.y() + 300, "above")
        bar._sync_to_pet()
        self.assertLessEqual(bar.x() + bar.width(), geo.right() + 1)

        # Far left peeking
        pet.operator_anchor.return_value = (geo.x() - 50, geo.y() + 300, "above")
        bar._sync_to_pet()
        self.assertGreaterEqual(bar.x(), geo.x())

        # Top edge hanging upside-down ("below")
        pet.operator_anchor.return_value = (geo.x() + 400, geo.y() + 180, "below")
        bar._sync_to_pet()
        self.assertGreaterEqual(bar.y(), geo.y() + 180)
        bar.stop_and_close()

    def test_second_pet_name_helpers_edge_cases(self):
        cfg = {"pet_name": "小Gemi", "second_pet_name": "小Gemi"}
        names = second_pet_names(cfg)
        self.assertNotIn("小Gemi", names)
        self.assertIn("Mini Gemi", names)

        cfg2 = {"pet_name": "哈Gemi", "second_pet_name": "团子"}
        self.assertTrue(mentions_second_pet("今天和团子玩", cfg2))
        self.assertTrue(mentions_second_pet("hello mini gemi!", cfg2))
        self.assertFalse(mentions_second_pet("今天写代码", cfg2))


if __name__ == "__main__":
    unittest.main()
