import io
import json
import unittest
from unittest import mock

from PIL import Image

from brain.acp_control import (
    AcpControlSession,
    StreamingReplyFilter,
    discover_agy_binary,
    parse_skydive_plan,
    pcm16_to_wav_bytes,
)
from perception.uia_som import (
    DualLaneBfsQueue,
    UiElement,
    format_elements_manifest,
    lookup_som_center,
    render_som_jpeg,
)


class TestUiaSomAndAcp(unittest.TestCase):
    def test_dual_lane_bfs_prioritizes_document_controls(self):
        q = DualLaneBfsQueue(max_visited=50, collect_cap=20)
        for i in range(5):
            q.push(f"chrome_{i}", 1, False)
            q.push(f"doc_{i}", 2, True)
        order = []
        while True:
            nxt = q.pop_next()
            if nxt is None:
                break
            order.append(nxt[0])
        # First 2 pops should be from doc lane before 1 from chrome lane
        self.assertEqual(order[:3], ["doc_0", "doc_1", "chrome_0"])

    def test_render_som_jpeg_and_manifest_and_lookup(self):
        buf = io.BytesIO()
        Image.new("RGB", (640, 360), (245, 245, 245)).save(buf, format="JPEG")
        base_jpg = buf.getvalue()

        els = [
            UiElement(som_id=1, name="关闭", role="Button", x=1200, y=100, width=60, height=40),
            UiElement(som_id=2, name="搜索框", role="Edit", x=400, y=100, width=300, height=44, focused=True),
        ]
        self.assertEqual(lookup_som_center(els, 1), (1230, 120))
        self.assertIsNone(lookup_som_center(els, 99))

        manifest = format_elements_manifest(els)
        self.assertIn('[1] Button "关闭"', manifest)
        self.assertIn('[2] Edit "搜索框" [focused]', manifest)

        marked = render_som_jpeg(
            base_jpg,
            els,
            region={"left": 0, "top": 0, "width": 1920, "height": 1080},
            last_click=(0.5, 0.5),
        )
        im_base = Image.open(io.BytesIO(base_jpg)).convert("RGB")
        im_mark = Image.open(io.BytesIO(marked)).convert("RGB")
        self.assertEqual(im_mark.size, (640, 360))
        # Badge near (1200/3, 100/3) = (400, 33) should differ from white background
        self.assertNotEqual(im_mark.getpixel((405, 33)), im_base.getpixel((405, 33)))

    def test_streaming_reply_filter_suppresses_plan_and_json(self):
        flt = StreamingReplyFilter()
        out = []
        for ch in ["好的", "，这就", "点开。\n", "<skyd", "ive_plan>\n", '{"action_batch":{}}', "</skydive_plan>"]:
            piece = flt.push(ch)
            if piece:
                out.append(piece)
        tail = flt.flush()
        if tail:
            out.append(tail)
        joined = "".join(out)
        self.assertIn("好的，这就点开。", joined)
        self.assertNotIn("skydive_plan", joined)
        self.assertNotIn("action_batch", joined)

        flt_json = StreamingReplyFilter()
        self.assertIsNone(flt_json.push('{"action_batch":{}}'))
        self.assertTrue(flt_json.suppressing)

    def test_parse_skydive_plan_variants(self):
        raw = (
            "这就点赞。\n"
            "<skydive_plan>\n"
            '{"heard":"一键三连","action_batch":{"intent":"长按点赞","norm":true,"actions":[{"action":"long_press","som_id":5,"seconds":3.0}],"continue_after":false}}\n'
            "</skydive_plan>"
        )
        parsed = parse_skydive_plan(raw)
        self.assertEqual(parsed["reply"], "这就点赞。")
        self.assertEqual(parsed["heard"], "一键三连")
        self.assertEqual(parsed["action_batch"]["actions"][0]["som_id"], 5)

        fenced = '好的。\n```json\n{"actions":[{"action":"click","at":[500,300]}]}\n```'
        parsed2 = parse_skydive_plan(fenced)
        self.assertEqual(parsed2["reply"], "好的。")
        self.assertEqual(parsed2["action_batch"]["actions"][0]["at"], [500, 300])

    def test_pcm16_to_wav_bytes_header(self):
        wav = pcm16_to_wav_bytes(b"\x01\x00" * 160)
        self.assertEqual(wav[:4], b"RIFF")
        self.assertEqual(wav[8:12], b"WAVE")
        self.assertEqual(len(wav), 44 + 320)

    def test_acp_control_session_som_click_and_type(self):
        statuses = []
        transcripts = []
        ctl = AcpControlSession(
            agy_path="agy.exe",
            on_status=lambda m, r: statuses.append((m, r)),
            on_transcript=lambda t: transcripts.append(t),
        )
        ctl._ready = True
        ctl._session_id = "sess-1"
        ctl._proc = mock.Mock()
        ctl._proc.poll.return_value = None

        els = [UiElement(som_id=3, name="搜索框", role="Edit", x=400, y=200, width=200, height=40)]

        def fake_rpc(method, params, timeout=45.0):
            if method == "session/prompt":
                ctl._active_chunks = [
                    '帮你搜啦。\n<skydive_plan>{"heard":"搜哈Gemi","action_batch":{"actions":[{"action":"click","som_id":3},{"action":"type_text","text":"哈Gemi","press_enter":true}],"continue_after":false}}</skydive_plan>'
                ]
            return {}

        buf = io.BytesIO()
        Image.new("RGB", (640, 360), (50, 50, 50)).save(buf, format="JPEG")
        jpg = buf.getvalue()

        with mock.patch.object(ctl, "_ensure_session", return_value=True), \
                mock.patch.object(ctl, "_rpc", side_effect=fake_rpc), \
                mock.patch("brain.acp_control.get_foreground_window_info", return_value={"hwnd": 1, "process": "chrome.exe", "title": "B站"}), \
                mock.patch("brain.acp_control.last_capture_region", return_value={"left": 0, "top": 0, "width": 1920, "height": 1080}), \
                mock.patch("brain.acp_control.capture_screen_jpeg", return_value=(jpg, "b64")), \
                mock.patch("brain.acp_control.extract_foreground_elements", return_value=els), \
                mock.patch("brain.acp_control.click_at", return_value=True) as mock_click, \
                mock.patch("brain.acp_control.type_unicode", return_value=True) as mock_type, \
                mock.patch("brain.acp_control.press_hotkey", return_value=True) as mock_hk:
            ctl._run_turn_loop(None, b"RIFFfakewav")

        self.assertEqual(transcripts, ["搜哈Gemi"])
        # som_id=3 center is (400+100, 200+20) = (500, 220)
        self.assertEqual(mock_click.call_args.args[:2], (500, 220))
        mock_type.assert_called_once()
        mock_hk.assert_called_once_with(["enter"], guard=ctl._guard)
        self.assertEqual(statuses[-1], ("帮你搜啦。", False))

    def test_discover_agy_binary_returns_str_or_none(self):
        res = discover_agy_binary("")
        self.assertTrue(res is None or isinstance(res, str))


if __name__ == "__main__":
    unittest.main()
