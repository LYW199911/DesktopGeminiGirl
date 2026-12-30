"""While she peeks from behind an edge: her bubble keeps to the bit of her that shows, and whatever happens is only to be seen
on her face, until she is asked to come out."""
import os
import sys
import unittest
from unittest import mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_window_side as ws
from tests.test_gravity import HAS_QT

if HAS_QT:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
    from PyQt6.QtGui import QImage, QMouseEvent
    from PyQt6.QtWidgets import QApplication

PACKS = {"live2d_rt_actions": False, "dynamic_idle_style": "classic"}
PEEKING = ("peek_enter", "peek")
PLACES = [(where, side) for where in ("screen", "window") for side in ("left", "right")]


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Edge(ws.Pets):
    beside, carry, to = ws.WindowSide.beside, ws.WindowSide.carry, ws.WindowSide.to

    def setUp(self):
        for name, new in (("ui.bubble_place.windows_on", lambda screen: self.windows), ("ui.bubble_place.QCursor.pos", lambda: QPoint(-5000, -5000))):
            p = mock.patch(name, new)
            p.start()
            self.addCleanup(p.stop)
        self.windows = []

    def peek(self, where="screen", side="right", settle=True, up=0, **cfg):
        """Let go at that edge of the screen, or beside that side of the window; `settle`: until she keeps still."""
        p = self.beside(None, **cfg)
        self.addCleanup(p.bubble.hide)
        p.show_critique("本喵已就位", duration_ms=600000)
        if where == "window":
            self.carry(p, side)
        else:
            pad = round(200 * p.scale_factor)
            self.to(p, -pad if side == "left" else self.edge.width() - p.width() + pad, p._ground_y() - up)
        self.let_go(p)
        self.assertTrue(p._is_peeking)
        if p._rig is not None:
            p._rig._peek["wait"] = 1e9
        if settle:
            self.ticks(p, 500, lambda: p.current_action_key == "peek" and p._sink_v == 0.0)
            if p._rig is not None:
                p._rig._peek["wait"] = 1e9
            self.ticks(p, 60)
        return p

    def seen(self, p) -> QRect:
        """What of her can be seen, on the screen."""
        if p._fade is not None:                 # (begins with the first picture: let it pass)
            self.look(p)
            self.clock.t += 0.5
        img = QImage(p.size(), QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p.render(img, flags=p.RenderFlag.DrawChildren)
        a = np.frombuffer(img.constBits().asstring(img.sizeInBytes()), np.uint8).reshape(img.height(), img.width(), 4)[:, :, 3] > 60
        g = self.edge.translated(-p.pos())
        a[:, :max(0, g.x())] = a[:, max(0, g.x() + g.width()):] = False
        ys, xs = np.where(a)
        return QRect(p.x() + int(xs.min()), p.y() + int(ys.min()), int(xs.max() - xs.min()) + 1, int(ys.max() - ys.min()) + 1)

    @staticmethod
    def tip(b) -> QPoint:
        """The end of the bubble's tail."""
        at = b._tail_at
        return b.pos() + {"above": QPoint(at, b.height()), "below": QPoint(at, 0), "left": QPoint(b.width(), at), "right": QPoint(0, at)}[b._tail_from]

    def near(self, p, msg=None):
        her, b = self.seen(p), p.bubble.geometry()
        tip = self.tip(p.bubble)
        off = max(her.x() - tip.x(), tip.x() - her.right(), her.y() - tip.y(), tip.y() - her.bottom(), 0)
        self.assertLess(off, 16, msg)                                       # it points at her
        self.assertTrue(self.edge.contains(b), msg)
        face = QRect(her.x(), her.y() + 14, her.width(), her.height() // 3)
        self.assertLess(b.intersected(face).width() * b.intersected(face).height(), 0.08 * face.width() * face.height(), msg)

    # ---- the bubble ----
    def test_it_is_beside_the_bit_that_shows(self):
        for cfg in ({}, PACKS, {"target_height": 300}):
            for where, side in PLACES:
                with self.subTest(where=where, side=side, **cfg):
                    if where == "window" and "target_height" in cfg:
                        continue
                    p = self.peek(where, side, **cfg)
                    self.near(p)
                    p.show_critique("再说一句，这句长一点点喵", duration_ms=600000)
                    self.near(p)
                    if where == "window":               # and not over there
                        b, r = p.bubble.geometry(), self.rect
                        if side == "right" and r["left"] + r["width"] + b.width() + 16 < self.edge.width():
                            self.assertGreaterEqual(b.x(), r["left"] + r["width"])
                        elif side == "left" and r["left"] > b.width() + 16:
                            self.assertLess(b.x() + b.width(), r["left"] + 1)

    def test_it_keeps_still_while_she_tucks_in_and_looks_out(self):
        for where, side in PLACES:
            p = self.peek(where, side)
            at = p.bubble.pos()
            for to in (1.0, 0.0):
                p._rig._peek.update(to=to, wait=1e9)
                for i in range(130):
                    self.ticks(p, 1)
                    if i % 40 == 0:
                        p._bubble_look()                # (its timer)
                    self.assertEqual(p.bubble.pos(), at, (where, side, to))

    def follow(self, p, until, msg, n=600):
        """Step by step: no leap, always on the same side of her."""
        at, side = p.bubble.pos(), p._bubble_side
        for i in range(n):
            self.ticks(p, 1)
            if i % 42 == 0:
                p._bubble_look()
            now = p.bubble.pos()
            self.assertLess(abs(now.x() - at.x()), 34, (msg, i))
            self.assertLess(abs(now.y() - at.y()), 34, (msg, i))
            self.assertTrue(self.edge.contains(p.bubble.geometry()), (msg, i))
            self.assertEqual(p._bubble_side, side, (msg, i))
            at = now
            if until():
                return
        self.fail(msg)

    def test_it_goes_along_without_leaps(self):
        for cfg in ({}, PACKS):
            for where, side in PLACES:
                msg = where, side, bool(cfg)
                p = self.peek(where, side, settle=False, up=260, **cfg)
                self.follow(p, lambda: p.current_action_key == "peek" and p._sink_v == 0.0, msg + ("in and down",))
                self.ticks(p, 30)
                self.near(p, msg)
                if where == "window":                   # found out
                    self.rect = None
                    p._look_at_side()
                else:
                    p._exit_peek_mode()
                standing = lambda: p.current_action_key == "idle" and p._air is None and p.y() == p._ground_y()
                self.follow(p, standing, msg + ("out",))
                self.ticks(p, 100)
                self.near(p, msg)

    def test_moved_by_hand_it_stays_there(self):
        p = self.peek(up=200, settle=False)
        p.bubble.move(100, 90)
        p.bubble.moved_by_hand = True
        self.ticks(p, 300)
        p._exit_peek_mode()
        self.ticks(p, 200)
        self.assertEqual(p.bubble.pos(), QPoint(100, 90))

    # ---- what happens stays on her face ----
    def stays(self, p, what, n=200):
        x = p.x()
        for _ in range(n):
            self.ticks(p, 1)
            self.assertIn(p.current_action_key, PEEKING, what)
            self.assertEqual((p.x(), p._is_peeking), (x, True), what)

    def test_reactions(self):
        from brain.emotions import EMOTIONS
        calls = {"happy": lambda p: p.trigger_happy_reaction(), "thinking": lambda p: (p.set_thinking(True), p.set_thinking(False)),
                 "focus": lambda p: p.move_to_focus(200, p.y()), "gesture": lambda p: p.trigger_gesture("wave"), "action": lambda p: p.set_action("shocked"),
                 **{"feels " + em: lambda p, em=em: p.set_emotion(em) for em in EMOTIONS},
                 **{"does " + do: lambda p, do=do: p._run_intent(None, do, None) for do in ("happy", "shocked", "think", "wave", "shy", "cry", "work", "sit", "peek")},
                 "goes": lambda p: p._run_intent("left", None, None)}
        for settle in (True, False):
            p = self.peek("screen", "right", settle=settle, walk_enabled=True, jetpack_fly_enabled=True)
            for name, call in calls.items():
                if not settle:
                    p = self.peek("screen", "right", settle=False) if p.current_action_key == "peek" else p
                call(p)
                self.stays(p, (name, settle), 40 if settle else 3)
            p._mood_until = 0.0
            self.assertEqual([k for k, _ in p._action_queue if k == "emotion"], [])      # nothing is kept for later

    def test_her_face_shows_it(self):
        p = self.peek()
        p.trigger_happy_reaction()
        self.assertEqual(p._rig.expression, "happy")
        p.set_thinking(True)
        self.assertEqual(p._rig.expression, "think")
        p._exit_peek_mode()                             # out, and still thinking
        self.ticks(p, 200, lambda: p.current_action_key == "thinking")

    def test_hearts_come_from_where_she_shows(self):
        for cfg in ({}, PACKS):
            for where, side in PLACES:
                p = self.peek(where, side, **cfg)
                p.particles.clear()
                her = self.seen(p)
                p.trigger_happy_reaction()
                self.assertEqual(len(p.particles), 7)
                for h in p.particles:
                    self.assertTrue(her.adjusted(-22, -5, 22, 5).contains(round(p.x() + h.x), round(p.y() + h.y)), (where, side, h.x, h.y, her))

    def test_coming_out_is_not_broken_off(self):
        for call in (lambda p: p.trigger_happy_reaction(), lambda p: p.set_emotion("shocked")):
            p = self.peek()
            p._exit_peek_mode()
            self.ticks(p, 40)
            call(p)
            self.ticks(p, 3)
            self.assertEqual(p.current_action_key, "peek_exit")
            self.ticks(p, 200, lambda: p.current_action_key == "idle")

    # ---- clicks ----
    def press(self, p, kind):
        at = QPointF(self.seen(p).center())
        left, none = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
        QApplication.sendEvent(p, QMouseEvent(kind, at - QPointF(p.pos()), at, left, none if kind == QEvent.Type.MouseButtonRelease else left,
                                              Qt.KeyboardModifier.NoModifier))

    def test_double_click(self):
        T = QEvent.Type
        for cfg in ({}, PACKS):
            for where, side in PLACES:
                p = self.peek(where, side, **cfg)
                x, y, bubble = p.x(), p.y(), p.bubble.pos()
                self.press(p, T.MouseButtonPress)
                self.ticks(p, 4)
                self.press(p, T.MouseButtonRelease)
                self.assertEqual(p.current_action_key, "peek_exit")         # a click works at once, as ever
                self.ticks(p, 9)
                self.press(p, T.MouseButtonDblClick)
                self.ticks(p, 4)
                self.press(p, T.MouseButtonRelease)
                self.assertTrue(p.particles)
                self.stays(p, (where, side))
                self.assertEqual((p.x(), p.y()), (x, y))
                self.assertLess((p.bubble.pos() - bubble).manhattanLength(), 4)
                self.assertFalse(p._peek_timer.isActive())          # (no end to it, as before)
                self.assertFalse(p._double_click)

    def test_slow_double_click_and_single_click(self):
        T = QEvent.Type
        for double in (True, False):
            p = self.peek()
            self.press(p, T.MouseButtonPress)
            self.press(p, T.MouseButtonRelease)
            self.ticks(p, 28)                           # she is jumping out already
            if double:
                self.press(p, T.MouseButtonDblClick)
                self.press(p, T.MouseButtonRelease)
                self.assertTrue(p.particles)
            self.ticks(p, 120, lambda: p.current_action_key == "idle")
            self.assertFalse(p._is_peeking)

    def test_asked_for_she_comes_out_and_does_it(self):
        p = self.peek()
        p.cycle_next_outfit()                           # wheel, middle button
        self.assertEqual(p.current_action_key, "peek_exit")
        self.ticks(p, 200, lambda: p.current_action_key == "idle")
        p = self.peek()
        p.request_pose("wave")
        self.ticks(p, 200, lambda: p.current_action_key == "wave")
        p = self.peek(up=250, gravity_mode="anti", jetpack_fly_enabled=True)
        self.assertTrue(p.is_flying())
        p.request_flight(False)                         # 降落
        self.assertEqual(p.current_action_key, "peek_exit")
        self.ticks(p, 900, lambda: p.current_action_key == "idle" and p.y() == p._ground_y())

    # ---- the settings, sleep, other small things ----
    def test_saving_the_settings(self):
        for cfg in ({}, PACKS):
            for where, side in PLACES:
                p = self.peek(where, side, **cfg)
                p.physics_timer.start = lambda *_: None
                was = p.x(), p.y(), p.current_action_key
                p.update_size(240)
                p.reload_textures()
                p.set_sprite_enabled(True)
                self.assertEqual((p.x(), p.y(), p.current_action_key, p._slide_now()), (*was, 0.0), (where, side))
                self.stays(p, (where, side), 60)

    def test_another_size(self):
        for where, side in PLACES:
            p = self.peek(where, side)
            soles, r = p.y() + p._soles(), self.rect
            edge = {"screen": {"left": 0, "right": self.edge.width()}, "window": {"left": r["left"], "right": r["left"] + r["width"]}}[where][side]
            for h in (300, 180):
                p.update_size(h)
                self.ticks(p, 40)
                her = self.seen(p)
                on_left = (where, side) in (("screen", "left"), ("window", "right"))
                self.assertLessEqual(abs((her.x() if on_left else her.x() + her.width()) - edge), 1, (where, side, h))
                self.assertLessEqual(abs(p.y() + p._soles() - soles), 1.5)
                self.near(p, (where, side, h))

    def test_going_to_sleep_she_comes_out_first(self):
        for where, side in PLACES:
            p = self.peek(where, side)
            p.enter_sleep_animation()
            self.assertFalse(p.bubble.isVisible())
            seen = [p.current_action_key]
            for _ in range(200):
                self.ticks(p, 1)
                if seen[-1] != p.current_action_key:
                    seen.append(p.current_action_key)
            self.assertEqual(seen[:2], ["peek_exit", "sleep_enter"])
            self.assertTrue(p._is_sleeping_anim)
        p = self.peek()
        p.enter_sleep_animation()
        p.wake_from_sleep_animation()                   # thought better of it
        self.ticks(p, 200)
        self.assertEqual((p.current_action_key, p._is_sleeping_anim), ("idle", False))
        p = self.peek()
        p.enter_sleep_animation()
        self.to(p, 300, p._ground_y() - 100)            # taken away meanwhile
        self.let_go(p)
        self.assertTrue(p._is_sleeping_anim)

    def test_she_is_not_turned_round(self):
        from ui.second_pet import SecondPetKeeper
        for side in ("left", "right"):
            p = self.peek(side=side)
            was = p._facing_left
            for x in (0, 700):
                SecondPetKeeper._look_at(p, QRect(x, 500, 100, 200), 3.0)
                self.assertEqual(p._facing_left, was)

    def test_microphone_and_the_box_for_words(self):
        for where, side in PLACES:
            p = self.peek(where, side)
            her = self.seen(p)
            x = p.x() + p._mic_x() - 28
            self.assertTrue(her.x() - 40 < x < her.right() + 40 and 18 <= x <= self.edge.width() - 18, (where, side, x, her))
            box = p._dialog_from()
            self.assertLess(abs(box.x() + 45 - her.x()), p.width() * 0.5)


if __name__ == "__main__":
    unittest.main()
