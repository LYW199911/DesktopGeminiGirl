"""The tests keep Qt's application until the end.

One that is kept by a test only (self.app = QApplication([])) goes with that test. Qt then takes down the threads it
converts pictures with, and if her pictures are just being made in the background (ui/hidpi.py, Job) the whole of
Python crashes, at once or some tests later (0xC0000005 in Qt6Core.dll)."""
import ast
import glob
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
MAKES_PICTURES = ("DesktopPetWidget", "HagemiRig", "SecondPet(", "FramePack")


def kept_by_a_test_only(source: str) -> list:
    """The lines where the application is made and nothing but `self` (or a name in a function) keeps it."""
    tree, out = ast.parse(source), []
    for f in ast.walk(tree):
        if not isinstance(f, ast.FunctionDef):
            continue
        shared = {n for s in ast.walk(f) if isinstance(s, ast.Global) for n in s.names}
        for s in ast.walk(f):
            if isinstance(s, ast.Assign) and any(isinstance(c, ast.Call) and getattr(c.func, "id", "") == "QApplication" for c in ast.walk(s.value)):
                names = [t for target in s.targets for t in (target.elts if isinstance(target, ast.Tuple) else [target])]
                if not any(t.id in shared if isinstance(t, ast.Name) else getattr(t.value, "id", "self") != "self" for t in names):
                    out.append(s.lineno)
    return out


class AppKept(unittest.TestCase):
    def test_the_check(self):
        make = "QApplication.instance() or QApplication([])"
        for line, n in ((f"self.app = {make}", 1), (f"app = {make}", 1), (f"self.app, self.x = {make}, None", 1),
                        (f"self.app = Pets.app = {make}", 0), (f"cls.app = {make}", 0), (f"global app; app = {make}", 0)):
            self.assertEqual(len(kept_by_a_test_only(f"def f(self, cls):\n    {line}\n")), n, line)

    def test_every_test_with_her_pictures_keeps_it(self):
        for path in glob.glob(os.path.join(HERE, "test_*.py")):
            with open(path, encoding="utf-8") as f:
                source = f.read()
            if path != os.path.abspath(__file__) and any(m in source for m in MAKES_PICTURES):
                self.assertEqual(kept_by_a_test_only(source), [], os.path.basename(path))


if __name__ == "__main__":
    unittest.main()
