import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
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
        for d in (self.brain, self.db):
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

    def test_measure_and_clear(self):
        a, b, now = self.talk(1), self.talk(2, picture=False), self.talk(3, day="")
        mine = self.talk(4, where="file:///C:/code", asked=("我自己的",))
        s = ac.measure()
        self.assertEqual((s.talks, s.pictures), (3, 2))
        self.assertGreater(s.bytes, ac.clear("agy"))
        self.assertEqual((self.left(), sorted(os.listdir(self.brain)), sorted(self.cleaned)), ([now, mine], [now, mine], [a, b]))

    def test_an_agy_that_cannot_clean(self):
        self.talk(1)
        with mock.patch.object(ac.subprocess, "run", side_effect=OSError):
            self.assertGreater(ac.clear("agy"), 0)
        self.assertEqual((self.left(), os.listdir(self.brain)), ([], []))

    def test_clears_by_itself(self):
        self.talk(1)
        new, mine = self.talk(3, day=""), self.talk(4, where="file:///C:/code", asked=("我自己的",))
        with mock.patch.object(ac.threading, "Thread") as thread:
            ac.clear_quietly("")
            thread.assert_not_called()
            ac.clear_quietly("agy")
            thread.call_args.kwargs["target"]()
        self.assertEqual(self.left(), [new, mine])
        self.assertFalse(ac.busy.locked())

    def test_when_it_clears(self):
        import main
        c = mock.Mock(_game_hwnd=0, _is_analyzing=False, _cache_cleared=0.0)
        config = {"cache_autoclear": True}
        c.config_mgr.get = lambda k, d=None: config.get(k, d)
        with mock.patch.object(main.agy_cache, "clear_quietly") as clear:
            tick = lambda: main.DesktopPetController._clear_cache(c)
            for c._game_hwnd, c._is_analyzing in ((7, False), (0, True)):
                tick()
            clear.assert_not_called()
            c._is_analyzing = False
            tick()
            tick()
            clear.assert_called_once()
            c._cache_cleared -= 1801
            tick()
            self.assertEqual(clear.call_count, 2)
            c._cache_cleared, config["cache_autoclear"] = 0.0, False
            tick()
            self.assertEqual(clear.call_count, 2)


try:
    from PyQt6.QtWidgets import QApplication, QMessageBox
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

    def test_the_switch(self):
        for answer, on in ((QMessageBox.StandardButton.No, False), (QMessageBox.StandardButton.Yes, True)):
            with mock.patch.object(QMessageBox, "question", return_value=answer):
                self.rows.chk_auto.click()
            self.assertEqual((self.rows.chk_auto.isChecked(), bool(self.saved.get("cache_autoclear"))), (on, on))
        self.rows.chk_auto.click()                              # off again: nothing to ask
        self.assertFalse(self.saved["cache_autoclear"])

    def test_the_button(self):
        self.talk(1)
        for answer, left in ((QMessageBox.StandardButton.No, 1), (QMessageBox.StandardButton.Yes, 0)):
            with mock.patch.object(QMessageBox, "question", return_value=answer):
                self.rows.clear()
            if left:
                self.assertFalse(self.rows.busy)
            else:
                self.assertIn("清理好了", self.done())
            self.assertEqual(len(self.left()), left)
        self.assertTrue(self.rows.btn_clear.isEnabled())


if __name__ == "__main__":
    unittest.main()
