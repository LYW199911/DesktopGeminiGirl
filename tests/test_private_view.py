"""Private windows are blacked out in every picture of the screen (perception/private_view.py)."""
import base64
import io
import os
import sys
import types
import unittest
from unittest import mock

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from perception import private_view as pv, screen_capture as sc  # noqa: E402

W = pv.Window
BOX = {"left": 100, "top": 50, "width": 400, "height": 200}


def white(size=(400, 200)):
    return Image.new("RGB", size, "white")


class Hide(unittest.TestCase):
    def seen(self, img, *points):
        return [img.getpixel(p) == (255, 255, 255) for p in points]

    def test_nothing_private_leaves_the_picture_alone(self):
        img = white()
        self.assertEqual(pv.hide(img, BOX, [W((100, 50, 500, 250), False, True)]), 0.0)
        self.assertEqual(img.tobytes(), white().tobytes())

    def test_only_what_shows_is_hidden(self):
        img = white()
        front, private, back = W((100, 50, 200, 250), False, True), W((150, 50, 300, 250), True, False), W((100, 50, 500, 250), False, True)
        share = pv.hide(img, BOX, [front, private, back])
        self.assertAlmostEqual(share, 0.25, places=2)               # x 200..300 of 400
        self.assertEqual(self.seen(img, (99, 5), (100, 5), (199, 5), (200, 5)), [True, False, False, True])

    def test_covered_completely(self):
        self.assertEqual(pv.hide(white(), BOX, [W((0, 0, 900, 900), False, True), W((150, 60, 300, 200), True, False)]), 0.0)

    def test_scaled_picture_and_other_screen(self):
        img = white((800, 400))                                     # a Retina capture: two pixels per point
        pv.hide(img, BOX, [W((300, 50, 900, 250), True, False)])
        self.assertEqual(self.seen(img, (398, 3), (401, 3), (799, 399)), [True, False, False])
        self.assertEqual(pv.hide(white(), BOX, [W((-900, 0, 100, 900), True, False)]), 0.0)


class Capture(unittest.TestCase):
    def shoot(self, *lists, allow=None, **cfg):
        """Takes a picture of a white 400 x 200 screen on which the windows of `lists` stand before and after."""
        class Screen:
            monitors = [BOX, BOX]

            def __enter__(self): return self
            def __exit__(self, *a): pass

            def grab(self, box):
                size = (box["width"], box["height"])
                return types.SimpleNamespace(left=box["left"], top=box["top"], width=size[0], height=size[1], size=size, bgra=b"\xff" * (4 * size[0] * size[1]))
        self.args = []
        with mock.patch.object(sc.mss, "mss", Screen), mock.patch.object(sc, "ConfigManager", lambda: cfg), \
                mock.patch.object(pv, "windows_on_screen", side_effect=lambda *a: (self.args.append(a), lists[min(len(self.args), len(lists)) - 1])[1]):
            cap = sc.capture_screen_jpeg(allow=allow)
        return Image.open(io.BytesIO(base64.b64decode(cap[1]))).convert("L") if cap else None

    def test_beside_the_window_in_front(self):
        img = self.shoot([W((100, 50, 300, 250), True, False)], activity_blocklist=["日记"], allow=("a.exe", "t"))
        self.assertLess(img.getpixel((20, 20)), 80)
        self.assertGreater(img.getpixel((300, 20)), 240)
        self.assertEqual(self.args[0], (["日记"], ("a.exe", "t")))

    def test_one_that_comes_up_meanwhile(self):
        self.assertLess(self.shoot([], [W((100, 50, 300, 250), True, False)]).getpixel((20, 20)), 80)
        self.assertLess(self.shoot([W((100, 50, 300, 250), True, False)], []).getpixel((20, 20)), 80)

    def test_no_picture_when_all_is_private_or_unknown(self):
        self.assertIsNone(self.shoot([W((0, 0, 900, 900), True, False)]))
        with mock.patch("builtins.print"):
            self.assertIsNone(self.shoot(None))                     # (what windows there are cannot be told)


class HerOwn(unittest.TestCase):
    def test_only_while_one_is_kept_out(self):
        with mock.patch.object(pv, "_kept_out", set()), mock.patch.object(pv, "windows_on_screen", return_value=[W((0, 0, 9, 9), True, False)]) as look:
            self.assertEqual(pv.own_windows(), [])
            look.assert_not_called()
            pv.keep_out(5)
            self.assertEqual(len(pv.own_windows()), 1)
            pv.keep_out(5, False)
            pv.keep_out(5, False)
            self.assertEqual(pv.own_windows(), [])


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class RealWindows(unittest.TestCase):
    def test_lists_without_errors(self):
        for w in pv.windows_on_screen():
            self.assertTrue(w.rect[0] < w.rect[2] and w.rect[1] < w.rect[3] and w.private != w.covers)


if __name__ == "__main__":
    unittest.main()
