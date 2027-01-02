"""On a Mac an update replaces the whole app. The script that does it is really run here, on small made-up apps:
on a Mac with its own tools (build_mac.yml), elsewhere with stand-ins for ditto, xattr and open."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    import update_checker as uc
except ImportError:                     # (no PyQt6)
    uc = None

MAC = sys.platform == "darwin"
BASH = shutil.which("bash")
if BASH and "system32" in BASH.lower() or BASH and "windowsapps" in BASH.lower():
    BASH = None                         # (that one belongs to WSL)
NOBODY = 99999999                       # a process id that nothing has
STANDINS = {"ditto": 'cp -a "$1" "$2"', "xattr": "exit 0"}


@unittest.skipUnless(uc, "needs PyQt6")
class Update(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="hagemi update ").replace("\\", "/")       # (a space in it, too)
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.installed, self.new = self.dir + "/Applications/Ha-Gemi.app", self.dir + "/new/Ha-Gemi.app"
        self.app(self.installed, "old", only_old="x")
        self.app(self.new, "new", only_new="x")

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def app(self, at, text, **extra):
        for name in ("MacOS/Ha-Gemi", "Frameworks/lib.dylib", "Resources/assets/rig.json", *("Resources/assets/" + e for e in extra)):
            self.write(f"{at}/Contents/{name}", text)

    def install(self, **standins):
        """Runs the script. What it has opened."""
        tools, log, script = self.dir + "/tools", self.dir + "/opened.txt", self.dir + "/update.sh"
        self.write(log, "")
        for name, does in {**({} if MAC else STANDINS), "open": 'printf "%s\\n" "$*" >> "$OPENED"', **standins}.items():
            self.write(f"{tools}/{name}", "#!/bin/bash\n" + does + "\n")
            os.chmod(f"{tools}/{name}", 0o755)
        self.write(script, uc._MAC_INSTALLER)
        env = {**os.environ, "PATH": tools + os.pathsep + os.environ["PATH"], "OPENED": log}
        subprocess.run([BASH, script, str(NOBODY), self.new, self.installed], env=env, timeout=60, capture_output=True)
        self.assertFalse(os.path.exists(script))
        self.assertEqual(os.listdir(self.dir + "/Applications"), ["Ha-Gemi.app"])       # nothing is left lying about
        return self.read(log).splitlines()

    @unittest.skipUnless(BASH, "needs bash")
    def test_all_of_the_app_is_new(self):
        self.write(self.installed + "/Contents/Resources/assets/custom_shocked_1.png", "mine")
        opened = self.install()
        inside = self.installed + "/Contents/"
        for name in ("MacOS/Ha-Gemi", "Frameworks/lib.dylib", "Resources/assets/rig.json", "Resources/assets/only_new"):
            self.assertEqual(self.read(inside + name), "new")
        self.assertFalse(os.path.exists(inside + "Resources/assets/only_old"))
        self.assertEqual(self.read(inside + "Resources/assets/custom_shocked_1.png"), "mine")
        self.assertEqual(opened, [self.installed])      # the app, not the program in it
        self.assertFalse(os.path.exists(self.new))

    @unittest.skipUnless(BASH, "needs bash")
    def test_when_it_fails_the_old_one_is_still_there(self):
        refuse = 'case "$1" in *.new) exit 1;; esac; exec /bin/mv "$@"'
        for standins in ({"ditto": "exit 1"}, {"mv": "exit 1"}, {"mv": refuse}):
            opened = self.install(**standins)
            self.assertEqual(self.read(self.installed + "/Contents/MacOS/Ha-Gemi"), "old")
            self.assertEqual(self.read(self.installed + "/Contents/Resources/assets/only_old"), "old")
            self.assertEqual(opened, ["-R " + self.new, self.installed])        # shown, to be put there by hand

    def start(self, app, new=None):
        with mock.patch.object(uc.sys, "platform", "darwin"), mock.patch.object(uc.subprocess, "Popen") as run, \
                mock.patch.object(uc.tempfile, "gettempdir", lambda: self.dir):
            return uc.launch_auto_installer(new or self.new, app + "/Contents/MacOS", "Ha-Gemi", pid=7), run

    def test_it_is_started_for_the_app_itself(self):
        ok, run = self.start(self.installed)
        self.assertTrue(ok)
        (_, script, *rest), = run.call_args.args
        self.assertEqual([r.replace("\\", "/") for r in rest], ["7", self.new, os.path.abspath(self.installed).replace("\\", "/")])
        self.assertEqual(self.read(script), uc._MAC_INSTALLER)

    def test_what_cannot_be_replaced_is_left_alone(self):
        for app, new in ((self.dir + "/source", None), (self.dir + "/AppTranslocation/1/d/Ha-Gemi.app", None),
                         (self.dir + "/not there/Ha-Gemi.app", None), (self.installed, self.dir + "/new")):
            with mock.patch.object(uc.os.path, "abspath", lambda p: p):
                ok, run = self.start(app, new)
            self.assertFalse(ok, app)
            run.assert_not_called()

    @unittest.skipUnless(MAC, "needs macOS")
    def test_the_package_is_unpacked_with_its_links(self):
        os.chmod(self.new + "/Contents/MacOS/Ha-Gemi", 0o755)
        os.symlink("lib.dylib", self.new + "/Contents/Frameworks/link.dylib")
        subprocess.run(["zip", "-r", "-q", "-y", "../a.zip", "Ha-Gemi.app"], cwd=self.dir + "/new", check=True)
        app = uc.extract_update_zip(self.dir + "/a.zip", self.dir + "/out")
        self.assertEqual(app, self.dir + "/out/Ha-Gemi.app")
        self.assertTrue(os.path.islink(app + "/Contents/Frameworks/link.dylib"))
        self.assertTrue(os.access(app + "/Contents/MacOS/Ha-Gemi", os.X_OK))

    @unittest.skipIf(MAC, "the other systems")
    def test_elsewhere_the_folder_with_the_program(self):
        with zipfile.ZipFile(self.dir + "/a.zip", "w") as z:
            z.writestr("Ha-Gemi/Ha-Gemi.exe", "x")
        self.assertEqual(os.path.basename(uc.extract_update_zip(self.dir + "/a.zip", self.dir + "/out")), "Ha-Gemi")


@unittest.skipUnless(uc and MAC, "needs macOS")
class RealWindow(unittest.TestCase):
    def test_clicks_beside_her_are_let_through(self):
        """ui/click_through.py on a real window of macOS."""
        code = """
import sys
from unittest import mock
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget
from ui import click_through as c
app = QApplication([])
w = QWidget(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
w.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
w.setGeometry(100, 100, 200, 200)
w.show()
app.processEvents()
def picture():
    p = QPixmap(200, 200); p.fill(Qt.GlobalColor.transparent)
    q = QPainter(p); q.fillRect(80, 80, 40, 40, QColor("red")); q.end()
    return p
b, seen = c.Beside(w, picture), []
def at(x):
    with mock.patch.object(c.QCursor, "pos", staticmethod(lambda: w.pos() + QPoint(x, 100))):
        b.tick()
    seen.append(bool(c._native(w).ignoresMouseEvents()))
at(100); at(10); at(100)
c.apply(w, True); at(100); c.apply(w, False); at(10); at(100)
print(app.platformName(), seen)
"""
        r = subprocess.run([sys.executable, "-c", code], env={**os.environ, "QT_QPA_PLATFORM": "cocoa"}, timeout=60, capture_output=True,
                           text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.assertIn("cocoa [False, True, False, True, True, False]", r.stdout, r.stderr)


if __name__ == "__main__":
    unittest.main()
