"""Carries out what the user tells her about herself (brain/self_orders.py): be quiet, talk less, sleep, a focus
session, 陪看, and the way back. It only switches what is there already, and she says in a line what she did.

The companion owns one (ui/companion.py). Being quiet is what it already does in a focus session: no remarks of her
own, but she answers, and reminders and timers come. It is not kept over a restart.
"""
from __future__ import annotations

import time

from PyQt6.QtCore import QTimer

from brain import relationship
from brain import self_orders as so
from brain.emotions import split_emotion
from lang import tr


class SelfOrders:
    A_WHILE = 30                    # minutes 「安静一会儿」 lasts
    OFTEN, SELDOM = 15, 120         # s between two remarks: the ends of the slider in the settings
    LAST_WORDS_MS = 3500            # the still picture is gone while she sleeps: so long her line is on the screen before

    def __init__(self, companion):
        self.c, self.o = companion, companion.owner
        self.until = 0.0            # quiet until then; inf: until told
        self._bed = QTimer(companion)
        self._bed.setSingleShot(True)
        self._bed.timeout.connect(lambda: self.o.set_sleep_mode(True))

    def quiet(self) -> bool:
        return time.time() < self.until

    def takes(self, text: str) -> bool:
        """False: the words are about something else, or there is nothing to do (then she answers as usual)."""
        order = so.read(text, str(self.c.get("pet_name", "") or ""))
        if order is None:
            return False
        o, live = self.o, getattr(self.o, "live", None)
        watching, asleep = bool(live and live.running), o._is_sleeping
        if watching and order.kind in (so.QUIET, so.SPEAK, so.LESS, so.MORE, so.WATCH):
            return False                        # she is in the middle of a talk by voice: the words go there
        if order.kind == so.WAKE and not asleep or order.kind == so.SPEAK and not (asleep or self.quiet() or not o.auto_mode):
            return False
        second = getattr(o, "second_pet", None)
        if second and second.takes_reply(text):
            return True                         # (otherwise the two stop their own talk here)
        o.logger.info(f"主人吩咐: \"{text}\"")
        self._drop()
        {so.QUIET: self._quiet, so.SPEAK: self._speak, so.LESS: self._less, so.MORE: self._more, so.SLEEP: self._sleep, so.WAKE: self._speak,
         so.FOCUS: self._focus, so.FOCUS_END: self._focus_end, so.WATCH: self._watch, so.WATCH_END: self._watch_end}[order.kind](order)
        return True

    def _drop(self):
        """What she is saying, was about to say or is thinking about is over."""
        o = self.o
        self._bed.stop()
        o._analyze_seq += 1
        o._opened_turn += 1
        o._is_analyzing, o._pending_focus_ctx = False, None
        o._analyze_watchdog.stop()
        o._set_pet_thinking(False)
        o.click_consent.cancel()
        o.speaker.clear_queue()
        o.speaker.stop()

    def _say(self, line: str):
        o = self.o
        if not o._is_sleeping:
            self.c.say(line)
            return
        words = split_emotion(relationship.say(line, self.c.get))[1]        # a face would end her sleep on the screen
        o._last_line = (words, time.time())
        o.logger.critique(words)
        o.pet.show_critique(words, duration_ms=6000)
        o.speaker.speak_async(words)

    # ------------------------------------------------------------------ talking
    def _quiet(self, order):
        minutes = order.minutes or self.A_WHILE
        self.until = float("inf") if order.until_told else time.time() + 60 * minutes
        how_long = "在你叫我说话之前" if order.until_told else f"这 {minutes} 分钟"
        self._say(f"[relieved] 好，{how_long}我不自己开口，你定的提醒照常。想我了就说「可以说话了」喵~")

    def _speak(self, order):
        self.until = 0.0
        woke = self.o._is_sleeping
        if woke:
            self.o.set_sleep_mode(False)        # she says so herself
        if order.kind == so.SPEAK and not self.o.auto_mode:
            # The user has switched that off themselves: she is not to look at the screen by herself again for a word like this
            self._say("[curious] 自动感知是你关掉的，所以我不会自己开口。想让我自己看、自己说，就在右键菜单的「快捷开关」里打开「自动感知」喵~")
        elif not woke:
            self._say("[happy] 憋坏本喵了，又可以说话啦喵~")

    def _less(self, _order):
        self._every(max(self._now_every(), min(self.SELDOM, 2 * self._now_every())), "[relieved] 好，少说点。现在两次之间至少隔 {n} 秒，想热闹了就说「多说点话」喵~",
                    "[helpless] 已经是最少的了（至少隔 {n} 秒）。想清静就说「安静一会儿」喵~")

    def _more(self, _order):
        self._every(min(self._now_every(), max(self.OFTEN, self._now_every() // 2)), "[happy] 那本喵不客气啦，现在隔 {n} 秒就可能说一句喵~", "[confident] 已经是话最多的一档了（隔 {n} 秒）喵~")

    def _now_every(self) -> int:
        return int(self.o.rate_limiter.cooldown_seconds)

    def _every(self, n: int, line: str, at_the_end: str):
        """The setting 「两次之间至少隔」."""
        if n != self._now_every():
            self.o.config_mgr.save({"cooldown_seconds": n})
            self.o.rate_limiter.cooldown_seconds = float(n)
            page = getattr(self.o, "settings_win", None)
            if page is not None:
                page.slider_cooldown.setValue(n)
                page._as_loaded["cooldown_seconds"] = n
        else:
            line = at_the_end
        self._say(line.format(n=n))

    # ------------------------------------------------------------------ sleeping
    def _sleep(self, _order):
        o, line = self.o, "[sleepy] 那本喵睡啦，有事就说「醒醒」喵…"
        if o._is_sleeping:
            self._say("[sleepy] 在睡了喵…想叫我起来就说「醒醒」…")
        elif o.pet_mode == "dynamic" or not o._sprite_on():
            o.set_sleep_mode(True)
            self._say(line)
        else:
            self._say(line)
            self._bed.start(self.LAST_WORDS_MS)

    def _up(self):
        if self.o._is_sleeping:
            self.o.set_sleep_mode(False)
            self.o.speaker.clear_queue()        # what she does now is said, not that she is awake

    # ------------------------------------------------------------------ focus sessions and 陪看
    def _focus(self, order):
        self._up()
        if self.c.focus.phase == "focus" and not order.minutes:
            self._say(f"[confident] 已经在专注啦，还剩 {self.c.focus.left(time.time())} 分钟喵~")
        else:
            self.c.start_focus(order.minutes or int(self.c.get("focus_minutes", 25)))

    def _focus_end(self, _order):
        if self.c.focus.phase:
            self.c.stop_focus()
        else:
            self._say("[curious] 现在没有在专注呀。想开始就说「专注25分钟」喵~")

    def _watch(self, _order):
        if self.o.live.start():                 # otherwise she has said what is missing
            self.until = 0.0
            self._say("[excited] 来啦，陪你一起看，正在连线喵~")

    def _watch_end(self, _order):
        if self.o.live.running:
            self.o.live.stop("陪看结束啦")
        else:
            self._say("[curious] 现在没有在陪看呀。想开始就说「开始陪看」喵~")

    # ------------------------------------------------------------------ the menu
    def add_menu(self, add):
        """The way back with the mouse, only while she is quiet."""
        if self.quiet():
            until = "" if self.until == float("inf") else time.strftime(tr("（本来安静到 %H:%M）"), time.localtime(self.until))
            add(tr("可以说话了") + until, lambda: self.takes("可以说话了"))
