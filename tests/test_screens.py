"""Several screens: the ways between made-up layouts, and the real pet widget on made-up screens (Qt's
offscreen platform draws nothing on the user's own)."""
import json
import os
import random
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_gravity import Reader
from ui import screens
from ui.screens import Scr

WIN = sys.platform == "win32"
SCALED = 144 if WIN else 96             # 150 %: elsewhere Qt lays scaled screens out in another way
LAYOUT = [("A", 0, 0, 2560, 1440, SCALED), ("B", 2560, 200, 1920, 1080, 96), ("C", -1920, -300, 1920, 1080, 96),
          ("Up", 300, -1080, 1920, 1080, 96)]


def scr(name, x, y, w, h, k=1.0, bar=0, main=False):
    """x, y, w, h and the taskbar's height in physical px."""
    full = (x, y, round(w / k), round(h / k))
    return Scr(name, full, (*full[:3], full[3] - round(bar / k)), k, main)


A = scr("A", 0, 0, 2560, 1440, 1.5, 72, True)


class Ways(unittest.TestCase):
    def test_sides_with_scaling_and_offsets(self):
        self.assertEqual(A.full, (0, 0, 1707, 960))                             # so there is a gap up to 2560
        for other, side in ((scr("r", 2560, 200, 1920, 1080), "right"), (scr("l", -1920, -300, 1920, 1080, 1.25), "left"),
                            (scr("u", 300, -1080, 1920, 1080), "above"), (scr("d", -500, 1440, 3840, 2160, 2.0), "below"),
                            (scr("corner", 2560, 1440, 1920, 1080), None), (scr("far", 5000, 0, 800, 600), None)):
            self.assertEqual(screens.side_of(A, other), side, other.name)
            back = {"right": "left", "left": "right", "above": "below", "below": "above", None: None}[side]
            self.assertEqual(screens.side_of(other, A), back, other.name)

    def test_physical_and_back(self):
        s = scr("s", -2560, 300, 2560, 1440, 1.25)
        self.assertEqual(s.phys(-2560, 300), (-2560, 300))
        self.assertEqual(s.logical(*s.phys(-1000.0, 700.0)), (-1000.0, 700.0))
        self.assertAlmostEqual(s.box[2], 0.0)

    def test_how_she_gets_over(self):
        for y, h, bar, want in ((0, 1440, 72, "walk"), (0, 1440, 60, "walk"), (0, 1440, 0, "leap"), (300, 1080, 0, "walk"), (400, 1080, 0, "leap"),
                                (100, 1080, 40, "leap"), (700, 1440, 0, "drop"), (-900, 1080, 0, "fly"), (1400, 1080, 0, "fly")):
            self.assertEqual(screens.way(A, scr("B", 2560, y, 1920, h, 1.0, bar)), want, (y, h, bar))
        self.assertEqual(screens.way(A, scr("B", 0, -1080, 1920, 1080)), "fly")            # stacked

    def test_walk_or_fly(self):
        flat, low, up = [A, scr("B", 2560, 0, 1920, 1440, 1.0, 72)], [A, scr("B", 2560, 700, 1920, 1440)], [A, scr("B", 0, -1080, 1920, 1080)]
        choose = screens.choose
        self.assertEqual([choose(r, True, True) for r in (flat, low, up)], ["walk", "walk", "fly"])
        self.assertEqual([choose(r, True, False) for r in (flat, low, up)], ["walk", "walk", None])
        self.assertEqual([choose(r, False, False) for r in (flat, low, up)], [None] * 3)
        self.assertEqual([choose(r, False, False, asked=True) for r in (flat, low, up)], ["walk", "walk", "fly"])
        self.assertEqual(choose(flat, True, False, aloft=True), None)
        self.assertEqual(choose(low, True, True, anti=True), "fly")                         # nothing falls there
        self.assertEqual(choose(low, True, False, asked=True, anti=True), "fly")

    def test_path_goes_round_a_film(self):
        b, c, d = scr("B", 2560, 0, 1920, 1080), scr("C", 4480, 0, 1920, 1080), scr("D", 2560, 1080, 3840, 1080)
        self.assertEqual([s.name for s in screens.path([A, b, c, d], A, c)], ["A", "B", "C"])
        self.assertEqual([s.name for s in screens.path([A, b, c, d], A, c, {b.key})], ["A", "D", "C"])
        self.assertEqual(screens.path([A, b, c], A, c, {b.key}), [])                       # not in front of it
        apart = scr("E", 9000, 0, 800, 600)
        self.assertEqual(screens.path([A, apart], A, apart), [A, apart])

    def test_crossing_stays_on_both_screens(self):
        rnd = random.Random(1)
        for _ in range(300):
            k1, k2 = rnd.choice((1.0, 1.25, 1.5, 2.0)), rnd.choice((1.0, 1.25, 1.5, 2.0))
            a = scr("a", rnd.randint(-3000, 3000), rnd.randint(-2000, 2000), 2560, 1440, k1)
            l, t, r, b = a.box
            w, h = rnd.choice(((1920, 1080), (1080, 1920), (3840, 2160)))
            x, y = rnd.choice(((round(r), rnd.randint(int(t) - h + 40, int(b) - 40)), (rnd.randint(int(l) - w + 40, int(r) - 40), round(t) - h)))
            other = scr("b", x, y, w, h, k2)
            self.assertIsNotNone(screens.side_of(a, other))
            out, into = screens.crossing(a, other, rnd.uniform(l - 500, r + 500), rnd.uniform(t - 500, b + 500), 150)
            for p, s in ((out, a), (into, other)):
                self.assertTrue(s.box[0] - 2 <= p[0] <= s.box[2] + 2 and s.box[1] - 2 <= p[1] <= s.box[3] + 2)
            self.assertLess(abs(out[0] - into[0]) + abs(out[1] - into[1]), screens.TOUCH)   # the eye sees no jump

    def test_names_in_the_menu(self):
        r, r2, up = scr("B", 2560, 0, 1920, 1080), scr("C", 4480, 0, 1920, 1080), scr("D", 0, -1080, 1920, 1080)
        self.assertEqual([t for _, t in screens.titles([A, r], A)], ["右边的屏幕"])
        self.assertEqual([t for _, t in screens.titles([A, r], r)], ["左边的屏幕（主屏幕）"])
        self.assertEqual([t for _, t in screens.titles([A, r, r2, up], A)], ["上面的屏幕", "右边的屏幕 1", "右边的屏幕 2"])
        self.assertEqual(len({k for k, _ in screens.titles([A, r, r2, up], A)}), 3)

    def test_edges_to_hide_behind(self):
        b = scr("B", 2560, 700, 1920, 1080)
        self.assertTrue(screens.open_edge([A, b], A, "left", 500))
        self.assertTrue(screens.open_edge([A, b], A, "right", 200))        # above the other screen's top
        self.assertFalse(screens.open_edge([A, b], A, "right", 800))


