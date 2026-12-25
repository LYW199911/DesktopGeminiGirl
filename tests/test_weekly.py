"""The weekly summary (brain/weekly.py, ui/weekly_dialog.py) from made-up records in a file of our own."""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import weekly
from brain.activity_log import ActivityLog
from brain.companion_lines import LINES
from config_manager import DEFAULT_CONFIG
from tests.test_companion import Base, QApplication, comp

MONDAY = datetime(2026, 3, 2)                   # of the week that is running
NOW = MONDAY + timedelta(days=3, hours=20)      # Thursday, 20:00
H = 3600.0


class Records(unittest.TestCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = {**DEFAULT_CONFIG, "activity_log_enabled": True}
        self.log = ActivityLog(os.path.join(tmp.name, "a.db"), lambda k, d=None: self.config.get(k, d))
        self.addCleanup(self.log.close)

    def put(self, day, hour, hours, scene="work", process="code", content="秘密项目 main.py"):
        """day: counted from MONDAY, negative for the week before."""
        start = (MONDAY + timedelta(days=day, hours=hour)).timestamp()
        db = self.log._conn()
        db.execute("INSERT INTO sessions (scene, process, source, content, start, end) VALUES (?,?,?,?,?,?)",
                   (scene, process, "某网站", content, start, start + hours * H))
        db.commit()

    def two_weeks(self):
        for day in range(-7, 0):
            self.put(day, 9, 2)
            self.put(day, 20, 1, "video", "chrome", "某个视频")
        for day in range(0, 4):
            self.put(day, 9, 3)
            self.put(day, 14, 1, "game", "steam", "某个游戏")

    def read(self, ago=0, now=NOW):
        return weekly.read(self.log, now.timestamp(), ago)


class Numbers(Records):
    def test_totals_by_kind_day_and_program(self):
        self.two_weeks()
        week, before = self.read()
        self.assertEqual({k: v / H for k, v in week.kinds.items()}, {"work": 12, "video": 0, "game": 4, "general": 0})
        self.assertEqual([v / H for v in week.days], [4, 4, 4, 4, 0, 0, 0])
        self.assertEqual([(n, v / H) for n, v in week.apps], [("VS Code", 12), ("Steam", 4)])

    def test_compared_with_the_same_days_of_the_week_before(self):
        self.two_weeks()
        _, before = self.read()                                 # until Thursday, 20:00
        self.assertEqual((before.kinds["work"] / H, before.kinds["video"] / H), (8, 3))
        week, before = self.read(ago=1)                         # a week that is over: all of it
        self.assertEqual((week.kinds["work"] / H, week.kinds["video"] / H), (14, 7))
        self.assertFalse(weekly.comparable(before))             # nothing was recorded then

    def test_a_week_recorded_only_in_part_is_not_compared(self):
        self.put(-4, 9, 5)
        self.put(0, 9, 5)
        week, before = self.read()
        self.assertGreater(before.total, weekly.ENOUGH)
        self.assertFalse(weekly.comparable(before))
        self.assertTrue(week.whole)

    def test_a_session_over_midnight_and_over_the_week(self):
        self.put(-1, 22, 4)                                     # Sunday 22:00 to Monday 2:00
        self.put(1, 23.5, 1)
        week, before = self.read()
        self.assertEqual([v / H for v in week.days[:3]], [2, 0.5, 0.5])
        self.assertEqual(week.late / H, 3)
        self.assertEqual(self.read(ago=1)[0].days[6] / H, 2)

    def test_the_longest_focus(self):
        self.put(0, 9, 1)
        self.put(0, 10 + 4 / 60, 1)                             # four minutes off: still the same stretch
        self.put(0, 11.5, 1)
        self.put(1, 9, 1.5, "video", "chrome")
        week, _ = self.read()
        self.assertAlmostEqual(week.focus / H, 2 + 4 / 60, places=3)
        self.assertEqual(datetime.fromtimestamp(week.focus_at), MONDAY + timedelta(hours=9))

    def test_writing_is_work_too(self):
        self.put(0, 9, 2, "general", "winword", "报告")
        self.put(0, 12, 1, "general", "explorer", "文件夹")
        week, _ = self.read()
        self.assertEqual((week.kinds["work"] / H, week.kinds["general"] / H, week.focus / H), (2, 1, 2))

    def test_nothing_recorded(self):
        week, before = self.read()
        self.assertEqual((week.total, week.focus, week.apps), (0, 0, []))
        self.assertIn(weekly.remark(week, before), LINES["week_little"])

    def test_differences_in_words(self):
        self.assertEqual([weekly.difference(a * H, b * H) for a, b in ((2, 1), (1, 2.5), (2, 2.05))],
                         ["多 1 小时 0 分", "少 1 小时 30 分", "差不多"])


class Words(Records):
    def test_her_remark_fits_the_numbers_and_stays(self):
        self.two_weeks()
        week, before = self.read()
        line = weekly.remark(week, before)
        self.assertIn(line, [t.format(span="4小时") for k in ("week_more_work", "week_more_game") for t in LINES[k]])
        self.assertEqual(line, weekly.remark(week, before))
        week, before = self.read(ago=1)
        self.assertIn(weekly.remark(week, before), [t.format(span="2小时") for t in LINES["week_focus"]])

    def test_every_kind_of_remark_exists(self):
        for k in ("work", "game", "video"):
            self.assertTrue(LINES[f"week_more_{k}"] and LINES[f"week_less_{k}"])
        for k in weekly.KINDS:
            self.assertTrue(LINES[f"week_most_{k}"])

    def test_the_ai_gets_totals_and_nothing_else(self):
        self.two_weeks()
        text = weekly.PROMPT.format(facts=weekly.facts(*self.read(), running=True))
        self.assertIn("工作 12 小时 0 分", text)
        self.assertIn("上周同一时间", text)
        for secret in ("秘密项目", "某网站", "某个游戏", "某个视频", "VS Code", "Steam", "code", "steam"):
            self.assertNotIn(secret, text)

    def test_the_engine_sends_no_picture_window_or_history(self):
        try:
            from tests.test_relationship import Client, GeminiCritiqueEngine
        except ImportError:
            self.skipTest("needs PyQt6")
        if GeminiCritiqueEngine is None:
            self.skipTest("needs PyQt6")
        e = GeminiCritiqueEngine.__new__(GeminiCritiqueEngine)
        cfg = {**DEFAULT_CONFIG, "relationship": "friend", "user_address": "小明", "api_key": "k", "api_provider": "gemini"}
        e.config_mgr = SimpleNamespace(get=lambda k, d=None: cfg.get(k, d))
        e.long_memory = SimpleNamespace(persona_prompt=lambda: "")
        for answer, words in (("[happy] 忙了一周喵 [INTENT: do=wave]", "[happy] 忙了一周喵"), ("[relieved] 喵呜！网络…", ""),
                              ("[curious] 喵？Vertex AI 凭据未就绪", "")):
            with mock.patch.object(e, "_call_gemini_native", return_value=answer) as call:
                self.assertEqual(e.remark_on("主人的一周"), words)
            system, user, picture, _ = call.call_args.args
            self.assertEqual((user, picture), ("小明的一周", None))
        cfg["api_key"] = ""
        self.assertEqual(e.remark_on("x"), "")


class Notice(unittest.TestCase):
    def test_once_a_week_from_monday_morning(self):
        at = lambda **d: (MONDAY + timedelta(**d)).timestamp()
        key = "2026-03-02"
        self.assertIsNone(weekly.notice_due(at(hours=8), ""))
        self.assertEqual(weekly.notice_due(at(hours=9), "2026-02-23"), key)
        self.assertEqual(weekly.notice_due(at(days=4), ""), key)
        self.assertIsNone(weekly.notice_due(at(days=4), key))
        self.assertEqual(weekly.notice_due(at(days=7, hours=10), key), "2026-03-09")


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Announced(Records, Base):
    def start(self, **config):
        patch = mock.patch.object(comp.ActivityLog, "instance", lambda: self.log)
        patch.start()
        self.addCleanup(patch.stop)
        c = self.companion(remind_water=False, **config)
        self.owner.engine = None
        self.owner.pet.bubble = mock.Mock()
        self.now = (MONDAY + timedelta(hours=8, minutes=50)).timestamp()
        return c

    def test_on_monday_when_there_is_a_quiet_moment(self):
        self.two_weeks()
        c = self.start()
        self.assertEqual(self.run_for(c, 9), [])
        self.info["scene"] = "game"
        self.assertEqual(self.run_for(c, 60), [])
        self.info["scene"] = "work"
        shown = self.run_for(c, 2)
        self.assertEqual((len(shown), shown[0][2]), (1, ["看看", "不用了"]))
        self.assertEqual(self.owner.config["weekly_announced"], "2026-03-02")
        with mock.patch.object(c, "open_weekly") as opened:
            self.assertTrue(comp.takes_reply(self.owner, "看看"))
        opened.assert_called_once_with(1)
        self.assertEqual(len(self.run_for(c, 120)), 1)

    def test_no_thanks(self):
        self.two_weeks()
        c = self.start()
        self.run_for(c, 12)
        self.assertTrue(comp.takes_reply(self.owner, "不用了"))
        self.assertIn("专注模式", self.owner.shown[-1][0])

    def test_nothing_without_records_or_when_switched_off(self):
        self.assertEqual(self.run_for(self.start(), 30), [])        # nothing recorded last week
        self.two_weeks()
        self.assertEqual(self.run_for(self.start(weekly_notice=False), 30), [])
        self.config["activity_log_enabled"] = False
        self.assertEqual(self.run_for(self.start(), 30), [])


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Window(Records):
    def dialog(self, engine=None):
        from ui.weekly_dialog import WeeklyDialog
        self.app = Window.app = QApplication.instance() or QApplication([])
        self.saved = {}
        mgr = SimpleNamespace(get=lambda k, d=None: self.config.get(k, d),
                              save=lambda v: (self.config.update(v), self.saved.update(v)))
        d = WeeklyDialog(mgr, engine, self.log, clock=NOW.timestamp)
        self.addCleanup(d.deleteLater)
        return d

    def test_recording_off_explains_and_offers_to_switch_it_on(self):
        from ui import weekly_dialog as wd
        self.config["activity_log_enabled"] = False
        d = self.dialog()
        self.assertFalse(d.card_off.isHidden())
        self.assertTrue(d.numbers.isHidden())                   # an explanation, no zeros
        heard = []
        d.recording_changed.connect(lambda: heard.append(1))
        No, Yes = wd.QMessageBox.StandardButton.No, wd.QMessageBox.StandardButton.Yes
        with mock.patch.object(wd.QMessageBox, "question", return_value=No) as ask:
            d.btn_on.click()
        self.assertEqual((ask.call_args.args[2], self.saved, heard), (wd.CONSENT, {}, []))
        with mock.patch.object(wd.QMessageBox, "question", return_value=Yes):
            d.btn_on.click()
        self.assertEqual((self.saved, heard, d.btn_on.isHidden()), ({"activity_log_enabled": True}, [1], True))
        self.assertTrue(d.numbers.isHidden())                   # just begun: still nothing to show
        self.assertIn("已经在记录了", d.lbl_off.text())
        self.two_weeks()
        d.refresh()
        self.assertEqual((d.card_off.isHidden(), d.numbers.isHidden()), (True, False))

    def test_without_memory_it_sends_to_the_settings(self):
        self.config.update(activity_log_enabled=False, enable_persistent_memory=False)
        d, wanted = self.dialog(), []
        d.settings_wanted.connect(lambda: wanted.append(1))
        d.btn_on.click()
        self.assertEqual((wanted, self.saved), ([1], {}))

    def test_old_records_are_still_shown(self):
        self.two_weeks()
        self.config["activity_log_enabled"] = False
        d = self.dialog()
        self.assertEqual((d.card_off.isHidden(), d.numbers.isHidden()), (False, False))

    def test_both_weeks(self):
        self.two_weeks()
        d = self.dialog()
        self.assertEqual(d.tiles[0].value.text(), "16 小时 0 分")
        self.assertIn("多 5 小时", d.tiles[0].more.text())
        self.assertFalse(d.legend.isHidden())
        d.combo.setCurrentIndex(1)
        self.assertEqual(d.tiles[0].value.text(), "21 小时 0 分")
        self.assertTrue(d.legend.isHidden())                    # nothing to compare with
        self.assertFalse(d.lbl_compare.isHidden())
        self.assertFalse(d.grab().isNull())

    def test_the_ai_is_asked_only_by_the_button(self):
        import time
        self.two_weeks()
        engine = mock.Mock()
        engine.remark_on.return_value = "[happy] 干了12小时活，主人真棒喵"
        d = self.dialog(engine)
        engine.remark_on.assert_not_called()
        d.btn_ask.click()
        until = time.time() + 5
        while not d.btn_ask.isEnabled() and time.time() < until:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertEqual(d.lbl_remark.text(), "干了12小时活，主人真棒喵")
        self.assertNotIn("秘密项目", engine.remark_on.call_args.args[0])
        d._on_remark(d._asked - 1, "[happy] 太晚了")              # for a week no longer shown
        self.assertNotIn("太晚了", d.lbl_remark.text())
        d._on_remark(d._asked, "")
        self.assertIn("没连上 AI", d.lbl_remark.text())


if __name__ == "__main__":
    unittest.main()
