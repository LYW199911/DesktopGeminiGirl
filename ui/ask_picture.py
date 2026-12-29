"""「定住画面问她」: a shortcut holds the screen still. In full screen she comes to it and is asked about all of it or a piece;
on the desktop a piece is framed first and she stays where she is. Then the user is back at once where they were. She answers in words; what she has marked on the picture is there to be looked at afterwards.
When the user wants the picture changed she says so and goes to work on it; meanwhile the user does what they like.

Nothing is taken or sent but on the user's own key. One picture is kept, the last one, only in memory and for KEEP_MINUTES."""
from __future__ import annotations

import re
import threading
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import QObject, QRect, QTimer, pyqtSignal

from brain import picture_edit, picture_talk
from brain.agy_session import NotWanted
from brain.emotions import split_emotion
from brain.user_profile import without_secrets
from lang import tr
from perception import front_window, private_view
from ui import click_through, snip
from ui.live_watch import live_of
from ui.picture_window import PictureWindow

KEEP_MINUTES = 60               # longer than a round of most games
WAIT_FOR_GAME = 180             # seconds a still picture is kept for the user to come out of an exclusive game
STEP_ASIDE = 2.5                # seconds the game has for getting out of the way, and for coming back
SEE, AGAIN = "看图", "再问一次"
_SEE = re.compile(r"(?:我)?(?:看|打开|给我看)(?:一下|一看|看)?(?:你|她)?(?:刚才|刚刚)?(?:标|画|改|修)?(?:好|出来)?的?图[吧呀啊喵~。！! ]*")


class Talk:
    """What was said about one picture, and what she has made of it."""

    def __init__(self, shot: snip.Shot):
        self.shot = shot
        self.turns: List[picture_talk.Turn] = []
        self.edited = None                      # the picture as she has changed it, the last time
        self.on_edited = False                  # that is the one being looked at, and asked about
        self._marks = {}                        # on_edited → the marks on that picture

    @property
    def image(self):
        return self.edited if self.on_edited else self.shot.image

    @property
    def marks(self) -> Tuple[picture_talk.Mark, ...]:
        return self._marks.get(self.on_edited, ())

    @marks.setter
    def marks(self, marks):
        self._marks[self.on_edited] = tuple(marks)