class FullScreen(unittest.TestCase):
    def test_only_what_really_fills_a_screen(self):
        from perception.full_screen import pick
        one, two = (0, 0, 2560, 1440), (2560, 0, 4480, 1080)
        film, small = ((2560, 0, 4480, 1080), False), ((2700, 100, 3200, 600), False)
        self.assertEqual(pick([small, film], [one, two]), {1})
        self.assertEqual(pick([], [one, two]), set())
        self.assertEqual(pick([((2560, 0, 4480, 1080), True)], [one, two]), set())             # only maximised
        self.assertEqual(pick([((2560, 0, 4480, 1040), False)], [one, two]), set())            # leaves the taskbar
        self.assertEqual(pick([((2560, 0, 4400, 1040), False), film], [one, two]), set())      # behind another window
        self.assertEqual(pick([((2560, 0, 4480, 1080), True), film], [one, two]), set())
        self.assertEqual(pick([film, ((0, 0, 2560, 1440), False)], [one, two]), {0, 1})

    def test_a_game_left_with_the_desktop_key_has_the_taskbar_over_it(self):
        from perception.full_screen import under_a_bar
        game = (0, 0, 2560, 1440)
        self.assertTrue(under_a_bar(game, [(0, 1392, 2560, 1440)]))
        self.assertFalse(under_a_bar(game, []))                                                # it is in front of the taskbar
        self.assertFalse(under_a_bar(game, [(0, 1438, 2560, 1486)]))                           # a taskbar that hides by itself
        self.assertFalse(under_a_bar(game, [(2560, 1032, 4480, 1080)]))                        # that of the other screen


try:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QGuiApplication, QMouseEvent
    from PyQt6.QtWidgets import QApplication, QMenu
except ImportError:
    QApplication = None


