"""She is as sharp as the screen allows at every scaling, and nothing about where she is depends on it.

Five screens side by side stand for 100 % to 200 % scaling. That needs a Qt application of its own, so run this
module by itself (python -m unittest tests.test_hidpi); together with other Qt tests it is skipped."""
import contextlib
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import numpy as np
    from PIL import Image
    from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt
    from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter
    from PyQt6.QtWidgets import QApplication
    HAS_QT = True
except ImportError:
    HAS_QT = False

RATIOS = (1.0, 1.25, 1.5, 1.75, 2.0)
W, H = 1920, 1040
app = None


def setUpModule():
    global app, DesktopPetWidget, dpw, hidpi, ConfigManager, tmp
    if not HAS_QT:
        raise unittest.SkipTest("needs PyQt6, Pillow and numpy")
    if QApplication.instance():
        raise unittest.SkipTest("needs a Qt application of its own: python -m unittest tests.test_hidpi")
    tmp = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(tmp.cleanup)
    old = os.getcwd()
    os.chdir(tmp.name)                              # (Qt splits the setting at ":", as in C:\...)
    try:
        with open("screens.json", "w") as f:
            json.dump({"screens": [{"name": str(r), "x": i * W, "y": 0, "width": W, "height": H, "logicalDpi": 96,
                                    "logicalBaseDpi": 96, "dpr": r} for i, r in enumerate(RATIOS)]}, f)
        with mock.patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen:configfile=screens.json"}):
            app = QApplication([])
    finally:
        os.chdir(old)
    from config_manager import ConfigManager
    import ui.dynamic_pet_widget as dpw
    import ui.hidpi as hidpi
    from ui.pet_widget import DesktopPetWidget


def pixels(img) -> "np.ndarray":
    img = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    a = np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8)
    return a.reshape(img.height(), img.width(), 4).astype(np.float32)


def drawn(widget, ratio):
    """Where something is drawn in the widget, in logical px: left, top, right, bottom."""
    img = widget.grab().toImage()
    assert abs(img.devicePixelRatio() - ratio) < 0.01, (img.devicePixelRatio(), ratio)
    a = pixels(img)[..., 3] > 100
    xs, ys = np.flatnonzero(a.any(0)), np.flatnonzero(a.any(1))
    return np.array([xs[0], ys[0], xs[-1] + 1, ys[-1] + 1]) / ratio


