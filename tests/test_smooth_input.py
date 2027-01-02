import unittest
from unittest import mock

from PyQt6.QtWidgets import QApplication

import perception.desktop_actor as da
from perception.smooth_input import HumanStopGuard, cubic_bezier_points
from ui.guide_overlay import GuideOverlay


class TestSmoothInputAndOverlay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
    def test_cubic_bezier_endpoints_and_arc(self):
        pts = cubic_bezier_points((100, 100), (500, 300), steps=30, arc=0.15)
        self.assertEqual(len(pts), 31)
        self.assertEqual(pts[0], (100, 100))
        self.assertEqual(pts[-1], (500, 300))
        # Midpoint should curve slightly off the straight line due to arc > 0
        mid_x, mid_y = pts[15]
        self.assertNotEqual((mid_x, mid_y), (300, 200))

    def test_human_stop_guard_mouse_drift_and_esc(self):
        pos = [200, 200]
        esc = [False]
        g = HumanStopGuard(tolerance_px=15, cursor_fn=lambda: tuple(pos), esc_fn=lambda: esc[0])

        g.expect(200, 200)
        self.assertFalse(g.check())

        # Tiny jitter within tolerance does not trigger
        pos[0] = 205
        self.assertFalse(g.check())

        # Real human mouse move > tolerance triggers immediately
        pos[0] = 230
        self.assertTrue(g.check())
        self.assertEqual(g.reason, "mouse")

        # Reset and verify Esc trigger
        g.reset()
        pos[0] = 200
        g.expect(200, 200)
        self.assertFalse(g.check())
        esc[0] = True
        self.assertTrue(g.check())
        self.assertEqual(g.reason, "esc")

    def test_guide_overlay_draw_and_clear(self):
        ov = GuideOverlay()
        self.addCleanup(ov.deleteLater)
        ov.highlight_box((100, 100, 200, 60), label="测试框", tone="accent", duration_ms=3000)
        ov.arrow((50, 50), (120, 100), label="点这里", tone="mint", duration_ms=3000)
        ov.callout((100, 100), 1, "步骤 1", tone="amber", duration_ms=3000)
        ov.push_trail(80, 80)
        ov.push_trail(95, 90)
        ov.repaint()
        self.app.processEvents()
        self.assertTrue(ov.isVisible())
        ov.clear()
        self.assertFalse(ov.isVisible())

    @unittest.skipUnless(da.IS_WIN, "Windows only")
    def test_desktop_actor_smooth_click_and_human_stop(self):
        trail = []
        actor = da.DesktopActor(min_click_interval=0.5, on_trail=lambda x, y: trail.append((x, y)))
        at = [100, 100]
        with mock.patch.object(da, "_user32") as u, mock.patch.object(actor, "_own_windows_at", return_value=[]), \
                mock.patch("perception.window_tracker.window_at", return_value={"hwnd": 7}), \
                mock.patch("perception.desktop_actor.time.sleep"):
            u.GetAsyncKeyState.return_value = 0
            u.SetCursorPos.side_effect = lambda x, y: at.__setitem__(slice(None), [x, y])
            u.GetCursorPos.side_effect = lambda p: (setattr(p._obj, "x", at[0]), setattr(p._obj, "y", at[1]))
            ok, why = actor.click(300, 260, 7, "测试按钮")
            self.assertTrue(ok, why)
            self.assertGreater(len(trail), 10)
            self.assertEqual(u.mouse_event.call_count, 2)

        # Now simulate human nudging mouse far away mid-glide -> aborts without clicking
        actor2 = da.DesktopActor(min_click_interval=0.5)
        at2 = [100, 100]
        calls = [0]

        def set_pos(x, y):
            calls[0] += 1
            at2[:] = [x + 80, y + 80] if calls[0] == 3 else [x, y]

        with mock.patch.object(da, "_user32") as u, mock.patch.object(actor2, "_own_windows_at", return_value=[]), \
                mock.patch("perception.window_tracker.window_at", return_value={"hwnd": 7}), \
                mock.patch("perception.desktop_actor.time.sleep"):
            u.GetAsyncKeyState.return_value = 0
            u.SetCursorPos.side_effect = set_pos
            u.GetCursorPos.side_effect = lambda p: (setattr(p._obj, "x", at2[0]), setattr(p._obj, "y", at2[1]))
            ok, why = actor2.click(300, 260, 7, "测试按钮")
            self.assertFalse(ok)
            self.assertIn("鼠标", why)
            u.mouse_event.assert_not_called()

    def test_highpass_80hz_blocks_rumble_keeps_speech(self):
        import numpy as np
        from perception.local_asr import _highpass_80hz

        sr = 16000
        t = np.arange(sr // 2, dtype=np.float32) / sr
        rumble = (12000.0 * np.sin(2 * np.pi * 20.0 * t) + 5000.0).astype(np.int16)
        speech = (12000.0 * np.sin(2 * np.pi * 1000.0 * t)).astype(np.int16)

        r_out = np.frombuffer(_highpass_80hz(rumble.tobytes()), dtype=np.int16).astype(np.float32)
        s_out = np.frombuffer(_highpass_80hz(speech.tobytes()), dtype=np.int16).astype(np.float32)

        r_rms_in = float(np.sqrt(np.mean(rumble.astype(np.float32) ** 2)))
        r_rms_out = float(np.sqrt(np.mean(r_out[200:-200] ** 2)))
        s_rms_in = float(np.sqrt(np.mean(speech.astype(np.float32) ** 2)))
        s_rms_out = float(np.sqrt(np.mean(s_out[200:-200] ** 2)))

        self.assertLess(r_rms_out / r_rms_in, 0.20)
        self.assertGreater(s_rms_out / s_rms_in, 0.85)

    def test_voice_start_prewarms_engine(self):
        from perception.voice_controller import VoiceInputMixin

        class DummyPet:
            def show(self): pass
            def show_critique(self, msg): pass
            def set_voice_listening(self, on): pass

        class DummyController(VoiceInputMixin):
            def __init__(self):
                self._voice_stream = None
                self._voice_chunks = []
                self._voice_recording = False
                self._voice_transcribing = False
                self._is_analyzing = False
                self._voice_context = None
                self.pet = DummyPet()
                self.config_mgr = {"asr_provider": "tencent", "tencent_secret_id": "id", "tencent_secret_key": "k"}
                self.logger = mock.Mock()
                self.voice_timeout_timer = mock.Mock()
                self.engine = mock.Mock()

        c = DummyController()
        fake_sd = mock.Mock()
        with mock.patch.dict("sys.modules", {"sounddevice": fake_sd}), \
                mock.patch("perception.voice_controller.get_foreground_window_info", return_value={"is_self": True}):
            c._start_voice_input()
        c.engine.expect_reply.assert_called_once()


if __name__ == "__main__":
    unittest.main()
