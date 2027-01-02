"""On a Mac a click beside her goes to the window behind, though her own window is larger than she is."""
import os
import sys
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests.test_gravity import HAS_QT
from tests.test_natural_moves import Pets

if HAS_QT:
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QColor, QImage
    from ui import click_through


class Native:
    """An NSWindow after Qt has set ignoresMouseEvents to NO once: all of it takes the clicks."""
    through, calls = False, 0

    def ignoresMouseEvents(self):
        return self.through

    def setIgnoresMouseEvents_(self, on):
        self.through, self.calls = on, self.calls + 1


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Beside(Pets):
    def setUp(self):
        self.native, self.cur, self.held = Native(), QPoint(), Qt.MouseButton.NoButton
        for what, name, to in ((click_through, "_native", lambda w: self.native),
                               (click_through.QCursor, "pos", staticmethod(lambda *a: self.cur)),
                               (click_through.QGuiApplication, "mouseButtons", staticmethod(lambda: self.held))):
            patch = mock.patch.object(what, name, to)
            patch.start()
            self.addCleanup(patch.stop)

    def at(self, p, x, y) -> bool:
        """Whether a click at that place of her window goes through."""
        p.show()
        self.cur = p.pos() + QPoint(round(x), round(y))
        p._beside._mac, p._beside._image = True, None
        p._beside.tick()
        return self.native.through

    def check(self, p):
        middle, low = p.width() / 2, p.height() * 0.6
        self.assertFalse(self.at(p, middle, low), "on her")
        self.assertTrue(self.at(p, 6, low), "left of her")
        self.assertFalse(self.at(p, middle, low), "on her again")
        self.assertTrue(self.at(p, p.width() - 4, 6), "above her shoulder")
        self.assertTrue(self.at(p, -200, low), "outside of her window")

    def test_the_live_drawing(self):
        self.check(self.pet())

    def test_the_drawn_frames(self):
        self.check(self.pet(dynamic_idle_style="classic", live2d_rt_actions=False))

    def test_the_second_pet_and_its_picture(self):
        p = self.pet(second=True)
        self.check(p)
        p._rig, p._picture = None, QImage(100, 300, QImage.Format.Format_ARGB32)
        p._picture.fill(QColor("red"))
        self.check(p)

    def test_the_still_drawing(self):
        import ui.pet_widget as pw
        self.pet()                              # (patches the config)
        p = pw.DesktopPetWidget()
        p._anim_timer.stop()
        self.addCleanup(p.deleteLater)
        p.show()
        self.assertFalse(self.at(p, p.width() / 2, p.height() * 0.5))
        self.assertTrue(self.at(p, 2, 2))

    def test_what_flies_about_is_not_her(self):
        p = self.pet()
        star = mock.Mock()
        p.particles.append(star)
        self.assertTrue(self.at(p, 6, p.height() * 0.6))
        star.paint.assert_not_called()

    def test_while_the_button_is_held_nothing_changes(self):
        p = self.pet()
        self.assertFalse(self.at(p, p.width() / 2, p.height() * 0.6))
        self.held = Qt.MouseButton.LeftButton
        self.assertFalse(self.at(p, 6, p.height() * 0.6))

    def test_it_is_asked_at_her_steps_and_set_only_when_it_changes(self):
        p = self.pet()
        p._beside._mac = True
        p.show()
        self.cur = p.pos() + QPoint(6, round(p.height() * 0.6))
        self.ticks(p, 5)
        self.assertEqual((self.native.through, self.native.calls), (True, 1))

    def test_the_users_own_choice_stays(self):
        p = self.pet()
        click_through.apply(p, True)
        self.native.through = True              # (Qt has done that)
        self.assertTrue(self.at(p, p.width() / 2, p.height() * 0.6))
        self.assertEqual(self.native.calls, 0)
        click_through.apply(p, False)
        self.assertFalse(self.at(p, p.width() / 2, p.height() * 0.6))

    @unittest.skipIf(sys.platform == "darwin", "there it does")
    def test_elsewhere_it_does_nothing(self):
        p = self.pet()
        self.cur = p.pos() + QPoint(6, 6)
        self.ticks(p, 3)
        self.assertEqual((self.native.calls, p._beside._image), (0, None))


if __name__ == "__main__":
    unittest.main()