def made_up_screens():
    """An application on LAYOUT. Qt reads the file while it starts, by a name without a colon."""
    if QApplication.instance() is None:
        os.environ.pop("QT_QPA_PLATFORM", None)
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
        old = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "screens.json"), "w", encoding="utf-8") as f:
                json.dump({"synchronousWindowSystemEvents": True, "windowFrameMargins": False, "screens": [
                    {"name": n, "x": x, "y": y, "width": w, "height": h, "logicalDpi": dpi, "logicalBaseDpi": 96, "dpr": 1}
                    for n, x, y, w, h, dpi in LAYOUT]}, f)
            os.chdir(tmp)
            try:
                made_up_screens.app = QApplication(["test", "-platform", "offscreen:configfile=screens.json"])
            finally:
                os.chdir(old)
    return QApplication.instance()


class Clock:
    def __init__(self):
        self.t = 1000.0

    def perf_counter(self):
        return self.t

    time = monotonic = perf_counter


@unittest.skipIf(QApplication is None, "needs PyQt6")
class OnScreens(unittest.TestCase):
    reader = Reader()

    def pet(self, kind="dynamic", **cfg):
        from config_manager import ConfigManager
        import ui.bubble_place as bp
        import ui.dynamic_pet_widget as dpw
        import ui.pet_gravity as pg
        import ui.pet_travel as pt
        self.app = made_up_screens()
        if len(screens.now()) != len(LAYOUT):
            self.skipTest("another test has already started Qt with one screen: run this file by itself")
        self.clock = Clock()
        base = {"gravity_mode": "normal", "move_locked": False, "walk_enabled": False, "jetpack_fly_enabled": False,
                "dev_desktop_agent_enabled": False, "window_interaction_enabled": False, "roam_screens": False,
                "dynamic_idle_style": "live2d_rt", "pet_pos_x": None, "pet_pos_y": None, "target_height": 240}
        for p in (mock.patch.object(ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(ConfigManager, "load", lambda s: s.config), mock.patch.object(bp, "windows_on", lambda s: []),
                  mock.patch.object(dpw, "_reader", self.reader), mock.patch.object(dpw, "time", self.clock), mock.patch.object(pg, "time", self.clock),
                  mock.patch.object(pt, "time", self.clock), mock.patch.object(screens, "full_screen_keys", lambda scrs: set())):
            p.start()
            self.addCleanup(p.stop)
        patch = mock.patch.dict(ConfigManager().config, {**base, **cfg})
        patch.start()
        self.addCleanup(patch.stop)
        if kind == "static":
            from ui.pet_widget import DesktopPetWidget
            p = DesktopPetWidget(target_height=240)
            p._anim_timer.stop()
        else:
            p = dpw.DynamicDesktopPetWidget()
            p.physics_timer.stop()
        self.addCleanup(p.deleteLater)
        self.addCleanup(p.hide)
        p.setUpdatesEnabled(False)                  # drawing every step takes most of the time and is not looked at
        p.show()
        self.app.processEvents()
        return p

    def key(self, name):
        return next(s.key for s in screens.now() if s.name == name)

    def on(self, p):
        return p._here(screens.now()).name

    def steps(self, p, n, until=None, each=None):
        for i in range(n):
            self.clock.t += 1 / 60
            p._step_60fps()
            if each:
                each()
            if until and until():
                return i + 1
        return n

    def put(self, p, name, x=300, dy=0):
        p._stop_nav()
        p._air = None
        g = next(s for s in screens.now() if s.name == name).avail
        from PyQt6.QtCore import QRect
        p.move(g[0] + x, p._ground_y(QRect(*g)) - dy)
        p._apply_size()                             # (only the offscreen platform changes her size on the way)
        p.set_action("idle")

    def travel(self, p, name):
        """Sends her there and checks every step: always on a screen, no jump the eye could see."""
        last = [None]

        def look():
            c = p.geometry().center()
            s = screens.at(screens.now(), c.x(), c.y())
            self.assertIsNotNone(s, (c, p.current_action_key))
            x, y = s.phys(p.x() + p.width() / 2, p.y() + p.height() / 2)
            if last[0] is not None:
                self.assertLess(abs(x - last[0][0]) + abs(y - last[0][1]), 170, (last, x, y, s.name))
            last[0] = (x, y)
        n = self.steps(p, 5000, lambda: not p._trip and not p._nav_state and not p._air, look)
        self.assertLess(n, 5000)
        self.assertEqual(self.on(p), name)
        self.assertEqual(p.screen().name(), name)

    def go_everywhere(self, **cfg):
        p = self.pet(**cfg)
        for a, b in (("A", "B"), ("B", "A"), ("A", "C"), ("C", "B"), ("A", "Up"), ("Up", "B")):
            self.put(p, a)
            self.steps(p, 2)
            self.assertTrue(p.send_to_screen(self.key(b)), (cfg, a, b))
            self.travel(p, b)
            self.assertEqual(p.y(), p._ground_y(), (cfg, a, b))
            self.assertIn(p.current_action_key, ("idle", "peek", "peek_enter"))
        self.assertEqual(screens.saved_screen(p.config_mgr, p.width(), p.height()).name(), "B")

    def test_everywhere_on_foot(self):
        self.go_everywhere(walk_enabled=True)

    def test_everywhere_flying(self):
        self.go_everywhere(jetpack_fly_enabled=True)

    def test_everywhere_when_asked(self):
        self.go_everywhere()                        # neither is switched on, but the user sends her

    def test_everywhere_with_the_webp_drawings(self):
        self.go_everywhere(walk_enabled=True, jetpack_fly_enabled=True, dynamic_idle_style="classic")

    def test_everywhere_while_the_drawings_are_still_read(self):
        self.reader = Reader(later=45)              # (3/4 s; also in the middle of a leap)
        for fly in (False, True):
            self.go_everywhere(walk_enabled=not fly, jetpack_fly_enabled=fly, dynamic_idle_style="classic")

    def test_anti_gravity_arrives_as_high_as_she_was(self):
        p = self.pet(gravity_mode="anti", jetpack_fly_enabled=True)
        self.put(p, "A", dy=300)
        self.steps(p, 2)
        self.assertTrue(p._aloft())
        self.assertTrue(p.send_to_screen(self.key("B")))
        self.assertEqual(p._trip.mode, "fly")
        self.travel(p, "B")
        self.assertTrue(p._aloft())
        self.assertEqual(p.current_action_key, "idle")

    def test_locked_and_interrupted(self):
        p = self.pet(move_locked=True)
        self.put(p, "A")
        self.assertFalse(p.send_to_screen(self.key("B")))
        self.assertIsNone(p._trip)
        p.config_mgr.config.update(move_locked=False, walk_enabled=True)
        p.set_move_locked(False)
        self.assertTrue(p.send_to_screen(self.key("B")))
        self.steps(p, 40)
        p.config_mgr.config["move_locked"] = True
        p.set_move_locked(True)                     # in the middle of the way
        x = p.x()
        self.steps(p, 60)
        self.assertEqual((p._trip, p._nav_state, p.x(), p.current_action_key), (None, None, x, "idle"))

    def test_sitting_she_gets_up_first(self):
        p = self.pet(walk_enabled=True)
        self.put(p, "A")
        self.assertTrue(p.trigger_floor_sit())
        self.steps(p, 100)
        self.assertTrue(p.send_to_screen(self.key("B")))
        self.assertIsNone(p._trip)
        self.steps(p, 400, lambda: p._trip is not None)
        self.travel(p, "B")

    def drop(self, p, x, y):
        def mouse(kind, x, y):
            ev = QMouseEvent(kind, QPointF(p.mapFromGlobal(QPointF(x, y))), QPointF(x, y), Qt.MouseButton.LeftButton,
                             Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
            {QEvent.Type.MouseButtonPress: p.mousePressEvent, QEvent.Type.MouseMove: p.mouseMoveEvent,
             QEvent.Type.MouseButtonRelease: p.mouseReleaseEvent}[kind](ev)
        c = p.geometry().center()
        mouse(QEvent.Type.MouseButtonPress, c.x(), c.y())
        for px, py in ((c.x() + 20, c.y() - 20), (x, y)):
            mouse(QEvent.Type.MouseMove, px, py)
            self.steps(p, 2)
        mouse(QEvent.Type.MouseButtonRelease, x, y)
        self.steps(p, 200)

    def test_dropped_she_falls_where_she_is(self):
        p = self.pet()
        for x, y, name in ((3300, 400, "B"), (2600, 700, "B"), (-1000, -100, "C"), (900, -700, "Up"), (900, 300, "A")):
            self.drop(p, x, y)
            self.assertEqual((self.on(p), p.y(), p.current_action_key), (name, p._ground_y(), "idle"), (x, y))
        p.config_mgr.config["gravity_mode"] = "anti"
        self.drop(p, 3300, 500)
        self.assertEqual((self.on(p), p._aloft()), ("B", True))

    def test_thrown_she_stays_on_the_screen_she_was_let_go_on(self):
        p = self.pet()
        for x, y, name in ((2000, 400, "A"), (2700, 500, "B"), (-300, 100, "C"), (900, -300, "Up")):
            for v in ((3000, -2000), (-3000, -2000), (4000, 0), (0, 3000)):
                with self.subTest(at=name, v=v):
                    self.put(p, name)
                    p.move(x - p.width() // 2, y - p.height() // 2)
                    here = self.on(p)
                    p._drag_v = v
                    p._let_go()
                    n = self.steps(p, 400, lambda: p._air is None, lambda: self.assertEqual(self.on(p), here))
                    self.assertLess(n, 400)
                    self.assertEqual(p.y(), p._ground_y())

    def test_the_second_pet_comes_over_from_another_screen(self):
        from ui.second_pet import SecondPet
        main = self.pet(walk_enabled=True)
        clock = mock.patch("ui.second_pet.time", self.clock)
        clock.start()
        self.addCleanup(clock.stop)
        p = SecondPet(main.config_mgr)
        self.addCleanup(p.leave)
        p.physics_timer.stop()
        p.setUpdatesEnabled(False)
        p.show()
        p.company = lambda: [main._bubble_anchor()[1]]
        self.put(main, "A", 700)
        self.put(p, "B")
        self.assertTrue(p.visit(asked=True))
        self.travel(p, "A")
        p.visit()                               # (nothing to walk if she happened to arrive beside her)
        self.steps(p, 3000, lambda: not p._nav_state)
        apart = abs(p.x() + p.width() / 2 - main.x() - main.width() / 2) / p.body()
        self.assertTrue(1.0 < apart < 1.7, apart)
        self.assertEqual((p.y(), p.config_mgr._main.get("pet_pos_x")), (p._ground_y(), None))

    def test_hiding_and_coming_out_on_any_screen_without_a_jump(self):
        p = self.pet()
        for name, side in (("C", "left"), ("B", "right"), ("A", "right"), ("Up", "left")):
            for left in (False, True):
                with self.subTest(screen=name, side=side, facing_left=left):
                    g = next(s for s in screens.now() if s.name == name).avail
                    w = p.width()
                    self.put(p, name, -w // 2 + 60 if side == "left" else g[2] - w // 2 - 60, 40 if name == "A" else 0)
                    p._facing_left = left
                    self.steps(p, 30)
                    seen = [p.x() + w / 2]

                    def look():
                        seen.append(p.x() + p.width() / 2 + p._body_off() + p._slide_now())
                    p.enter_peek_mode(side)
                    look()
                    self.steps(p, 400, lambda: p.current_action_key == "peek", look)
                    p._exit_peek_mode()
                    look()
                    self.steps(p, 400, lambda: p.current_action_key == "idle", look)
                    self.steps(p, 30, each=look)
                    self.assertLess(max(abs(b - a) for a, b in zip(seen, seen[1:])), 8)
                    self.assertAlmostEqual(seen[-1], p.x() + p.width() / 2, delta=0.5)
                    self.assertEqual(self.on(p), name)

    def test_no_hiding_between_two_screens(self):
        p = self.pet()
        right = 2560 + 1920
        self.drop(p, right - 20, 700)
        self.assertTrue(p._is_peeking)              # the desktop ends there
        p._is_peeking = False
        self.drop(p, 2560 + 20, 700)
        self.assertFalse(p._is_peeking)             # but not here
        self.assertEqual(p._hiding_side(), "right")

    def test_starts_where_she_was(self):
        for kind in ("dynamic", "static"):
            p = self.pet(kind, pet_pos_x=3000, pet_pos_y=700)
            self.assertEqual((p.pos(), p.screen().name()), (QPoint(3000, 700), "B"), kind)
            self.assertEqual(self.pet(kind, pet_pos_x=9000, pet_pos_y=700).screen().name(), "A", kind)

    def test_a_screen_is_unplugged(self):
        for kind, mode in (("dynamic", "normal"), ("dynamic", "anti"), ("static", "")):
            p = self.pet(kind, gravity_mode=mode)
            without_b = [s for s in screens.now() if s.name != "B"]
            if kind == "dynamic":
                self.put(p, "B", dy=300 if mode == "anti" else 0)
            else:
                p.send_to_screen(self.key("B"))
            self.assertEqual(self.on(p), "B")
            with mock.patch.object(screens, "now", lambda: without_b):
                p._screens_changed()
            self.app.processEvents()
            self.assertEqual((self.on(p), p.screen().name()), ("A", "A"), (kind, mode))
            self.assertTrue(0 <= p.x() + p.width() / 2 <= 2560 and p.y() > 0)
            if kind == "dynamic":
                self.steps(p, 200)
                self.assertEqual(p.current_action_key, "idle")
                self.assertEqual(p._aloft(), mode == "anti")
            there = p.pos()
            p._screens_changed()                    # nothing has changed any more
            self.assertEqual(p.pos(), there)

    def test_a_screen_shrinks(self):
        """Its floor is somewhere else afterwards: she stands on it, with anti-gravity too if she did before."""
        for mode in ("normal", "anti"):
            p = self.pet(gravity_mode=mode)
            for old_h, new_h in ((1080, 720), (720, 1080)):
                def lay(h):
                    return [s if s.name != "B" else s._replace(full=(*s.full[:3], h), avail=(*s.avail[:3], h)) for s in screens.now()]
                before, after = lay(old_h), lay(new_h)
                from PyQt6.QtCore import QRect
                p.move(3000, p._ground_y(QRect(*next(s for s in before if s.name == "B").avail)))
                p._screens_seen = before
                with mock.patch.object(screens, "now", lambda: after):
                    p._screens_changed()
                self.assertEqual(p.y(), p._ground_y(QRect(*next(s for s in after if s.name == "B").avail)), (mode, new_h))

    def test_on_the_way_to_a_screen_that_goes(self):
        p = self.pet(jetpack_fly_enabled=True)
        self.put(p, "A")
        p.send_to_screen(self.key("B"))
        self.steps(p, 300)
        self.assertEqual(p._nav_state, "jetpack_fly")
        without_b = [s for s in screens.now() if s.name != "B"]
        with mock.patch.object(screens, "now", lambda: without_b):
            p._screens_changed()
            self.steps(p, 600)
        self.assertEqual((p._trip, self.on(p)), (None, "A"))

    def test_by_herself_only_if_allowed_and_never_to_a_film(self):
        p = self.pet(walk_enabled=True, jetpack_fly_enabled=True)
        self.put(p, "A")
        self.clock.t += 9999
        with mock.patch("ui.pet_travel.random.random", lambda: 0.0):
            self.assertFalse(p._roam())                                     # as it always was
            p.config_mgr.config["roam_screens"] = True
            films = {self.key(n) for n in ("B", "C", "Up")}
            with mock.patch.object(screens, "full_screen_keys", lambda scrs: films):
                self.assertFalse(p._roam())
            self.assertFalse(p._roam())                                     # not again so soon
            self.clock.t += 9999
            with mock.patch.object(screens, "full_screen_keys", lambda scrs: films - {self.key("C")}):
                self.assertTrue(p._roam())
            self.assertEqual(p._trip.route[-1].name, "C")
            self.travel(p, "C")
            p.set_move_locked(True)
            self.clock.t += 9999
            self.assertFalse(p._roam())

    def test_menu_and_bubble(self):
        p = self.pet()
        self.put(p, "B")
        menu = QMenu()
        p.add_screen_entries(menu)
        self.assertEqual([a.text() for a in menu.actions()], ["去别的屏幕"])
        self.assertEqual(len(menu.actions()[0].menu().actions()), 3)
        with mock.patch.object(screens, "now", lambda two=screens.now()[:2]: two):
            menu = QMenu()
            p.add_screen_entries(menu)
            self.assertEqual([a.text() for a in menu.actions()], ["去左边的屏幕（主屏幕）"])
        with mock.patch.object(screens, "now", lambda one=screens.now()[:1]: one):
            menu = QMenu()
            p.add_screen_entries(menu)
            self.assertEqual(menu.actions(), [])
        for name in ("A", "B", "C", "Up"):
            self.put(p, name, x=0)
            x, y = p._calc_bubble_pos(300, 120, new=True)
            s = next(s for s in screens.now() if s.name == name).avail
            self.assertTrue(s[0] <= x and x + 300 <= s[0] + s[2] and s[1] <= y and y + 120 <= s[1] + s[3], (name, x, y))


if __name__ == "__main__":
    unittest.main()
