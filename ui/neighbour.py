"""Desktop pets of other programs beside her (perception/other_pets.py finds them, brain/neighbour.py has the rules).

`NeighbourKeeper` belongs to the controller. The other pet is only looked at, never touched. `NeighbourCard` is its
card in the settings, 外观 →「别家的桌宠」."""
from __future__ import annotations

import sys
import threading
import time

from PyQt6.QtCore import QObject, QPoint, QRect, QTimer

from brain.activity_log import last_input_idle_seconds
from brain.neighbour import Neighbour
from brain.pet_chat import Seen
from lang import tr
from perception import other_pets
from ui import companion, screens
from ui.settings_kit import Card, Combo, Switch

BODY = 0.36                     # of her own window's width is her body
NOBODY = 300.0                  # s without input: nobody is there to see it


def on_desktop(box, scrs):
    """A window's box (physical px) as a QRect in Qt's coordinates."""
    s = screens.nearest(scrs, 0, 0) if len(scrs) == 1 else None
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    s = s or next((s for s in scrs if s.box[0] <= x < s.box[2] and s.box[1] <= y < s.box[3]), None)
    if s is None:
        return None
    (l, t), (r, b) = s.logical(box[0], box[1]), s.logical(box[2], box[3])
    return QRect(round(l), round(t), round(r - l), round(b - t))


