"""Water, sitting, eyes, bedtime (brain/reminders.py) with a clock of our own."""
import os
import random
import sys
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import reminders as rem
from brain.companion_lines import LINES, Picker
from brain.emotions import EMOTIONS
from brain.reminders import DONE, NOT_NOW, Moment, Reminders
from perception.fullscreen import is_fullscreen

NOON = datetime(2026, 3, 4, 12, 0).timestamp()


class Clock:
    """Plays the time in steps of five seconds and keeps what she says: (minutes since the start, kind)."""

    def __init__(self, start=NOON, **config):
        off = {f"remind_{k}": False for k in rem.KINDS}
        self.config = {**off, "remind_quiet_from": "", "remind_quiet_to": "", **config}
        self.r = Reminders(lambda k, d=None: self.config.get(k, d), rng=random.Random(1))
        self.start = self.now = start
        self.said, self.lines = [], []

    def run(self, minutes, idle=0.0, scene="work", busy=False, step=5.0):
        """idle: a number, or "growing" from now on (nobody touches anything)."""
        end, began = self.now + minutes * 60, self.now
        while self.now < end - 0.001:
            self.now += step
            line = self.r.tick(Moment(self.now, self.now - began if idle == "growing" else idle, scene, busy))
            if line:
                self.said.append((round((self.now - self.start) / 60), self.r.asked[0]))
                self.lines.append(line)
        return self

    def answer(self, text):
        return self.r.answer(text, self.now)


class Intervals(unittest.TestCase):
    def test_everything_off_says_nothing(self):
        self.assertEqual(Clock().run(600).said, [])

    def test_only_sitting_is_on_by_default(self):
        from config_manager import DEFAULT_CONFIG
        r = Reminders(DEFAULT_CONFIG.get)
        self.assertEqual([k for k in rem.KINDS if r.on(k)], ["sit"])
        self.assertEqual({k: rem.minutes(DEFAULT_CONFIG.get, k) for k in rem.DEFAULT_MINUTES}, rem.DEFAULT_MINUTES)

    def test_each_comes_after_its_interval_again_and_again(self):
        self.assertEqual(Clock(remind_water=True, remind_water_minutes=60).run(185).said, [(60, "water"), (120, "water"), (180, "water")])

    def test_only_time_at_the_computer_counts(self):
        c = Clock(remind_water=True, remind_water_minutes=60).run(40)
        c.run(20, idle="growing")                       # five of these minutes look like reading
        c.run(30)
        self.assertEqual(c.said, [(75, "water")])

    def test_a_drink_is_assumed_after_a_long_absence(self):
        c = Clock(remind_water=True, remind_water_minutes=60).run(50).run(40, idle="growing").run(59)
        self.assertEqual(c.said, [])
        self.assertEqual(c.run(2).said, [(150, "water")])

    def test_strange_values_in_the_config(self):
        for v in ("abc", None, [], float("nan")):
            self.assertEqual(rem.minutes({"remind_water_minutes": v}.get, "water"), 60)
        self.assertEqual(rem.minutes({"remind_water_minutes": 0}.get, "water"), 5)


class Sitting(unittest.TestCase):
    CFG = dict(remind_sit=True, remind_sit_minutes=60)

    def test_a_real_break_starts_it_again(self):
        c = Clock(**self.CFG).run(50).run(6, idle="growing").run(58)
        self.assertEqual(c.said, [])
        self.assertEqual(c.run(5).said, [(116, "sit")])

    def test_a_short_pause_does_not(self):
        self.assertEqual(Clock(**self.CFG).run(50).run(3, idle="growing").run(10).said, [(60, "sit")])

    def test_the_computer_asleep_is_a_break(self):
        c = Clock(**self.CFG).run(50)
        c.now += 20 * 60
        self.assertEqual(c.run(55).said, [])

    def test_watching_without_touching_anything_is_sitting(self):
        c = Clock(**self.CFG).run(55, idle="growing", scene="video").run(6, idle=1, scene="video")
        self.assertEqual(c.said, [(60, "sit")])

    def test_the_line_tells_how_long_it_really_was(self):
        c = Clock(**self.CFG).run(150)
        self.assertEqual(c.said, [(60, "sit"), (120, "sit")])
        c.r.lines.lines = {**LINES, "sit": ("{span}",)}
        c.run(31)
        self.assertEqual(c.lines[-1], "三个小时")
        c.answer(DONE)                                  # got up: counted from here
        c.run(61)
        self.assertEqual(c.lines[-1], "一个小时")

    def test_getting_up_rests_the_eyes(self):
        c = Clock(remind_eyes=True, remind_eyes_minutes=60, **self.CFG).run(100)
        self.assertEqual(c.said, [(60, "sit")])


