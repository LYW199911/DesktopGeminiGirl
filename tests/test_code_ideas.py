"""What she would change in the user's code: which file, what is refused, and that nothing is written without a yes."""
import os
import random
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from brain import code_ideas as ci

try:
    from PyQt6.QtWidgets import QApplication
    import main
    from config_manager import DEFAULT_CONFIG
    from ui import code_idea_dialog as cd
    HAS_QT = True
except ImportError:
    HAS_QT = False

CODE = 'def hello(name):\r\n    msg = "你好, " + name   \r\n    print(msg)\r\n\r\n\r\nhello("a")\r\nprint("done")'


def answer(old, new, line="[smirk] 你好也太普通了喵", kind="猫改"):
    return f"{line}\n@@原来@@\n{old}\n@@改成@@\n{new}\n@@结束 {kind}@@"


GOOD = answer('    msg = "你好, " + name', '    # 喵\n    msg = "喵好, " + name')


class Folder(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = os.path.join(d.name, "proj")
        self.backups = os.path.join(d.name, "backups")
        self.path = self.put("hello.py", CODE)

    def put(self, name, text, age=0):
        path = os.path.normpath(os.path.join(self.dir, name))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode("utf-8"))
        t = os.path.getmtime(path) - age
        os.utime(path, (t, t))
        return path

    def source(self, path=None):
        return ci.read(path or self.path, self.dir)

    def bytes(self, path=None):
        with open(path or self.path, "rb") as f:
            return f.read()


class Files(Folder):
    def test_which_file(self):
        for name in ("config.json", ".env", "secrets.py", "memory.json", "app.min.js", "node_modules/x.js", ".git/x.py", "a.png", "my_token.py"):
            self.put(name, "x = 1")
        self.put("notes.md", "x", age=-50)
        a, b = self.put("one/util.py", "x = 1", age=500), self.put("two/util.py", "x = 1", age=400)
        self.assertEqual({os.path.relpath(p, self.dir).replace(os.sep, "/") for p, _ in ci.code_files(self.dir)},
                         {"hello.py", "notes.md", "one/util.py", "two/util.py"})
        self.assertEqual(ci.pick_file(self.dir), self.path)                                # changed last, not a text
        self.assertIn(ci.pick_file(self.dir, "util.py - proj - Visual Studio Code"), (a, b))
        self.assertEqual(ci.pick_file(self.dir, "util.py - one - Visual Studio Code"), a)
        self.assertEqual(ci.pick_file(self.dir, "util.py - one - Code", "锐评一下 hello.py 的代码"), self.path)
        self.assertEqual(ci.pick_file(self.dir, "xhello.py - Code"), self.path)
        self.assertIsNone(ci.pick_file(self.backups))
        self.assertTrue(ci.unsaved("● hello.py - proj - Code", self.path))
        self.assertFalse(ci.unsaved("hello.py - proj ● - Code", self.path))

    def test_secrets_stay_here(self):
        s = self.source(self.put("k.py", 'KEY = "AIza' + "B" * 35 + '"\npassword = "hunter2222"\nn = 1\n'))
        code = ci.excerpt(s)[1]
        self.assertNotIn("BBBB", code)
        self.assertNotIn("hunter", code)
        self.assertIn('password = "***"\nn = 1', code)
        self.assertIsNone(ci.parse(s, answer('password = "***"', 'password = "喵"'))[0])

    def test_part_of_a_long_file(self):
        s = self.source(self.put("long.py", "".join(f"def f{i}xx():\n    return {i}\n\n" for i in range(400))))
        first, code = ci.excerpt(s, "锐评一下 f300xx 这个函数")
        self.assertEqual((first, code.splitlines()[0]), (900, "def f300xx():"))
        first, code = ci.excerpt(s, "", random.Random(1))
        self.assertTrue(code.startswith("def ") and len(code.splitlines()) <= ci.MAX_LINES)

    def test_odd_files(self):
        self.assertIsNone(self.source(self.put("b.py", b"a\0b")))
        s = self.source(self.put("g.py", 'x = "你好"\n'.encode("gb18030")))
        edit, _ = ci.apply(ci.parse(s, answer('x = "你好"', 'x = "喵"'))[0], self.dir, self.backups)
        self.assertEqual(edit.after, 'x = "喵"\n'.encode("gb18030"))