def body_in(window: QRect) -> QRect:
    """Where the pet itself is in its window: in the middle, down to the lower edge; the sides are often empty."""
    wide = round(min(window.width(), 0.8 * window.height()))
    return QRect(window.center().x() - wide // 2, window.y(), wide, window.height())


class NeighbourKeeper(QObject):
    ALONE_MS, TOGETHER_MS = 3000, 1000

    def __init__(self, controller):
        super().__init__(controller)
        self.c, self.cfg = controller, controller.config_mgr
        self.rules = Neighbour(disturbs=self._in_the_way)
        self.found = self.body = self._main = None
        self._at, self._name = {}, (0, "")
        self._spot, self._looker = None, None   # where it is in a window as large as the screen, and who looks
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        controller.settings_win.settings_applied.connect(self._settings)
        self._settings()

    def _settings(self):
        other_pets.chosen = str(self.cfg.get("neighbour_program", "") or "").lower()
        if sys.platform == "win32" and self.cfg.get("neighbour_enabled", True):
            self.timer.start(self.ALONE_MS)
        else:
            self.close()

    def close(self):
        self.timer.stop()
        self.found = self.body = None

    def tick(self):
        try:
            self._look_round()
        except Exception as e:                  # (one escaping a Qt slot would end the whole app)
            self.body = None
            self.c.logger.error(f"看别家桌宠时出错: {type(e).__name__}: {e}")

    def _look_round(self):
        main = self.c.pet
        if main is None:
            return
        if self._main is not main:              # her bubble and her ways keep clear of it, also without a word
            self._main, main.neighbours = main, lambda: [self.body] if self.body is not None else []
        was, self.found = self.found, other_pets.find(self.found.hwnd if self.found else 0)
        if bool(was) != bool(self.found):
            self.timer.setInterval(self.TOGETHER_MS if self.found else self.ALONE_MS)
        scrs = screens.now()
        if self.found and self.found.overlay:
            self.body = on_desktop(self._spot, scrs) if self._spot else None
            self._look_into(self.found)
        else:
            window, self._spot = on_desktop(self.found.box, scrs) if self.found else None, None
            self.body = body_in(window) if window is not None else None
        if not main.isVisible():
            return
        me, other = self._me(main, scrs), self._other(scrs)
        walk, fly = self.cfg.move_modes()
        can_go = hasattr(main, "beside") and (fly if main._aloft() else walk or fly)
        if self.found and self.found.pid != self._name[0]:      # (some change their title all the time)
            self._name = self.found.pid, other_pets.name_of(self.found)
        for what, *more in self.rules.step(self._name[1] if self.found else "", me, other, self._quiet(main), can_go):
            self._do(main, what, *more)

    # ---- where both are ----
    def _look_into(self, window):
        """Aside from this thread: the other program may take its time."""
        if self._looker is not None and self._looker.is_alive():
            return

        def look():
            try:
                self._spot = other_pets.body_box(window)
            except Exception as e:
                self._spot = None
                self.c.logger.error(f"看不出别家桌宠站在哪: {type(e).__name__}: {e}")
        self._looker = threading.Thread(target=look, name="neighbour-look", daemon=True)
        self._looker.start()

    def _moved(self, who, place) -> bool:
        before, self._at[who] = self._at.get(who, place), place
        return before != place

    def _me(self, main, scrs) -> Seen:
        moved, x = self._moved("me", (main.x(), main.y())), main.x() + main.width() / 2
        here = screens.nearest(scrs, x, main.y() + main.height() / 2).key
        if not hasattr(main, "_sit_state"):     # the still picture
            return Seen(here, x, main.y() + main.height(), 0.7 * main.width(), not moved, not moved)
        still = not (moved or main.is_dragging or main._is_sleeping_anim or main._is_peeking or main._carry_state
                     or main._nav_state or main._air == "fall")
        return Seen(here, x, main.y() + main._soles(), BODY * main.width(), still,
                    still and main._sit_state is None and main._air is None and main.current_action_key == "idle")

    def _other(self, scrs):
        b = self.body
        if b is None:
            return None
        still = not self._moved("other", (b.x(), b.y()))
        return Seen(screens.nearest(scrs, b.center().x(), b.center().y()).key, b.center().x(), b.y() + b.height(), b.width(), still, still)

    # ---- when she leaves it alone ----
    def _quiet(self, main) -> bool:
        c = self.c
        live, face, second = getattr(c, "live", None), getattr(main, "face_capture", None), getattr(c, "second_pet", None)
        rules = getattr(second, "rules", None)
        return bool(c._is_sleeping or not c.auto_mode or c._is_analyzing or c._voice_recording or c._voice_transcribing
                    or getattr(c, "_game_hwnd", 0) or live and live.running or face and face.on or companion.keeps_quiet(c)
                    or not self.cfg.get("enable_bubble", True) or main.bubble.isVisible() or main.interaction_dialog.isVisible()
                    or c.click_consent.pending() or c.speaker.is_playing() or rules is not None and rules.talking)

    def _in_the_way(self) -> bool:
        idle = last_input_idle_seconds()
        if idle is not None and idle > NOBODY:
            return True
        scrs, main = screens.now(), self.c.pet
        here = screens.nearest(scrs, main.x() + main.width() / 2, main.y() + main.height() / 2)
        return here.key in screens.full_screen_keys(scrs)

    # ---- what the rules decide ----
    def _do(self, main, what, *more):
        if what == "say":
            emotion, words, gesture = more
            self.c.critique_ready.emit(f"[{emotion}] {words}")
            if gesture and hasattr(main, "trigger_gesture"):
                QTimer.singleShot(0, lambda: main.trigger_gesture(gesture))     # (after the face that goes with the line)
        elif what == "look":
            self._look_at(main)
        elif self.body is not None:             # "go", "aside"
            x = main.beside(self.body)
            if x is not None:
                main.move_to_focus(x, main.y() if main._aloft() else main._ground_y())

    def _look_at(self, main, seconds: float = 6.0):
        if self.body is None or not hasattr(main, "_intent_look"):
            return
        head = QPoint(self.body.center().x(), self.body.y() + self.body.height() // 4)
        main._intent_look = head, time.perf_counter() + seconds
        main._wander_pause_ticks = max(main._wander_pause_ticks, int(60 * seconds))
        if main._sit_state is None and not main._nav_state:
            main._facing_left = head.x() < main.x() + main.width() / 2


class NeighbourCard(Card):
    def __init__(self):
        super().__init__("别家的桌宠")
        self.chk_on = Switch()
        self.chk_on.toggled.connect(self._fit)
        self.row("和它们打招呼", self.chk_on, hint="桌面上有别的软件的桌宠时，她会打招呼、走过去说说话，站到一起了会让开。只有她这边在动，对方不会回应；不用 AI。")
        self.combo_program = Combo()
        self.row_program = self.row("哪一个是桌宠", self.combo_program, hint="认不出来时，先把那只桌宠打开，再到这里选它。")
        self._fit()

    def _fit(self, *_):
        self.row_program.setVisible(self.chk_on.isChecked())

    def load(self, cfg):
        self.chk_on.setChecked(bool(cfg.get("neighbour_enabled", True)))
        self._fill(str(cfg.get("neighbour_program", "") or "").lower())
        self._fit()

    def _fill(self, pick: str):
        try:
            there = other_pets.programs()
        except Exception as e:
            print(f"[neighbour] cannot list the windows: {e}")
            there = []
        if pick and pick not in dict(there):
            there.append((pick, tr("{pick}（没开着）", pick=pick)))
        self.combo_program.clear()
        for program, title in [("", tr("自动认")), *there]:
            self.combo_program.addItem(title, program)
        self.combo_program.setCurrentIndex(max(0, self.combo_program.findData(pick)))

    def showEvent(self, e):
        super().showEvent(e)
        self._fill(self.combo_program.currentData() or "")      # what has been opened meanwhile

    def values(self) -> dict:
        return {"neighbour_enabled": self.chk_on.isChecked(), "neighbour_program": self.combo_program.currentData() or ""}
