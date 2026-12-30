"""「定住画面问她」: the still screen, the game that steps aside for it, the marks in her answer, and who comes first."""
import base64
import io
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("HAGEMI_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image  # noqa: E402

from brain import chat_api, gemini_client as gc, picture_edit as pe, picture_talk as pt  # noqa: E402
from perception import front_window as fw, hotkey_listener as hl, private_view as pv, system_hotkey as sh  # noqa: E402

try:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QApplication
    from ui import ask_picture, snip
    from ui.picture_window import PictureWindow, around, in_part, with_marks
    app = QApplication.instance() or QApplication([])
except ImportError:
    app = None


class Marks(unittest.TestCase):
    def marks(self, *tags):
        return pt.read("[happy] 好。" + "".join(f"[MARK: {t}]" for t in tags)).marks

    def test_every_kind(self):
        a = pt.read("[curious] 我猜在这儿喵~\n[MARK: circle x=590 y=640 r=80 guess 下一个圈]\n[MARK: pin x=100 y=200 机场]"
                    "[MARK: box x1=400 y1=300 x2=100 y2=200 这行][MARK: arrow x1=0 y1=0 x2=500 y2=1000]")
        self.assertEqual(a.text, "[curious] 我猜在这儿喵~")
        self.assertEqual(a.marks, (pt.Mark("circle", (0.59, 0.64, 0.08), "下一个圈", True), pt.Mark("pin", (0.1, 0.2), "机场"),
                                   pt.Mark("box", (0.1, 0.2, 0.4, 0.3), "这行"), pt.Mark("arrow", (0.0, 0.0, 0.5, 1.0))))

    def test_other_ways_of_writing(self):
        self.assertEqual(self.marks("circle, x=0.42, y=0.31, r=0.08, 这里")[0], pt.Mark("circle", (0.42, 0.31, 0.08), "这里"))
        self.assertEqual(self.marks("point x：420 y：310 \"门\"")[0], pt.Mark("pin", (0.42, 0.31), "门"))
        self.assertEqual(self.marks("rect x1=1 y1=2 x2=300 y2=400 label=表头")[0].label, "表头")

    def test_nonsense_is_left_out(self):
        self.assertEqual(self.marks("circle x=420 y=310 这里", "star x=1 y=2", "circle x=1800 y=300 r=50", "pin x=-200 y=5", "circle x=500 y=500 r=0",
                                    "box x1=10 y1=10 x2=10 y2=500", "arrow x1=5 y1=5 x2=6 y2=6", "circle x=a y=b r=c"), ())
        self.assertEqual(self.marks("pin x=1015 y=-10")[0].at, (1.0, 0.0))      # just over the edge
        self.assertEqual(pt.read("[happy] 在这儿 [MARK: circle x=4").text, "[happy] 在这儿")
        self.assertEqual(pt.read("").text, "")

    def test_not_too_many(self):
        self.assertEqual(len(self.marks(*(f"pin x={i * 10} y=5" for i in range(1, 30)))), pt.MOST)
        self.assertEqual(len(self.marks("pin x=1 y=5", "pin x=1 y=5")), 1)

    def test_the_picture_cannot_make_her_do_things(self):
        a = pt.read("[happy] 好的 [SYS: volume_up][CLICK:1,2,x][OPEN: a][REMEMBER: b]【MEMORY: c】喵")
        self.assertEqual((a.text, a.marks), ("[happy] 好的 喵", ()))

    def test_a_wish_to_change_it(self):
        a = pt.read("[happy] 我来改。\n[EDIT: 四周加绿色滤镜，\n中间淡一些] [MARK: pin x=5 y=5]")
        self.assertEqual((a.text, a.edit, a.marks), ("[happy] 我来改。", "四周加绿色滤镜， 中间淡一些", ()))
        a = pt.read("[happy] 我来改。【EDIT：背景换成雪地")         # the end is missing
        self.assertEqual((a.text, a.edit), ("[happy] 我来改。", "背景换成雪地"))
        self.assertEqual(pt.read("[happy] 好 [EDIT: ]"), pt.Answer("[happy] 好"))
        p = pt.prompt((9, 9), "再深一点", [pt.Turn("加滤镜", "我来改", (), "四周加绿", "已经改好了")], edited=True)
        self.assertIn("[EDIT: 四周加绿]（已经改好了）", p)
        self.assertIn("改过的图", p)

    def test_there_and_back(self):
        for m in self.marks("circle x=590 y=640 r=80 guess 下一个圈", "box x1=1 y1=2 x2=300 y2=400 这行", "arrow x1=9 y1=9 x2=500 y2=70", "pin x=3 y=4"):
            self.assertEqual(pt.read("x " + pt.write(m)).marks, (m,))

    def test_what_is_asked(self):
        p = pt.prompt((900, 500), "那第二可能呢", [pt.Turn("下一个圈在哪", "我猜机场", (pt.Mark("pin", (0.5, 0.5), "机场", True),))])
        for part in ("宽 900、高 500", "那第二可能呢", "下一个圈在哪", "[MARK: pin x=500 y=500 guess 机场]"):
            self.assertIn(part, p)
        self.assertIn("没有说话", pt.prompt((9, 9), ""))

    def test_size(self):
        for size, sent in (((300, 150), (900, 450)), ((100, 50), (300, 150)), ((1000, 400), (1000, 400)), ((3840, 2160), (1536, 864))):
            data, told = pt.fit(Image.new("RGB", size))
            self.assertEqual((told, Image.open(io.BytesIO(base64.b64decode(data))).size), (sent, sent))
        self.assertEqual(pt.fit(Image.new("RGB", (3840, 2160)), whole=True)[1][0], pt.WHOLE)

    def test_whole_or_framed(self):
        self.assertIn("整块屏幕", pt.prompt((9, 9), "", whole=True))
        self.assertIn("框了一块", pt.prompt((9, 9), ""))


class Keys(unittest.TestCase):
    def test_reading_them(self):
        self.assertEqual([sh.parse(k) for k in ("Ctrl+F8", "Ctrl+Shift+X", "F7", "Print", "Alt+PgUp")],
                         [(2, 0x77), (6, 0x58), (0, 0x76), (0, 0x2C), (1, 0x21)])
        for bad in ("", "X", "Shift+X", "Space", "Ctrl", "Ctrl+", "Ctrl+Foo", "X+Ctrl", "F99", "Ctrl+中"):
            self.assertIsNone(sh.parse(bad), bad)

    def manager(self, key, got=True):
        with mock.patch.object(hl, "SystemHotkey") as system, mock.patch.object(hl, "keyboard", mock.Mock()), mock.patch.object(hl.sys, "platform", "win32"):
            system.return_value.start.return_value = got
            self.refused = []
            m = hl.GlobalHotkeyManager(lambda: None, on_toggle_voice_input=lambda: None, voice_hotkey="Ctrl+F1", on_ask_picture=lambda: None,
                                       picture_hotkey=key, on_refused=self.refused.append)
            m.start()
            return system.return_value, m

    def test_who_has_it(self):
        self.manager("Ctrl+F8")[0].start.assert_called_once_with("Ctrl+F8")
        self.assertEqual(self.refused, [])
        self.manager("Ctrl+F8", got=False)
        self.assertEqual(self.refused, ["Ctrl+F8"])
        self.manager("Ctrl+F1")[0].start.assert_not_called()        # that is the voice
        self.assertEqual(self.refused, ["Ctrl+F1"])
        self.manager("")[0].start.assert_not_called()
        self.assertEqual(self.refused, [])


def reply(code, said):
    body = {"choices": [{"message": {"content": said}, "finish_reason": "stop"}]} if code == 200 else {"error": {"message": said}}
    return types.SimpleNamespace(status_code=code, text=json.dumps(body), json=lambda: body)


class Asking(unittest.TestCase):
    def engine(self, provider, url="https://openrouter.ai/api/v1", key="k"):
        config = {"api_provider": provider, "api_key": key, "custom_api_url": url, "model": "some-model"}
        e = gc.GeminiCritiqueEngine.__new__(gc.GeminiCritiqueEngine)
        e.config_mgr = types.SimpleNamespace(get=lambda k, d=None: config.get(k, d), config=config)
        e.logger, e.context_memory, e.antigravity_helper = mock.Mock(), mock.Mock(), mock.Mock()
        e._persona_prompt, e._bond_prompt = lambda name: "人设", lambda: ""
        return e

    def test_every_provider_sees_it_once(self):
        for provider, way in (("gemini", "_call_gemini_native"), ("vertex", "_call_vertex_ai"), ("antigravity", "_call_antigravity"),
                              ("openai_compatible", "_call_openai_compatible")):
            e = self.engine(provider)
            with mock.patch.object(e, way, return_value="[happy] 在这儿 [MARK: pin x=500 y=500]") as call:
                a = e.ask_about_picture("PICTURE", (900, 500), "机场在哪")
            call.assert_called_once()
            self.assertEqual((call.call_args.args[2], a.text, len(a.marks), a.failed), ("PICTURE", "[happy] 在这儿", 1, False))
            kept = str(e.context_memory.mock_calls)                 # the words are remembered, nothing else
            self.assertIn("在这儿", kept)
            self.assertNotIn("PICTURE", kept)
            self.assertNotIn("MARK", kept)

    def wish(self, e, question, said="[happy] 我来改，稍等喵~ [EDIT: 四周加一层绿色滤镜]"):
        with mock.patch.object(e, {"gemini": "_call_gemini_native", "antigravity": "_call_antigravity"}.get(e.provider, "_call_openai_compatible"),
                               return_value=said) as call:
            a = e.ask_about_picture("PICTURE", (900, 500), question)
        call.assert_called_once()
        return a

    def test_she_decides_to_change_it(self):
        a = self.wish(self.engine("gemini"), "四周加绿色滤镜")
        self.assertEqual((a.text, a.edit, a.marks), ("[happy] 我来改，稍等喵~", "四周加一层绿色滤镜", ()))
        self.assertEqual(self.wish(self.engine("gemini"), "").edit, "")          # nobody has asked for it

    def test_where_it_cannot_be_done(self):
        for url in ("http://localhost:1234/v1", "https://api.deepseek.com/v1"):
            a = self.wish(self.engine("openai_compatible", url), "四周加绿色滤镜")
            self.assertEqual((a.text, a.edit, a.failed), (pe.UNABLE, "", False))
        self.assertEqual(len(self.wish(self.engine("openai_compatible", "http://localhost:1234/v1"), "机场在哪", "[happy] 这儿 [MARK: pin x=5 y=5]").marks), 1)
        e = self.engine("antigravity")
        e.antigravity_helper.can_search.return_value = False
        self.assertEqual(self.wish(e, "加滤镜").text, pe.UNABLE)

    PNG = io.BytesIO()
    Image.new("RGB", (64, 48), "green").save(PNG, format="PNG")
    PNG = base64.b64encode(PNG.getvalue()).decode()

    def edit(self, e, answer, status=200):
        r = types.SimpleNamespace(status_code=status, text=json.dumps(answer), json=lambda: answer)
        with mock.patch.object(pe.requests, "post", return_value=r) as post, mock.patch("brain.token_tracker.TokenTracker") as count:
            try:
                return e.edit_picture(Image.new("RGB", (900, 600)), "加滤镜")
            finally:
                self.post, self.count = post, count
                self.assertEqual(post.call_count, 1)        # never a second time

    def test_ways_of_changing_it(self):
        google = {"candidates": [{"content": {"parts": [{"text": "好"}, {"inlineData": {"mimeType": "image/png", "data": self.PNG}}]}}],
                  "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 1000}}
        self.assertEqual(self.edit(self.engine("gemini", key="SECRET"), google).size, (64, 48))
        self.assertIn(f"/{pe.MODELS['gemini']}:generateContent", self.post.call_args.args[0])
        self.assertNotIn("SECRET", self.post.call_args.args[0])
        parts = self.post.call_args.kwargs["json"]["contents"][0]["parts"]
        self.assertIn("加滤镜", parts[1]["text"])
        self.assertAlmostEqual(self.count.return_value.record.call_args.kwargs["cost_usd"], 0.0315)

        e = self.engine("vertex")
        e.vertex_auth = mock.Mock()
        e.vertex_auth.get_auth.return_value = ("T", "proj", "", "")
        self.assertEqual(self.edit(e, google).size, (64, 48))
        self.assertIn("/projects/proj/locations/global/", self.post.call_args.args[0])

        for url, where in (("https://api.openai.com/v1", "https://api.openai.com/v1/images/edits"), ("https://openrouter.ai/api/v1", "https://openrouter.ai/api/v1/images")):
            self.assertEqual(self.edit(self.engine("openai_compatible", url), {"data": [{"b64_json": self.PNG}]}).size, (64, 48))
            self.assertEqual(self.post.call_args.args[0], where)
        with self.assertRaises(pe.Trouble):
            self.engine("openai_compatible", "http://localhost:1/v1").edit_picture(Image.new("RGB", (9, 9)), "加滤镜")

    def test_what_goes_wrong_with_it(self):
        for status, answer, say in ((429, {"error": {"message": "Quota exceeded, limit: 0"}}, pe.NO_QUOTA), (503, {}, pe.CROWDED), (404, {}, pe.NO_MODEL),
                                    (400, {"error": {"code": "moderation_blocked"}}, pe.REFUSED), (400, {"error": "API key not valid k"}, pe.NO_KEY),
                                    (200, {"candidates": [{"finishReason": "IMAGE_SAFETY"}]}, pe.REFUSED), (200, {"candidates": [{"finishReason": "STOP"}]}, pe.BROKEN),
                                    (200, {"candidates": [{"content": {"parts": [{"inlineData": {"data": "bm90IGEgcGljdHVyZQ=="}}]}}]}, pe.BROKEN)):
            with self.assertRaises(pe.Trouble) as t:
                self.edit(self.engine("gemini", key="SECRET"), answer, status)
            self.assertEqual(t.exception.say, say, (status, answer))
        for e, say in ((TimeoutError("agy 在 180 秒内没有答复"), pe.SLOW), (RuntimeError("Quota limit reached"), pe.NO_QUOTA), (gc.Unsupported("x"), pe.OLD_AGY)):
            engine = self.engine("antigravity")
            engine.antigravity_helper.session.edit_picture.side_effect = e
            with self.assertRaises(pe.Trouble) as t:
                engine.edit_picture(Image.new("RGB", (9, 9)), "加滤镜")
            self.assertEqual(t.exception.say, say)

    def test_size_for_openai(self):
        for size in ((900, 600), (40, 400), (2560, 1440), (300, 20), (1700, 1700), (3000, 1000)):
            w, h = map(int, pe._openai_size(size).split("x"))
            self.assertTrue(w % 16 == h % 16 == 0 and max(w, h) <= 3840 and 655_360 <= w * h <= 8_294_400 and max(w, h) <= 3 * min(w, h), (size, w, h))

    def test_not_remembered_when_nobody_waits(self):
        e = self.engine("gemini")
        with mock.patch.object(e, "_call_gemini_native", return_value="[happy] 在这儿"):
            e.ask_about_picture("P", (9, 9), "?", wanted=lambda: False)
        self.assertEqual(e.context_memory.mock_calls, [])

    def test_no_key(self):
        self.assertTrue(self.engine("gemini", key="").ask_about_picture("P", (9, 9)).failed)

    def ask(self, *answers, **kw):
        e, self.sent = self.engine("openai_compatible", **kw), []

        def post(url, json=None, **_):
            self.sent.append(__import__("json").dumps(json))
            return answers[min(len(self.sent), len(answers)) - 1]
        with mock.patch.object(chat_api.requests, "post", side_effect=post), mock.patch("brain.token_tracker.TokenTracker", mock.Mock()), \
                mock.patch.dict(chat_api._fits, clear=True), mock.patch.object(chat_api.lm_studio, "off", return_value=False):
            return e.ask_about_picture("PICTURE", (9, 9), "这是什么")

    def test_a_model_that_cannot_see(self):
        for code, said in ((404, "No endpoints found that support image input"), (400, "Invalid content type. image_url is only supported by certain models."),
                           (400, "unknown variant `image_url`, expected `text`")):
            a = self.ask(reply(code, said))
            self.assertEqual((a.text, a.failed), (pt.CANNOT_SEE, True), said)
        self.assertNotEqual(self.ask(reply(400, "image too large")).text, pt.CANNOT_SEE)
        self.assertEqual(self.ask(reply(200, "[NO_PICTURE]")).text, pt.CANNOT_SEE)

    def test_a_blind_model_here_does_not_guess(self):
        a = self.ask(reply(400, "Model does not support images"), url="http://localhost:1234/v1")
        self.assertEqual(a.text, pt.CANNOT_SEE)
        self.assertTrue(all("PICTURE" in s for s in self.sent))     # never the question without the picture


def frame(size=(800, 400), box=None, private=(), keys=(), color="white", front=0, exclusive=False, full=True):
    raw = types.SimpleNamespace(width=size[0], height=size[1], bgra=Image.new("RGBA", size, color).tobytes("raw", "BGRA"))
    return snip.Frame(raw, box or {"left": 0, "top": 0, "width": size[0], "height": size[1]}, [list(private)], list(keys), front, exclusive, full)


BANK, KEYS = pv.Window((100, 100, 200, 200), True, False), pv.Window((300, 100, 400, 200), True, False)


def drag(hold, a, b, button=None):
    button = button or Qt.MouseButton.LeftButton
    for kind, at, fn in ((QEvent.Type.MouseButtonPress, a, hold.mousePressEvent), (QEvent.Type.MouseMove, b, hold.mouseMoveEvent),
                         (QEvent.Type.MouseButtonRelease, b, hold.mouseReleaseEvent)):
        fn(QMouseEvent(kind, QPointF(*at), QPointF(*at), button, button, Qt.KeyboardModifier.NoModifier))


@unittest.skipIf(app is None, "needs PyQt6")
class Still(unittest.TestCase):
    def test_private_windows(self):
        f = frame(private=[BANK, KEYS], keys=[KEYS])
        seen = [[i.getpixel((x, 105)) == (255, 255, 255) for x in (50, 150, 350)] for i in (f.shut, f.bare)]
        self.assertEqual(seen, [[True, False, False], [True, True, False]])     # the user may show the bank, never the keys
        self.assertEqual([f.hides(p) for p in ((0, 0, 800, 400), (90, 90, 150, 150), (250, 50, 500, 300))], [True, True, False])
        self.assertIsNone(frame(private=[KEYS], keys=[KEYS]).bare)

    def test_other_screen_and_points(self):
        there = pv.Window((-900, 50, -800, 100), True, False)
        shut = frame((2000, 1000), {"left": -1000, "top": 0, "width": 1000, "height": 500}, [there]).shut
        self.assertEqual([shut.getpixel(p) == (255, 255, 255) for p in ((190, 150), (210, 150), (390, 150), (410, 150))], [True, False, False, True])

    def test_dark(self):
        self.assertTrue(frame(color="black").dark())
        self.assertFalse(frame().dark())

    def test_keys_are_found_by_the_same_rule(self):
        got = []
        with mock.patch.object(pv.sys, "platform", "win32"), mock.patch.object(pv, "_windows_win32", side_effect=lambda secret: got.append(secret) or []):
            pv.windows_on_screen(only_keys=True)
            pv.windows_on_screen()
        self.assertEqual([[s("a.exe", t) for t in ("config.json - VS Code", "登录")] for s in got], [[True, False], [True, True]])

    full = None

    def take(self, spot, windows):
        """Two screens side by side, the second with more pixels than points."""
        self.order = []
        grabbed = types.SimpleNamespace(width=100, height=100, bgra=Image.new("RGBA", (100, 100), "white").tobytes())
        sct = mock.MagicMock(monitors=[{}, {"left": 0, "top": 0, "width": 50, "height": 50}, {"left": 50, "top": 0, "width": 50, "height": 50}])
        sct.__enter__.return_value = sct
        sct.grab.side_effect = lambda box: self.order.append(box["left"]) or grabbed
        with mock.patch.object(snip.mss, "mss", return_value=sct), mock.patch.object(snip, "_mouse", return_value=spot), \
                mock.patch.object(snip.private_view, "windows_on_screen", side_effect=windows), \
                mock.patch.object(snip.front_window, "current", return_value=7), \
                mock.patch.object(snip.front_window, "full_screen_spot", return_value=self.full), mock.patch.object(snip.front_window, "exclusive_game", return_value=False):
            return snip.take()

    def test_the_screen_where_the_user_is(self):
        self.assertEqual((self.take((60, 10), lambda *a, **k: []).box["left"], self.order), (50, [50]))
        self.assertEqual(self.take((10, 10), lambda *a, **k: []).box["left"], 0)
        self.assertEqual(self.take((999, 999), lambda *a, **k: []).box["left"], 0)

    def test_a_private_window_that_comes_up_meanwhile(self):
        calls = []

        def windows(*_a, **k):
            calls.append(k)
            return [pv.Window((50, 0, 75, 50), True, False)] if len(calls) == 2 else []
        f = self.take((60, 10), windows)
        self.assertNotEqual(f.shut.getpixel((10, 10)), (255, 255, 255))
        self.assertEqual(f.shut.getpixel((90, 10)), (255, 255, 255))

    def test_no_picture_rather_than_a_private_one(self):
        with self.assertRaises(OSError):
            self.take((0, 0), mock.Mock(side_effect=OSError("EnumWindows failed")))

    def test_a_game_that_fills_a_screen_counts_more_than_the_mouse(self):
        self.assertFalse(self.take((10, 10), lambda *a, **k: []).full)
        self.full = (60, 10)
        f = self.take((10, 10), lambda *a, **k: [])
        self.assertEqual((f.box["left"], f.full), (50, True))

    # ---- its window ----
    def hold(self, size=(1600, 1600), **kw):
        h = snip.Hold(frame(size, **kw))
        h.setGeometry(0, 0, 800, 800)
        h.open()
        self.over, self.asked = [], []
        h.given_up.connect(self.over.append)
        h.asked.connect(self.asked.append)
        self.addCleanup(h.shut_down)
        return h

    def test_whole_framed_and_whole_again(self):
        h = self.hold()                         # as on a scaled screen: two pixels to a point
        shot = h.shot()
        self.assertEqual((shot.whole, shot.image.size, shot.corner, shot.size), (True, (1600, 1600), (0, 0), (800, 800)))
        self.assertTrue(h.row.b_whole.isHidden())
        drag(h, (300, 200), (100, 100))
        shot = h.shot()
        self.assertEqual((shot.whole, shot.image.size, shot.corner, shot.size), (False, (400, 200), (100, 100), (200, 100)))
        self.assertFalse(h.row.b_whole.isHidden() or h.row.isHidden())
        drag(h, (700, 700), (1300, 1300))       # another one, over the edge
        self.assertEqual(h.shot().image.size, (200, 200))
        drag(h, (50, 50), (52, 51))             # a click
        self.assertTrue(h.shot().whole)
        drag(h, (300, 200), (100, 100))
        h.row.b_whole.click()
        self.assertTrue(h.shot().whole)
        self.assertEqual((self.over, self.asked), ([], []))

    def test_only_a_frame_on_the_desktop(self):
        h = self.hold(full=False)
        self.assertTrue(h.row.isHidden())
        h._send()
        drag(h, (50, 50), (52, 51))             # a click frames nothing, and is not the whole screen either
        self.assertTrue(h.row.isHidden())
        self.assertEqual((h.ready(), self.asked), (False, []))
        for a, b in (((300, 200), (100, 100)), ((10, 10), (790, 80)), ((10, 700), (400, 790)), ((10, 10), (200, 790)), ((600, 10), (790, 790))):
            drag(h, a, b)
            self.assertFalse(h.row.isHidden())
            self.assertTrue(h.row.b_whole.isHidden() and h.rect().contains(h.row.geometry()))
            self.assertFalse(QRectF(h.row.geometry()).intersects(h.framed), (a, b))
        framed = QRectF(h.framed)
        drag(h, (50, 50), (52, 51))
        self.assertEqual((h.framed, h.row.isHidden(), h.shot().whole), (framed, False, False))
        drag(h, (0, 0), (800, 800))             # everything: the line has to lie over it
        self.assertTrue(h.rect().contains(h.row.geometry()))
        self.assertFalse(h.shot().whole)
        h._send()
        self.assertEqual(self.asked, [""])

    def test_the_keyboard_is_elsewhere(self):
        h = self.hold()
        h._was_ours = False
        with mock.patch.object(h, "activateWindow") as ask, mock.patch.object(snip.QApplication, "activeWindow", return_value=None):
            h._look_round()
            self.assertNotIn("点一下", h.row.note.text())
            for _ in range(5):
                h._look_round()
            ask.assert_called_once()
            self.assertIn("点一下", h.row.note.text())
            h.status("正在倾听")
            self.assertEqual(h.row.note.text(), "正在倾听")
            h.status("")
        with mock.patch.object(snip.QApplication, "activeWindow", return_value=h):
            h._look_round()
        self.assertNotIn("点一下", h.row.note.text())
        self.assertEqual(self.over, [])

    def test_asking_and_leaving(self):
        h = self.hold()
        h.row.line.setText(" 小地图在哪 ")
        h._send()
        self.assertEqual(self.asked, ["小地图在哪"])
        drag(h, (50, 50), (52, 51), Qt.MouseButton.RightButton)
        h.close()
        h._end.timeout.emit()
        self.assertEqual(self.over, [False] * 3)

    def test_the_user_goes_elsewhere(self):
        h = self.hold()
        with mock.patch.object(snip.QApplication, "activeWindow", return_value=None):
            h._was_ours = False
            h._look_round()
            self.assertEqual(self.over, [])     # it has not come to the front yet
            h._was_ours = True
            h._look_round()
        self.assertEqual(self.over, [True])

    def test_shown_this_once(self):
        h = self.hold((800, 800), private=[BANK, KEYS], keys=[KEYS])
        self.assertFalse(h.row.b_open.isHidden() or h.shot().private)
        self.assertNotIn(int(h.winId()), pv._kept_out)
        drag(h, (500, 500), (700, 700))
        self.assertTrue(h.row.b_open.isHidden())
        drag(h, (90, 90), (450, 250))
        self.assertFalse(h.row.b_open.isHidden())
        h.row.b_open.click()
        shot = h.shot()
        self.assertTrue(shot.private and h.row.b_open.isHidden())
        self.assertEqual([shot.image.getpixel(p) == (255, 255, 255) for p in ((60, 60), (260, 60))], [True, False])
        self.assertIn(int(h.winId()), pv._kept_out)
        drag(h, (500, 500), (700, 700))
        self.assertFalse(h.shot().private)

    def test_the_line_keeps_out_of_the_way(self):
        h = self.hold()
        body = QRect(600, 500, 150, 280)
        h.stands_at(body)
        self.assertFalse(h.row.geometry().intersects(body))
        self.assertTrue(h.rect().contains(h.row.geometry()))
        h.framed = QRectF(h.row.geometry())
        h.place_row()
        r = QRectF(h.row.geometry()) & h.framed
        self.assertLess(r.width() * r.height(), 0.2 * h.framed.width() * h.framed.height())

    def test_from_close_by(self):
        size, circle, pin = (2000, 1000), pt.Mark("circle", (0.9, 0.8, 0.02)), pt.Mark("pin", (0.95, 0.9))
        part = around((circle, pin), size)
        self.assertEqual((part, around((circle, pt.Mark("pin", (0.1, 0.1))), size), around((), size)), ((1600, 600, 2000, 1000), None, None))
        self.assertEqual([[round(v, 3) for v in in_part(m, part, size).at] for m in (circle, pin)], [[0.5, 0.5, 0.1], [0.75, 0.75]])
        talk = ask_picture.Talk(snip.Shot(Image.new("RGB", size), (0, 0), size, True))
        talk.marks = (circle, pin)
        w = PictureWindow(talk)
        self.assertEqual(w.image.size, (400, 400))
        w.b_part.click()
        self.assertEqual((w.image.size, w.view.marks), (size, talk.marks))
        talk.shot = talk.shot._replace(whole=False)             # what the user has framed is shown as it is
        self.assertIsNone(PictureWindow(talk).part)

    def test_the_picture_with_marks(self):
        out = with_marks(Image.new("RGB", (200, 100), "white"), (pt.Mark("circle", (0.5, 0.5, 0.2), "这里"), pt.Mark("pin", (0.1, 0.9), "", True),
                                                                 pt.Mark("arrow", (0.1, 0.1, 0.4, 0.4)), pt.Mark("box", (0.8, 0.1, 1.0, 0.3), "右上")))
        self.assertEqual((out.width(), out.height()), (800, 400))
        self.assertNotEqual(out.pixelColor(400 + 160, 200).name(), "#ffffff")       # on the circle
        self.assertEqual(out.pixelColor(400, 200).name(), "#ffffff")                # in its middle


@unittest.skipUnless(sys.platform == "win32", "needs Windows")
class InFront(unittest.TestCase):
    def test_what_fills_the_screen(self):
        def spot(rect, facts, zoomed=False, stem="a"):
            user32 = mock.Mock()
            user32.IsZoomed.return_value = zoomed

            def rect_of(_h, r):
                r._obj.left, r._obj.top, r._obj.right, r._obj.bottom = rect
                return 1
            user32.GetWindowRect.side_effect = rect_of
            with mock.patch.object(fw, "_user32", return_value=user32), mock.patch("perception.fullscreen._facts", return_value=(facts, 1)), \
                    mock.patch("perception.fullscreen._stem", return_value=stem), mock.patch("perception.fullscreen.screens", return_value=[(0, 0, 1000, 800)]):
                return fw.full_screen_spot(7)
        self.assertEqual(spot((0, 0, 1000, 800), True), (500, 400))
        self.assertIsNone(spot((-8, -8, 1008, 808), True, zoomed=True))         # maximised, without a title bar of Windows' own
        self.assertIsNone(spot((-8, -8, 1008, 768), False, zoomed=True))
        self.assertIsNone(spot((100, 100, 600, 500), False))
        self.assertIsNone(spot((0, 0, 1000, 800), True, stem="explorer"))       # the desktop itself

    def test_on_a_mac(self):
        info = {"process": "Keynote", "rect": {"left": 0, "top": 0, "width": 1000, "height": 800}}
        with mock.patch.object(fw.sys, "platform", "darwin"), mock.patch("perception.fullscreen.screens", return_value=[(0, 0, 1000, 800)]), \
                mock.patch("perception.window_tracker.get_foreground_window_info", return_value=info):
            self.assertEqual(fw.full_screen_spot(7), (500, 400))
            info["rect"]["height"] = 700
            self.assertIsNone(fw.full_screen_spot(7))
            info["rect"] = None
            self.assertIsNone(fw.full_screen_spot(7))

    def test_each_call_once(self):
        user32 = mock.Mock()
        with mock.patch.object(fw, "_user32", return_value=user32):
            user32.IsIconic.return_value = 1
            fw.put_aside(7)
            fw.bring_back(7)
            self.assertEqual([c.args[1] for c in user32.ShowWindowAsync.call_args_list], [6, 9])
            user32.IsIconic.return_value = 0    # one that is only behind is not made another size
            fw.bring_back(7)
            self.assertEqual((user32.ShowWindowAsync.call_count, user32.SetForegroundWindow.call_count), (2, 2))
            fw.bring_back(0)
            fw.put_aside(0)
            self.assertEqual(user32.SetForegroundWindow.call_count, 2)


@unittest.skipIf(app is None, "needs PyQt6")
class First(unittest.TestCase):
    """The talk about a picture among everything else she does."""

    def setUp(self):
        self.cfg = {"picture_hotkey": "Ctrl+Alt+S"}
        c = self.c = mock.Mock(_is_analyzing=False, _analyze_seq=0, _reviewing=0, _unanswered="", _is_sleeping=False, _voice_recording=False,
                               _voice_transcribing=False, _opened_turn=0, _game_hwnd=0, _click_through=False)
        c.engine.timeout, c.live, c.make_way_for_user.return_value = 30, None, True
        c.config_mgr.get = lambda k, d=None: self.cfg.get(k, d)
        pet = c.pet
        self.shown = True
        pet.isVisible.side_effect = lambda: self.shown
        pet.set_sprite_enabled.side_effect = lambda on: setattr(self, "shown", on)
        pet._move_locked = False
        pet.geometry.return_value, pet.pos.return_value = QRect(100, 100, 100, 200), QPoint(100, 100)
        pet.width.return_value, pet.height.return_value = 100, 200
        pet._bubble_anchor.return_value = (QPoint(150, 100), QRect(120, 100, 60, 200))

        def stop():
            c._analyze_seq += 1
            c._is_analyzing = False
        c._stop_thinking.side_effect = stop
        self.asked, self.threads = [], []

        def look(picture, size, question, turns, wanted, whole, edited):
            self.asked.append((question, len(turns)))
            self.whole, self.edited = whole, edited
            return self.answer
        c.engine.ask_about_picture = look
        self.answer = pt.Answer("[happy] 在这儿", (pt.Mark("pin", (0.5, 0.5), "", True),))
        self.through, self.front = [], mock.Mock()
        self.front.exclusive_game.return_value = False
        self.front.gone.return_value = False
        self.front.current.return_value = 7
        self.front.full_screen_spot.side_effect = lambda h: (1, 1) if h == 7 else None
        for p in (mock.patch.object(ask_picture.threading, "Thread", lambda target, daemon=None: types.SimpleNamespace(start=lambda: self.threads.append(target), join=lambda s: None)),
                  mock.patch.object(ask_picture.click_through, "apply", lambda w, on: self.through.append(on)),
                  mock.patch.object(ask_picture, "front_window", self.front), mock.patch.object(snip, "warm_up")):
            p.start()
            self.addCleanup(p.stop)
        self.p = ask_picture.AskPicture(c)
        self.addCleanup(self.p.stop)

    def press(self, **kw):
        self.p._on_key(frame(**kw))
        return self.p.hold

    def work(self):
        self.threads.pop(0)()
        app.processEvents()

    def said(self):
        return [a.args[0] for a in self.c._on_critique_ready.call_args_list]

    def marked(self):
        """Asked and answered; the picture is kept."""
        self.press().asked.emit("机场在哪")
        self.work()
        return self.p.last

    # ---- question and answer ----
    def test_words_first_and_then_the_picture(self):
        h = self.press()
        h.asked.emit("机场在哪")
        self.assertIsNone(self.p.hold)          # the screen is free while she thinks
        self.assertTrue(self.p.asking())
        self.work()
        self.assertEqual((self.asked, self.whole), ([("机场在哪", 0)], True))
        self.c._on_critique_ready.assert_called_once_with("[happy] 在这儿", ("看图",), "图上标好了，右键我就能看。")
        self.assertEqual(self.c.speaker.speak_async.call_args.args, ("图上标好了，右键我就能看。",))
        self.assertIsNone(self.p.window)
        self.c.tray.act_seen.setVisible.assert_called_with(True)
        self.assertTrue(self.p.takes_reply("看图"))
        w = self.p.window
        self.assertEqual((w.words.text(), len(w.view.marks)), ("在这儿", 1))
        self.assertIn("猜", w.note.text())
        self.answer = pt.Answer("[happy] 不用标")
        w.line.setText("那为什么")
        w._send()
        self.assertTrue(w.view.looking)
        self.work()
        self.assertEqual((self.asked[-1], w.words.text(), len(w.view.marks)), (("那为什么", 1), "不用标", 1))      # the last marks stay
        self.assertEqual(self.c._on_critique_ready.call_args.args, ("[happy] 不用标", (), ""))        # no reminder: it is before the user

    def test_nothing_marked(self):
        self.answer = pt.Answer("[happy] 是番茄炒蛋")
        self.press().asked.emit("")
        self.assertTrue(self.c._unanswered)     # an answer the user waits for: a recording does not drop it
        self.work()
        self.c._on_critique_ready.assert_called_once_with("[happy] 是番茄炒蛋", (), "")
        self.assertEqual((self.p.last, self.p._talk, self.p.takes_reply("看图")), (None, None, False))

    def test_one_picture_is_kept(self):
        first = self.marked()
        self.assertTrue(self.p._forget.isActive())
        second = self.marked()
        self.assertIsNot(first, second)
        self.assertIs(self.p.last, second)
        self.p._forget.timeout.emit()
        self.assertIsNone(self.p.last)
        self.c.tray.act_seen.setVisible.assert_called_with(False)

    def test_what_opens_it(self):
        self.p.last = object()
        with mock.patch.object(self.p, "show_last") as show:
            for said in ("看图", "看图吧", "给我看看你标的图", "看你标好的图", "看看你改好的图"):
                self.assertTrue(self.p.takes_reply(said), said)
            for said in ("看图说话", "看", "这张图是什么", "帮我找张图"):
                self.assertFalse(self.p.takes_reply(said), said)
            self.assertEqual(show.call_count, 5)
        self.p.last = None

    def test_window_closed_while_she_looks(self):
        self.marked()
        self.p.show_last()
        self.p.window._send()
        self.p.window.close()
        self.assertFalse(self.c._is_analyzing)
        self.work()
        self.assertEqual((len(self.said()), self.p.window), (1, None))

    def test_a_second_question_joins_the_first(self):
        self.press().asked.emit("这是什么")
        self.p.also("贵不贵")                   # said to her in the ordinary way
        self.work()
        self.assertEqual(self.said(), [])
        self.work()
        self.assertEqual((self.asked[-1][0], len(self.said())), ("这是什么\n贵不贵", 1))

    def test_another_picture(self):
        self.press().asked.emit("这是什么")
        h = self.press()
        self.assertTrue(self.p.asking())        # still wanted, as long as nothing else is asked
        self.assertIn("上一张", h.row.note.text())
        h.asked.emit("那这个呢")
        self.work()
        self.assertEqual(self.said(), [])
        self.work()
        self.assertEqual((self.asked[-1][0], len(self.said())), ("那这个呢", 1))

    def test_no_answer(self):
        self.answer = pt.Answer(pt.CANNOT_SEE, (), True)
        self.marked()
        self.assertEqual(self.c._on_critique_ready.call_args.args, (pt.CANNOT_SEE, ("再问一次",), ""))
        self.assertIsNone(self.p.last)
        self.answer = pt.Answer("[happy] 好了")
        self.assertTrue(self.p.takes_reply("再问一次"))
        self.work()
        self.assertEqual(self.asked[-1], ("机场在哪", 0))
        self.assertFalse(self.p.takes_reply("再问一次"))

    def test_unheard_and_unseen(self):
        self.c._is_sleeping = True
        self.marked()
        self.assertEqual(self.said(), [])
        self.c.speaker.speak_async.assert_not_called()
        self.assertEqual(self.p.window.words.text(), "在这儿")

    # ---- the picture changed ----
    def change(self, h=None):
        self.answer = pt.Answer("[happy] 我来改，稍等喵~", (), False, "四周加绿色滤镜")
        self.made, self.wishes = Image.new("RGB", (300, 200), "green"), []

        def edit(image, wish, wanted):
            self.wishes.append((image, wish))
            self.wanted = wanted
            if isinstance(self.made, Exception):
                raise self.made
            return self.made
        self.c.engine.edit_picture = edit
        (h or self.press()).asked.emit("四周加绿色滤镜")
        self.work()

    def test_changed_and_then_the_reminder(self):
        self.change()
        self.assertEqual((self.said(), self.c._is_analyzing), (["[happy] 我来改，稍等喵~"], False))        # she is free for other things
        self.work()
        self.assertEqual(self.c._on_critique_ready.call_args.args, ("[happy] 图改好了喵~", ("看图",), "右键我就能看。"))
        self.assertEqual((self.p.seen(), len(self.wishes)), ("看她改的图", 1))
        self.p.show_last()
        w, talk = self.p.window, self.p.last
        self.assertEqual((w.image, w.b_other.text(), w.b_other.isHidden()), (self.made, "看原图", False))
        w.b_other.click()
        self.assertEqual((w.image, w.b_other.text()), (talk.shot.image, "看改好的"))
        w.b_other.click()

        self.answer = pt.Answer("[happy] 再深一点，等我", (), False, "绿色再深一点")        # on from the changed one
        w.line.setText("再深一点")
        w._send()
        self.work()
        self.assertTrue(self.edited and w.view.looking)
        self.assertIn("正在改图", w.words.text())
        first, self.made = self.made, Image.new("RGB", (300, 200), "darkgreen")
        self.work()
        self.assertIs(self.wishes[-1][0], first)
        self.assertEqual((w.image, w.view.looking), (self.made, False))
        self.assertEqual([t.came for t in talk.turns], ["已经改好了"] * 2)

        self.answer = pt.Answer("[happy] 在这儿", (pt.Mark("pin", (0.5, 0.5)),))           # and is marked like any other
        w.line.setText("按钮在哪")
        w._send()
        self.work()
        self.assertEqual((len(w.view.marks), w.image), (1, self.made))
        w.b_other.click()
        self.assertEqual(w.view.marks, ())      # those belong to the other picture

    def test_nobody_waits_for_the_change(self):
        self.change()
        self.answer = pt.Answer("[happy] 是地图")
        self.press().asked.emit("那这是什么")
        self.work()
        self.assertFalse(self.wanted())
        self.assertNotIn("[happy] 图改好了喵~", self.said())
        self.work()
        self.change()
        self.p.show_last()
        self.p.window.close()
        self.work()
        self.assertFalse(self.wanted())
        self.assertIsNone(self.p.last.edited)
        self.assertIn("没改完", self.p.last.turns[-1].came)
        self.change()
        self.p.stop()
        while self.threads:
            self.work()
        self.assertIsNone(self.p.last)

    def test_talk_goes_on_meanwhile(self):
        self.change()
        self.c._is_analyzing = True             # about something else: that comes first
        with mock.patch.object(ask_picture.QTimer, "singleShot") as later:
            self.work()
        self.assertEqual(len(self.said()), 1)
        self.c._is_analyzing = False
        later.call_args.args[1]()
        self.assertEqual(self.said()[-1], "[happy] 图改好了喵~")

    def test_not_changed(self):
        self.change()
        self.made = pe.Trouble(pe.NO_QUOTA, "429")
        self.work()
        self.assertEqual(self.c._on_critique_ready.call_args.args, (pe.NO_QUOTA, ("再问一次",), ""))
        self.assertEqual((self.threads, self.p.last.edited, self.p.last.turns[-1].came), ([], None, "没改成"))       # not tried again
        self.p.show_last()
        self.assertIn("没改成", self.p.window.words.text())

    def test_no_picture(self):
        self.p._on_key(OSError("BitBlt"))
        self.assertIsNone(self.p.hold)
        self.p._on_key(frame(color="black", exclusive=True, front=7))
        self.assertIsNone(self.p.hold)
        self.assertIn("无边框窗口", self.said()[-1])
        self.front.put_aside.assert_not_called()

    # ---- she herself ----
    def test_she_stands_still_on_it(self):
        self.press()
        self.assertEqual((self.c.pet.set_move_locked.call_args.args, self.through), ((True,), [True]))
        self.p._on_key(None)                    # the key again
        self.assertIsNone(self.p.hold)
        self.assertEqual((self.c.pet.set_move_locked.call_args.args, self.through), ((False,), [True, False]))
        self.c.pet.move.assert_not_called()

    def test_on_the_desktop_she_stays_where_she_is(self):
        self.c.pet.geometry.return_value = QRect(-5000, 100, 100, 200)
        h = self.press(full=False)
        self.assertTrue(h.row.isHidden())
        h.came_up()
        self.c.pet.raise_.assert_not_called()
        self.c.pet.move.assert_not_called()
        self.c.pet.set_sprite_enabled.assert_not_called()
        self.assertEqual(self.c.pet.set_move_locked.call_args.args, (True,))
        drag(h, (10, 10), (200, 200))
        h._send()
        self.assertEqual(self.c.pet.set_move_locked.call_args.args, (False,))
        self.work()
        self.assertFalse(self.whole)
        self.c._on_critique_ready.assert_called_once_with("[happy] 在这儿", ("看图",), "图上标好了，右键我就能看。")

    def test_she_comes_from_another_screen_and_goes_back(self):
        self.c.pet.geometry.return_value = QRect(-5000, 100, 100, 200)
        self.c.pet.pos.return_value = QPoint(-5000, 100)
        self.press()
        self.assertGreaterEqual(self.c.pet.move.call_args.args[0], 0)
        self.p._release()
        self.assertEqual(self.c.pet.move.call_args.args, (QPoint(-5000, 100),))
        self.assertTrue(self.shown)

    def test_hidden_and_asleep_she_stays_away(self):
        self.shown = False
        self.assertTrue(self.press())
        self.c._is_sleeping, self.shown = True, True
        self.p._release()
        self.press()
        self.c.pet.set_sprite_enabled.assert_not_called()
        self.assertEqual(self.through, [])

    # ---- games ----
    def test_behind_a_game(self):
        self.c._game_hwnd, self.shown = 7, False
        self.press(front=7)
        self.assertTrue(self.shown and self.p.busy)
        self.front.put_aside.assert_not_called()        # borderless: the still screen simply lies over it
        self.p.hold.asked.emit("下一个圈")
        self.assertFalse(self.shown)
        self.front.bring_back.assert_called_once_with(7)
        self.assertTrue(self.p.busy)            # until the game has had its time to come back
        self.p._are_we_back()
        self.assertFalse(self.p.busy)
        self.work()
        self.c._on_critique_ready.assert_not_called()
        self.assertEqual([a.args[0] for a in self.c.speaker.speak_async.call_args_list], ["在这儿", "图上标好了，再按 Ctrl+Alt+S 就能看。"])
        h = self.press(front=7)
        self.assertFalse(h.row.b_last.isHidden())
        h.see_last.emit()
        self.assertEqual((self.p.hold, self.front.bring_back.call_count), (None, 1))
        self.assertTrue(self.p.window)
        self.p.window.close()
        self.assertEqual(self.front.bring_back.call_count, 2)
        self.assertEqual(self.p._back, (0, False))

    def test_no_voice_behind_a_game(self):
        self.c._game_hwnd, self.shown, self.c.speaker.enabled = 7, False, False
        self.marked()
        self.assertIsNone(self.p.window)        # not over the game
        self.c._game_hwnd = 0
        self.p.tell_late()
        self.assertTrue(self.p.window)
        self.p.window.close()
        self.p.tell_late()
        self.assertIsNone(self.p.window)

    def test_exclusive(self):
        self.front.exclusive_game.return_value = True
        self.assertIsNone(self.press(front=7, exclusive=True))
        self.front.put_aside.assert_called_once_with(7)
        self.p._wait_for_game()
        self.assertTrue(self.p.hold is None and self.p.busy)
        self.front.exclusive_game.return_value = False
        self.p._wait_for_game()
        self.assertTrue(self.p.hold)
        self.p.hold.given_up.emit(False)
        self.front.bring_back.assert_called_once_with(7)
        self.p._are_we_back()
        self.assertEqual(self.said(), [])

    def test_impatient_while_the_game_steps_aside(self):
        self.front.exclusive_game.return_value = True
        self.press(front=7, exclusive=True)
        first = self.p._frame
        with mock.patch.object(snip, "take", side_effect=lambda *a: frame(front=9, full=False)) as take:
            self.p.key()
            take.assert_not_called()
            self.p._on_key(frame(front=9, full=False))          # taken before the first had arrived
            self.p._on_key(None)
            self.assertIs(self.p._frame, first)
            self.front.put_aside.assert_called_once_with(7)
            self.front.exclusive_game.return_value = False
            self.p._wait_for_game()
            self.assertIs(self.p.hold.frame, first)
            self.p.key()                        # now it means: never mind
            app.processEvents()
            take.assert_not_called()
            self.assertIsNone(self.p.hold)
            self.front.bring_back.assert_called_once_with(7)
            self.front.exclusive_game.return_value = True
            self.press(front=7, exclusive=True)
            self.p._until = 0
            self.p._wait_for_game()             # it does not go: from here on the key takes a new picture
            self.p.key()
            app.processEvents()
            take.assert_called_once()
        self.assertEqual(self.p.hold.frame.front, 9)

    def test_a_game_that_does_not_go_or_come(self):
        self.front.exclusive_game.return_value = True
        self.press(front=7, exclusive=True)
        self.p._until = 0
        self.p._wait_for_game()
        self.assertIn("无边框窗口", self.said()[-1])
        self.assertTrue(self.p._frame)          # the user may still come out
        self.p._until = 0
        self.p._wait_for_game()
        self.assertEqual((self.p._frame, self.p._game.isActive()), (None, False))
        self.front.put_aside.assert_called_once()
        self.press(front=7).given_up.emit(False)
        self.front.current.return_value = 9
        self.p._are_we_back()
        self.assertIn("任务栏", self.said()[-1])
        self.front.bring_back.assert_called_once()      # said, not tried again

    def test_gone_elsewhere(self):
        self.press(front=7).given_up.emit(True)
        self.front.bring_back.assert_not_called()
        self.assertEqual(self.p._back, (0, False))

    # ---- by voice ----
    def test_by_voice(self):
        self.assertFalse(self.p.takes_voice() or self.p.voice_status("x") or self.p.heard("x"))
        h = self.press()
        self.assertTrue(self.p.takes_voice() and self.p.voice_status("正在倾听"))
        self.assertEqual(h.row.note.text(), "正在倾听")
        self.assertTrue(self.p.heard("机场在哪"))
        self.assertIsNone(self.p.hold)
        self.work()
        self.assertEqual(self.asked, [("机场在哪", 0)])
        self.press()
        self.p.takes_voice()
        self.p._release()
        self.assertTrue(self.p.heard("晚了"))   # closed meanwhile: not said to her as ordinary talk either
        self.assertEqual(self.threads, [])

    def test_voice_before_anything_is_framed(self):
        self.press(full=False)
        self.assertFalse(self.p.takes_voice())          # an ordinary word to her: the still screen goes
        self.assertIsNone(self.p.hold)
        h = self.press(full=False)
        drag(h, (10, 10), (200, 200))
        self.assertTrue(self.p.takes_voice())
        self.p.heard("机场在哪")
        self.work()
        self.assertEqual((self.asked, self.whole), ([("机场在哪", 0)], False))

    def test_voice_in_the_window(self):
        self.marked()
        self.p.show_last()
        with mock.patch.object(PictureWindow, "isActiveWindow", return_value=False):    # the user is elsewhere: ordinary talk
            self.assertFalse(self.p.takes_voice())
        with mock.patch.object(PictureWindow, "isActiveWindow", return_value=True):
            self.assertTrue(self.p.takes_voice())
        self.p.heard("那第二呢")
        self.work()
        self.assertEqual(self.asked[-1], ("那第二呢", 1))

    def test_watching_along(self):
        with mock.patch.object(ask_picture, "live_of", return_value=object()):
            self.assertTrue(self.press().row.b_speak.isHidden())

    def test_a_private_window_shown_once(self):
        h = self.press(private=[BANK])
        h.row.b_open.click()
        h.asked.emit("")
        self.work()
        self.p.show_last()
        number = int(self.p.window.winId())
        self.assertIn(number, pv._kept_out)
        self.p.window.close()
        self.assertNotIn(number, pv._kept_out)


@unittest.skipIf(app is None, "needs PyQt6")
class InTheProgram(unittest.TestCase):
    def setUp(self):
        import main
        self.main, self.C = main, main.DesktopPetController
        c = self.c = mock.Mock(web=None, hands=None, live=None, second_pet=None, _is_analyzing=True, _unanswered="这是什么", _analyze_seq=3,
                               _game_hwnd=0, _game_shown=0, _game_seen=(0, 0), _is_sleeping=False)
        c._danmu_said_yes.return_value = c._answered_about_code.return_value = False
        c.companion.reply.return_value = c.companion.order.return_value = False
        c.config_mgr.get = lambda k, d=None: True
        c.pet.winId.return_value = 1

    def test_what_the_user_says(self):
        self.c.picture.takes_reply.return_value = True
        self.C.handle_user_reply(self.c, "看图")
        self.c.picture.also.assert_not_called()
        self.c.picture.takes_reply.return_value, self.c.picture.asking.return_value = False, True
        self.C.handle_user_reply(self.c, "贵不贵")
        self.c.picture.also.assert_called_once_with("贵不贵")
        self.assertEqual(self.c._analyze_seq, 3)

    def test_nobody_else_moves_her_meanwhile(self):
        with mock.patch.object(self.main, "game_in_front", return_value=7):
            self.c.picture.busy = True
            for _ in range(4):
                self.C._watch_fullscreen_game(self.c)
            self.c._step_back.assert_not_called()
            self.c.picture.busy = False
            for _ in range(2):
                self.C._watch_fullscreen_game(self.c)
            self.c._step_back.assert_called_once_with(7)

    def test_back_from_the_game(self):
        self.C._step_back(self.c, 7)
        self.c.picture.tell_late.assert_not_called()
        self.C._step_back(self.c, 0)
        self.c.picture.tell_late.assert_called_once()


if __name__ == "__main__":
    unittest.main()