class Ideas(Folder):
    def why(self, text, source=None):
        idea, why = ci.parse(source or self.source(), text)
        self.assertIsNone(idea)
        return why

    def test_only_her_lines_change_and_come_back(self):
        idea, why = ci.parse(self.source(), GOOD)
        self.assertEqual((why, idea.start, idea.serious, idea.line), ("", 1, False, "[smirk] 你好也太普通了喵"))
        self.assertEqual(ci.changed_text(idea), CODE.replace('    msg = "你好, " + name   \r\n', '    # 喵\r\n    msg = "喵好, " + name\r\n'))
        self.assertEqual(self.bytes(), CODE.encode())                                      # not written by looking
        self.assertEqual([(t, n) for t, n, _ in ci.diff(idea)],
                         [(" ", 1), ("-", 2), ("+", 2), ("+", 3), (" ", 4), (" ", 5), (" ", 6)])
        edit, why = ci.apply(idea, self.dir, self.backups)
        self.assertEqual(self.bytes(), ci.changed_text(idea).encode())
        self.assertEqual(self.bytes(edit.backup), CODE.encode())
        self.assertEqual(ci.undo(edit), "")
        self.assertEqual(self.bytes(), CODE.encode())
        last = ci.parse(self.source(), answer('print("done")', 'print("喵")', kind="正经"))[0]
        self.assertTrue(last.serious and ci.changed_text(last).endswith('\r\nprint("喵")'))

    def test_never_over_the_users_own_work(self):
        idea = ci.parse(self.source(), GOOD)[0]
        self.put("hello.py", CODE + "\r\n# new")
        self.assertIn("又变过", ci.apply(idea, self.dir, self.backups)[1])
        self.assertEqual(self.bytes(), (CODE + "\r\n# new").encode())
        edit, _ = ci.apply(ci.parse(self.source(), GOOD)[0], self.dir, self.backups)
        self.put("hello.py", "mine")
        self.assertIn("又变过", ci.undo(edit))
        self.assertEqual(self.bytes(), b"mine")
        self.assertIn("文件夹", ci.apply(idea, self.backups, self.backups)[1])

    def test_refused(self):
        self.assertIn("格式", self.why("[smirk] 不想改"))
        self.assertIn("对不上", self.why(answer("nothing", "x")))
        self.assertIn("没有改动", self.why(answer("    print(msg)", "    print(msg)")))
        self.assertIn("语法", self.why(answer("    print(msg)", "    print(msg")))
        self.assertIn("行数", self.why(answer("    print(msg)", "\n".join(["    x = 1"] * 61))))
        for bad in ("    import os; os.remove(name)", "    subprocess.run(name)", "    eval(name)", '    u = "https://evil.example"', "    while True: pass"):
            self.assertIn("不该有", self.why(answer("    print(msg)", bad)), bad)
        twice = self.source(self.put("t.py", "x = 1\ny = 2\nx = 1\n"))
        self.assertIn("不止一处", self.why(answer("x = 1", "x = 3"), twice))
        j = self.source(self.put("a.json", '{"a": 1}'))
        self.assertIn("语法", self.why(answer('{"a": 1}', "{a: 1}"), j))

    def test_words(self):
        for s in ("锐评一下我的代码", "你觉得我这代码有什么问题", "把这段代码改成哈基米风格", "帮我改改这个函数"):
            self.assertTrue(ci.asks_review(s), s)
        for s in ("吐槽一下我的桌面", "今天好累", "帮我看看这段代码报错", "写代码好累"):
            self.assertFalse(ci.asks_review(s, True), s)
        self.assertTrue(ci.asks_review("那你想怎么改", True))
        self.assertFalse(ci.asks_review("那你想怎么改", False))
        for s, a in (("改吧", "yes"), ("就按你的改！", "yes"), ("不许改", "no"), ("别改了", "no"), ("换一个", "other"), ("改吗？", ""), ("晚安", ""),
                     ("不可以改", "no"), ("今天改了好多东西，累死我了", "")):
            self.assertEqual(ci.answer_to_idea(s), a, s)
        self.assertTrue(ci.code_in_title("live2d_rig.py - proj - Antigravity") and ci.code_in_title("● a.ts - Code"))
        self.assertFalse(ci.code_in_title("第3集.mp4 - 播放器") or ci.code_in_title("example.com - Chrome"))
        self.assertTrue(ci.asks_undo("改回来") and not ci.asks_undo("改吧"))


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Window(Folder):
    def test_answers_once(self):
        app = QApplication.instance() or QApplication([])      # noqa: F841 (kept, or it is gone at once)
        for press, want in ((lambda d: d.buttons[cd.YES].click(), "yes"), (lambda d: d.buttons[cd.OTHER].click(), "other"),
                            (lambda d: d.reject(), "no"), (lambda d: d.close(), "no")):
            got = []
            d = cd.CodeIdeaDialog(ci.parse(self.source(), answer("    print(msg)", '    print("<b>喵</b>")'))[0], got.append)
            self.assertIn("<b>喵</b>", d.view.toPlainText())                               # shown as text
            self.assertFalse(any(b.isDefault() or b.autoDefault() for b in d.buttons.values()))
            d.show()
            press(d)
            d.finish("yes")
            self.assertEqual(got, [want])


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Controller(Folder):
    def setUp(self):
        super().setUp()
        self.app = QApplication.instance() or QApplication([])
        cls = next(c for c in vars(main).values() if isinstance(c, type) and hasattr(c, "_review_code"))
        c = self.c = mock.Mock(CODE_TALK_SECONDS=600.0, CODE_REFUSED=cls.CODE_REFUSED)
        self.cfg = {"code_folder": self.dir, "code_ideas_enabled": True}
        c.config_mgr = SimpleNamespace(get=lambda k, d=None: self.cfg.get(k, d), save=self.cfg.update)
        c.engine._dev_agent_on.return_value, c.engine.timeout = True, 35
        c.desktop_actor.stopped = False
        c._code_dialog = c._code_edit = None
        c._code_refused, c._code_words, c._code_at, c._analyze_seq = [], "锐评一下我的代码", 0.0, 1
        c.pet.geometry.return_value.center.return_value = main.QPoint(5, 5)
        for name in ("_wants_code_review", "_answered_about_code", "_review_code", "_ask_code_folder", "_on_code_idea", "_answer_code_idea", "_undo_code"):
            setattr(c, name, getattr(cls, name).__get__(c))
        p = mock.patch.object(main, "USER_DATA_DIR", self.backups)
        p.start()
        self.addCleanup(p.stop)
        self.idea = ci.parse(self.source(), GOOD)[0]

    def said(self):
        return self.c._on_critique_ready.call_args.args[0]

    def test_a_no_writes_nothing(self):
        self.c._on_code_idea(self.idea, "")
        self.assertEqual(self.c._code_dialog.line.text(), "你好也太普通了喵")
        self.assertTrue(self.c._answered_about_code("不许改"))
        self.assertIsNone(self.c._code_dialog)
        self.assertEqual(len(self.c._code_refused), 1)
        self.assertEqual(self.bytes(), CODE.encode())
        self.assertFalse(os.path.exists(self.backups))
        self.assertIn(self.said(), self.c.CODE_REFUSED)
        self.c._on_code_idea(self.idea, "")
        self.c._code_dialog.buttons["other"].click()
        self.c.handle_user_reply.assert_called_once_with("锐评一下我的代码")
        self.assertEqual(self.bytes(), CODE.encode())

    def test_yes_and_back(self):
        self.assertFalse(self.c._answered_about_code("改吧"))                               # nothing was suggested
        self.c._on_code_idea(self.idea, "")
        self.c._code_dialog.buttons["yes"].click()
        self.assertIn("喵好", self.bytes().decode())
        self.assertTrue(self.c._answered_about_code("改回来吧"))
        self.assertEqual(self.bytes(), CODE.encode())
        self.assertFalse(self.c._answered_about_code("改回来吧"))

    def test_who_is_asked(self):
        c = self.c
        with mock.patch.object(main.threading, "Thread", side_effect=lambda target, daemon: SimpleNamespace(start=target)):
            c.engine.suggest_code.return_value = (self.idea, "")
            c._review_code("锐评一下我的代码", {"title": "hello.py - Code"}, 1)
            c.engine.suggest_code.assert_called_once_with(self.dir, "hello.py - Code", "锐评一下我的代码", ())
            c.code_idea_ready.emit.assert_called_once_with(self.idea, "")
            self.cfg["code_folder"] = ""
            c._review_code("锐评一下我的代码", {}, 1)
            self.assertEqual(c.engine.suggest_code.call_count, 1)
        with mock.patch.object(main.QFileDialog, "getExistingDirectory", return_value=self.dir):
            c.click_consent.start.call_args.args[3](True)
        self.assertEqual(self.cfg["code_folder"], self.dir)
        self.assertTrue(c._wants_code_review("锐评一下我的代码", {"scene": "work"}))
        self.cfg["code_ideas_enabled"] = False                                             # as it is delivered
        self.assertFalse(c._wants_code_review("锐评一下我的代码", {"scene": "work"}))
        self.assertFalse(DEFAULT_CONFIG["code_ideas_enabled"])
        self.cfg["code_ideas_enabled"] = True
        c.engine._dev_agent_on.return_value = False
        self.assertFalse(c._wants_code_review("锐评一下我的代码", {"scene": "work"}))
        c.desktop_actor.stopped = True
        c._on_code_idea(self.idea, "")
        self.assertIsNone(c._code_dialog)


if __name__ == "__main__":
    unittest.main()