class AskPicture(QObject):
    pressed = pyqtSignal(object)                # a snip.Frame, or why there is none; from the thread of the shortcut
    refused = pyqtSignal(str)                   # the shortcut that could not be had
    _answered = pyqtSignal(int, object)
    _painted = pyqtSignal(int, object)          # the changed picture, or picture_edit.Trouble

    def __init__(self, controller):
        super().__init__()
        self.c = controller
        self.hold: Optional[snip.Hold] = None
        self.window: Optional[PictureWindow] = None
        self.last: Optional[Talk] = None        # the picture kept for looking at
        self._failed = None                     # (Talk, question) that got no answer
        self._talk: Optional[Talk] = None       # what she is thinking about, for the request
        self._seq = 0
        self._question = ""
        self._about_edited = False              # it is about the picture as she has changed it
        self._painting: Optional[Talk] = None   # whose picture she is changing, _paint_no: the how manieth
        self._paint_no = 0
        self._painter: Optional[threading.Thread] = None
        self._late = False                      # she had no way of giving her last answer
        self._listening = None                  # the window that the words now being recorded are for
        self._frame: Optional[snip.Frame] = None        # waits for a game to step aside
        self._until = 0.0
        self._asked_aside = False
        self._back = (0, False)                 # the window to return to, and whether it filled the screen
        self._returning = False
        self._brought = False                   # she was fetched from behind a game
        self._was_at = None                     # where she stood on another screen
        self.pressed.connect(self._on_key)
        self.refused.connect(self._no_key)
        self._answered.connect(self._on_answer)
        self._painted.connect(self._on_painted)
        self._game = QTimer(self)
        self._game.timeout.connect(self._wait_for_game)
        self._forget = QTimer(self)
        self._forget.setSingleShot(True)
        self._forget.timeout.connect(lambda: self._keep(None))
        self._home = QTimer(self)
        self._home.setSingleShot(True)
        self._home.timeout.connect(self._are_we_back)
        self._home_to = (0, False)
        snip.warm_up()

    def _get(self, key, default):
        return self.c.config_mgr.get(key, default) or default

    def _no_key(self, key: str):
        self.c.logger.warning(f"「定住画面问她」的快捷键 {key} 用不了：被别的软件或别的功能占着，或者不能当快捷键。")
        say = f"[curious] 「定住画面问她」的快捷键 {key} 用不了，可能被别的软件占着。到设置的「说话与互动」里换一个喵~"
        QTimer.singleShot(4000, lambda: self.c.critique_ready.emit(say))        # (after her greeting)

    # ---- the still screen ----
    @property
    def busy(self) -> bool:
        """The screen is held, or a game is just going or coming: nobody else decides now whether she steps back."""
        return self.hold is not None or self._returning or self._stepping_aside()

    def _stepping_aside(self) -> bool:
        """The picture is there and the game is just making way for it: another key press must not take its place."""
        return self._frame is not None and self._asked_aside

    def key(self):
        """The shortcut, in its own thread: the picture first, everything else later."""
        if self._stepping_aside():
            return
        if self.hold is not None:
            self.pressed.emit(None)
            return
        start = time.perf_counter()
        try:
            frame = snip.take([str(w) for w in self.c.config_mgr.get("activity_blocklist", []) or []])
            self.c.logger.info(f"按键后 {(time.perf_counter() - start) * 1000:.0f} 毫秒，画面已经定住。")
        except Exception as e:                  # rather no picture than one with a private window in it
            frame = e
        self.pressed.emit(frame)

    def from_menu(self):
        QTimer.singleShot(250, self.key)        # the menu is gone by then

    def _on_key(self, frame):
        if self.hold is not None:               # pressed again: never mind
            self._release()
            return
        if self._stepping_aside():              # (a picture taken before the first one had arrived here)
            return
        self._game.stop()
        self._home.stop()
        self._returning = False
        self._frame, self._asked_aside = None, False
        if not isinstance(frame, snip.Frame):
            if frame is not None:
                self.c.logger.error(f"定住画面失败: {frame}")
                self._tell("[shocked] 画面没截下来，再按一次试试喵？")
            return
        if frame.dark():                        # nothing to ask about, and the game is left alone
            self._tell("[curious] 截出来是黑的。如果这是独占全屏的游戏，把显示模式改成「无边框窗口」就行了喵~")
            return
        self._frame = frame
        self._back = (frame.front, frame.full)
        if frame.exclusive:                     # no window shows over it: it goes down to the taskbar until the question is asked
            self._asked_aside = True
            self._until = time.monotonic() + STEP_ASIDE
            front_window.put_aside(frame.front)
            self._game.start(100)
        else:
            self._show()

    def _wait_for_game(self):
        if not front_window.exclusive_game():
            self._game.stop()
            self._show()
        elif time.monotonic() > self._until:
            if self._asked_aside:               # it will not go by itself; not asked twice
                self._asked_aside = False
                self._until = time.monotonic() + WAIT_FOR_GAME
                self._game.start(500)
                self._tell("[curious] 画面定住了，可是游戏没让开。你切出来就能问；把显示模式改成「无边框窗口」就不用切了喵~")
            else:
                self._frame = None
                self._game.stop()

    def _show(self):
        c, frame = self.c, self._frame
        self._frame, self._asked_aside = None, False
        if self.window is not None:             # an answer on its way comes all the same, in her bubble
            self._close_window()
        c.make_way_for_user()
        h = self.hold = snip.Hold(frame, self._get("voice_hotkey", "Ctrl+F1"), self.last is not None,
                                  "上一张还在看。现在再问，就不等它了" if self.asking() else
                                  "上一张还在改。现在再问，就不改它了" if self._painting else "")
        h.row.b_speak.setVisible(not live_of(c))        # (during 陪看 the voice belongs to that)
        h.asked.connect(self._ask_held)
        h.speak.connect(self._speak)
        h.see_last.connect(self._see_last)
        h.given_up.connect(lambda elsewhere: self._release(back=not elsewhere))
        if h.whole:
            h.came_up = self._put_her_in_front
            self._fetch_her(h.screen_)
        else:
            self._leave_her()
        h.open()
        if h.whole:
            self._put_her_in_front()
            h.stands_at(self._where_she_is(h))
        c.engine.expect_reply()

    def _release(self, back: bool = True):
        """The real screen again. back: and what was in front of it."""
        h, self.hold = self.hold, None
        if h is None:
            return
        if self._listening is h and self.c._voice_recording:
            self.c._cleanup_voice_input()
        if back:
            self._go_back()                     # (while the front is still ours to give away)
        self._back = (0, False)
        h.shut_down()
        self._let_her_go()

    def _go_back(self):
        (front, full), self._back = self._back, (0, False)
        if not front or front_window.gone(front):
            return
        front_window.bring_back(front)
        self._returning = full
        self._home_to = (front, full)
        self._home.start(int(STEP_ASIDE * 1000))

    def _are_we_back(self):
        front, full = self._home_to
        self._returning = False
        if not full or self.hold is not None or self.window is not None or front_window.gone(front) or front_window.current() == front:
            return
        self.c.logger.info("没能切回刚才的全屏窗口。")
        self._tell("[helpless] 没能帮你切回去，点一下任务栏里的窗口就行喵~")

    # ---- she herself on it ----
    def _fetch_her(self, screen):
        """In front of the still screen, wherever she was; not when the user has hidden her or she is asleep."""
        c, pet = self.c, self.c.pet
        self._brought, self._was_at = False, None
        if c._is_sleeping or not c.config_mgr.get("enable_pet_sprite", True):
            return
        if c._game_hwnd:
            self._brought = True
            pet.set_sprite_enabled(True)
        elif not pet.isVisible():
            return
        g = screen.availableGeometry()
        if self._brought or not screen.geometry().contains(pet.geometry().center()):
            self._was_at = pet.pos()
            if not self._brought:               # (she gets up from where she sits, and stands there again afterwards)
                pet.set_sprite_enabled(False)
                pet.set_sprite_enabled(True)
            pet.move(g.x() + int((g.width() - pet.width()) * 0.3), g.bottom() - pet.height() + 1)      # (games have their maps in the corners)
        pet.bubble.hide()
        self._hold_her()
        click_through.apply(pet, True)          # a frame may begin where she stands

    def _leave_her(self):
        """She stays where she is, under the still picture, and is there again when it goes."""
        self._brought, self._was_at = False, None
        if self.c.pet.isVisible():
            self._hold_her()

    def _hold_her(self):
        pet = self.c.pet
        self._was_locked = bool(getattr(pet, "_move_locked", False))
        if hasattr(pet, "set_move_locked"):
            pet.set_move_locked(True)

    def _on_it(self) -> bool:
        pet = self.c.pet
        return bool(pet.isVisible() and not self.c._is_sleeping)

    def _put_her_in_front(self):
        if self.hold is not None and self._on_it():
            self.c.pet.raise_()

    def _where_she_is(self, hold) -> QRect:
        if not self._on_it():
            return QRect()
        body = self.c.pet._bubble_anchor()[1]
        return body if hold.geometry().intersects(body) else QRect()

    def _let_her_go(self):
        c, pet = self.c, self.c.pet
        if not hasattr(self, "_was_locked"):
            return
        if hasattr(pet, "set_move_locked"):
            pet.set_move_locked(self._was_locked)
        del self._was_locked
        click_through.apply(pet, c._click_through)
        if self._was_at is not None:
            if not c._game_hwnd:
                pet.set_sprite_enabled(False)
            pet.move(self._was_at)
            if not c._game_hwnd:
                pet.set_sprite_enabled(True)
        if self._brought and c._game_hwnd:
            pet.set_sprite_enabled(False)       # behind the game again, as she was
        self._brought, self._was_at = False, None

    # ---- the picture that is kept ----
    def _keep(self, talk: Optional[Talk]):
        self.last = talk
        if talk is None:
            self._failed = None
            self._forget.stop()
        else:
            self._forget.start(KEEP_MINUTES * 60000)
        self.name_entry()

    def name_entry(self):
        self.c.tray.act_seen.setText(self.seen() or tr("看她标的图"))
        self.c.tray.act_seen.setVisible(self.last is not None)

    def seen(self) -> str:
        """The menus' entry for the picture that is kept, "" when there is none."""
        return "" if self.last is None else tr("看她改的图") if self.last.edited else tr("看她标的图")

    def takes_reply(self, text: str) -> bool:
        """「看图」 and 「再问一次」 on her bubble, or said to her."""
        text = (text or "").strip()
        if self.last is not None and _SEE.fullmatch(text):
            self.show_last()
            return True
        if self._failed is not None and text == AGAIN:
            (talk, question), self._failed = self._failed, None
            self.ask(question, talk)
            return True
        return False

    def _see_last(self):
        """From the still screen: the game waits until the window is closed."""
        back = self._back
        self._release(back=False)
        self.show_last()
        self._back = back

    def show_last(self, in_front: bool = True):
        if self.last is None:
            return
        if self.window is not None and self.window.talk is self.last:
            self.window.open()
            return
        self._close_window()
        w = self.window = PictureWindow(self.last, self._get("pet_name", "哈Gemi"), self._get("voice_hotkey", "Ctrl+F1"),
                                        lambda: self.asking() or self._painting is not None)
        w.asked.connect(lambda question: self.ask(question, w.talk))
        w.speak.connect(self._speak)
        w.closed.connect(self._window_closed)
        if w.talk.shot.private:                 # the user showed it to her this once; no later picture is to have it
            private_view.keep_out(int(w.winId()))
        if self.asking() and self._talk is w.talk:
            w.looking(self._question)
        elif self._painting is w.talk:
            w.looking(self._question, "改图")
        w.open(in_front)

    def _window_closed(self):
        if self.window is not None and self.asking() and self._talk is self.window.talk:
            self.c._stop_thinking()             # the answer was for this window
        if self.window is not None and self._painting is self.window.talk:
            self._stop_painting()
        if self._back[0]:
            self._go_back()
        self._close_window()

    def _close_window(self):
        w, self.window = self.window, None
        if w is None:
            return
        if self._listening is w and self.c._voice_recording:
            self.c._cleanup_voice_input()
        private_view.keep_out(int(w.winId()), False)
        w.hide()
        w.deleteLater()

    def stop(self):
        """The program ends."""
        self._game.stop()
        self._home.stop()
        self._frame, self._back = None, (0, False)
        self._release(back=False)
        self._close_window()
        self._forget.stop()
        self._stop_painting()
        if self._painter is not None and self.c.engine.provider == "antigravity":
            # agy's files go with it (the program ends without waiting for threads)
            self._painter.join(4)
        self.last = self._failed = self._talk = None

    # ---- asking ----
    def asking(self) -> bool:
        """Whether what she is thinking about is a picture."""
        return bool(self._seq) and self.c._is_analyzing and self.c._analyze_seq == self._seq

    def _ask_held(self, question: str):
        if self.hold is not None:
            talk = Talk(self.hold.shot())
            self._release()
            self.ask(question, talk)

    def also(self, question: str):
        """Something else the user says while she is looking at a picture: she answers both, with the picture."""
        self.ask(question, self._talk)

    def ask(self, question: str, talk: Talk):
        c = self.c
        c.make_way_for_user()
        if self._listening is not None and c._voice_recording:      # typed after all
            c._cleanup_voice_input()
            if self.window is not None:
                self.window.recording(False)
        # What she has not answered yet she answers as well, unless it was about another picture or the user's code
        other = self.asking() and self._talk is not talk or c._reviewing == c._analyze_seq
        before = c._unanswered if c._is_analyzing and not other else ""
        question = "\n".join(p for p in (before, question) if p and p != picture_talk.NOTHING_ASKED)
        self._stop_painting()
        self._question, self._talk, self._failed = question, talk, None
        c._stop_thinking()
        c._is_analyzing, c._unanswered = True, question or picture_talk.NOTHING_ASKED
        c._analyze_seq += 1
        seq = self._seq = c._analyze_seq
        c._analyze_watchdog.start((max(c.engine.timeout, 60) + 15) * 1000)
        c._set_pet_thinking(True)
        c._last_ai_at = time.time()
        c.rate_limiter.user_engaged()
        c._opened_turn += 1                     # this answer opens and clicks nothing
        c._intent_region = c._click_shot = c._desktop_shot = c._system_for = None
        image, turns, whole, edited = talk.image, list(talk.turns), talk.shot.whole, talk.on_edited
        self._about_edited = edited
        c.logger.info(f"主人定住画面问她（{'她改过的图' if edited else '整屏' if whole else '框了一块'}，{image.width} × {image.height}）："
                      + (f"\"{without_secrets(question)}\"" if question else "（没说话）"))
        if self.window is not None and self.window.talk is talk:
            self.window.looking(question)

        def worker():
            try:
                picture, size = picture_talk.fit(image, whole)
                answer = c.engine.ask_about_picture(picture, size, question, turns, whole=whole, edited=edited,
                                                    wanted=lambda: seq == c._analyze_seq)
            except Exception as e:
                c.logger.error(f"看图出错: {e}")
                answer = picture_talk.Answer("[shocked] 喵呜，网络开小差了，刚才没看成…", (), True)
            self._answered.emit(seq, answer)
        threading.Thread(target=worker, daemon=True).start()

    def _on_answer(self, seq: int, answer):
        c, talk = self.c, self._talk
        if seq != c._analyze_seq or talk is None:
            return                              # the window was closed, or something newer has been said
        c._is_analyzing = False
        c._analyze_watchdog.stop()
        c._set_pet_thinking(False)
        words = split_emotion(answer.text)[1]
        w = self.window if self.window is not None and self.window.talk is talk else None
        if answer.failed:
            if w is not None:
                w.stopped(words)
                self._tell(answer.text)
            else:
                if self.last is not talk:
                    self._keep(None)            # one picture, the newest
                self._failed = (talk, self._question)
                self._forget.start(KEEP_MINUTES * 60000)
                self._tell(answer.text, "", AGAIN)
            return
        talk.turns.append(picture_talk.Turn(self._question, words, answer.marks, answer.edit))
        if answer.edit:
            self._paint(talk, answer.edit, talk.edited if self._about_edited else talk.shot.image)
            self._tell(answer.text)
            return
        if answer.marks:
            talk.on_edited = self._about_edited         # (the user may have looked at the other one meanwhile)
            talk.marks = answer.marks
            c.logger.info(f"她在图上标了 {len(answer.marks)} 处。")
            self._keep(talk)
        if w is not None:
            w.answer(words, answer.marks)
            self._tell(answer.text or "看图上的标记喵~")
        elif not self._tell(answer.text or "[happy] 标在图上了喵~", self._reminder() if answer.marks else "", SEE if answer.marks else ""):
            self._keep(talk)                    # neither seen nor heard: at least there to be read
            self._late = True
            if not c._game_hwnd:
                self.tell_late()
        if talk is not self.last:
            self._talk = None

    # ---- changing the picture ----
    def _paint(self, talk: Talk, wish: str, image):
        c = self.c
        self._keep(talk)
        self._painting = talk
        self._paint_no += 1
        no = self._paint_no
        c.logger.info(f"她去改图了：{without_secrets(wish)}")
        if self.window is not None and self.window.talk is talk:
            self.window.looking(self._question, "改图")

        def worker():
            try:
                made = c.engine.edit_picture(image, wish, wanted=lambda: no == self._paint_no)
            except NotWanted:
                return
            except picture_edit.Trouble as e:
                c.logger.error(f"图没改成：{e}")
                made = e
            except Exception as e:
                c.logger.error(f"改图出错: {type(e).__name__}: {e}")
                made = picture_edit.Trouble(picture_edit.BROKEN)
            self._painted.emit(no, made)
        self._painter = threading.Thread(target=worker, daemon=True)
        self._painter.start()

    def _stop_painting(self):
        """What she is making is not wanted any more."""
        talk, self._painting = self._painting, None
        self._paint_no += 1
        if talk is not None:
            self.c.logger.info("改到一半的图不要了。")
            self._came(talk, "没改完，主人就不等了")

    @staticmethod
    def _came(talk: Talk, how: str):
        talk.turns[-1] = talk.turns[-1]._replace(came=how)

    def _on_painted(self, no: int, made):
        if no != self._paint_no or self._painting is None:
            return
        talk, w = self._painting, self.window
        w = w if w is not None and w.talk is talk else None
        if w is None and self.c._is_analyzing:  # she is just about to say something else
            QTimer.singleShot(1000, lambda: self._on_painted(no, made))
            return
        self._painting = None
        self._talk = None
        if isinstance(made, picture_edit.Trouble):
            self._came(talk, "没改成")
            if w is not None:
                w.stopped(split_emotion(made.say)[1])
                self._tell(made.say)
            else:
                self._failed = (talk, self._question)
                self._tell(made.say, "", AGAIN)
            return
        self._came(talk, "已经改好了")
        talk.edited, talk.on_edited, talk.marks = made, True, ()
        self._keep(talk)
        if w is not None:
            w.edited()
            self._tell("[happy] 改好了喵，看看行不行~")
        elif not self._tell("[happy] 图改好了喵~", self._reminder(""), SEE):
            self._late = True
            if not self.c._game_hwnd:
                self.tell_late()

    def tell_late(self):
        """Back from the game: an answer that the user can neither have seen nor heard there."""
        late, self._late = self._late, False
        if late and self.last is not None:
            self.show_last(in_front=False)

    def _reminder(self, done: str = "图上标好了，") -> str:
        if self.c.pet.isVisible() and not self.c._game_hwnd:
            return f"{done}右键我就能看。"
        key = self.c.config_mgr.get("picture_hotkey", "")
        return f"{done}再按 {key} 就能看。" if key else f"{done}回到桌面右键我就能看。"

    def _tell(self, text: str, reminder: str = "", button: str = "") -> bool:
        """Bubble and voice as ever; where she is not to be seen she stays unseen, and asleep she is quiet. False: the user
        can neither have seen nor heard it. reminder: from the program, so it goes no further than the bubble and the voice."""
        c = self.c
        if c._is_sleeping:
            return False
        aloud = bool(c.speaker.enabled) and not (live_of(c) or c._voice_recording or c._voice_transcribing)
        seen = c.pet.isVisible() and bool(c.config_mgr.get("enable_bubble", True))
        if c.pet.isVisible():
            c._on_critique_ready(text, (button,) if button else (), reminder)
        else:
            words = split_emotion(text)[1]
            c.logger.critique(words)
            if aloud:
                c.speaker.speak_async(words)
        if reminder and aloud:
            c.speaker.speak_async(reminder)
        return seen or aloud

    # ---- by voice (perception/voice_controller.py) ----
    def _speak(self):
        self.c._toggle_voice_input()

    def takes_voice(self) -> bool:
        """At the start of a recording: are the words for the picture? On the still screen, or with its window in front.
        Nothing framed yet where that is needed: the user simply wants to talk to her, so the still screen goes."""
        if self.hold is not None and not self.hold.ready():
            self._release()
        w = self.window
        self._listening = self.hold or (w if w is not None and w.isVisible() and w.isActiveWindow() else None)
        return self._listening is not None

    def voice_status(self, message: str) -> bool:
        """Shown here instead of in her bubble? For the words that are for the picture."""
        here = self._listening
        if here is None:
            return False
        if here is self.hold or here is self.window:        # (else it has been closed meanwhile)
            here.status(message)
            here.recording(self.c._voice_recording)
        return True

    def heard(self, text: str) -> bool:
        """The words that were for the picture: they are asked at once, like everything the user says to her."""
        here, self._listening = self._listening, None
        if here is None:
            return False
        if here is self.hold:
            self._ask_held(text)
        elif here is self.window:
            here.recording(False)
            self.ask(text, here.talk)
        return True
