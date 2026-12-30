"""Where the bubble goes: off the window the user works in, next to her, on the screen."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PyQt6.QtCore import QPoint, QRect
    from PyQt6.QtWidgets import QApplication
    from ui import bubble_place as bp
    HAS_QT = True
except ImportError:
    HAS_QT = False


@unittest.skipUnless(HAS_QT, "needs PyQt6")
class Place(unittest.TestCase):
    SIZE = (320, 104)

    def at(self, x, y, *windows, screen=(0, 0, 1600, 860), **k):
        """She stands with the top left of her body at x, y."""
        self.screen, self.body = QRect(*screen), QRect(x, y, 150, 230)
        s = bp.choose(self.SIZE, QPoint(x + 75, y), self.body, self.screen, [(QRect(*w[:4]), w[4] if len(w) > 4 else bp.MAIN) for w in windows], **k)
        r = QRect(s.x, s.y, *self.SIZE)
        self.assertTrue(self.screen.contains(r), s)
        self.assertLess(bp._share(r, self.body), 0.05)
        length = self.SIZE[0] if s.side in ("above", "below") else self.SIZE[1]
        self.assertTrue(bp.CORNER <= s.tail <= length - bp.CORNER, s)
        return s, max((bp._share(r, QRect(*w[:4])) for w in windows), default=0.0)

    def test_over_her_head_when_nothing_is_in_the_way(self):
        s, _ = self.at(900, 500)
        self.assertEqual((s.side, s.tail), ("above", self.SIZE[0] - bp.CORNER))
        self.assertEqual(self.at(900, 500, (0, 0, 400, 300))[0], s)

    def test_off_the_window_in_use(self):
        game = (200, 40, 900, 560)
        for x in (960, 1100, 1300, 1440):                       # beside its lower right corner, up to the edge of the screen
            s, covered = self.at(x, 520, game)
            self.assertEqual(covered, 0, (x, s))
        self.assertEqual(self.at(1440, 520, game)[0].side, "above")
        s, covered = self.at(1440, 520, (200, 40, 1390, 560))   # as in the user's picture: only the lower left is free
        self.assertEqual((s.side, covered), ("left", 0))
        self.assertGreaterEqual(s.y, 600)
        self.assertEqual(self.at(1100, 560, (0, 0, 1090, 860))[1], 0)
        self.assertEqual(self.at(0, 10, (0, 260, 1600, 600))[1], 0)

    def test_as_usual_if_there_is_no_room(self):
        full = (0, 0, 1600, 860)
        for x, y in ((700, 610), (1440, 300), (1440, 620)):
            s, _ = self.at(x, y, full, mouse=QPoint(x - 60, y - 60))
            self.assertEqual(s, self.at(x, y)[0])
            self.assertEqual((s.side, s.tail), ("above", self.SIZE[0] - bp.CORNER))      # her upper left

    def test_the_window_in_use_matters_most(self):
        other = (1110, 0, 480, 500, bp.OTHER)
        s, _ = self.at(1000, 520, (0, 0, 1100, 860), other)
        self.assertLess(bp._share(QRect(s.x, s.y, *self.SIZE), QRect(0, 0, 1100, 860)), 0.1)

    def test_it_does_not_jump_about(self):
        edge = [(200, 40, 900, y) for y in range(440, 480, 4)]
        last, changes = "", 0
        for w in edge + edge[::-1]:
            s, _ = self.at(1000, 480, w, last=last)
            changes += bool(last) and s.side != last
            last = s.side
        self.assertLessEqual(changes, 2)

    def test_small_or_second_screen(self):
        self.at(-900, 400, (-1900, 0, 900, 700), screen=(-1920, 0, 1920, 1040))
        s = bp.choose(self.SIZE, QPoint(150, 60), QRect(75, 60, 150, 230), QRect(0, 0, 340, 300))
        self.assertGreaterEqual(s.x, 0)

    def test_the_bubble_takes_the_size_of_what_she_says_now(self):
        """It stayed too high after a longer line, and Qt complained about it at every change."""
        from PyQt6.QtCore import qInstallMessageHandler
        from PyQt6.QtWidgets import QApplication
        from ui.bubble_widget import SpeechBubble
        from ui.dynamic_bubble_widget import DynamicSpeechBubble
        app = QApplication.instance() or QApplication([])
        said, before = [], qInstallMessageHandler(lambda _kind, _where, text: said.append(text))
        self.addCleanup(qInstallMessageHandler, before)
        long, short = "大晚上快十一点了才来打招呼，今晚又打算折腾哪行代码喵？" * 2, "好"
        for kind in (DynamicSpeechBubble, SpeechBubble):
            b = kind()
            for text, replies in ((long, []), (short, []), (short, ["好呀", "才不要"]), (long, ["好呀"]), (short, []), (long, [])):
                with self.subTest(kind=kind.__name__, text=len(text), replies=len(replies)):
                    b.set_replies(replies)
                    size = b.fit(text)
                    self.assertEqual(b.label.text(), "")        # nothing of the last line in the new place
                    b.move(40, 40)
                    b.show_text(text)
                    app.processEvents()
                    self.assertEqual((b.width(), b.height()), size)
                    b.label.setText(text)                       # all of it typed: it still fits
                    app.processEvents()
                    self.assertEqual((b.width(), b.height()), size)
                    self.assertGreaterEqual(b.label.height(), b.label.heightForWidth(b.label.width()))
            b.hide()
            b.deleteLater()
        self.assertEqual([t for t in said if "geometry" in t], [])

    def test_widgets_follow_and_leave_a_moved_bubble_alone(self):
        app = QApplication.instance() or QApplication([])
        from ui.dynamic_bubble_widget import DynamicSpeechBubble
        from ui.bubble_widget import SpeechBubble
        for cls in (DynamicSpeechBubble, SpeechBubble):
            b = cls()
            b.apply_style_settings(100, 11)
            size = b.calculate_size("你好呀")
            total = lambda: (lambda m: (m.left() + m.right(), m.top() + m.bottom()))(b.layout().contentsMargins())
            across = b.TAIL[0] * 2
            for side in ("above", "below", "left", "right"):
                b.set_tail(side, 40)
                b.show_text("你好呀")
                app.processEvents()
                self.assertEqual((b.width(), b.height()), size)
                self.assertEqual(total(), (across, sum(b.TAIL[:2])), side)
                self.assertFalse(b.grab().isNull())
            pet = mock.Mock(bubble=b)
            pet._calc_bubble_pos.return_value = (300, 200)
            with mock.patch.object(bp, "QCursor", mock.Mock(pos=lambda: QPoint(5000, 5000))):
                b.moved_by_hand = True
                before = b.pos()
                bp.PlacesBubble._bubble_look(pet)
                self.assertEqual(b.pos(), before)
                b.show_text("下一句")
                bp.PlacesBubble._bubble_look(pet)
                self.assertEqual(b.pos(), QPoint(300, 200))
            b.hide_bubble()
            bp.PlacesBubble._bubble_look(pet)
            pet._bubble_timer.stop.assert_called_once()
            b.deleteLater()


if __name__ == "__main__":
    unittest.main()
