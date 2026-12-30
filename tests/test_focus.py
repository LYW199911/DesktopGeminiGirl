"""Focus sessions: the rules (brain/focus.py), her part in them (ui/companion.py) and the menu."""
import os
import random
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain.companion_lines import LINES, Picker
from brain.focus import AGAIN, BACK, ENOUGH, FINE, REST, Focus
from brain.reminders import Moment
from tests.test_companion import Base, QApplication, comp


class Clock:
    def __init__(self, minutes=25):
        self.f = Focus(Picker(rng=random.Random(2)))
        self.start = self.now = 1_772_600_000.0
        self.said = []                          # (minutes since the start, buttons)
        self.lines = []
        self.f.start(minutes, self.now)

    def run(self, minutes, scene="work", idle=0.0, busy=False):
        end, began = self.now + minutes * 60, self.now
        while self.now < end - 0.001:
            self.now += 5
            say = self.f.tick(Moment(self.now, self.now - began if idle == "growing" else idle, scene, busy))
            if say:
                self.said.append((round((self.now - self.start) / 60, 1), say.buttons))
                self.lines.append(say.line)
        return self

    def answer(self, text):
        return self.f.answer(text, self.now)


class Session(unittest.TestCase):
    def test_a_session_and_its_break(self):
        c = Clock(25).run(24)
        self.assertEqual((c.said, c.f.phase, c.f.left(c.now)), ([], "focus", 1))
        c.run(1)
        self.assertEqual((c.said, c.f.phase, c.f.left(c.now)), ([(25.0, (REST, AGAIN))], "break", 5))
        self.assertNotIn("真正专注", c.lines[0])
        self.assertIn(c.answer(REST).line, [t.format(rest=5) for t in LINES["focus_rest"]])
        c.run(5)
        self.assertEqual((c.said[-1], c.f.phase), ((30.0, (AGAIN, ENOUGH)), ""))
        self.assertIn(c.answer(ENOUGH).line, LINES["focus_enough"])
        self.assertEqual(len(c.run(60).said), 2)

    def test_longer_ones_get_a_longer_break(self):
        for n, rest in ((25, 5), (45, 10), (90, 15)):
            c = Clock(n).run(n)
            self.assertEqual(c.f.left(c.now), rest)

    def test_another_round(self):
        c = Clock(45).run(45)
        c.answer(AGAIN)
        self.assertEqual((c.f.phase, c.f.left(c.now)), ("focus", 45))
        c.run(55 + 45 - 10)
        self.assertEqual([t for t, _ in c.said], [45.0, 90.0, 100.0])

    def test_the_length_is_kept_in_bounds(self):
        self.assertEqual([Clock(n).f.minutes for n in (0, 25, 9999)], [5, 25, 180])

    def test_stopping(self):
        c = Clock(25).run(12)
        self.assertIn("10分钟", c.f.stop(c.now).line)
        self.assertEqual(c.f.phase, "")
        self.assertIsNone(c.f.stop(c.now))
        c = Clock(25).run(2)
        self.assertIn(c.f.stop(c.now).line, LINES["focus_stop_early"])
        c = Clock(25).run(26)
        self.assertIn(c.f.stop(c.now).line, LINES["focus_break_off"])

    def test_time_is_up_while_nobody_hears_it(self):
        c = Clock(25).run(20).run(10, busy=True)
        self.assertEqual(c.said, [])
        self.assertEqual(c.run(1).said[0][0], 30.1)
        c = Clock(25).run(20).run(60, busy=True).run(5)
        self.assertEqual((c.said, c.f.phase), ([], ""))          # too late to be of interest