class Waiting(unittest.TestCase):
    ALL = dict(remind_water=True, remind_water_minutes=30, remind_sit=True, remind_sit_minutes=30, remind_eyes=True, remind_eyes_minutes=20)

    def test_a_game_is_not_interrupted_and_nothing_piles_up(self):
        c = Clock(**self.ALL).run(180, scene="game", busy=True)
        self.assertEqual(c.said, [])
        c.run(16)                                       # a moment of quiet first, then one at a time
        self.assertEqual([k for _, k in c.said], ["sit", "water"])
        self.assertEqual(c.said[0][0], 181)
        self.assertGreaterEqual(c.said[1][0] - c.said[0][0], 10)

    def test_never_close_together(self):
        c = Clock(**self.ALL).run(400)
        times = [t for t, _ in c.said]
        self.assertGreater(len(times), 15)
        self.assertTrue(all(b - a >= 10 for a, b in zip(times, times[1:])), times)
        self.assertEqual({k for _, k in c.said}, {"sit", "water", "eyes"})

    def test_short_gaps_between_busy_moments_are_not_used(self):
        c = Clock(**self.ALL).run(60, busy=True)
        for _ in range(20):
            c.run(0.5).run(0.5, busy=True)
        self.assertEqual(c.said, [])


class Answers(unittest.TestCase):
    CFG = dict(remind_water=True, remind_water_minutes=60)

    def test_done_starts_the_interval_again(self):
        c = Clock(**self.CFG).run(61)
        self.assertIn(c.answer(DONE), LINES["done"])
        self.assertEqual(c.run(70).said, [(60, "water"), (120, "water")])

    def test_later_comes_back_after_ten_minutes(self):
        c = Clock(**self.CFG).run(60.5)
        self.assertIn("10分钟", c.answer(NOT_NOW))
        self.assertEqual([t for t, _ in c.run(9).said], [60])
        self.assertEqual(len(c.run(2).said), 2)

    def test_later_is_forgotten_after_a_break(self):
        c = Clock(remind_sit=True, remind_sit_minutes=60).run(60.5)
        c.answer(NOT_NOW)
        self.assertEqual(len(c.run(6, idle="growing").run(30).said), 1)

    def test_no_answer_is_no_nagging(self):
        self.assertEqual(len(Clock(**self.CFG).run(118).said), 1)

    def test_own_words_count_only_right_after_the_question(self):
        c = Clock(**self.CFG).run(61)
        self.assertIsNone(c.answer("好了吗这个网页"))
        self.assertIsNone(c.answer("你觉得这个怎么样"))
        self.assertIsNotNone(c.answer("喝了喵~"))
        self.assertIsNone(c.answer(DONE))                # answered already
        c.run(60).run(5)
        self.assertIsNone(c.answer(DONE))                # too long ago: about something else
        for text, said in (("好啦！", DONE), ("等一下", NOT_NOW), ("待会儿~", NOT_NOW), ("好难", None), ("", None)):
            self.assertEqual(rem.reading(text), said, text)


