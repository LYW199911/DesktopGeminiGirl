"""Clicked and stroked: what counts as which, what she does and when she says something about it."""
import os
import random
import sys
import types
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_gravity import HAS_QT, Clock
from tests.test_natural_moves import Pets

if HAS_QT:
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent
    import ui.touch as touch

NONE = Qt.MouseButton.NoButton if HAS_QT else None


class TouchTest(Pets):
    def pet(self, second=False, part="head", **cfg):
        p = super().pet(second=second, **cfg)
        self.clock.monotonic = self.clock.perf_counter
        patch = mock.patch.object(touch, "time", self.clock)
        patch.start()
        self.addCleanup(patch.stop)
        self.did, self.said, self.part = [], [], part
        if p._rig is not None:                  # (what the rig itself makes of it: tests/test_touch_rig.py or the like)
            p._rig.part_at = lambda x, y: self.part(x, y) if callable(self.part) else self.part
            p._rig.touch = lambda part, how, dx=0.0, dy=0.0: self.did.append((part, how, dx, dy))
            p._rig.touching = lambda: False
        p.touch.say = lambda line, instead=False: (self.said.append(line), True)[1]
        self.dice = mock.patch.object(touch.random, "random", lambda: 0.0)      # she always wants to say something
        self.dice.start()
        self.addCleanup(self.dice.stop)
        self.at = p.x() + p.width() / 2, p.y() + p.height() * 0.4
        return p

    def controller(self, pet, **cfg):
        c = types.SimpleNamespace(
            pet=pet, live=None, picture=None, companion=None, second_pet=None, _game_hwnd=0, _is_sleeping=False, _is_analyzing=False,
            _voice_recording=False, _voice_transcribing=False, _code_dialog=None, click_consent=mock.Mock(), speaker=mock.Mock(),
            logger=mock.Mock(), config_mgr=cfg, _last_line=("", 0.0))
        c.click_consent.pending.return_value = False
        c.speaker.is_playing.return_value = False
        return c

    def still(self):
        p = types.SimpleNamespace(set_speaking=mock.Mock(), stop_speaking=mock.Mock(), _api_thinking=False, last_critique_text="",
                                  touch=types.SimpleNamespace(line=None),
                                  bubble=mock.Mock(isVisible=lambda: False, _full_text=""), interaction_dialog=mock.Mock(isVisible=lambda: False))

        def show(text, duration_ms=None, replies=None):
            p.last_critique_text = p.bubble._full_text = text
            p.bubble.isVisible = lambda: True
        p.show_critique = mock.Mock(side_effect=show)
        return p

    def hows(self):
        return [d[1] for d in self.did]

    def event(self, p, kind, button=None, buttons=None):
        left = Qt.MouseButton.LeftButton
        glob = QPointF(*self.at)
        button = left if button is None else button
        ev = QMouseEvent(kind, QPointF(p.mapFromGlobal(glob)), glob, button, button if buttons is None else buttons, Qt.KeyboardModifier.NoModifier)
        {QEvent.Type.MouseButtonPress: p.mousePressEvent, QEvent.Type.MouseMove: p.mouseMoveEvent, QEvent.Type.MouseButtonDblClick: p.mouseDoubleClickEvent,
         QEvent.Type.MouseButtonRelease: p.mouseReleaseEvent}[kind](ev)

    def click(self, p, wait=1):
        self.event(p, QEvent.Type.MouseButtonPress)
        self.ticks(p, 4)
        self.event(p, QEvent.Type.MouseButtonRelease, buttons=NONE)
        self.ticks(p, wait)

    def double(self, p):
        self.click(p, 6)
        self.event(p, QEvent.Type.MouseButtonDblClick)
        self.ticks(p, 4)
        self.event(p, QEvent.Type.MouseButtonRelease, buttons=NONE)

    def hover(self, p, vx, vy, n, button=None):
        """The mouse goes on over her for n steps, no button held."""
        for _ in range(n):
            self.at = self.at[0] + vx / 60, self.at[1] + vy / 60
            self.event(p, QEvent.Type.MouseMove, NONE, button or NONE)
            self.ticks(p, 1)

    def rub(self, p, times=6, v=300.0, steps=10, **how):
        for i in range(times):
            self.hover(p, v if i % 2 else -v, 0.0, steps, **how)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Clicks(TouchTest):
    def test_a_click_shows_at_once(self):
        p = self.pet(part="tail")
        self.event(p, QEvent.Type.MouseButtonPress)
        self.assertEqual(self.did, [])
        self.event(p, QEvent.Type.MouseButtonRelease, buttons=NONE)
        self.assertEqual(self.did, [("tail", "click", 0.0, 0.0)])

    def test_dragging_is_no_click(self):
        p = self.pet()
        self.pick_up(p)
        self.pull(p, 300, n=20)
        self.let_go(p)
        self.ticks(p, 60)
        self.assertEqual((self.did, self.said), ([], []))

    def test_beside_her(self):
        p = self.pet(part="")
        self.click(p, 60)
        self.assertEqual((self.did, self.said), ([], []))

    def test_a_double_click_makes_her_happy(self):
        p = self.pet(part="tail")
        self.double(p)
        self.assertEqual(p.current_action_key, "happy")
        self.assertEqual(self.hows(), ["click", "end"])
        self.assertEqual(self.said, [])
        at = p.pos()
        self.ticks(p, 60)
        self.assertEqual((self.said, p.pos()), ([], at))

    def test_a_double_click_where_she_does_not_want_it(self):
        p = self.pet(part="keep_off")
        self.double(p)
        self.assertEqual((p.current_action_key, self.hows(), p.particles), ("idle", ["click", "click"], []))

    def test_on_and_on(self):
        p = self.pet(part="tail")
        self.double(p)
        for _ in range(3):
            self.ticks(p, 6)
            self.double(p)
        self.assertEqual(self.hows().count("click"), 7)     # all but the first double click are pokes
        self.ticks(p, 60)
        self.assertEqual(len(self.said), 1)
        self.assertIn(self.said[0], touch.LINES["main"]["tail"][touch.AGAIN])

    def test_asleep_a_click_only_wakes_her(self):
        p = self.pet()
        p.enter_sleep_animation()
        self.ticks(p, 200)
        self.click(p, 60)
        self.assertEqual((self.did, self.said), ([], []))
        self.assertNotEqual(p.current_action_key, "sleep_loop")

    def test_switched_off_it_is_as_before(self):
        p = self.pet(touch_reactions_enabled=False)
        self.rub(p)
        self.click(p, 60)
        self.assertEqual((self.did, self.said), ([], []))
        self.assertGreater(p._rig.pat_amt, 0.0)

    def test_right_button_and_long_press(self):
        p = self.pet()
        right = Qt.MouseButton.RightButton
        with mock.patch.object(p, "_show_context_menu") as menu:
            self.event(p, QEvent.Type.MouseButtonPress, right)
            self.rub(p, button=right)
            self.event(p, QEvent.Type.MouseButtonRelease, right, NONE)
        menu.assert_called_once()
        self.assertEqual(self.did, [])

    def test_where_it_is_on_the_canvas(self):
        for left in (False, True):
            p = self.pet()
            seen = []
            self.part = lambda x, y: seen.append((x, y)) or "head"
            p._facing_left = left
            on_screen = p._her_transform().map(p._rig_transform().map(QPointF(500.0, 300.0)))
            p.touch.click(on_screen)
            self.assertAlmostEqual(seen[-1][0], 500.0, 3)
            self.assertAlmostEqual(seen[-1][1], 300.0, 3)
            p.touch_react("head", "stroke", 10.0, 0.0)
            self.assertGreater(self.did[-1][2] * (-1 if left else 1), 10.0)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Stroked(TouchTest):
    def test_to_and_fro(self):
        p = self.pet()
        self.rub(p, 3)
        self.assertEqual(self.did, [])          # (half a second: not yet)
        self.rub(p, 7)
        self.assertEqual(set(self.hows()), {"stroke"})
        self.ticks(p, 60)
        self.assertEqual(self.hows()[-1], "end")
        self.assertEqual(self.hows().count("end"), 1)

    def test_up_and_down_and_round(self):
        import math
        p = self.pet()
        for i in range(10):
            self.hover(p, 0.0, 300.0 if i % 2 else -300.0, 10)
        self.assertIn("stroke", self.hows())
        self.ticks(p, 60)
        self.did.clear()
        for i in range(120):
            self.hover(p, 250 * math.cos(i / 6), 250 * math.sin(i / 6), 1)
        self.assertIn("stroke", self.hows())

    def test_passing_by_and_back(self):
        for v, slant in ((200, 0), (900, 0), (300, 250), (120, 60)):
            p = self.pet()
            self.at = p.x() + 60, self.at[1]
            self.hover(p, v, slant, int(150 / v * 60))
            self.hover(p, -v, -slant, int(150 / v * 60))
            self.ticks(p, 60)
            self.assertEqual(self.did, [], (v, slant))

    def test_resting_and_trembling(self):
        p = self.pet()
        self.ticks(p, 120)
        self.rub(p, 40, v=120.0, steps=3)       # 6 px to and fro
        self.assertEqual(self.did, [])

    def test_not_where_she_only_takes_clicks(self):
        for part in ("face", "keep_off", ""):
            p = self.pet(part=part)
            self.rub(p, 14)
            self.assertEqual(self.did, [], part)

    def test_across_the_face_for_a_moment(self):
        p = self.pet()
        self.part = lambda x, y: "face" if 420 < x < 450 else "head" if x < 440 else "ear_R"
        self.rub(p, 14)
        self.assertIn("stroke", self.hows())
        self.assertNotIn("end", self.hows())
        self.assertNotIn("face", [d[0] for d in self.did])

    def test_from_the_head_to_the_tail(self):
        p = self.pet()
        self.rub(p, 10)
        self.part = "tail"
        self.rub(p, 14)
        parts = [d[0] for d in self.did]
        end = self.hows().index("end")
        self.assertEqual((set(parts[:end + 1]), set(parts[end + 1:])), ({"head"}, {"tail"}))

    def test_when_she_is_not_to_be_stroked(self):
        def live(p): p.switch_states = lambda: {"live": True}
        def carried(p): p.is_dragging = True
        def hiding(p): p._is_peeking = True
        def asleep(p): p._is_sleeping_anim = True
        def gone(p): p._sprite_enabled = False
        def walking(p): p._nav_state = "walking"
        def face(p): p.face_capture = types.SimpleNamespace(on=True, face=lambda: None)
        for how in (live, carried, hiding, asleep, gone, walking, face):
            p = self.pet()
            how(p)
            for i in range(80):                 # (without her own steps)
                self.clock.t += 1 / 60
                p.touch.moved(QPointF(100, 100), QPointF(100 + 40 * (i // 8 % 2), 100))
            self.assertEqual(self.did, [], how.__name__)

    def test_picked_up_while_stroked(self):
        p = self.pet()
        self.rub(p, 10)
        self.event(p, QEvent.Type.MouseButtonPress)
        self.assertEqual(self.hows()[-1], "end")

    def test_she_does_not_walk_off(self):
        p = self.pet(walk_enabled=True)
        p._wander_pause_ticks = 60
        self.rub(p, 20)
        self.assertGreater(p._wander_pause_ticks, 100)

    def test_what_is_under_the_mouse_is_asked_rarely(self):
        p = self.pet()
        asked = []
        self.part = lambda x, y: asked.append(1) or "head"
        for i in range(1000):                   # a mouse that reports 1000 times a second
            self.clock.t += 0.001
            p.touch.moved(QPointF(100, 100), QPointF(100 + i % 30, 100))
        self.assertLessEqual(len(asked), 26)

    def test_thirty_pictures_again_afterwards(self):
        p = self.pet()
        self.rub(p, 10)
        self.assertFalse(p._standing_still())
        self.ticks(p, 400)
        stood = sum(1 for _ in range(300) if (self.ticks(p, 1), p._standing_still())[1])
        self.assertGreater(stood, 40)               # (between two blinks and glances, as ever)


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Words(TouchTest):
    def test_not_again_and_again(self):
        p = self.pet(part="hand")
        for _ in range(6):
            self.click(p, 5 * 60)               # (5 s apart: each by itself)
        self.assertEqual(len(self.said), 1)
        self.ticks(p, 15 * 60)
        self.click(p, 60)
        self.assertEqual(len(self.said), 2)

    def test_mostly_she_only_moves(self):
        p = self.pet(part="hand")
        said = 0
        with mock.patch.object(touch.random, "random", random.Random(3).random):
            for _ in range(200):
                self.clock.t += 100.0
                self.said.clear()
                p.touch.click(QPointF(100, 100))
                self.clock.t += 1.0
                p.touch.tick()
                said += len(self.said)
        self.assertTrue(20 < said < 80, said)

    def test_when_she_could_not_speak_it_is_not_said_later(self):
        p = self.pet()
        p.touch.say = lambda line: False
        self.click(p, 60)
        p.touch.say = lambda line, instead=False: self.said.append(line) or True
        self.ticks(p, 600)
        self.assertEqual(self.said, [])

    def test_no_words_when_she_takes_no_notice(self):
        p = self.pet()
        p._rig.touch = lambda *a: False
        self.click(p, 60)
        self.rub(p, 30)
        self.assertEqual(self.said, [])

    def test_stroked_for_a_while(self):
        p = self.pet()
        self.rub(p, 30)
        self.assertEqual(len(self.said), 1)
        self.assertIn(self.said[0], touch.LINES["main"]["head"][touch.STROKED])

    def test_there_are_lines_for_everything(self):
        parts = ("ear_L", "ear_R", "head", "face", "hair", "hand", "belly", "tail", "leg", "keep_off")
        for who in (*touch.LINES, "somebody else"):
            for part in parts:
                for kind in (touch.ONCE, touch.AGAIN, *((touch.STROKED,) if part in touch.PLACE else ())):
                    said = touch.lines(who, part, kind)
                    self.assertTrue(said, (who, part, kind))
                    self.assertTrue(all(0 < len(s) <= 24 for s in said), said)

    def test_the_second_pet_has_her_own(self):
        p = self.pet(second=True, part="tail", second_pet_character="calm")
        self.click(p, 60)
        self.assertEqual(self.said, ["别动尾巴。"])

    # ---- whether she may speak ----
    def test_she_does_not_interrupt(self):
        def ok(c): pass
        def speaking(c): c.speaker.is_playing.return_value = True
        def listening(c): c._voice_recording = True
        def writing(c): c._voice_transcribing = True
        def thinking(c): c._is_analyzing = True
        def bubble(c): c.pet.bubble.isVisible = lambda: True
        def dialog(c): c.pet.interaction_dialog.isVisible = lambda: True
        def live(c): c.live = types.SimpleNamespace(running=True)
        def quiet(c): c.companion = types.SimpleNamespace(quiet=lambda: True)
        def game(c): c._game_hwnd = 5
        def asking(c): c.click_consent.pending.return_value = True
        def others(c): c.second_pet = types.SimpleNamespace(pet=self.still(), _next=[1], _asking="")
        for how in (ok, speaking, listening, writing, thinking, bubble, dialog, live, quiet, game, asking, others):
            c = self.controller(self.still())
            how(c)
            self.assertEqual(touch.speak(c, c.pet, "主人，喵。"), how is ok, how.__name__)
            self.assertEqual(c.pet.show_critique.called, how is ok, how.__name__)

    def test_read_aloud_only_where_it_is_free(self):
        for cfg, free in (({}, True), ({"tts_engine": "hachimic"}, True), ({"tts_engine": "gemini_tts"}, False),
                          ({"tts_engine": "openai_tts", "tts_api_url": "http://127.0.0.1:9880/v1/audio/speech"}, True),
                          ({"tts_engine": "openai_tts", "tts_api_url": "https://example.com/v1/audio/speech"}, False)):
            c = self.controller(self.still(), **cfg)
            self.assertTrue(touch.speak(c, c.pet, "喵。"))
            self.assertEqual(c.speaker.speak_async.called, free, cfg)

    def test_the_second_pet_speaks_without_a_voice(self):
        c = self.controller(self.still())
        other = self.still()
        c.second_pet = types.SimpleNamespace(pet=other, _next=[], _asking="", _speaks_until=0.0)
        self.assertTrue(touch.speak(c, other, "嗯。"))
        other.show_critique.assert_called_once()
        c.pet.show_critique.assert_not_called()
        c.speaker.speak_async.assert_not_called()


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Instead(TouchTest):
    """Clicked somewhere else while she still speaks about the last touch: the new line takes its place."""

    def speaker_of(self, second=False, **cfg):
        """(pet, controller): the real way from her Touch to the bubble; her line about her tail is on."""
        p = self.pet(second=second, part="tail", **cfg)
        c = self.controller(self.still() if second else p, **cfg)
        c.config_mgr = p.config_mgr
        if second:
            c.second_pet = types.SimpleNamespace(pet=p, _next=[], _asking="", _speaks_until=0.0)
        touch.listen(c, p)
        self.click(p, 40)
        self.assertIn(p.last_critique_text, self.of(p, "tail"))
        self.assertTrue(p.bubble.isVisible())
        c.speaker.is_playing.return_value = not second
        c.speaker.reset_mock()
        self.addCleanup(p.bubble.hide_bubble)
        return p, c

    def of(self, p, part):
        from brain import relationship
        return [relationship.say(s, p.config_mgr.get) for kind in (0, 1) for s in touch.lines(p.touch_voice(), part, kind)]

    def test_clicks_elsewhere_replace_it(self):
        for second in (False, True):
            p, c = self.speaker_of(second)
            self.part = "hand"
            self.click(p, 20)
            self.click(p, 200)
            self.assertIn(p.last_critique_text, self.of(p, "hand"))
            self.assertEqual(p.bubble._full_text, p.last_critique_text)
            names = [x[0] for x in c.speaker.method_calls if x[0] != "is_playing"]
            self.assertEqual(names, [] if second else ["cut_off", "speak_async"])

    def test_a_quick_double_click_elsewhere_too(self):
        p, _ = self.speaker_of()
        self.part = "head"
        self.double(p)
        self.assertEqual(p.current_action_key, "idle")      # not the happy hop: it goes with what she says
        self.ticks(p, 200)
        self.assertIn(p.last_critique_text, self.of(p, "head"))

    def test_one_click_elsewhere_or_more_on_the_same_part_do_not(self):
        p, c = self.speaker_of()
        line = p.last_critique_text
        self.part = "hand"
        self.click(p, 200)
        self.part = "tail"
        for _ in range(8):
            self.click(p, 10)
        self.ticks(p, 200)
        self.assertEqual(p.last_critique_text, line)
        c.speaker.cut_off.assert_not_called()

    def test_not_one_line_after_the_other(self):
        p, _ = self.speaker_of()
        lines = [p.last_critique_text]
        for i in range(60):                     # 5 clicks a second for 12 s, always somewhere else
            self.part = ("hand", "hand", "head", "head", "leg", "leg")[i % 6]
            self.click(p, 8)
            if p.last_critique_text != lines[-1]:
                lines.append(p.last_critique_text)
        self.assertTrue(3 <= len(lines) <= 7, lines)

    def test_what_others_say_is_left_alone(self):
        def ai(p, c):
            c._last_line = ("别的话", 0.0)
            p.show_critique("别的话")
        def ai_only_heard(p, c): c._last_line = ("别的话", 0.0)
        def shown_only(p, c): p.show_critique("提醒")
        def live(p, c): c.live = types.SimpleNamespace(running=True)
        def recording(p, c): c._voice_recording = True
        def thinking(p, c): c._is_analyzing = True
        def buddy(p, c): c.second_pet = types.SimpleNamespace(pet=None, _next=[1], _asking="")
        for how in (ai, ai_only_heard, shown_only, live, recording, thinking, buddy):
            for late in (False, True):          # before the clicks, or between them and her line
                p, c = self.speaker_of()
                if not late:
                    how(p, c)
                line = p.last_critique_text
                self.part = "hand"
                self.click(p, 2)
                self.click(p, 2)
                if late:
                    how(p, c)
                    line = p.last_critique_text
                self.ticks(p, 200)
                self.assertEqual(p.last_critique_text, line, (how.__name__, late))
                c.speaker.cut_off.assert_not_called()

    def test_the_main_pets_words_are_not_cut_by_the_second(self):
        p, c = self.speaker_of(second=True)
        c.speaker.is_playing.return_value = True
        line, self.part = p.last_critique_text, "hand"
        self.click(p, 20)
        self.click(p, 200)
        self.assertEqual(p.last_critique_text, line)
        c.speaker.cut_off.assert_not_called()


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class OtherLooks(TouchTest):
    def test_two_pets_count_for_themselves(self):
        a, b = self.pet(), self.pet(second=True)
        self.assertIsNot(a.touch, b.touch)
        a.touch.click(QPointF(100, 100))
        self.assertEqual((a.touch._clicks, b.touch._clicks), (1, 0))

    def test_the_drawn_frames(self):
        p = self.pet(dynamic_idle_style="classic", live2d_rt_actions=False)
        self.assertFalse(p._rig_active())
        self.at = self.at[0], p.y() + p._soles() - 280 * p.scale_factor
        self.click(p, 2)
        self.assertEqual(p.current_action_key, "happy")
        p.set_action("idle")
        self.at = self.at[0], p.y() + p._soles() - 60 * p.scale_factor
        self.click(p, 2)
        self.assertEqual(p.current_action_key, "shocked")

    def test_the_still_drawing(self):
        import ui.pet_widget as pw
        self.pet()                              # (patches the config and the clock)
        patch = mock.patch.object(pw, "time", self.clock)
        patch.start()
        self.addCleanup(patch.stop)
        p = pw.DesktopPetWidget()
        p._anim_timer.stop()
        self.addCleanup(p.deleteLater)
        p.touch.say = lambda line: self.said.append(line) or True
        before = p.current_filename

        def steps(n):
            for _ in range(n):
                self.clock.t += 0.08
                p._step_hover()
        self.at = p.x() + p.width() / 2, p.y() + 40
        self.event(p, QEvent.Type.MouseButtonPress)
        self.event(p, QEvent.Type.MouseButtonRelease, buttons=NONE)
        self.assertNotEqual(p.current_filename, before)
        steps(40)
        self.assertEqual((p.current_filename, len(self.said)), (before, 1))
        self.event(p, QEvent.Type.MouseButtonPress)     # carried
        self.at = self.at[0] - 80, self.at[1]
        self.event(p, QEvent.Type.MouseMove)
        self.event(p, QEvent.Type.MouseButtonRelease, buttons=NONE)
        self.assertEqual(p.current_filename, before)


if __name__ == "__main__":
    unittest.main()