class Drifting(unittest.TestCase):
    def test_a_word_after_three_minutes(self):
        c = Clock(45).run(5).run(2.9, "video").run(1).run(2.9, "game")
        self.assertEqual(c.said, [])                            # looked, and went back
        c.run(1).run(4, "video")
        self.assertEqual(len(c.said), 1)
        self.assertEqual(c.said[0][1], (BACK, FINE))

    def test_no_nagging(self):
        c = Clock(120).run(90, "video")
        self.assertEqual([t for t, _ in c.said], [3.0, 13.0, 23.0])

    def test_it_was_work(self):
        c = Clock(45).run(3.1, "video")
        self.assertIn(c.answer(FINE).line, LINES["focus_fine"])
        c.run(42, "video")
        self.assertEqual([b for _, b in c.said], [(BACK, FINE), (REST, AGAIN)])
        self.assertNotIn("拐走", c.lines[-1])

    def test_back_again(self):
        c = Clock(25).run(4, "game")
        c.now = c.start + 3.5 * 60
        self.assertIn(c.answer(BACK).line, LINES["focus_back"])
        self.assertIsNone(c.answer(FINE))                       # answered already
        self.assertIsNone(c.answer("今天天气怎么样"))

    def test_the_summary_is_honest(self):
        c = Clock(45).run(10).run(6, "video").run(20).run(9, idle="growing")
        c.run(0.1)
        self.assertEqual(c.said[-1][1], (REST, AGAIN))
        self.assertIn("真正专注30分钟，视频拐走了6分钟，离开了9分钟", c.lines[-1])

    def test_the_computer_asleep_counts_as_away(self):
        c = Clock(45).run(10)
        c.now += 20 * 60
        c.run(15.2)
        self.assertIn("离开了20分钟", c.lines[-1])

    def test_a_film_without_a_touch_is_not_away(self):
        c = Clock(25).run(20, "video", idle="growing")
        self.assertEqual((c.f.away, round(c.f.drifted / 60)), (0.0, 20))


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Her(Base):
    def test_she_is_quiet_and_reminds_afterwards(self):
        c = self.companion(remind_water=True, remind_water_minutes=5, remind_sit=True, remind_sit_minutes=5)
        c.start_focus(25)
        shown = self.run_for(c, 24)
        self.assertEqual(len(shown), 1)                         # the start
        self.assertTrue(comp.keeps_quiet(self.owner))
        self.run_for(c, 1.1)
        self.assertEqual(shown[-1][2], [REST, AGAIN])
        self.assertTrue(comp.takes_reply(self.owner, REST))
        self.assertFalse(comp.keeps_quiet(self.owner))
        self.run_for(c, 2)
        self.assertEqual(shown[-1][2], ["好了", "等会儿"])        # water; sitting was dealt with by the break

    def test_a_nudge_comes_over_a_game(self):
        c = self.companion()
        c.start_focus(25)
        self.info["scene"] = "game"
        shown = self.run_for(c, 4)
        self.assertEqual(shown[-1][2], [BACK, FINE])
        self.assertTrue(comp.takes_reply(self.owner, FINE))
        self.assertEqual(len(self.run_for(c, 15)), 3)


