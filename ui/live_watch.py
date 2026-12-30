"""陪看: she watches the screen with the user in real time and talks about it (Gemini Live API).

This is the conductor. The connection is in brain/live_session.py, prompt, prices and limits in brain/live_watch.py,
what may be seen in perception/live_eyes.py, the microphone in perception/live_ears.py, the sound of the computer
in perception/system_audio.py and her voice in tts/live_voice.py.
"""

import functools
import random
import re
import threading
import time
from typing import Any, Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QDialog

from brain import live_session, live_watch, relationship
from brain.activity_log import last_input_idle_seconds
from brain.live_session import LiveSession, make_setup
from brain.live_watch import DayBook, Limits, number
from brain.token_tracker import TokenTracker
from brain.user_profile import without_secrets
from lang import info, tr
from perception import live_ears, live_eyes, system_audio
from perception.live_ears import Ears
from perception.live_eyes import Eyes, Guard
from perception.system_audio import SystemAudio
from perception.voice_controller import recogniser
from tts.live_voice import LiveVoice
from ui.live_badge import LiveBadge

PAGE = "陪看模式"                   # its page in the settings
STILL_THERE_SECONDS = 60            # time to answer "are you still there?"
PRIVATE_SECONDS = 300               # nothing but private windows for this long: nobody is watching anything
WRITE_SECONDS = 6.0                 # she answers after this long, even if what was said is not written down yet
HEARD_SECONDS = 6.0                 # what she heard stays on the badge
SLEPT_SECONDS = 30                  # a gap like this between two seconds: the computer was asleep


def live_of(owner) -> Optional["LiveWatch"]:
    """The watch-along of this controller while it is running, else None."""
    live = getattr(owner, "live", None)
    return live if live is not None and live.running else None


