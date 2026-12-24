"""QT_QPA_PLATFORM=offscreen python -m unittest tests.test_tags_tab_ui  (no window on screen; no real config or db)"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
except Exception as e:                       # PyQt6 or its system libraries missing
    QApplication = None
    _why = str(e)

from brain.activity_log import ActivityLog, period_start  # noqa: E402

Yes, No = (QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No) if QApplication else (None, None)


class Cfg:
    def __init__(self):
        self.d = {"enable_persistent_memory": True}

    def get(self, k, d=None):
        return self.d.get(k, d)

    def save(self, kw):
        self.d.update(kw)


@unittest.skipIf(QApplication is None, "PyQt6 not available")
class TagsTabUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        from ui.tags_tab import TagsTab
        self.dir = tempfile.mkdtemp()
        self.cfg = Cfg()
        self.log = ActivityLog(os.path.join(self.dir, "activity.db"), self.cfg.get, idle=lambda: 0.0)
        self.answers = []
        self.warnings = []
        patches = [mock.patch.object(QMessageBox, "question", lambda *a, **k: self.answers.pop(0)),
                   mock.patch.object(QMessageBox, "information", lambda *a, **k: None),
                   mock.patch.object(QMessageBox, "warning", lambda *a, **k: self.warnings.append(a[1]))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.tab = TagsTab(self.cfg, self.log)
        self.addCleanup(self.log.close)

    def feed(self, title, proc, scene, start, secs):
        for i in range(int(secs / 2.5) + 1):
            self.log.feed({"title": title, "process": proc, "scene": scene}, now=start + i * 2.5)

    def item(self, text):
        t = self.tab.tree
        for i in range(t.topLevelItemCount()):
            h = t.topLevelItem(i)
            for j in range(h.childCount()):
                if text in h.child(j).text(0):
                    return h.child(j)
        return None

    def test_flow(self):
        tab = self.tab
        self.answers.append(No)
        tab.chk_enabled.setChecked(True)
        self.assertFalse(tab.chk_enabled.isChecked())
        self.assertFalse(self.cfg.get("activity_log_enabled", False))
        self.answers.append(Yes)
        tab.chk_enabled.setChecked(True)
        self.assertTrue(self.cfg.get("activity_log_enabled"))

        t = period_start("today") + 20 * 3600
        self.feed("【猫猫】第一次见到雪_哔哩哔哩_bilibili - Google Chrome", "chrome.exe", "video", t, 2400)
        self.feed("● main.py - gemini_desktop_pet - Visual Studio Code", "code.exe", "work", t + 2500, 2000)
        self.feed("崩坏：星穹铁道", "starrail.exe", "game", t - 6 * 3600, 900)
        self.log.feed({}, now=t + 5000)
        for i in range(4):
            tab.combo_period.setCurrentIndex(i)
            self.assertGreater(tab.tree.topLevelItemCount(), 0)
        tab.combo_period.setCurrentIndex(0)
        chips = [tab.chips_lay.itemAt(i).widget().text() for i in range(tab.chips_lay.count())
                 if tab.chips_lay.itemAt(i).widget()]
        self.assertIn("爱看视频", chips)
        self.assertGreater(sum(tab.chart.values), 0)

        tab.tree.setCurrentItem(tab.tree.topLevelItem(0))
        self.assertFalse(tab.btn_delete.isEnabled())               # a scene header is not deletable
        tab.tree.setCurrentItem(self.item("星穹铁道"))
        self.assertTrue(tab.btn_delete.isEnabled())
        tab.btn_delete.click()
        self.assertIsNone(self.item("星穹铁道"))
        tab.tree.setCurrentItem(self.item("猫猫"))
        tab.btn_never.click()
        self.assertIsNone(self.item("猫猫"))
        self.assertIn("【猫猫】第一次见到雪", self.cfg.get("activity_blocklist"))
        self.assertIn("【猫猫】第一次见到雪", tab.input_block.text())

        tab.input_block.setText("微信, 工作报告")
        tab.input_block.editingFinished.emit()
        self.assertEqual(self.cfg.get("activity_blocklist"), ["微信", "工作报告"])
        tab.combo_keep.setCurrentIndex(3)
        self.assertEqual(self.cfg.get("activity_retention_days"), 0)

        for ext in ("md", "json"):
            out = os.path.join(self.dir, "out." + ext)
            with mock.patch.object(QFileDialog, "getSaveFileName", lambda *a, **k: (out, "")):
                tab._export()
            with open(out, encoding="utf-8") as f:
                text = f.read()
            self.assertIn("gemini_desktop_pet", text)
            if ext == "json":
                json.loads(text)

        self.log.feed({"title": "x - Google Chrome", "process": "chrome.exe", "scene": "general"}, now=t + 7000)
        tab.chk_enabled.setChecked(False)
        self.assertIsNone(self.log._cur)
        self.answers.append(Yes)
        tab._clear()
        self.assertEqual(tab.tree.topLevelItem(0).text(0), "还没有记录")
        self.assertEqual(self.warnings, [])

    def test_database_errors_do_not_abort(self):
        """An exception escaping a Qt slot aborts the whole app under PyQt6."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTreeWidgetItem
        it = QTreeWidgetItem(["x"])
        it.setData(0, Qt.ItemDataRole.UserRole, ("video", "s", "x"))
        self.tab.tree.addTopLevelItem(it)
        self.tab.tree.setCurrentItem(it)

        def boom(*a):
            raise RuntimeError("database is locked")
        self.log.delete_item = boom
        self.log.clear = boom
        self.tab.btn_delete.click()
        self.answers.append(Yes)
        self.tab._clear()
        self.assertEqual(self.warnings, ["删除失败", "清空失败"])


if __name__ == "__main__":
    unittest.main()