class Pets(unittest.TestCase):
    def setUp(self):
        base = {"gravity_mode": "normal", "move_locked": False, "walk_enabled": False, "jetpack_fly_enabled": False,
                "dev_desktop_agent_enabled": False, "window_interaction_enabled": False, "outfits": {}, "rig_palette": {},
                "live2d_gaze_follow": False, "dynamic_idle_style": "live2d_rt", "dynamic_low_memory_mode": True,
                "pet_pos_x": None, "pet_pos_y": None, "target_height": 250}
        for p in (mock.patch.object(ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(ConfigManager, "load", lambda s: s.config),       # (never the user's own file)
                  mock.patch("ui.bubble_place.windows_on", lambda screen: [])):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = mock.patch.dict(ConfigManager().config, base)
        self.cfg.start()
        self.addCleanup(self.cfg.stop)

    def pet(self, style, height=250):
        if style == "static":
            p = DesktopPetWidget(target_height=height)
            p._anim_timer.stop()
        else:
            broken = style == "broken rig"          # the parts cannot be read: the pre-rendered idle stands in
            ConfigManager().config["dynamic_idle_style"] = "live2d_rt" if broken else style
            with mock.patch("ui.live2d_rig.HagemiRig", side_effect=OSError("no parts")) if broken else contextlib.nullcontext():
                p = dpw.DynamicDesktopPetWidget()
            p.physics_timer.stop()
            p.eviction_timer.stop()
            p.update_size(height)
            p._air = None
        self.addCleanup(p.deleteLater)
        return p

    def put(self, p, i, x=700, y=None):
        """On screen i, standing on its lower edge if she can."""
        p.move(i * W + x, 0 if y is None else y)
        if y is None:
            p.move(i * W + x, p._ground_y() if hasattr(p, "_ground_y") else H - p.height())
        self.settle(p)

    def settle(self, p):
        """Paint until the pictures for this screen are there."""
        for _ in range(3):
            p.grab()
            jobs = [p._rig._job] if getattr(p, "_rig", None) else []
            jobs += [a["frames"]._job for a in vars(p).get("actions", {}).values() if a["frames"]]
            for j in jobs:
                j.wait()

    def mouse(self, p, kind, x, y):
        glob = QPointF(x, y)
        ev = QMouseEvent(kind, QPointF(p.mapFromGlobal(glob)), glob, Qt.MouseButton.LeftButton,
                         Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        {QEvent.Type.MouseButtonPress: p.mousePressEvent, QEvent.Type.MouseMove: p.mouseMoveEvent,
         QEvent.Type.MouseButtonRelease: p.mouseReleaseEvent}[kind](ev)


class NothingMoves(Pets):
    SIZE = {"static": (162, 264), "classic": (451, 266), "live2d_rt": (451, 266)}

    def test_size_place_feet_and_bubble_are_the_same_on_every_screen(self):
        for style, size in self.SIZE.items():
            p = self.pet(style)
            first = None
            for i, r in enumerate(RATIOS):
                self.put(p, i)
                self.assertEqual(p.devicePixelRatioF(), r)
                self.assertEqual((p.width(), p.height()), size, (style, r))
                head, body = p._bubble_anchor()
                bubble = p._calc_bubble_pos(300, 104, new=False)
                p._bubble_side = ""
                now = [p.x() - i * W, p.y(), head.x() - i * W, head.y(), body.x() - i * W, body.y(), body.width(), body.height(),
                       bubble[0] - i * W, bubble[1]]
                if style != "static":
                    now += [round(v, 6) for v in p._sit_anchor()]
                    now += [p._rig_hit_head(QPointF(200, y)) for y in range(0, 266, 5)]         # her head can be stroked
                box = drawn(p, r)
                if first is None:
                    first = now, box
                    if style != "static":           # her soles are on the taskbar
                        self.assertAlmostEqual(p.y() + box[3], H, delta=3)
                self.assertEqual(now, first[0], (style, r))
                self.assertLessEqual(np.abs(box - first[1]).max(), 1.0, (style, r, box, first[1]))

    def test_new_pictures_do_not_move_her(self):
        for style in self.SIZE:
            p = self.pet(style)
            self.put(p, 0)
            where, box = p.pos(), drawn(p, 1.0)
            for i in (4, 2, 0):
                p.move(where + QPoint(i * W, 0))
                at = p.geometry()
                early = drawn(p, RATIOS[i])         # the pictures of the other screen are still in use
                self.settle(p)
                self.assertEqual(p.geometry(), at)
                for b in (early, drawn(p, RATIOS[i])):
                    self.assertLessEqual(np.abs(b - box).max(), 1.0, (style, i, b, box))

    def test_dragged_as_far_as_the_mouse_moves(self):
        for style in ("static", "classic", "live2d_rt"):
            p = self.pet(style)
            for i in range(len(RATIOS)):
                self.put(p, i)
                x, y, at = p.x() + p.width() // 2, p.y() + p.height() // 2, p.pos()
                self.mouse(p, QEvent.Type.MouseButtonPress, x, y)
                self.mouse(p, QEvent.Type.MouseMove, x - 40, y - 60)
                self.mouse(p, QEvent.Type.MouseMove, x - 131, y - 207)
                self.assertEqual(p.pos() - at, QPoint(-131, -207), (style, i))
                self.mouse(p, QEvent.Type.MouseButtonRelease, x - 131, y - 207)
                self.assertEqual(p.pos() - at, QPoint(-131, -207), (style, i))
                p._air = None

    def test_sits_on_the_same_spot_of_a_window(self):
        p = self.pet("live2d_rt")
        seen = set()
        for i, r in enumerate(RATIOS):
            geom = QRect(i * W, 0, W, H)
            rect = {k: v * r for k, v in (("left", 400), ("top", 500), ("width", 800), ("height", 300))}     # physical px
            rect["left"] += i * W           # (a screen starts at the same place in both kinds of px)
            self.put(p, i)
            seats = [p._sit_target(rect, edge, 300.0, r, geom) for edge in ("top", "bottom")]
            self.assertNotIn(None, seats, r)
            seen.add(tuple((x - i * W, y) for x, y in seats))
        self.assertEqual(len(seen), 1, seen)


class Sharp(Pets):
    def test_static_picture_has_every_pixel_of_the_screen(self):
        p = self.pet("static")
        whole = Image.open(p.avatar_path).convert("RGBa")
        for i, r in enumerate(RATIOS):
            self.put(p, i)
            pix = p._base_pixmap
            self.assertEqual((pix.width(), pix.height()), (round(150 * r), round(250 * r)))
            want = np.asarray(whole.resize((pix.width(), pix.height()), Image.Resampling.LANCZOS)).astype(np.float32)
            got = pixels(pix.toImage())
            self.assertLess(np.abs(got[..., 2::-1] - want[..., :3]).mean(), 1.0)
            if r == int(r):                         # and it gets to the screen as it is
                x, y = int(6 * r), int(7 * r)
                shown = pixels(p.grab().toImage())[y:y + pix.height(), x:x + pix.width()]
                self.assertLess(np.abs(shown - got).mean(), 0.5)

    def test_rig_textures_follow_the_screen_and_the_size(self):
        from ui.live2d_rig import FINER
        p = self.pet("live2d_rt")
        for i, h in ((0, 250), (4, 250), (2, 250), (2, 320), (1, 150), (0, 250)):
            p.update_size(h)
            self.put(p, i)
            want = min(1.0, dpw.RIG_TO_LOGICAL * p.scale_factor * RATIOS[i] * FINER)
            self.assertAlmostEqual(p._rig._pix_scale / want, 1.0, delta=0.09)

    def test_animations_follow_the_screen_and_the_size(self):
        for style in ("classic", "broken rig"):
            p = self.pet(style)
            for i, h in ((0, 250), (4, 250), (2, 320), (1, 150), (0, 250)):
                p.update_size(h)
                self.put(p, i)
                act = p.actions["idle"]
                f = act["frames"]
                shown = act["crop"][2] * p.scale_factor * RATIOS[i] / f.cell[0]       # screen px per px in the file
                whole = f.cell[0] * f.cell[1] * act["columns"] * act["rows"] * 4
                self.assertTrue(f.scale > shown * 0.99 or f.scale == 1.0 or f.bytes() > 0.8 * whole, (style, i, h, f.scale, shown))
                self.assertLessEqual(f.bytes(), whole * 1.1)

    def test_the_first_picture_on_another_screen_does_not_wait(self):
        for style in ("classic", "live2d_rt"):
            p = self.pet(style)
            self.put(p, 0)
            p.move(p.x() + 4 * W, p.y())
            with mock.patch.object(hidpi.Job, "run", lambda job, fn: None):         # it is still being made
                self.assertGreater(drawn(p, 2.0)[3], 200)

    def test_without_the_rig_the_pre_rendered_idle_stands_in(self):
        for low in (True, False):
            ConfigManager().config["dynamic_low_memory_mode"] = low
            p, q = self.pet("broken rig"), self.pet("live2d_rt")
            self.assertIsNone(p._rig)
            self.assertIsNotNone(q._rig)
            self.assertTrue(p.actions["idle"]["webp_path"].endswith("_live2d.webp"))
            self.assertEqual(p.size(), q.size())
            self.put(p, 0)
            self.assertGreater(drawn(p, 1.0)[3], 200)

    def test_low_memory_mode_saves_memory(self):
        for i in (0, 4):
            size = {}
            for low in (True, False):
                ConfigManager().config["dynamic_low_memory_mode"] = low
                p = self.pet("classic")
                p.set_action("walk_slow")               # (there with 12 and with 24 pictures a second)
                self.put(p, i)
                size[low] = p.actions["walk_slow"]["frames"].bytes()
            self.assertLess(size[True], 0.6 * size[False])


    def test_changing_her_expression_reads_each_drawing_once(self):
        p = self.pet("static")
        for _ in range(4):
            p.cycle_next_outfit()
        with mock.patch("ui.pet_widget.for_screen", side_effect=AssertionError):
            for _ in range(8):
                p.cycle_next_outfit()
        p.update_size(300)
        self.assertEqual(p._base_pixmap.height(), 300)
        self.assertLessEqual(len(p._drawings), 4)


class Frames(unittest.TestCase):
    def sheet(self):
        """3 x 2 cells of 120 x 80, five of them used and the last of those empty."""
        img = QImage(360, 160, QImage.Format.Format_ARGB32)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(4):
            p.setBrush(QColor(60 * i, 200, 90))
            p.drawEllipse(QRectF(i % 3 * 120 + 40 + 3 * i, i // 3 * 80 + 20, 30, 44))
        p.end()
        path = os.path.join(tmp.name, "sheet.png")
        img.save(path)
        return path, img

    def test_a_frame_is_drawn_where_the_whole_cell_would_be(self):
        path, img = self.sheet()
        pack = hidpi.FramePack(path, 3, 2, 5)
        self.assertEqual((len(pack), pack.cell), (5, (120, 80)))
        self.assertLess(pack.bytes(), 0.25 * 360 * 160 * 4)
        for scale in (1.0, 0.5, 1.7):
            for _ in range(2):
                pack.fit(scale)
                pack._job.wait()
            for i in range(5):
                out = []
                for whole in (True, False):
                    to = QImage(200, 160, QImage.Format.Format_ARGB32_Premultiplied)
                    to.fill(0)
                    p = QPainter(to)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    cell = QRectF(7, 5, 120 * 1.5, 80 * 1.5)
                    if whole:
                        p.drawImage(cell, img, QRectF(i % 3 * 120, i // 3 * 80, 120, 80))
                    else:
                        pack.paint(p, i, cell)
                    p.end()
                    out.append(pixels(to))
                self.assertLess(np.abs(out[0] - out[1]).mean(), 1.0, (scale, i))
                a, b = ((o[..., 3].sum(0) @ np.arange(200) / max(1, o[..., 3].sum()), o[..., 3].sum(1) @ np.arange(160) /
                         max(1, o[..., 3].sum())) for o in out)
                self.assertLess(max(abs(a[0] - b[0]), abs(a[1] - b[1])), 0.35, (scale, i))

    def test_small_changes_of_size_make_no_new_pictures(self):
        pack = hidpi.FramePack(self.sheet()[0], 3, 2, 5)
        pack.fit(0.4)
        pack._job.wait()
        pack.fit(0.4)
        self.assertAlmostEqual(pack.scale, 0.5)
        with mock.patch.object(hidpi.Job, "run", side_effect=AssertionError):
            for s in (0.4, 0.41, 0.39, 0.42):
                pack.fit(s)

    def test_scaling_makes_no_colour_brighter_than_its_alpha(self):
        img = QImage(self.sheet()[0])
        for w, h in ((90, 40), (717, 333)):
            a = pixels(hidpi.resized(img, w, h))
            self.assertEqual(a.shape, (h, w, 4))
            self.assertLessEqual((a[..., :3] - a[..., 3:]).max(), 0)

    def test_a_failed_job_is_reported_once_and_harmless(self):
        job = hidpi.Job()
        with mock.patch("builtins.print") as said:
            for _ in range(3):
                self.assertIsNone(job.run(lambda: 1 / 0))
                job.wait()
        self.assertEqual(said.call_count, 1)

    def test_pictures_in_dialogs(self):
        label = hidpi.PictureLabel()
        self.addCleanup(label.deleteLater)
        label.set_picture(self.sheet()[0], 90, 90)
        label.resize(100, 100)
        for i, r in enumerate(RATIOS):
            label.move(i * W + 300, 300)
            label.grab()
            self.assertEqual((label.pixmap().width(), label.pixmap().height()), (round(90 * r), round(40 * r)))
            self.assertEqual(label.pixmap().devicePixelRatio(), r)
        label.set_picture(os.path.join(tmp.name, "none.png"), 90, 90)      # nothing to show: no error
        label.grab()


class WidePictures(Pets):
    def picture(self, w, h):
        path = os.path.join(tmp.name, f"{w}x{h}.png")
        if not os.path.exists(path):
            img = QImage(w, h, QImage.Format.Format_ARGB32)
            img.fill(QColor(200, 90, 120))
            img.save(path)
        return path

    def test_proportions_and_a_sensible_size(self):
        for i in (0, 2, 4):
            for height in (80, 250, 600):
                p = self.pet("static", height)
                p.move(i * W + 200, 100)
                for w, h in ((300, 900), (800, 800), (1100, 800), (1600, 900), (900, 300), (2000, 200)):
                    p._load_avatar(self.picture(w, h))
                    pw, ph, k = p.width() - 12, p.height() - 14, w / h
                    self.assertAlmostEqual(pw / k, ph, delta=0.51 + 0.51 / k)
                    self.assertLessEqual(ph, height)
                    self.assertLessEqual(pw, W / 2)
                    before = min(height * k, 360)                   # no picture got smaller than it was
                    self.assertGreaterEqual(pw, min(before, W / 2 - 12) - 1)
                    if k <= 1.4:
                        self.assertEqual(ph, height)
                    elif pw > 361 and pw < W / 2 - 13:              # as large as one of 1.44 : 1
                        self.assertAlmostEqual(pw * ph / (1.44 * height * height), 1.0, delta=0.05)

    def test_she_and_her_bubble_stay_on_the_screen(self):
        p = self.pet("static")
        narrow, wide = self.picture(300, 500), self.picture(2000, 500)
        for i in range(len(RATIOS)):
            area = QRect(i * W, 0, W, H)
            for x, y in ((0, 0), (W - 162, 0), (0, H - 264), (W - 162, H - 264), (800, 400), (W - 300, 500)):
                p._load_avatar(narrow)
                p.move(i * W + x, y)
                at = p.pos()
                for _ in range(2):
                    p._load_avatar(wide)
                    self.assertGreater(p.width(), 500)
                    self.assertTrue(area.contains(p.geometry()), (i, x, y, p.geometry()))
                    self.assertTrue(area.contains(QRect(*p._calc_bubble_pos(380, 118), 380, 118)))
                    if x == 800:
                        self.assertEqual(p.pos(), at)
                    p._load_avatar(narrow)
                    self.assertEqual(p.pos(), at)                   # back where she was
                p._load_avatar(wide)
                p.move(i * W + 500, 300)                            # moved by the user meanwhile: she stays there
                p._load_avatar(narrow)
                self.assertEqual(p.pos(), QPoint(i * W + 500, 300))

    def test_partly_off_the_screen_by_hand_stays_so(self):
        p = self.pet("static")
        narrow = p.avatar_path
        for x, y in ((-60, 300), (W - 70, 300), (500, H - 90)):
            p._load_avatar(narrow)
            p.move(x, y)
            for path in (self.picture(2000, 500), narrow):
                p._load_avatar(path)
                self.assertEqual(p.pos(), QPoint(x, y))

    def test_a_wide_picture_from_the_start(self):
        ConfigManager().config.update({"pet_pos_x": W - 162, "pet_pos_y": 500})
        p = DesktopPetWidget(self.picture(2000, 500), 250)
        self.addCleanup(p.deleteLater)
        self.assertTrue(QRect(0, 0, W, H).contains(p.geometry()))
        ConfigManager().config.update({"pet_pos_x": W - 90})
        p = DesktopPetWidget(None, 250)
        self.addCleanup(p.deleteLater)
        self.assertEqual(p.pos(), QPoint(W - 90, 500))

    def test_her_own_drawings_are_as_large_as_before(self):
        from app_paths import ASSETS_DIR
        for height in (80, 250, 330):
            p = self.pet("static", height)
            for fn in ("avatar_standing.png", "avatar_bust.png", "avatar_shocked.png", "avatar_relieved.png"):
                img = QImage(os.path.join(ASSETS_DIR, fn))
                p.change_outfit(fn)
                self.assertEqual((p.width(), p.height()), (round(height * img.width() / img.height()) + 12, height + 14), fn)


if __name__ == "__main__":
    unittest.main()
