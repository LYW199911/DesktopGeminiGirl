"""Where her speech bubble goes: next to her, and off the window the user works in if there is room,
else at her upper left as usual."""
import sys
import time
from typing import List, NamedTuple, Optional, Tuple

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QCursor, QPainter, QPen, QPolygon
from PyQt6.QtWidgets import QApplication

EDGE = 8                       # to the edge of the screen
GAP = 6                        # to the edge of a window
CORNER = 24                    # the tail keeps this far from the bubble's corners
NO_ROOM = 0.7                  # every place covers this much of the bubble with the window in use
MAIN, OTHER = 1.0, 0.25        # how bad it is to cover the window in use, and any other window


class Spot(NamedTuple):
    x: int
    y: int
    side: str                  # where the bubble is, seen from her: above, below, left, right
    tail: int                  # the tip of the tail, from the bubble's left (above, below) or top (left, right)


def _clamp(v, low, high):
    return max(low, min(v, high)) if low <= high else (low + high) // 2


def _share(a: QRect, b: QRect) -> float:
    """How much of a lies under b, 0..1."""
    o = a.intersected(b)
    return max(0, o.width()) * max(0, o.height()) / max(1, a.width() * a.height()) if o.isValid() else 0.0


def choose(size: Tuple[int, int], head: QPoint, body: QRect, screen: QRect, windows: List[Tuple[QRect, float]] = (),
           last: str = "", mouse: Optional[QPoint] = None, others: List[QRect] = (), speech: List[QRect] = (), at: Optional[QPoint] = None, only: str = "") -> Spot:
    """head: the top of her head, where a bubble above points to. windows: [(rect, how bad covering it is)].
    last: the side of the bubble now, kept unless another one is clearly better. others: pets beside her. speech: their bubbles, which are to be read too.
    at: where the bubble is; it stays there if that is as good as any other place. only: this side, if there is room."""
    bw, bh = size
    left, top = screen.x() + EDGE, screen.y() + EDGE
    right, bottom = screen.x() + screen.width() - EDGE - bw, screen.y() + screen.height() - EDGE - bh
    main = [r for r, bad in windows if bad >= OTHER * 2]

    spots = []
    # above and below: the tail must reach her head, so the bubble can only slide a little
    low, high = head.x() - (bw - CORNER), head.x() - CORNER
    xs = [(low, 0.0), (high, 0.02), (head.x() - bw // 2, 0.03)]
    xs += [(v, 0.02) for r in main for v in (r.x() + r.width() + GAP, r.x() - GAP - bw)]
    xs += [(at.x(), -0.01)] if at is not None else []
    for x, dislike in xs:
        x = _clamp(_clamp(x, low, high), left, right)
        tail = _clamp(head.x() - x, CORNER, bw - CORNER)
        if head.y() - bh >= top:
            spots.append((Spot(x, head.y() - bh, "above", tail), dislike))
        if body.y() + body.height() <= bottom:
            spots.append((Spot(x, body.y() + body.height(), "below", tail), dislike + 0.10))
    # beside her: the tail points at her body
    points_from, points_to = body.y() + body.height() // 4, body.y() + body.height() * 3 // 4
    low, high = points_from - (bh - CORNER), points_to - CORNER
    ys = [points_from - bh // 2, body.y() + body.height() - bh]
    ys += [v for r in main for v in (r.y() + r.height() + GAP, r.y() - GAP - bh)]
    ys[:0] = [at.y()] if at is not None else []
    for y in ys:
        y = _clamp(_clamp(y, low, high), top, bottom)
        tail = _clamp(_clamp(points_from, y + CORNER, y + bh - CORNER) - y, CORNER, bh - CORNER)
        if body.x() - bw >= left:
            spots.append((Spot(body.x() - bw, y, "left", tail), 0.05))
        if body.x() + body.width() <= right:
            spots.append((Spot(body.x() + body.width(), y, "right", tail), 0.05))
    spots = [e for e in spots if e[0].side == only] or spots
    if not spots:                                   # a very small screen
        x, y = _clamp(head.x() - bw // 2, left, right), _clamp(head.y() - bh, top, bottom)
        return Spot(x, y, "above", _clamp(head.x() - x, CORNER, bw - CORNER))

    def rect(s):
        return QRect(s.x, s.y, bw, bh)
    if main and min(max(_share(rect(s), w) for w in main) for s, _ in spots) >= NO_ROOM:
        windows, mouse = (), None                   # nowhere is free: where it always is

    def badness(entry):
        s, dislike = entry
        r = rect(s)
        total = dislike + sum(bad * _share(r, w) for w, bad in windows) + 0.8 * sum(_share(r, b) for b in (body, *others)) \
            + sum(0.4 + 2.0 * _share(r, b) for b in speech if _share(r, b) > 0.002)
        if s.side == last:
            total -= 0.12
        if mouse is not None and r.contains(mouse):
            total += 0.15
        return total
    return min(spots, key=badness)[0]


# ---------------------------------------------------------------- what is on the screen
def _on_screen(rect: dict, screen) -> QRect:
    """The part of a window (physical pixels on Windows) on this screen, in Qt's coordinates."""
    if not rect or not rect.get("width"):
        return QRect()
    g, k = screen.geometry(), (screen.devicePixelRatio() or 1.0) if sys.platform == "win32" else 1.0
    x, y = g.x() + (rect["left"] - g.x()) / k, g.y() + (rect["top"] - g.y()) / k
    return QRect(round(x), round(y), round(rect["width"] / k), round(rect["height"] / k)).intersected(g)


def windows_on(screen) -> List[Tuple[QRect, float]]:
    """The windows on this screen with how bad covering them is: the one in use most of all."""
    from perception.window_interaction import get_window_frame_rect, list_interactable_windows
    from perception.window_tracker import front_window_info
    out, front = [], 0
    try:
        info = front_window_info()
        if not info.get("is_self") and info.get("title") not in ("", None, "Program Manager"):
            front = info.get("hwnd") or 0
            r = _on_screen((get_window_frame_rect(front) if front and sys.platform == "win32" else None) or info.get("rect"), screen)
            if r.width() > 120 and r.height() > 80:
                out.append((r, MAIN))
        for w in list_interactable_windows():
            if w.get("hwnd") != front:
                r = _on_screen(w["rect"], screen)
                if r.isValid():
                    out.append((r, OTHER if front else OTHER * 2))      # none in use: any window counts for more
    except Exception:                               # only a nicer place is lost
        pass
    return out


class PlacesBubble:
    """For the pet widgets: keeps self.bubble at a good place. They say where her head and body are."""
    LOOK_MS = 700
    company = staticmethod(lambda: ())      # the bodies of other pets (ui/second_pet.py)
    speech = staticmethod(lambda: ())       # and their bubbles
    neighbours = staticmethod(lambda: ())   # the bodies of other programs' pets (ui/neighbour.py)
    _bubble_only = staticmethod(lambda: "")     # the only side for it, see choose

    def _bubble_anchor(self) -> Tuple[QPoint, QRect]:
        raise NotImplementedError

    def _bubble_area(self, screen, bw: int) -> QRect:
        return screen.availableGeometry()

    def _calc_bubble_pos(self, bw: int, bh: int, new: bool = False, stay: bool = False) -> Tuple[int, int]:
        """new: a new line, so she looks at the windows again and may choose any side. stay: not without a reason."""
        head, body = self._bubble_anchor()
        screen = QApplication.screenAt(body.center()) or self.screen() or QApplication.primaryScreen()
        now = time.monotonic()
        if new or now - getattr(self, "_windows_at", 0.0) > self.LOOK_MS / 1000:
            self._windows_seen, self._windows_at = windows_on(screen), now
        s = choose((bw, bh), head, body, self._bubble_area(screen, bw), self._windows_seen,
                   "" if new else getattr(self, "_bubble_side", ""), QCursor.pos() if new else None,
                   [*self.company(), *self.neighbours()], self.speech(), self.bubble.pos() if stay else None, self._bubble_only())
        self._bubble_side = s.side
        self.bubble.set_tail(s.side, s.tail)
        if new:
            self._watch_windows()
        return s.x, s.y

    def _watch_windows(self):
        """While she is speaking, the user may move a window or change to another one."""
        if not hasattr(self, "_bubble_timer"):
            self._bubble_timer = QTimer(self)
            self._bubble_timer.setInterval(self.LOOK_MS)
            self._bubble_timer.timeout.connect(self._bubble_look)
        self._bubble_timer.start()

    def _bubble_look(self):
        b = self.bubble
        if not b.isVisible():
            self._bubble_timer.stop()
        elif not b.moved_by_hand and not b.geometry().contains(QCursor.pos()):       # not while the user reads or clicks it
            spot = QPoint(*self._calc_bubble_pos(b.width(), b.height(), stay=True))
            if spot != b.pos():
                b.move(spot)


class Tail:
    """For the bubble widgets: the comic tail, on any of the four sides. TAIL: (margin without it, with it,
    how wide, how far it reaches out of the card, the line's width)."""
    TAIL = (6, 12, 14, 10, 2.0)
    SIDES = 34                  # what is left and right of the text
    moved_by_hand = False
    _tail_from, _tail_at = "above", None

    def fit(self, text: str) -> Tuple[int, int]:
        """Takes the size for the next text; call it before the bubble goes to its place. Her last words go first:
        while they are there, a smaller bubble is refused and stays too high (Qt says "Unable to set geometry")."""
        self.type_timer.stop()
        self.label.setText("")
        w, h = self.calculate_size(text)
        self.label.setFixedWidth(w - self.SIDES)
        self.setFixedSize(w, h)
        return w, h

    def set_tail(self, side: str, at: int):
        """side: where the bubble is, seen from her; the tail is on the other side."""
        if (side, at) == (self._tail_from, self._tail_at):
            return
        if side != self._tail_from:
            pad, room = self.TAIL[:2]
            half, rest = (pad + room) // 2, 2 * pad - room       # the bubble's size stays the same
            self.layout().setContentsMargins(*{"above": (pad, pad, pad, room), "below": (pad, room, pad, pad),
                                               "left": (rest, half, room, pad + room - half), "right": (room, half, rest, pad + room - half)}[side])
        self._tail_from, self._tail_at = side, at
        self.update()

    def paintEvent(self, event):
        _, _, wide, reach, line = self.TAIL
        card, side = self.card.geometry(), self._tail_from
        upright = side in ("above", "below")
        length = self.width() if upright else self.height()
        at = length - CORNER if self._tail_at is None else self._tail_at
        start = at - round(wide * at / max(1, length))           # it leans towards the middle of the bubble
        edge, out = {"above": (card.bottom(), 1), "below": (card.top(), -1), "left": (card.right(), 1), "right": (card.left(), -1)}[side]

        def p(along, off):
            return QPoint(along, edge + out * off) if upright else QPoint(edge + out * off, along)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(QBrush(QColor("#ffffff")))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(QPolygon([p(start, -2), p(start + wide, -2), p(at, reach)]))
        painter.setPen(QPen(QColor("#2d2645"), line, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.drawLine(p(start, -1), p(at, reach))
        painter.drawLine(p(at, reach), p(start + wide, -1))
