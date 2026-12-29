import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
import zipfile
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from brain import agy_cache as ac
from brain import agy_session

ID = "%08x-1111-2222-3333-444444444444"
OLD = "2026-12-24"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = os.path.join(tmp.name, "home", ".gemini", "antigravity-cli")
        self.brain, self.db = os.path.join(self.home, "brain"), os.path.join(self.home, "conversations")
        self.f, self.e = os.path.join(tmp.name, "F"), os.path.join(tmp.name, "E")
        for d in (self.brain, self.db, self.f, self.e):
            os.makedirs(d)
        self.cleaned = []
        for p in (mock.patch.object(agy_session, "TALKS", self.brain), mock.patch.object(ac.subprocess, "run", self.agy)):
            p.start()
            self.addCleanup(p.stop)

    def agy(self, cmd, **_k):
        self.assertEqual(cmd[:4], ["agy", "conversations", "clean", "--yes"])
        self.cleaned += cmd[4:]
        for talk in cmd[4:]:
            os.remove(os.path.join(self.db, talk + ".db"))

    def talk(self, n, day=OLD, where="file:///C:/Temp/hagemi_agy", asked=("【系统人设与角色准则】\n你是",), picture=True):
        talk = ID % n
        c = sqlite3.connect(os.path.join(self.db, talk + ".db"))
        c.execute("create table trajectory_metadata_blob (id, data)")
        c.execute("insert into trajectory_metadata_blob values (1, ?)", (where.encode(),))
        c.commit()
        c.close()
        logs = os.path.join(self.brain, talk, ".system_generated", "logs")
        os.makedirs(logs)
        with open(os.path.join(logs, "transcript.jsonl"), "w", encoding="utf-8") as f:
            for a in asked:
                f.write(json.dumps({"type": "USER_INPUT", "content": f"<USER_REQUEST>\n{a}\n</USER_REQUEST>"}) + "\n")
        if picture:
            os.makedirs(os.path.join(self.brain, talk, ".tempmediaStorage"))
            with open(os.path.join(self.brain, talk, ".tempmediaStorage", "media_1.jpg"), "wb") as f:
                f.write(b"picture %d" % n)
        at = time.mktime(time.strptime(day + " 12:00", "%Y-%m-%d %H:%M")) if day else time.time()
        for folder in (os.path.join(self.brain, talk), self.db):
            for d, _, names in os.walk(folder):
                for name in names:
                    if talk in os.path.join(d, name):
                        os.utime(os.path.join(d, name), (at, at))
        return talk

    def left(self):
        return sorted(n[:-3] for n in os.listdir(self.db))

    def files(self, root):
        return sorted(os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/") for d, _, names in os.walk(root) for n in names)


class Cache(Base):
    def test_only_her_talks(self):
        code = "file:///C:/code/gemini_desktop_pet"
        hers = [self.talk(1), self.talk(2, where=code), self.talk(3, asked=())]
        self.talk(4, where=code, asked=("帮我改一下代码",))
        self.talk(5, where=code, asked=("看看【系统人设与角色准则】这段",))
        self.talk(6, where=code, asked=("【系统人设与角色准则】是什么", "再说说"))
        self.talk(7, where=code, asked=())
        self.talk(8, day="")                                    # just now
        with open(os.path.join(self.db, "notes.db"), "w") as f:
            f.write("x")
        self.assertEqual([t.id for t in ac.talks()], hers)

    def test_move(self):
        a, b, c = self.talk(1), self.talk(2, "2026-12-25"), self.talk(3, asked=("我自己的",), where="file:///C:/code")
        root, seen = ac.place(self.f), []
        freed = ac.move("agy", root, progress=lambda i, n: seen.append((i, n)))
        self.assertGreater(freed, 0)
        self.assertEqual((self.left(), sorted(self.cleaned), os.listdir(self.brain)), ([c], [a, b], [c]))
        self.assertEqual(seen, [(1, 2), (2, 2)])
        self.assertEqual(self.files(root), [f"对话/{OLD}.zip", "对话/2026-12-25.zip", f"截图/{OLD}/120000_{a[:8]}.jpg", f"截图/2026-12-25/120000_{b[:8]}.jpg"])
        with zipfile.ZipFile(os.path.join(root, "对话", OLD + ".zip")) as z:
            self.assertEqual(sorted(z.namelist()), [f"{a}/.system_generated/logs/transcript.jsonl", f"{a}/{a}.db"])
        s = ac.measure(root)
        self.assertEqual((s.talks, s.pictures, s.here), (2, 2, 0))
        self.talk(9)                                            # the same day once more: nothing is written over
        ac.move("agy", root)
        self.assertIn(f"对话/{OLD}_2.zip", self.files(root))
        self.assertEqual(ac.measure(root).talks, 3)

    def test_only_the_days_before(self):
        a = self.talk(1)
        b = self.talk(2, "2026-12-26")
        ac.move("agy", ac.place(self.f), before=time.mktime(time.strptime("2026-12-26", "%Y-%m-%d")))
        self.assertEqual((self.cleaned, self.left()), ([a], [b]))

    def test_nothing_is_lost_when_it_goes_wrong(self):
        a = self.talk(1)
        root = ac.place(self.f)
        for broken in ("_check", "_copy"):
            with mock.patch.object(ac, broken, side_effect=OSError("disk")), self.assertRaises(OSError):
                ac.move("agy", root)
            self.assertEqual((self.left(), self.cleaned, self.files(self.f)), ([a], [], []))
            self.assertTrue(os.path.exists(os.path.join(self.brain, a, ".tempmediaStorage", "media_1.jpg")))
        asked = iter([False] * 2 + [True] * 9)
        self.assertEqual(ac.move("agy", ac.place(self.f), stop=lambda: next(asked)), 0)
        self.assertEqual((self.left(), self.files(self.f)), ([a], []))
        with mock.patch.object(ac.shutil, "disk_usage", return_value=mock.Mock(free=1000)), self.assertRaises(ac.Trouble):
            ac.move("agy", ac.place(self.f))
        self.assertEqual(self.left(), [a])

    def test_an_agy_that_cannot_clean(self):
        self.talk(1)
        with mock.patch.object(ac.subprocess, "run", side_effect=OSError):
            self.assertGreater(ac.move("agy", ac.place(self.f)), 0)
        self.assertEqual((self.left(), os.listdir(self.brain)), ([], []))

    def test_another_place(self):
        self.talk(1)
        first = ac.place(self.f)
        ac.move("agy", first)
        with open(os.path.join(first, "我的.txt"), "w") as f:       # not ours
            f.write("x")
        had = [n for n in self.files(first) if n != "我的.txt"]
        with mock.patch.object(ac, "_copy", side_effect=OSError), self.assertRaises(OSError):
            ac.move("agy", ac.place(self.e), old=first, settled=self.fail)
        self.assertEqual(self.files(self.e), [])
        settled = mock.Mock()
        second = ac.place(self.e)
        ac.move("agy", second, old=first, settled=settled)
        settled.assert_called_once()
        self.assertEqual((self.files(second), self.files(first)), (had, ["我的.txt"]))
        ac.move("agy", second, old=second)                      # the same one again
        self.assertEqual(self.files(second), had)

    def test_places_that_are_no_good(self):
        for bad in (self.home, self.brain, os.path.dirname(self.home)):
            with self.assertRaises(ac.Trouble):
                ac.place(bad)
        with mock.patch.object(ac.tempfile, "mkstemp", side_effect=PermissionError), self.assertRaises(ac.Trouble):
            ac.place(self.f)
        self.assertEqual(ac.place(ac.place(self.f)), os.path.join(self.f, ac.FOLDER))

    def test_export(self):
        a = self.talk(1)
        root = ac.place(self.f)
        ac.move("agy", root)
        b = self.talk(2)
        target = os.path.join(self.e, "out.zip")
        self.assertEqual(ac.export(target, root), os.path.getsize(target))
        with zipfile.ZipFile(target) as z:
            self.assertEqual(sorted(z.namelist()), sorted([f"{b}/.system_generated/logs/transcript.jsonl", f"{b}/.tempmediaStorage/media_1.jpg",
                             f"{b}/{b}.db", f"已搬走的/对话/{OLD}.zip", f"已搬走的/截图/{OLD}/120000_{a[:8]}.jpg"]))
        self.assertEqual((self.left(), len(self.files(root))), ([b], 2))    # nothing is taken away
        ac.clear("agy", root)
        with self.assertRaises(ac.Trouble):
            ac.export(target, root)

    def test_clear(self):
        self.talk(1)
        root = ac.place(self.f)
        ac.move("agy", root)
        self.talk(2)
        mine = self.talk(3, where="file:///C:/code", asked=("我自己的",))
        self.assertGreater(ac.clear("agy", root), 0)
        self.assertEqual((self.left(), os.listdir(self.brain), os.path.exists(root)), ([mine], [mine], False))
        os.makedirs(root)
        with open(os.path.join(root, "我的.txt"), "w") as f:
            f.write("x")
        ac.clear("agy", root)
        self.assertEqual(self.files(root), ["我的.txt"])

    def test_by_itself(self):
        with mock.patch.object(ac, "move", return_value=5) as move, mock.patch.object(ac.threading, "Thread") as thread:
            ac.move_older("agy", os.path.join(self.f, "gone", ac.FOLDER))       # that disk is not there
            ac.move_older("agy", "")
            thread.assert_not_called()
            ac.move_older("agy", self.f)
            thread.call_args.kwargs["target"]()
            self.assertEqual(move.call_args.args[2], time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d")))
        self.assertFalse(ac.busy.locked())

    def test_it_goes_on_by_itself_after_clearing(self):
        root = ac.place(self.f)
        self.talk(1)
        ac.move("agy", root)
        ac.clear("agy", root)
        self.assertFalse(os.path.exists(root))
        self.talk(2)
        with mock.patch.object(ac.threading, "Thread") as thread:
            ac.move_older("agy", root)
            thread.call_args.kwargs["target"]()
        self.assertEqual((self.left(), ac.measure(root).talks), ([], 1))


try:
    from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "needs PyQt6")
class Rows(Base):
    def setUp(self):
        super().setUp()
        from ui.cache_rows import CacheRows
        Rows.app = QApplication.instance() or QApplication([])
        self.saved = {}
        config = mock.Mock(get=lambda k, d=None: self.saved.get(k, d), save=self.saved.update)
        self.rows = CacheRows(config, lambda: "agy")
        self.addCleanup(self.rows.card.deleteLater)

    def done(self):
        end = time.monotonic() + 10
        while self.rows.busy and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(0.01)
        self.assertFalse(self.rows.busy)
        return self.rows.row.hint.text()

    def test_the_buttons(self):
        self.talk(1)
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=""):
            self.rows.move()
        self.assertFalse(self.rows.busy)
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=self.f):
            self.rows.move()
            self.assertFalse(self.rows.btn_clear.isEnabled())
            self.assertIn("搬好了", self.done())
        self.assertEqual(self.saved["cache_dir"], os.path.join(self.f, ac.FOLDER))
        self.assertIn(self.f, self.rows.row_place.hint.text())
        self.assertTrue(self.rows.btn_clear.isEnabled())
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(os.path.join(self.e, "a.zip"), "")):
            self.rows.export()
            self.assertIn("导出好了", self.done())
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.rows.clear()
        self.assertEqual(len(self.files(self.f)), 2)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.rows.clear()
            self.assertIn("清理好了", self.done())
        self.assertEqual(self.files(self.f), [])


if __name__ == "__main__":
    unittest.main()