class LiveWatch(QObject):
    _event = pyqtSignal(int, str, object)       # from the threads: number of the session, what, data

    def __init__(self, owner):
        super().__init__(owner if isinstance(owner, QObject) else None)
        self.owner, self.cfg = owner, owner.config_mgr
        self.book = DayBook()
        self.badge: Optional[LiveBadge] = None
        self._number = 0
        self._session: Optional[LiveSession] = None
        self._voice: Optional[LiveVoice] = None
        self._eyes: Optional[Eyes] = None
        self._ears: Optional[Ears] = None
        self._sound: Optional[SystemAudio] = None
        self._closing: Optional[threading.Thread] = None
        self._second = QTimer(self)
        self._second.setInterval(1000)
        self._second.timeout.connect(self._tick)
        self._beat = QTimer(self)
        self._beat.setInterval(90)
        self._beat.timeout.connect(self._on_beat)
        self._event.connect(self._on_event)
        self._reset()

    def _reset(self) -> None:
        self._ready = False
        self._used = self._usd = 0.0
        self._ticked = self._user_at = self._turn_at = time.monotonic()
        self._asked_at = self._private_since = 0.0
        self._wait = 1.0                        # times the usual pause until she is asked again
        self._title = self._told_title = ""
        self._news = False                      # something new was sent since she was last asked
        self._said, self._said_timer = "", False
        self._own_window = True                 # a window of hers is open: no pictures (until the first look)
        self._system_level, self._silent = 0.0, 0
        self._no_sound = self._no_mic = ""      # why these do not work
        self._sound_starting = False
        self._greeted = self._key_shown = False
        self._own_voice = False                 # she speaks with the usual text-to-speech
        self._cut = False                       # this answer was interrupted: its rest is not read aloud
        self._write = None                      # the user's speech recognition
        self._talk_no, self._spoken, self._writing = 0, [], False
        self._louder = live_ears.Louder()
        self._heard, self._heard_at, self._heard_times = "", 0.0, 0
        self._muted, self._tts_was = False, bool(getattr(self.owner.speaker, "enabled", True))

    # ------------------------------------------------------------ for the controller

    @property
    def running(self) -> bool:
        return self._session is not None

    def toggle(self) -> None:
        if self.running:
            self.stop("陪看结束啦")
        else:
            self.start()

    def start(self) -> bool:
        """False, and she says why, when something is missing."""
        if self.running:
            return False
        if getattr(self.owner, "_is_sleeping", False):
            self.owner.set_sleep_mode(False)
        why = live_watch.blocked_reasons(self.cfg, self.book)
        if why:
            self.owner.critique_ready.emit(tr("[curious] {why}喵~", why=tr(why[0])))
            if why[0] in (live_watch.NOT_ENABLED, live_watch.NOT_GEMINI, live_watch.NO_KEY):
                self._open_page("AI 模型" if why[0] == live_watch.NO_KEY else PAGE)
            return False
        self._reset()
        self._number += 1
        n, cfg = self._number, self.cfg
        if getattr(self.owner, "click_consent", None):
            self.owner.click_consent.cancel()
        self.owner.speaker.stop()
        self._own_voice = str(cfg.get("live_watch_voice") or "") == live_watch.OWN_VOICE
        self._voice = LiveVoice(lambda: 0.0 if self._muted else number(cfg, "tts_volume", 0, 200, 100) / 100)
        if not self._own_voice and not self._voice.start():
            self._bubble(self._voice.error)
        if cfg.get("live_watch_microphone", True):
            self._write = recogniser(cfg)
            if self._write and str(cfg.get("asr_provider")) == "local_asr":     # loads its model now, not at the first word
                threading.Thread(target=self._warm_up, args=(self._write,), daemon=True).start()
        guard = Guard(self.owner.activity.blocklist, lambda: self._own_window)
        self._eyes = Eyes(guard, self._on_frame, functools.partial(self._on_view, n), self._on_sound,
                          every=number(cfg, "live_watch_frame_seconds", 1, 60, 5))
        profile = getattr(self.owner.engine, "user_profile", None)
        words = live_watch.instruction(cfg, profile.get_prompt_snippet() if profile else "")
        setup = make_setup(str(cfg.get("live_watch_model") or live_watch.MODEL), words,
                           "Aoede" if self._own_voice else str(cfg.get("live_watch_voice") or "Aoede"),
                           language=info().live, trigger_tokens=live_watch.TRIGGER_TOKENS, keep_tokens=live_watch.KEEP_TOKENS)
        self._session = LiveSession(str(cfg.get("api_key", "")).strip(), setup, functools.partial(self._from_session, n),
                                    url=live_session.LIVE_URL)
        self._session.allow(180)                # every second of _tick allows some more
        self._session.start()
        if self.badge is None:
            self.badge = LiveBadge()
            self.badge.hush.connect(self.hush)
            self.badge.end.connect(lambda: self.stop("陪看结束啦"))
        self._show_state()
        self.badge.show_on(self.owner.pet.screen() if self.owner.pet else None)
        self._second.start()
        self._beat.start()
        self.owner.logger.info("陪看开始：正在连接 Gemini 实时模型。")
        return True

    def stop(self, reason: str = "", say: bool = True, wait: bool = False) -> None:
        """End it; `reason` is what she tells the user."""
        if self.running:
            self._show_said()
            self._quiet()
            self._number += 1                   # what still comes from the threads belongs to the past
            parts, session = (self._ears, self._sound, self._eyes, self._voice), self._session
            session.stop()                      # hangs up at once; the rest is tidied up beside the window program
            self._session = self._voice = self._eyes = self._ears = self._sound = None
            self._second.stop()
            self._beat.stop()
            if self.badge:
                self.badge.hide()
            pet = self.owner.pet
            if pet and hasattr(pet, "stop_speaking"):
                pet.stop_speaking()
            if pet and hasattr(pet, "set_voice_listening"):
                pet.set_voice_listening(False)
            self._closing = threading.Thread(target=self._close, args=(parts, session, self.book, self._closing), name="live-closing", daemon=True)
            self._closing.start()
            minutes = self._used / 60
            self.owner.logger.info(f"陪看结束（{reason or '停止'}）：{minutes:.1f} 分钟，听到你说话 {self._heard_times} 次，"
                                   f"按官方付费价约 {live_watch.money(self._usd)}。")
            if say and reason:
                spent = f"。这次 {max(1, round(minutes))} 分钟，按官方价大约 {live_watch.money(self._usd)}" if self._used >= 20 else ""
                self.owner.critique_ready.emit(relationship.say(f"[relieved] {reason}{spent}喵~", self.cfg.get))
        if wait and self._closing:
            self._closing.join(4)

    @staticmethod
    def _close(parts, session, book: DayBook, before: Optional[threading.Thread]) -> None:
        for part in parts:                      # the microphone first
            try:
                if part is not None:
                    part.stop()
            except Exception as e:
                print(f"[LiveWatch] closing: {type(e).__name__}: {e}", flush=True)
        session.stop(2)                         # its last word is what it cost
        if before:
            before.join(3)                      # whoever waits for this one waits for all of them
        book.save()

    def say(self, text: str) -> bool:
        """Typed words of the user. False: it is not running, so they go the usual way."""
        if not self.running:
            return False
        self._user_at = self._turn_at = time.monotonic()
        self._greeted = True                    # (typed before the connection stood)
        self._quiet()
        self._session.ask(live_watch.typed(text))
        self.owner.logger.info(f"主人说（陪看）：\"{without_secrets(text)}\"")
        self.owner.engine.context_memory.record_user_comment("video", self._title, text)
        return True

    def look_now(self) -> bool:
        """The hotkey for a comment: she looks at once and says something. May come from the thread of the hotkeys."""
        if not self.running:
            return False
        self._event.emit(self._number, "look", None)
        return True

    def _look(self) -> None:
        if self._eyes.state in (live_eyes.PRIVATE, live_eyes.UNKNOWN):
            self._bubble("前面是私密窗口，本喵把眼睛捂上了，不看喵！")
            return
        self._user_at = self._turn_at = time.monotonic()
        self._eyes.look_now()
        n = self._number
        QTimer.singleShot(1200, lambda: self._ask(live_watch.look_now(self._new_title())) if n == self._number else None)

    def hush(self) -> None:
        """She stops in the middle of the sentence; the rest goes on."""
        if self.running:
            self._session.hush()
            self._quiet()
            self._turn_at = time.monotonic()

    def key_talk(self) -> bool:
        """The voice key is pressed. False: the usual voice input takes it."""
        if not self.running or not self._ready or not self.cfg.get("live_watch_microphone", True) or self._ears is None:
            return False
        if not self._ears.key_down():
            self._no_mic = "麦克风打不开"
            return False
        self._show_key(True)
        return True

    def key_talk_end(self) -> bool:
        if not self.running or self._ears is None or not self._ears.key_held:
            return False
        self._ears.key_up()
        self._show_key(False)
        return True

    def _show_key(self, held: bool) -> None:
        self._key_shown = held
        if hasattr(self.owner.pet, "set_voice_listening"):
            self.owner.pet.set_voice_listening(held)
        self._show_state()

    # ------------------------------------------------------------ from the threads (keep these short)

    def _from_session(self, n: int, kind: str, data: Any) -> None:
        if kind == "usage":                     # also counts when it comes after the end
            usd, tokens_in, tokens_out = live_watch.cost(data)
            self.book.add(usd=usd)
            if n == self._number:
                self._usd += usd
            TokenTracker().record(tokens_in, tokens_out, str(self.cfg.get("live_watch_model") or live_watch.MODEL),
                                  "gemini", self.cfg, cost_usd=usd)
            return
        voice = self._voice
        if n != self._number or voice is None:
            return
        if kind == "audio":
            voice.feed(data)
            return
        if kind == "interrupted":
            voice.flush()
        elif kind in ("spoken", "turn_end"):
            voice.finish()
        self._event.emit(n, kind, data)

    def _on_frame(self, jpeg: bytes, title: str) -> None:
        session = self._session
        if session:
            session.send_frame(jpeg)
            self._title, self._news = title, True

    def _on_view(self, n: int, state: str) -> None:
        ears = self._ears
        if ears:
            ears.allowed = state not in (live_eyes.PRIVATE, live_eyes.UNKNOWN)
        self._event.emit(n, "view", state)

    def _on_system_audio(self, pcm: bytes) -> None:
        """What the computer plays right now; `_on_sound` gets it when it may leave the computer."""
        self._system_level = live_ears.level(pcm)
        eyes, sound, voice = self._eyes, self._sound, self._voice
        if eyes is None or sound is None or voice is None or not sound.excludes_self and self._speaking():
            return                              # (she would hear herself)
        eyes.hear(pcm)

    def _on_sound(self, pcm: bytes) -> None:
        session, ears = self._session, self._ears
        if session is None or self._writing or ears and ears.talking:    # the user speaks: only one voice at a time
            return
        self._silent = 0 if live_ears.level(pcm) > 6 else self._silent + 1
        if self._silent < 12:                   # half a second of silence says all there is to say
            session.send_audio(pcm)
            if not self._silent:
                self._news = True

    def _loudness(self) -> float:
        """What the microphone may pick up from the speakers."""
        voice = self._voice
        own = 3000.0 if self._own_voice and self.owner.speaker.is_playing() else 0.0
        return self._system_level + own + (voice.level() if voice else 0.0)

    def _talk_start(self) -> None:
        session, voice = self._session, self._voice
        if session and voice:
            self._talk_no += 1
            self._spoken, self._louder = [], live_ears.Louder()
            self._heard_times += 1
            session.talk_start(live_watch.SPEAKING)
            self._quiet()
            self._user_at = time.monotonic()

    def _talk_audio(self, pcm: bytes) -> None:
        session = self._session
        if session:
            pcm = self._louder(pcm)
            self._spoken.append(pcm)
            session.send_audio(pcm)

    def _talk_end(self) -> None:
        """The user has finished. The server gets the sounds of the film and of the microphone in one stream and does
        not keep words and sound in order, so what the user said goes along in writing before she may answer."""
        session, spoken = self._session, b"".join(self._spoken)
        self._spoken = []
        if not session:
            return
        self._user_at = self._turn_at = time.monotonic()
        if self._write is None or not spoken:
            session.talk_end()
            return
        self._writing = True
        n, talk = self._number, self._talk_no
        threading.Thread(target=self._write_down, args=(session, n, talk, spoken), name="live-writing", daemon=True).start()
        late = threading.Timer(WRITE_SECONDS, self._may_answer, (session, n, talk))
        late.daemon = True
        late.start()

    @staticmethod
    def _warm_up(write) -> None:
        try:
            write(bytes(live_ears.RATE))
        except Exception as e:
            print(f"[LiveWatch] speech recognition: {type(e).__name__}", flush=True)

    def _write_down(self, session, n: int, talk: int, pcm: bytes) -> None:
        try:
            text = str(self._write(pcm) or "").strip()
        except Exception as e:                  # then she has the sound alone, as without speech recognition
            print(f"[LiveWatch] speech recognition: {type(e).__name__}", flush=True)
            text = None
        if n != self._number or talk == self._talk_no and not self._writing:        # too late
            return
        if text is not None:
            session.ask(live_watch.spoken(text))        # (part of the turn that is still open)
            self._event.emit(n, "heard", text)
        self._may_answer(session, n, talk)

    def _may_answer(self, session, n: int, talk: int) -> None:
        ears = self._ears
        if n != self._number or talk != self._talk_no or not self._writing:
            return                              # it is over, or the user goes on speaking
        self._writing = False
        if not (ears and ears.talking):
            session.talk_end()
            self._user_at = self._turn_at = time.monotonic()

    # ------------------------------------------------------------ her voice: the real-time one or the usual one

    def _speaking(self) -> bool:
        return self._voice.playing or self._own_voice and self.owner.speaker.is_playing()

    def _quiet(self) -> None:
        """What she is saying ends here."""
        self._voice.flush()
        if self._own_voice:
            self._cut = True
            self.owner.speaker.clear_queue()
            self.owner.speaker.stop()

    # ------------------------------------------------------------ events (in the window thread)

    def _on_event(self, n: int, kind: str, data: Any) -> None:
        if n != self._number or not self.running:
            return
        if kind == "ready":
            self._ready = True
            self._ticked = self._user_at = self._turn_at = time.monotonic()
            self._on_beat()                     # whether a window of hers is open
            self._eyes.start()
            self._sync_senses()
            if not self._greeted:
                self._session.ask(live_watch.hello(), must_answer=True)
            self.owner.logger.info("陪看已经连上。")
        elif kind == "look":
            self._look()
            return
        elif kind == "heard":
            self._heard, self._heard_at = data or "没听清", time.monotonic()
            if data:
                self.owner.logger.info(f"主人说（陪看）：\"{without_secrets(data)}\"")
                self.owner.engine.context_memory.record_user_comment("video", self._title, data)
        elif kind == "text":
            if not self._said:
                self._cut = False               # a new answer
            self._said += str(data)
        elif kind in ("spoken", "turn_end", "interrupted"):
            if kind == "interrupted":
                self._cut = True
            self._turn_at = time.monotonic()
            if self._said and not self._said_timer:     # the last words may come after the sound
                self._said_timer = True
                QTimer.singleShot(400, lambda: self._show_said() if n == self._number else None)
        elif kind == "sound":
            self._sound_starting = False
            if data and self._sound:
                self._no_sound = data
                self._sound = None
        elif kind == "closed":
            code, text = data
            self.stop(f"陪看断开了：{text or '连接结束了'}")
            return
        elif kind == "reconnecting":
            self.owner.logger.warning(f"陪看的连接断了，正在重连：{data}")
        self._show_state(kind == "reconnecting")

    def _show_said(self) -> None:
        """Her words in the bubble, once per answer, and in her memory of what was said."""
        self._said_timer = False
        text, self._said = re.sub(r"\[[^\[\]]{1,24}\]", "", self._said).strip(), ""
        if not text or not self.running:
            return
        aloud = self._own_voice and not self._cut and not self._writing and not (self._ears and self._ears.talking)
        if aloud:
            self.owner.speaker.speak_async(text)
        lasts = 1.5 + 0.22 * len(text) if aloud else self._voice.remaining()
        self._turn_at = time.monotonic() + lasts
        self._wait = random.uniform(0.8, 1.3)
        owner = self.owner
        owner.logger.critique(f"[陪看] {text}")
        owner._last_line, owner._last_ai_at = (text, time.time()), time.time()
        owner.engine.context_memory.record_critique("video", self._title, text, pet_name=self.cfg.get("pet_name", "哈Gemi"))
        self._bubble(text, lasts)

    def _bubble(self, text: str, speech: float = 0.0) -> None:
        pet = self.owner.pet
        if pet:
            base = number(self.cfg, "bubble_duration", 1, 120, 8)
            pet.show_critique(text, duration_ms=int(1000 * max(4.0, base, speech + 2, 2 + 0.13 * len(text))), replies=[])

    def _open_page(self, title: str) -> None:
        self.owner.show_settings()
        nav = self.owner.settings_win.nav
        for i in range(nav.count()):
            if nav.item(i).text() == tr(title):
                nav.setCurrentRow(i)

    # ------------------------------------------------------------ every second

    def _new_title(self) -> str:
        """The title of the window when she has not been told yet."""
        if self._title == self._told_title:
            return ""
        self._told_title = self._title
        return self._title

    def _ask(self, text: str) -> None:
        if self.running and not self._writing and not (self._ears and self._ears.talking):
            self._news = False
            self._turn_at = time.monotonic()
            self._session.ask(text)

    def _tick(self) -> None:
        now = time.monotonic()
        gap, self._ticked = now - self._ticked, now
        limits = Limits(self.cfg)
        if gap > SLEPT_SECONDS:
            self.stop("电脑睡了一会儿，陪看先停了")
            return
        if not self.cfg.get("live_watch_enabled", False):
            self.stop("陪看关掉了")
            return
        if self._ready:
            self._used += gap
            self.book.add(seconds=gap)
            if int(self._used) // 30 != int(self._used - gap) // 30:
                self.book.save()
            why = limits.reached(self._used, self.book.seconds) or self._nobody_there(now, limits)
            if why:
                self.stop(why)
                return
            self._session.allow(limits.left(self._used, self.book.seconds) + 120)
            self._check_devices()
            self._sync_senses()
            self._maybe_ask(now)
        self._show_state()

    def _nobody_there(self, now: float, limits: Limits) -> str:
        """Why it should end because nobody seems to be watching, "" otherwise. She asks first."""
        idle = last_input_idle_seconds() or 0.0
        present = max(now - idle, self._user_at)
        if self._eyes.state != live_eyes.PRIVATE:
            self._private_since = 0.0
        elif not self._private_since:
            self._private_since = now
        elif now - self._private_since > PRIVATE_SECONDS:
            return "前面一直是私密窗口，陪看先停了"
        if now - present < limits.away:
            self._asked_at = 0.0
        elif not self._asked_at:
            self._asked_at = now
            self._bubble(relationship.say("主人还在看吗？动一下鼠标或者说句话，本喵就继续陪你。没动静的话，一分钟后先停啦", self.cfg.get))
        elif present > self._asked_at:
            self._asked_at = 0.0
        elif now - self._asked_at > STILL_THERE_SECONDS:
            return "主人好像走开了，陪看先停了"
        return ""

    def _maybe_ask(self, now: float) -> None:
        """Give her a turn now and then. She may use it or stay silent; both are billed, so nothing new = no turn."""
        pause = number(self.cfg, "live_watch_talk_seconds", 0, 600, 45)
        if (pause <= 0 or not self._news or self._asked_at or self._eyes.state != live_eyes.CLEAR
                or self._speaking() or now - self._turn_at < pause * self._wait or not self._session.is_open):
            return
        self._wait = random.uniform(0.8, 1.3)
        self._ask(live_watch.your_turn(self._new_title()))

    def _check_devices(self) -> None:
        """Headphones are pulled out, a sound card goes to sleep: open it again or say that it is gone."""
        if not self._voice.alive():
            self._voice.stop()
            self._voice.start()
        if self._ears and not self._ears.alive():
            self._drop_ears()                   # _sync_senses tries once more
        if self._sound and not self._sound_starting and not self._sound.running:
            self._no_sound, self._sound, self._system_level = self._sound.error or "听不到电脑的声音", None, 0.0
        if self._key_shown and not (self._ears and self._ears.key_held):
            self._show_key(False)               # held for too long
            if self._ears and not self._ears.auto:
                self._ears.stop()               # and nobody listens any more

    def _sync_senses(self) -> None:
        """The switches for microphone and sound count at once, also while it is running."""
        mic = bool(self.cfg.get("live_watch_microphone", True))
        auto = str(self.cfg.get("live_watch_mic_mode", "auto")) != "key"
        if self._ears is not None and (not mic or self._ears.auto != auto):
            self._drop_ears()
        if mic and self._ears is None and not self._no_mic:
            self._ears = Ears(self._talk_start, self._talk_audio, self._talk_end, self._loudness, auto)
            self._ears.allowed = self._eyes.state not in ("", live_eyes.PRIVATE, live_eyes.UNKNOWN)
            if not self._ears.start():
                self._ears, self._no_mic = None, "麦克风打不开"
                self._bubble(relationship.say("麦克风打不开，听不到主人说话。可以双击本喵打字聊喵~", self.cfg.get))
        elif not mic:
            self._no_mic = ""
        sound = bool(self.cfg.get("live_watch_system_audio", True)) and system_audio.supported()
        if self._sound is not None and not sound:
            old, self._sound, self._system_level = self._sound, None, 0.0
            threading.Thread(target=old.stop, daemon=True).start()
        elif sound and self._sound is None and not self._no_sound and not self._sound_starting:
            self._sound = SystemAudio(self._on_system_audio)
            self._sound_starting = True
            n, source = self._number, self._sound
            threading.Thread(target=lambda: self._event.emit(n, "sound", "" if source.start() else source.error), daemon=True).start()
        elif not sound:
            self._no_sound = ""

    def _drop_ears(self) -> None:
        ears, self._ears = self._ears, None
        ears.key_up()
        if ears.talking:
            self._talk_end()
        threading.Thread(target=ears.stop, daemon=True).start()

    def _show_state(self, reconnecting: bool = False) -> None:
        if not self.badge or not self.running:
            return
        if not self._ready:
            self.badge.update_state("陪看 · 正在连接…", "还没有发送任何东西", False)
            return
        left = int(Limits(self.cfg).left(self._used, self.book.seconds))
        title = f"陪看中 · 还剩 {left // 60}:{left % 60:02d}"
        state, ears = self._eyes.state, self._ears
        talking = bool(ears and ears.talking)
        if reconnecting or not self._session.is_open:
            self.badge.update_state(title, "网络断了，正在重连…", False)
            return
        if talking:
            words = "在听你说话…"
        elif self._writing:
            words = "听到了，正在想…"
        elif self._heard and time.monotonic() - self._heard_at < HEARD_SECONDS:
            words = "听到你说：" + (self._heard if len(self._heard) <= 18 else self._heard[:17] + "…")
        elif state in (live_eyes.PRIVATE, live_eyes.UNKNOWN):
            words = "私密窗口：没在看，也没在听" if state == live_eyes.PRIVATE else "看不清前面是什么窗口，先不看"
        else:
            words = {live_eyes.OWN: "本喵的窗口开着，先不看", live_eyes.NOTHING: "没有可看的窗口"}.get(state, "在看前面的窗口")
            parts = [words]
            if self.cfg.get("live_watch_system_audio", True):
                parts.append("在听电脑的声音" if self._sound else "听不到电脑的声音")
            if self.cfg.get("live_watch_microphone", True):
                parts.append(self._no_mic or ("麦克风开着" if ears and ears.auto else "按语音键说话"))
            words = " · ".join(parts)
        blocked = state in (live_eyes.PRIVATE, live_eyes.UNKNOWN) and not talking
        self.badge.update_state(title, words, not blocked)

    # ------------------------------------------------------------ mouth, and which windows of hers are open

    def _on_beat(self) -> None:
        owner, pet, voice = self.owner, self.owner.pet, self._voice
        enabled = bool(getattr(owner.speaker, "enabled", True))
        if enabled != self._tts_was:            # the switch for her voice also counts here
            self._tts_was, self._muted = enabled, not enabled
        if voice and pet and hasattr(pet, "set_speaking") and voice.level() > 200:
            pet.set_speaking(260)
        self._own_window = self._shows_own_window()

    def _shows_own_window(self) -> bool:
        """The settings show the keys, and what is being typed is nobody's business either."""
        pet = self.owner.pet
        typing = getattr(pet, "interaction_dialog", None)
        for w in QApplication.topLevelWidgets():
            if w.isVisible() and not w.isMinimized() and (isinstance(w, QDialog) or w is self.owner.settings_win or w is typing):
                return True
        return False