@unittest.skipIf(QApplication is None, "needs PyQt6")
class RealPets(Base):
    def menu(self, pet):
        """{title: action} of 专注模式 in the real menu of a pet."""
        from PyQt6.QtCore import QPoint
        from PyQt6.QtWidgets import QMenu
        found = []

        def shown(menu, *_):
            subs = [a for a in menu.actions() if a.text() == "专注模式"]
            found.append((len(subs), {a.text(): a for a in subs[0].menu().actions()} if subs else {}))
            self.keep = menu
        with mock.patch.object(QMenu, "exec", shown):
            pet._show_context_menu(QPoint(0, 0))
        return found[0]

    def pet(self, static=False, **cfg):
        from config_manager import DEFAULT_CONFIG, ConfigManager
        from ui.dynamic_pet_widget import DynamicDesktopPetWidget
        from ui.pet_widget import DesktopPetWidget
        for p in (mock.patch.object(ConfigManager, "save", lambda s, new=None: s.config.update(new or {})),
                  mock.patch.object(ConfigManager, "load", lambda s: s.config),
                  mock.patch.dict(ConfigManager().config, {**DEFAULT_CONFIG, **cfg})):
            p.start()
            self.addCleanup(p.stop)
        w = DesktopPetWidget() if static else DynamicDesktopPetWidget()
        self.addCleanup(w.deleteLater)
        if not static:
            w.physics_timer.stop()
            w._gravity_seen, w._air = w.gravity_mode(), None
            w.move(300, w._ground_y())
            w.set_action("idle")
        c = self.companion()
        self.owner.pet = w
        w.show_critique = lambda text, duration_ms, replies: self.owner.shown.append((text, duration_ms, replies))
        w.isVisible = lambda: True
        comp.attach(self.owner, w)
        return c, w

    def test_the_menu_of_both_pets(self):
        for static in (False, True):
            c, w = self.pet(static)
            n, items = self.menu(w)
            self.assertEqual(n, 1)
            self.assertEqual(list(items)[:3], ["专注 25 分钟", "专注 45 分钟", "专注多久我来定…"])
            items["专注 45 分钟"].trigger()
            self.assertEqual((c.focus.phase, c.focus.minutes), ("focus", 45))
            _, items = self.menu(w)
            self.assertFalse(items["专注中，还剩 45 分钟"].isEnabled())
            items["结束专注"].trigger()
            self.assertEqual(c.focus.phase, "")

    def test_the_menu_is_short(self):
        _, w = self.pet(dynamic_idle_style="live2d_rt", dev_desktop_agent_enabled=True)
        self.menu(w)
        top = [a.text() for a in self.keep.actions() if not a.isSeparator()]
        self.assertLessEqual(len(top), 10, top)
        play = next(a.menu() for a in self.keep.actions() if a.text() == "互动")
        inside = [a.text() for a in play.actions()]
        for title in ("起飞", "扛着窗口跑一段", "推一下当前窗口", "去窗口边上坐着", "恢复被移动的窗口原位", "紧急停止"):
            self.assertIn(title, inside)
        switches = next(a.menu() for a in self.keep.actions() if a.text() == "快捷开关")
        self.assertIn("反重力（拖到哪里就站在哪里）", [a.text() for a in switches.actions()])

    def test_the_menus_of_both_pets_are_alike(self):
        kinds = []
        for kind in ({"dynamic_idle_style": "live2d_rt"}, {"dynamic_idle_style": "classic"}, {"static": True}):
            _, w = self.pet(**kind)
            asked = []
            w.add_screen_entries = lambda menu: asked.append(menu.title())
            self.menu(w)
            self.assertEqual(asked, ["互动"])
            kinds.append([a.text() for a in self.keep.actions() if not a.isSeparator()])
            sub = next(a.menu() for a in self.keep.actions() if a.text() == "快捷开关")
            self.assertIn("睡眠模式 (关闭立绘与感知)", [a.text() for a in sub.actions()])
        own = {"装扮", "切换造型 (滚轮/中键/Ctrl+F11)", "禁止移动", "恢复移动"}
        self.assertEqual(len({tuple(t for t in top if t not in own) for top in kinds}), 1, kinds)
        for top in kinds:
            self.assertEqual(top[-2:], ["设置中心", "退出程序"])
            self.assertIn("鼠标穿透（点不到她）", top)

    def test_the_tray_ticks_what_is_on(self):
        from ui.tray_icon import DesktopPetTray
        tray = DesktopPetTray(icon_path="")
        self.addCleanup(tray.deleteLater)
        titles = [a.text() for a in tray.menu.actions() if not a.isSeparator()]
        self.assertEqual(titles[-2:], ["设置中心", "退出程序"])
        self.assertIn("鼠标穿透（点不到她）", titles)
        for on in (True, False):
            tray.tts_on = lambda: on
            tray.menu.aboutToShow.emit()
            self.assertEqual(tray.act_tts.isChecked(), on)
            tray.voice_only = tray.stepped_back = lambda: on
            tray.menu.aboutToShow.emit()
            self.assertEqual((tray.act_voice_only.isChecked(), tray.act_back.isVisible()), (on, on))

    def test_voice_only_is_in_her_menu(self):
        from PyQt6.QtWidgets import QMenu
        from ui import pet_menu
        for on in (True, False):
            _, w = self.pet(enable_pet_sprite=not on)
            menu, asked = QMenu(), []
            w.toggle_voice_only.connect(lambda: asked.append(1))
            pet_menu.end(menu, w)
            entry = next(a for m in (menu, *(b.menu() for b in menu.actions() if b.menu())) for a in m.actions() if a.text().startswith("只听声音"))
            self.assertEqual(entry.isChecked(), on)
            entry.trigger()
            self.assertEqual(asked, [1])

    def test_one_click_for_anti_gravity(self):
        _, w = self.pet(dynamic_idle_style="live2d_rt", gravity_mode="normal")
        w.show_critique = lambda *a, **k: None
        for want in ("anti", "normal"):
            self.menu(w)
            sub = next(a.menu() for a in self.keep.actions() if a.text() == "快捷开关")
            a = next(a for a in sub.actions() if a.text().startswith("反重力"))
            self.assertEqual(a.isChecked(), want == "normal")
            a.trigger()
            self.assertEqual(w.gravity_mode(), want)

    def test_a_menu_without_a_companion(self):
        _, w = self.pet()
        w.companion = None
        self.assertEqual(self.menu(w)[0], 0)

    def test_she_sits_down_to_type_and_gets_up_at_the_end(self):
        c, w = self.pet(dynamic_idle_style="live2d_rt", gravity_mode="normal")
        if not w._rig_handles("sit_loop"):
            self.skipTest("no drawings for the rig")
        c.start_focus(25)
        w.set_action("idle")                                    # (the start had a move of its own)
        c.tick()
        self.assertEqual((w.current_action_key, w._rig.sit_style), ("sit_enter", "floor_laptop"))
        first = w._sit_state["until"]
        c.tick()
        self.assertGreaterEqual(w._sit_state["until"], first)
        w._sit_state["until"] = 0.0                             # up for a pose the user picked: not held back
        c.tick()
        self.assertEqual(w._sit_state["until"], 0.0)
        w._sit_state["until"] = first
        c.stop_focus()
        self.assertEqual(w._sit_state["until"], 0.0)

    def test_the_other_drawings_code_standing(self):
        c, w = self.pet(dynamic_idle_style="classic")
        c.start_focus(25)
        w.set_action("idle")
        c.tick()
        self.assertEqual(w.current_action_key, "coding")
        c.stop_focus()
        self.assertNotEqual(w.current_action_key, "coding")

    def test_the_dialog_for_other_lengths(self):
        from ui.focus_dialog import FocusDialog
        c, _ = self.pet(static=True)
        with mock.patch.object(FocusDialog, "exec", lambda d: d.slider.setValue(14) or 1):
            c.choose_focus()
        self.assertEqual((c.focus.minutes, self.owner.config["focus_minutes"]), (70, 70))
        d = FocusDialog(70)
        self.addCleanup(d.deleteLater)
        self.assertEqual(d.minutes(), 70)


if __name__ == "__main__":
    unittest.main()
