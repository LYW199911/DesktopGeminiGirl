"""The shared logger: one instance, and no Qt class with a __new__ of its own.

A QObject subclass that overrides __new__ crashes Python outright with some
versions (seen on Linux, Python 3.12 and 3.13), and works with others. So the
code itself is checked too: a run on a version that works would not show it.
"""
import ast
import os
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP = {"tests", "build", "dist", "venv", "env", "node_modules", "__pycache__"}

try:
    import log_manager
except ImportError:
    log_manager = None


def _name(node):
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def qt_classes_with_new(source):
    """The classes in it that are Qt objects (also through each other) and have __new__."""
    classes = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.ClassDef)]
    qt = set()
    while True:
        more = {c.name for c in classes for b in c.bases
                if _name(b) in qt or (_name(b)[:1] == "Q" and _name(b)[1:2].isupper())} - qt
        if not more:
            break
        qt |= more
    return [c.name for c in classes if c.name in qt
            and any(isinstance(n, ast.FunctionDef) and n.name == "__new__" for n in c.body)]


class NoNewInQtClassesTest(unittest.TestCase):
    def test_the_check_finds_one(self):
        bad = ("class A(QObject):\n    def __new__(cls): pass\n"
               "class B(QtCore.QObject):\n    pass\n"
               "class C(B):\n    def __new__(cls): pass\n"
               "class D:\n    def __new__(cls): pass\n")
        self.assertEqual(qt_classes_with_new(bad), ["A", "C"])

    def test_none_in_the_project(self):
        found, seen = [], 0
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in SKIP and not d.startswith(".")]
            for name in files:
                if name.endswith(".py"):
                    path = os.path.join(folder, name)
                    with open(path, encoding="utf-8-sig") as f:
                        found += [f"{os.path.relpath(path, ROOT)}: {c}"
                                  for c in qt_classes_with_new(f.read())]
                    seen += 1
        self.assertGreater(seen, 20)
        self.assertEqual(found, [])


@unittest.skipUnless(log_manager, "needs PyQt6")
class SharedLoggerTest(unittest.TestCase):
    def test_starts_in_a_new_python(self):
        """In a process of its own: the crash would take the test run with it."""
        done = subprocess.run(
            [sys.executable, "-c", "import log_manager as m; m.get_log_manager(); print('fine')"],
            cwd=ROOT, capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "fine"), done.stderr)

    def test_one_for_everybody_also_from_threads(self):
        old = log_manager._manager
        self.addCleanup(setattr, log_manager, "_manager", old)
        log_manager._manager = None
        got, gate = [], threading.Barrier(8)

        def ask():
            gate.wait()
            got.append(log_manager.get_log_manager())
        threads = [threading.Thread(target=ask) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(got), 8)
        self.assertEqual(len({id(m) for m in got}), 1)

    def test_a_second_call_keeps_the_lines(self):
        logger = log_manager.LogManager()          # one of its own, not the shared one
        with tempfile.TemporaryDirectory() as folder:
            logger.log_file = os.path.join(folder, "test.log")
            old = log_manager._manager
            self.addCleanup(setattr, log_manager, "_manager", old)
            log_manager._manager = logger
            heard = []
            logger.log_added.connect(lambda *a: heard.append(a[1:]))
            log_manager.get_log_manager().info("one")
            log_manager.get_log_manager().error("two")
        self.assertEqual([e["message"] for e in logger.get_all_logs()], ["one", "two"])
        self.assertEqual(heard, [("INFO", "one"), ("ERROR", "two")])


if __name__ == "__main__":
    unittest.main()