class Night(unittest.TestCase):
    CFG = dict(remind_sleep=True, remind_sleep_at="23:30")
    TEN = datetime(2026, 3, 4, 22, 0).timestamp()

    def test_at_the_time_and_up_to_three_times(self):
        c = Clock(self.TEN, **self.CFG).run(8 * 60)
        self.assertEqual(c.said, [(91, "sleep"), (121, "sleep"), (151, "sleep")] if c.said[0][0] == 91 else
                         [(90, "sleep"), (120, "sleep"), (150, "sleep")])

    def test_good_night_ends_it_for_this_night(self):
        c = Clock(self.TEN, **self.CFG).run(91)
        self.assertIn(c.answer("好了"), LINES["goodnight"])
        self.assertEqual(len(c.run(300).said), 1)
        self.assertEqual(len(c.run(24 * 60).said), 4)    # the next night is a new one

    def test_later(self):
        c = Clock(self.TEN, **self.CFG).run(91)
        self.assertIn("20分钟", c.answer(NOT_NOW))
        self.assertEqual(len(c.run(18).said), 1)
        self.assertEqual(len(c.run(4).said), 2)

    def test_getting_up_early_is_not_staying_up(self):
        c = Clock(self.TEN, **self.CFG).run(60)
        c.now = datetime(2026, 3, 5, 4, 50).timestamp()
        self.assertEqual(c.run(60).said, [])

    def test_switched_on_after_bedtime(self):
        self.assertEqual(Clock(datetime(2026, 3, 5, 1, 0).timestamp(), **self.CFG).run(2).said, [(1, "sleep")])
        self.assertEqual(Clock(datetime(2026, 3, 5, 7, 0).timestamp(), **self.CFG).run(60).said, [])

    def test_quiet_hours_hold_everything_but_bedtime(self):
        c = Clock(self.TEN, remind_quiet_from="23:00", remind_quiet_to="08:00", remind_water=True, remind_water_minutes=50, **self.CFG)
        c.run(10 * 60 + 5)
        self.assertEqual([k for _, k in c.said], ["water", "sleep", "sleep", "sleep", "water"])
        self.assertGreaterEqual(c.said[-1][0], 600)

    def test_quiet_hours(self):
        at = lambda h, m=0: datetime(2026, 3, 4, h, m).timestamp()
        self.assertTrue(rem.in_quiet_hours(at(23), "23:00", "08:00"))
        self.assertTrue(rem.in_quiet_hours(at(7, 59), "23:00", "08:00"))
        self.assertFalse(rem.in_quiet_hours(at(8), "23:00", "08:00"))
        self.assertTrue(rem.in_quiet_hours(at(13), "12:30", "14:00"))
        for a, b in (("", "08:00"), ("23:00", ""), ("25:00", "08:00"), ("08:00", "08:00"), (None, 5)):
            self.assertFalse(rem.in_quiet_hours(at(3), a, b))


class Lines(unittest.TestCase):
    def test_enough_of_them_each_with_a_known_emotion(self):
        self.assertGreater(sum(map(len, LINES.values())), 60)
        for key, lines in LINES.items():
            self.assertEqual(len(set(lines)), len(lines), key)
            for t in lines:
                self.assertIn(t[1:t.index("]")], EMOTIONS, t)
                self.assertLess(len(t.format(span="12 小时 30 分", clock="23点30分", n=180, rest=15, who=" Claude Code ",
                                             when="明天 08:30「开会」", what="开会")), 60, t)

    def test_no_repeats_close_together(self):
        p = Picker(rng=random.Random(3))
        said = [p.pick("water") for _ in range(200)]
        near = len(LINES["water"]) // 2
        self.assertTrue(all(said[i] not in said[max(0, i - near):i] for i in range(len(said))))
        self.assertEqual(set(said), set(LINES["water"]))

    def test_how_long(self):
        self.assertEqual([rem.span(m * 60) for m in (2, 32, 58, 65, 90, 118, 150, 720)],
                         ["5分钟", "30分钟", "一个小时", "一个小时", "一个半小时", "两个小时", "两个半小时", "12个小时"])


class Fullscreen(unittest.TestCase):
    AREAS = [(0, 0, 2560, 1440), (2560, 0, 1920, 1080)]

    def info(self, *r, **kw):
        return {"rect": dict(zip(("left", "top", "width", "height"), r)), "process": "player.exe", "is_self": False, **kw}

    def test_covers_a_screen(self):
        self.assertTrue(is_fullscreen(self.info(0, 0, 2560, 1440), self.AREAS))
        self.assertTrue(is_fullscreen(self.info(2560, 0, 1920, 1080), self.AREAS))

    def test_other_windows_do_not(self):
        self.assertFalse(is_fullscreen(self.info(-8, -8, 2576, 1456), self.AREAS))           # maximised, no taskbar
        self.assertFalse(is_fullscreen(self.info(0, 0, 2560, 1392), self.AREAS))
        self.assertFalse(is_fullscreen(self.info(0, 0, 2560, 1440, process="explorer.exe"), self.AREAS))     # the desktop
        self.assertFalse(is_fullscreen(self.info(0, 0, 2560, 1440, is_self=True), self.AREAS))
        self.assertFalse(is_fullscreen({"rect": None, "process": ""}, self.AREAS))


if __name__ == "__main__":
    unittest.main()
