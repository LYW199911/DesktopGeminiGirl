"""Her company, worked out here without an AI: the reminders (brain/reminders.py), the timers the user asks for
(brain/timers.py), focus sessions (brain/focus.py), the weekly summary (brain/weekly.py), and whether a coding
assistant is at work (perception/agent_watch.py) or music is playing (perception/music_beat.py). They get their
view of the desktop from this object, and it lets her say what they decide.

The controller owns one. Its methods are reached through the functions at the end, which do nothing
for a controller without one (tests).
"""
from __future__ import annotations

import sys
import time

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtGui import QAction

import app_paths
from brain import relationship, timers, weekly
from brain.activity_log import ActivityLog, last_input_idle_seconds
from brain.focus import PRESETS, Focus
from brain.reminders import BUTTONS, TITLES, Moment, Reminders, first_time, in_quiet_hours, reading, span
from lang import tr
from perception.agent_watch import DONE, AgentWatch
from perception.fullscreen import is_fullscreen
from perception.window_tracker import get_foreground_window_info
from .self_orders import SelfOrders


class Companion(QObject):
    TICK_MS = 5000
    NOBODY = 120.0              # s without input: maybe not looking (except at a film)
    AFTER_HER_WORDS = 20.0      # s her last line is left alone
    BUTTONS_MS = 30000
    LOOK, NO_LOOK = "看看", "不用了"
    HEARD, AGAIN = "知道了", f"过{timers.SNOOZE}分钟再叫我"
    CANCEL_ALL = "全部取消"
    RING_LATE = 60.0            # s a timer waits at most for her to finish what she is saying
    WORTH_TELLING = 60.0        # s a coding assistant has worked before its end is news
    WORTH_ASKING = 10.0         # the same if it ends with a question
    NEWS_KEEPS = 600.0
    SETTLED = 120.0             # s after the start before she offers her new look

    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.get = owner.config_mgr.get
        self.reminders = Reminders(self.get)
        self.focus = Focus(self.reminders.lines)
        self.herself = SelfOrders(self)         # 「安静一会儿」, 「去睡觉」
        self._asked = ("", 0.0, None)           # her line with buttons, when, and whose question it is
        self._weekly = None                     # the window, once it was opened
        self._book = None                       # timers.Book, read when first needed
        self._unheard = None                    # (what a timer was for, when it rang): nobody was there
        self.agents = AgentWatch()
        self._agent_news = None                 # (her line, when it happened)
        self._works_along = False               # she sits at her laptop because an assistant is at work
        self.music = None                       # MusicEar, once it is wanted
        self._since = time.time()
        self._week_checked = ""                 # the Monday whose last week is not worth announcing
        page = getattr(getattr(owner, "settings_win", None), "page_companion", None)
        if page is not None:
            page.open_weekly = self.open_weekly
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(self.TICK_MS)

    # ------------------------------------------------------------------ the desktop
    def _occupied(self) -> bool:
        """She is busy, gone, or in the middle of something with the user."""
        o, pet = self.owner, self.owner.pet
        live = getattr(o, "live", None)         # 陪看: she is talking with the user, about something else
        return bool(live and live.running or o._game_hwnd or o._is_sleeping or o._is_analyzing or o._voice_recording or o._voice_transcribing or o._code_dialog
                    or o.click_consent.pending() or o.speaker.is_playing()
                    or time.time() - o._last_line[1] < self.AFTER_HER_WORDS
                    or pet is None or (self.get("enable_pet_sprite", True) and not pet.isVisible())
                    or pet.interaction_dialog.isVisible())

    def tick(self):
        try:
            self._listen_for_music()
            if self._ring(time.time()):
                return
            self._look_round()
        except Exception as e:                  # (one escaping a Qt slot would end the whole app)
            self.owner.logger.error(f"陪伴功能出错: {e}")

    def _look_round(self):
        info, idle, now = get_foreground_window_info(), last_input_idle_seconds(), time.time()
        scene = "general" if info.get("is_self") else info.get("scene", "general")
        away = idle is not None and idle >= self.NOBODY and scene != "video"
        taken = away or not (info.get("title") or info.get("process")) or self._occupied()
        said = self.focus.tick(Moment(now, idle, scene, taken))
        if said:
            self._say_focus(said)
        focusing = self.focus.phase == "focus"
        self._watch_agents(now, focusing, info)
        if focusing:
            self._work_along()
        busy = bool(taken or said or focusing or scene == "game" or is_fullscreen(info))
        line = self.reminders.tick(Moment(now, idle, scene, busy))
        if line:
            self.owner.logger.info(f"到点提醒：{TITLES[self.reminders.asked[0]]}")
            if not self.get("remind_intro_shown", False):
                self.owner.config_mgr.save({"remind_intro_shown": True})
                line = first_time(line)
            self.say(line, BUTTONS, self._answer_reminder)
        elif self._agent_news and not (taken or said or scene == "game" or is_fullscreen(info)):
            (line, _at, more), self._agent_news = self._agent_news, None
            self.say(line, more=more)
        elif not (busy or self.herself.quiet()) and self.reminders.may_speak(now):
            if not (self._offer_new_look(now) or self._explain_swaying()):
                self._announce_week(now)

    # ------------------------------------------------------------------ her words
    def say(self, line: str, buttons=(), answer=None, more: str = ""):
        """answer: takes the user's reply and says something to it, or returns False. more: only shown in the bubble."""
        self.owner._on_critique_ready(relationship.say(line, self.get), buttons, **({"more": more} if more else {}))
        self._asked = (self.owner._last_line[0], time.time(), answer) if buttons else ("", 0.0, None)

    def reply(self, text: str) -> bool:
        """The user's answer to a line with buttons; False: it is about something else."""
        if not self._asked[0] or self.owner._last_line[0] != self._asked[0]:
            return False                        # she has said something else since
        return bool(self._asked[2](text))

    def _answer_reminder(self, text: str) -> bool:
        line = self.reminders.answer(text, time.time())
        if line:
            self.owner.logger.info(f"主人回复提醒: \"{text}\"")
            self.say(line)
        return bool(line)

    # ------------------------------------------------------------------ timers
    @property
    def book(self) -> timers.Book:
        if self._book is None:
            self._book = timers.Book(app_paths.TIMERS_FILE)
        return self._book

    def order(self, text: str) -> bool:
        """「20分钟后叫我关火」, 「安静一会儿」 and the like; False: the words are about something else."""
        now = time.time()
        o = timers.read(text, now)
        if o is None:
            return self.herself.takes(text)
        pick = self.reminders.lines.pick
        if o.kind == "set":
            return self._keep(o.timer)
        elif o.kind == "list":
            waiting = [timers.tell(t, now) for t in self.book.timers]
            more = f"，还有 {len(waiting) - 5} 个" if len(waiting) > 5 else ""
            self.say(f"[confident] 本喵记着 {len(waiting)} 个：" + "；".join(waiting[:5]) + more + "。" if waiting else pick("timer_none"))
        elif o.kind == "cancel":
            gone = self.book.cancel(o.which, now)
            if gone:
                self.say(pick("timer_gone", when="；".join(timers.tell(t, now) for t in gone[:3]) + (f" 等 {len(gone)} 个" if len(gone) > 3 else "")))
            elif gone is None and o.which:
                return False                    # maybe about the reminders to drink something
            elif gone is None:
                self.say("[curious] 有好几个呢：" + "；".join(timers.tell(t, now) for t in self.book.timers[:5]) + "。取消哪一个？说「取消开会的提醒」这样就行。",
                         (self.CANCEL_ALL,), self._answer_cancel)
            else:
                self.say(pick("timer_none"))
        elif o.kind == "when":
            self.say(pick("timer_ask_when"), self.SOON, lambda words: self._answer_when(words, o.which))
        else:
            self.say(pick({"past": "timer_past"}.get(o.kind, "timer_odd")))
        return True

    SOON = ("10分钟后", "半小时后", "1小时后")

    def _answer_when(self, text: str, what: str) -> bool:
        """「五分钟后」 to her question when."""
        o = timers.read(text, time.time()) or timers.read(f"{text.strip(' 。.!！~～喵吧')}提醒我", time.time())
        if o is None or o.kind != "set":
            return False
        return self.order(text) if o.timer.what else self._keep(o.timer._replace(what=what))

    def _keep(self, timer: timers.Timer) -> bool:
        now = time.time()
        kept = self.book.add(timer)
        if kept:
            self.owner.logger.info(f"定时提醒：{timers.clock(timer.at, now)}" + ("，每天" if timer.daily else ""))
        self.say(self.reminders.lines.pick("timer_set", when=timers.tell(timer, now)) if kept else self.reminders.lines.pick("timer_full"))
        return True

    def heard_by_ai(self, line: str) -> str:
        """Her answer without the [TIMER] in it, which is set: the AI understood what read() did not."""
        now = time.time()
        line, o, tagged = timers.take_tag(line, now)
        if o and self.book.add(o.timer):
            self.owner.logger.info(f"定时提醒（AI 听懂的）：{timers.clock(o.timer.at, now)}" + ("，每天" if o.timer.daily else ""))
            return f"{line}（记下了：{timers.tell(o.timer, now)}）"
        return f"{line}（这个没记下来，换个说法，比如「5分钟后提醒我喝水」。）" if tagged else line

    def _answer_cancel(self, text: str) -> bool:
        if text.strip(" 。.!！~～喵") not in (self.CANCEL_ALL, "全部", "都取消", "所有"):
            return False
        self.book.cancel("全部", time.time())
        self.say(self.reminders.lines.pick("timer_ok"))
        return True

    def _ring(self, now: float) -> bool:
        """The user has asked for it, so it comes on time: also in a game, in a focus session or while she sleeps."""
        o = self.owner
        idle = last_input_idle_seconds()
        if self._unheard and idle is not None and idle < 10:
            what, at = self._unheard
            self._unheard = None
            if now - at < 4 * 3600:
                self._say_ring(what, f"（{timers.clock(at, now).split(' ')[1]} 就叫过你了，怕你没听到。）")
                return True
        first = self.book.timers[0] if self.book.timers else None
        if first is None or first.at > now:
            return False
        if o._is_sleeping:
            o.set_sleep_mode(False)
            return True
        talking = o._is_analyzing or o._voice_recording or o._voice_transcribing or o.speaker.is_playing()
        if talking and now - first.at < self.RING_LATE:
            return False
        due = self.book.take_due(now)
        late = f"（本来是 {timers.clock(due.at, now)} 的，那会儿本喵不在。）" if now - due.at > 180 else ""
        o.logger.info("定时提醒到点了。")
        if idle is not None and idle >= self.NOBODY:
            self._unheard = (due.what, now)
        self._say_ring(due.what, late)
        return True

    def _say_ring(self, what: str, more: str = ""):
        line = self.reminders.lines.pick("timer_ring", what=what.replace("我", "你")) if what else self.reminders.lines.pick("timer_ring_plain")

        def answer(text: str) -> bool:
            t = text.strip(" 。.!！~～喵")
            if t == self.AGAIN or "再叫" in t or reading(text) == BUTTONS[1]:
                self._unheard = None
                now = time.time()
                again = timers.Timer(now + timers.SNOOZE * 60, what)
                self.book.add(again)
                self.say(self.reminders.lines.pick("timer_set", when=timers.tell(again, now)))
            elif t == self.HEARD or reading(text) == BUTTONS[0]:
                self._unheard = None
                self.say(self.reminders.lines.pick("timer_ok"))
            else:
                return False
            return True
        self.say(line + more, (self.HEARD, self.AGAIN), answer)
        tray = getattr(self.owner, "tray", None)
        if tray is not None and not (self.owner._sprite_on() and self.get("enable_bubble", True)):
            tray.showMessage(str(self.get("pet_name", "哈Gemi")), f"时间到啦：{what}" if what else "时间到啦")

    # ------------------------------------------------------------------ coding assistants
    def _watch_agents(self, now: float, focusing: bool, info: dict):
        if not self.get("agent_watch_enabled", False):
            if self.agents.running:
                self.agents.stop()
                self._agent_news = None
        else:
            self.agents.words = True              # what it is about: in the bubble only
            self.agents.start()
        for n in self.agents.news():
            if n.kind == DONE and n.seconds < (self.WORTH_ASKING if "要你做：" in n.text else self.WORTH_TELLING):
                continue
            if str(info.get("process", "")).lower().startswith(n.who.lower().split()[0]):
                continue                        # the user is looking at it
            self._agent_news = (self.reminders.lines.pick("agent_done" if n.kind == DONE else "agent_ask", who=f" {n.who} ", span=span(n.seconds)), n.at, n.text)
        if self._agent_news and now - self._agent_news[1] > self.NEWS_KEEPS:
            self._agent_news = None
        if self.agents.working():
            o = self.owner
            if not (focusing or o._is_sleeping or o._game_hwnd or o._is_analyzing or not o.pet.isVisible()):
                self._works_along = True
                self._work_along()
        elif self._works_along:
            self._works_along = False
            if not focusing:
                self._get_up()

    # ------------------------------------------------------------------ music
    def _listen_for_music(self):
        pet, live = self.owner.pet, getattr(self.owner, "live", None)
        on = (bool(self.get("music_sway_enabled", False)) and sys.platform == "win32" and hasattr(pet, "_rig")
              and pet.isVisible() and not self.owner._is_sleeping and not (live and live.running))
        if on and self.music is None:
            from perception.music_beat import MusicEar
            self.music = MusicEar()
        if self.music is not None:
            self.music.switch(on)

    def _explain_swaying(self) -> bool:
        """The first time she sways: what she goes by, and where to switch it off."""
        if self.get("music_intro_shown", True) or self.beat() is None:
            return False
        self.owner.config_mgr.save({"music_intro_shown": True})
        self.say(tr("[happy] 听到音乐就想跟着晃喵！只在你电脑上听节拍，不录音也不上传。不喜欢的话，在设置中心「陪伴」里关掉。"))
        return True

    # ------------------------------------------------------------------ the live drawing
    def _offer_new_look(self, now: float) -> bool:
        """Once, to those who came from an older version with the older drawings: whether she should change."""
        if (self.get("new_look_offered", True) or now - self._since < self.SETTLED or not self.get("enable_bubble", True)
                or getattr(self.owner.pet, "idle_style", "") != "classic"):
            return False
        self.owner.config_mgr.save({"new_look_offered": True})
        yes, no = tr("换上"), tr("先不换")

        def answer(text: str) -> bool:
            t = text.strip(" 。.!！~～喵")
            if t == no or "不" in t:
                self.say(tr("[happy] 好，那就还是现在这样。想换的时候，在设置中心「外观」里选「Live2D 实时」喵。"))
            elif t == yes or t in ("换", "好", "好的", "好呀", "可以", "行", "换吧", "嗯"):
                self.owner.config_mgr.save({"dynamic_idle_style": "live2d_rt"})
                self.owner.settings_win.sync_look()
                self.owner.reload_settings()
                self.say(tr("[happy] 换好啦！现在可以给我换色、戴帽子，不喜欢就在设置中心「外观」里换回来喵。"))
            else:
                return False
            return True
        self.say(tr("[excited] 我有新的 Live2D 样子了，动作更多，还能换色和装扮，要换上看看吗？"), (yes, no), answer)
        return True

    def beat(self):
        """The beat of the music just now (music_beat.Beat), or None."""
        return self.music.beat if self.music is not None else None

    def close(self):
        self.timer.stop()
        self.agents.stop()
        if self.music is not None:
            self.music.switch(False)

    def quiet(self) -> bool:
        """No remarks of her own now: she was told so, a focus session, or her question is still on the screen."""
        return self.herself.quiet() or self.focus.phase == "focus" or bool(self._asked[0]) and time.time() - self._asked[1] < self.BUTTONS_MS / 1000

    # ------------------------------------------------------------------ focus sessions
    def start_focus(self, minutes: int):
        live = getattr(self.owner, "live", None)
        if live and live.running:
            live.stop("开始专注", say=False)
        self._say_focus(self.focus.start(minutes, time.time()))

    def choose_focus(self):
        from .focus_dialog import FocusDialog
        d = FocusDialog(self.get("focus_minutes", 25))
        if d.exec():
            self.owner.config_mgr.save({"focus_minutes": d.minutes()})
            self.start_focus(d.minutes())

    def stop_focus(self):
        said = self.focus.stop(time.time())
        self._get_up()
        if said:
            self._say_focus(said)

    def _say_focus(self, said):
        if self.focus.phase == "break":         # the end of a session: she tells the user to get up herself
            self.reminders.had_break()
            self._get_up()
        self.say(said.line, said.buttons, self._answer_focus)

    def _answer_focus(self, text: str) -> bool:
        said = self.focus.answer(text, time.time())
        if said:
            self._say_focus(said)
        return bool(said)

    # ------------------------------------------------------------------ the weekly summary
    def _announce_week(self, now: float):
        log = ActivityLog.instance()
        monday = weekly.notice_due(now, str(self.get("weekly_announced", "") or ""))
        if not monday or monday == self._week_checked or not self.get("weekly_notice", True) or not log.enabled() \
                or in_quiet_hours(now, self.get("remind_quiet_from", "23:00"), self.get("remind_quiet_to", "08:00")):
            return
        try:
            worth = weekly.read(log, now, 1)[0].total >= weekly.ENOUGH
        except Exception as e:
            self.owner.logger.warning(f"读取上周的记录时出错：{e}")
            worth = False
        if not worth:
            self._week_checked = monday         # last week does not change any more
            return
        self.owner.config_mgr.save({"weekly_announced": monday})
        self.reminders.spoke(now)
        self.say(self.reminders.lines.pick("week_notice"), (self.LOOK, self.NO_LOOK), self._answer_week)

    def _answer_week(self, text: str) -> bool:
        text = text.strip(" 。.!！~～喵")
        if text in (self.LOOK, "看", "看一下", "看一眼", "好", "好的", "要"):
            self._asked = ("", 0.0, None)
            self.owner.pet.bubble.hide()
            self.open_weekly(1)
        elif text in (self.NO_LOOK, "不看", "不用", "不要"):
            self.say(self.reminders.lines.pick("week_no"))
        else:
            return False
        return True

    def open_weekly(self, weeks_ago: int = 0):
        from .weekly_dialog import WeeklyDialog
        if self._weekly is None:
            self._weekly = d = WeeklyDialog(self.owner.config_mgr, getattr(self.owner, "engine", None))
            d.settings_wanted.connect(self.owner.show_settings)
            d.recording_changed.connect(lambda: self.owner.settings_win.tab_tags.load())
        self._weekly.open_week(weeks_ago)

    def _work_along(self):
        """She sits on the ground typing (real-time Live2D) or codes standing (WebP); a drawing just stands there."""
        pet = self.owner.pet
        if getattr(pet, "_operator_active", False):
            return
        action, seat = getattr(pet, "current_action_key", None), getattr(pet, "_sit_state", None)
        if action is None or pet.face_capture.on:       # (with the user's face she stands and looks at them)
            return
        if pet._rig_handles("sit_loop"):
            if seat is None and action == "idle" and pet._has_footing():
                pet.trigger_floor_sit(style="floor_laptop")
                seat = pet._sit_state
            if seat and seat["edge"] == "floor" and seat["until"]:          # 0: she is about to get up for something
                seat["until"] = time.perf_counter() + 60.0
        elif action == "idle" and not pet._rig_handles("idle"):
            pet.set_action("coding")

    def _get_up(self):
        pet = self.owner.pet
        if getattr(pet, "_operator_active", False):
            return
        seat = getattr(pet, "_sit_state", None)
        if seat and seat["edge"] == "floor":
            seat["until"] = 0.0
        elif getattr(pet, "current_action_key", None) == "coding":
            pet.set_action("idle")

    def add_menu(self, menu, pet):
        """专注模式 in her menu."""
        sub = menu.addMenu(tr("专注模式"))
        sub.setStyleSheet(menu.styleSheet() + "QMenu::item:disabled { color: #8f88a3; background: transparent; }")

        def add(title, slot=None, to=sub):
            a = QAction(title, pet)
            a.setEnabled(slot is not None)
            if slot:
                a.triggered.connect(lambda _checked=False: slot())
            to.addAction(a)
        self.herself.add_menu(lambda title, slot: add(title, slot, menu))
        left = self.focus.left(time.time())
        if self.focus.phase:
            resting = self.focus.phase == "break"
            add(tr("休息中，还剩 {left} 分钟", left=left) if resting else tr("专注中，还剩 {left} 分钟", left=left))
            if resting:
                add(tr("不休息了，再来一轮"), lambda: self.start_focus(self.focus.minutes))
            add(tr("结束休息") if resting else tr("结束专注"), self.stop_focus)
        else:
            for n in PRESETS:
                add(tr("专注 {n} 分钟", n=n), lambda n=n: self.start_focus(n))
            add(tr("专注多久我来定…"), self.choose_focus)


def attach(owner, pet):
    """A new pet widget: her menu reaches the controller's companion."""
    pet.companion = c = getattr(owner, "companion", None)
    if c is not None:
        pet.music_beat = c.beat


def add_menu(menu, pet):
    c = getattr(pet, "companion", None)
    if c is not None:
        c.add_menu(menu, pet)


def keeps_quiet(owner) -> bool:
    c = getattr(owner, "companion", None)
    return c is not None and c.quiet()


def heard_by_ai(owner, line: str) -> str:
    c = getattr(owner, "companion", None)
    return c.heard_by_ai(line) if c is not None else line


def takes_reply(owner, text: str) -> bool:
    c = getattr(owner, "companion", None)
    return c is not None and (c.reply(text) or c.order(text))
