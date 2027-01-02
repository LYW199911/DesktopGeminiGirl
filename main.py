"""
================================================================================
哈Gemi · 统一主程序 (Ha-Gemi Unified Edition)
================================================================================
整合「动态立绘模式」与「经典静态立绘模式」，支持在设置中心实时热切换。
================================================================================
"""

import os
import sys
import io
import gc
import random
import threading
import time
import ctypes
from contextlib import nullcontext

# Force UTF-8 on Windows
if sys.stdout:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
if sys.stderr:
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import antigravity_watch

if antigravity_watch.FLAG in sys.argv:       # waits for Antigravity, without loading Qt
    sys.exit(antigravity_watch.run())

if "OPENBLAS_NUM_THREADS" not in os.environ:     # numpy's threads: none here is needed, and each sets 30 MB aside
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    import numpy  # noqa: F401
    del os.environ["OPENBLAS_NUM_THREADS"]       # (not for the programs she starts)

from PyQt6.QtWidgets import QApplication, QFileDialog, QWidget
from PyQt6.QtCore import QObject, QPoint, pyqtSignal, QTimer, Qt
from PyQt6.QtGui import QGuiApplication

from app_paths import BASE_DIR, ASSETS_DIR, ICON_PATH, USER_DATA_DIR
from config_manager import ConfigManager
from lang import first_start, info, joined, tr
from log_manager import get_log_manager
from brain.gemini_client import GeminiCritiqueEngine
from brain.rate_limiter import CritiqueRateLimiter
from tts.edge_speaker import EdgeSpeaker
from perception.window_tracker import front_window_info, get_foreground_window_info, window_at
from perception.fullscreen import game_in_front
from perception.screen_capture import capture_screen_jpeg, enlarge, last_capture_region, looks_changed
from brain.emotions import split_emotion
from brain.intent import parse_intent
from brain import agy_cache, code_ideas, desktop_want, lm_studio, pet_duo, relationship, timers, web_search
from brain.activity_log import ActivityLog, is_private, last_input_idle_seconds, process_stem, shows_keys
from brain.user_profile import without_secrets
from brain.quick_reply import parse_replies
from brain.speech_style import is_failure, split_silent
from perception.hotkey_listener import GlobalHotkeyManager
from perception.voice_controller import VoiceInputMixin

from ui.pet_widget import DesktopPetWidget
from ui.dynamic_pet_widget import DynamicDesktopPetWidget
from ui.screen_pointer_overlay import ScreenPointerOverlay
from ui.guide_overlay import GuideOverlay
from ui.full_control_bar import FullControlBar
from ui.tray_icon import DesktopPetTray
from ui.settings_kit import TitleBar
from ui.settings_window import SettingsWindow
from ui import click_through, code_idea_dialog, touch
from ui import companion, screens
from ui.ground import ground
from ui.ask_picture import AskPicture
from ui.helping_hands import HelpingHands
from ui.web_answers import WebAnswers
from ui.live_watch import LiveWatch, live_of
from ui.second_pet import SecondPetKeeper
from ui.neighbour import NeighbourKeeper
from ui.click_consent import ASK_SECONDS, COUNTDOWN, OTHER, ClickConsent
from perception.desktop_actor import BROWSERS, PLAYERS, DesktopActor, has_danmu, judge, judge_danmu
from perception import desktop_items, private_view, system_actions
from perception.ui_element import control_at, element_at
from version import VERSION


def _resolve_initial_pet_mode(cfg_mgr: ConfigManager) -> str:
    """Resolve initial pet_mode from CLI args (--mode) or config.json."""
    if "--mode" in sys.argv:
        idx = sys.argv.index("--mode")
        if idx + 1 < len(sys.argv):
            arg_mode = str(sys.argv[idx + 1]).strip().lower()
            if arg_mode in ("dynamic", "static"):
                cfg_mgr.set("pet_mode", arg_mode)
                return arg_mode
    mode = str(cfg_mgr.get("pet_mode", "dynamic")).strip().lower()
    return mode if mode in ("dynamic", "static") else "dynamic"


def create_pet_widget(mode: str, cfg_mgr: ConfigManager):
    """Instantiate either DynamicDesktopPetWidget or DesktopPetWidget."""
    if mode == "static":
        init_height = int(cfg_mgr.get("target_height", 250))
        return DesktopPetWidget(target_height=init_height)
    return DynamicDesktopPetWidget()


class DesktopPetController(QObject, VoiceInputMixin):
    critique_ready = pyqtSignal(str)
    answer_ready = pyqtSignal(int, str)              # which request it belongs to, her words
    idle_thought_ready = pyqtSignal(str)
    speech_started = pyqtSignal(int)
    voice_toggle_requested = pyqtSignal()
    voice_result_ready = pyqtSignal(bool, str)
    code_idea_ready = pyqtSignal(object, str)        # code_ideas.Idea or None, why not
    opened_on_desktop = pyqtSignal(str, object)      # its name, the window that was in front before
    _trail_point = pyqtSignal(int, int)

    def __init__(self, pet_widget, tray: DesktopPetTray, settings_win: SettingsWindow, pet_mode: str = "dynamic"):
        super().__init__()
        self.pet = pet_widget
        self.tray = tray
        self.settings_win = settings_win
        self.pet_mode = pet_mode if pet_mode in ("dynamic", "static") else "dynamic"

        self.config_mgr = ConfigManager()
        self.logger = get_log_manager()

        # Brain & TTS Engines
        self.engine = GeminiCritiqueEngine()
        self.rate_limiter = CritiqueRateLimiter(cooldown_seconds=self.config_mgr.get("cooldown_seconds", 45),
                                                adaptive=bool(self.config_mgr.get("smart_talk_enabled", True)))
        self.speaker = EdgeSpeaker(
            voice=self.config_mgr.get("tts_voice", "zh-CN-XiaoyiNeural"),
            rate=self.config_mgr.get("tts_rate", "+10%"),
            pitch=self.config_mgr.get("tts_pitch", "+10Hz"),
            enabled=self.config_mgr.get("enable_tts", True),
            engine_type=self.config_mgr.get("tts_engine", "edge_tts"),
            api_url=self.config_mgr.get("tts_api_url", ""),
            api_key=self.config_mgr.get("tts_api_key", ""),
            model=self.config_mgr.get("tts_model", ""),
            gemini_api_key=self.config_mgr.get("api_key", ""),
            gemini_voice=self.config_mgr.get("gemini_tts_voice", "Aoede"),
            gemini_model=self.config_mgr.get("gemini_tts_model", "gemini-3.8-flash-tts"),
            hachimic_url=self.config_mgr.get("hachimic_url", "http://127.0.0.1:8794"),
            hachimic_voice=self.config_mgr.get("hachimic_voice", "kimi"),
            hachimic_speed=self.config_mgr.get("hachimic_speed", 1.0),
            volume=self.config_mgr.get("tts_volume", 100)
        )
        self.speaker.on_start = lambda duration: self.speech_started.emit(duration)

        self.auto_mode = self.config_mgr.get("auto_mode", True)
        self._auto_paused = False               # off only while the full control bar is open
        self._is_analyzing = False
        self._analyze_seq = 0
        self._unanswered = ""                   # the user's words she is thinking about; "": it is her own look
        self._reviewing = 0                     # the request that is a look at the user's code
        self._last_line = ("", 0.0)             # what she said last, and when
        self._analyze_watchdog = QTimer(self)
        self._analyze_watchdog.setSingleShot(True)
        self._analyze_watchdog.timeout.connect(self._on_analyze_watchdog_timeout)

        self._pending_focus_ctx = None
        self._intent_region = None          # desktop rect (physical px) the latest screenshot showed
        self._last_ai_at = time.time()      # last critique / reply / idle thought
        self._idle_thinking = False
        self._auto_pause = None             # why auto-observation is being skipped (see _note_auto_pause)
        self._is_sleeping = False
        self._move_settings = self.config_mgr.move_settings()
        self.pointer_overlay = ScreenPointerOverlay()
        self.guide_overlay = GuideOverlay()
        self._trail_point.connect(lambda x, y: self.guide_overlay.push_trail(*screens.spot(x, y)))
        self.desktop_actor = DesktopActor(logger=self.logger, on_trail=self._trail_point.emit)
        self.full_control_bar = FullControlBar(
            engine=self.engine,
            config_mgr=self.config_mgr,
            guide_overlay=self.guide_overlay,
            blocklist_fn=lambda: self.activity.blocklist() if hasattr(self, "activity") else [],
            logger=self.logger,
            pet_getter=lambda: self.pet,
        )
        self.full_control_bar.left.connect(self._full_control_left)
        self.click_consent = ClickConsent(self.desktop_actor.escape_pressed)
        self._want = None                       # desktop_want.Want: what she would like to open
        self._opened_turn = 0                  # goes up with every new click or word of the user: older openings are not looked at
        self._desktop_shot = None              # the things on the desktop that her next answer may open
        self._system_for = None                # the words and window her next answer may do something to the computer for
        self._code_dialog = None               # her suggestion for the user's code, while it is being looked at
        self._code_edit = None                 # code_ideas.Edit: the last one the user agreed to
        self._code_refused = []                # what she said about those the user did not want
        self._code_words, self._code_at = "", 0.0
        self._danmu_asked = None              # (when, sends it): the bullet comment she proposed
        self._click_shot = None                 # the screenshot sent with the user's words, if she may click on it

        # Connect controller signals
        self.critique_ready.connect(self._on_critique_ready)
        self.answer_ready.connect(self._on_answer)
        self.opened_on_desktop.connect(self._wait_for_opened)
        self.code_idea_ready.connect(self._on_code_idea)
        self.idle_thought_ready.connect(self._on_idle_thought_ready)
        self.speech_started.connect(self._on_speech_started)
        self._init_voice_input()
        self.live = LiveWatch(self)             # 陪看: seeing, hearing and talking in real time

        # Reminders, focus sessions and the weekly summary, all without an AI
        self.companion = companion.Companion(self)
        self.web = WebAnswers(self)
        self.hands = HelpingHands(self)
        self.picture = AskPicture(self)         # the screen held still, and what the user asks about it

        # Bind pet signals
        self._bind_pet_signals(self.pet)

        # Tray signals (delegated through controller methods so pet hot-swap stays valid)
        self.tray.open_settings.connect(self.show_settings)
        self.tray.call_back.connect(self.call_back)
        self.tray.stepped_back = lambda: bool(self._game_hwnd) and not self._voice_only()
        self.tray.toggle_voice_only.connect(self.toggle_voice_only)
        self.tray.voice_only = self._voice_only
        self.tray.toggle_tts.connect(self.toggle_tts)
        self.tray.tts_on = lambda: self.speaker.enabled
        self.tray.toggle_sleep_mode.connect(self.toggle_sleep_mode)
        self.tray.toggle_click_through.connect(self.toggle_click_through)
        self.tray.ask_picture.connect(self.picture.from_menu)
        self.tray.see_picture.connect(self.picture.show_last)
        self.tray.quit_requested.connect(self.quit)

        # Settings window signals
        self.settings_win.settings_applied.connect(self.reload_settings)
        self.settings_win.open_full_control_requested.connect(self._open_full_control)
        self.settings_win.appearance_preview.connect(self._on_appearance_preview)
        self.second_pet = SecondPetKeeper(self)      # another pet beside her, if the settings want one
        self.neighbour = NeighbourKeeper(self)       # pets of other programs

        # Global Hotkeys
        self.hotkeys = GlobalHotkeyManager(
            on_trigger_critique=self.trigger_manual_critique,
            on_toggle_mute=self.toggle_tts,
            on_switch_outfit=self._cycle_next_outfit,
            on_toggle_voice_input=self.voice_toggle_requested.emit,
            voice_hotkey=self.config_mgr.get("voice_hotkey", "Ctrl+F1"),
            on_ask_picture=self.picture.key,
            picture_hotkey=self.config_mgr.get("picture_hotkey", "Ctrl+Alt+S"),
            on_refused=self.picture.refused.emit
        )
        self.hotkeys.start()

        # "我的标签": what is in the foreground and for how long (off unless the user turns it on)
        self.activity = ActivityLog.instance()

        # Desktop perception timer (2.5s)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self._check_desktop_state)
        self.monitor_timer.start(2500)

        # Steps back while a full-screen game is in front (config: fullscreen_step_back)
        self.game_timer = QTimer(self)
        self.game_timer.timeout.connect(self._watch_fullscreen_game)
        self.game_timer.start(1000)
        ground.leaves = self._hides_on

        # Her own free time: now and then she decides by herself what to do (config: ai_idle_think_enabled)
        self.idle_think_timer = QTimer(self)
        self.idle_think_timer.timeout.connect(self._maybe_idle_think)
        self.idle_think_timer.start(30000)

        # What Antigravity has kept is deleted every half hour, if the user wants that (config: cache_autoclear)
        self._cache_cleared = 0.0
        self.cache_timer = QTimer(self)
        self.cache_timer.timeout.connect(self._clear_cache)
        self.cache_timer.start(300000)

        # Pre-warm local ASR model and warm agy process in the background after UI settles
        QTimer.singleShot(1500, self._prewarm_fast_path)

        # Startup Log & Greet
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        mem_count = len(self.engine.context_memory.history)
        mode_label = "动态立绘" if self.pet_mode == "dynamic" else "经典静态立绘"
        if mem_count > 0:
            self.logger.info(f"{pet_name} 启动就位！(版本: {VERSION}, 模式: {mode_label}, 已加载 {mem_count} 条前情记忆) 双击托盘图标或右键桌宠可打开设置中心。")
        else:
            self.logger.info(f"{pet_name} 启动就位！(版本: {VERSION}, 模式: {mode_label}) 双击托盘图标或右键桌宠可打开设置中心。")
        QTimer.singleShot(1000, lambda: self.critique_ready.emit(tr("{pet_name}已就位喵~", pet_name=pet_name)))      # (read aloud: short)

        # Startup flow: check update first (priority), otherwise show QQ group popup if enabled
        if "--auto-close" not in sys.argv:
            lm_studio.load_at_start(self.config_mgr, self.logger)
            if self.config_mgr.get("auto_check_update", True):
                QTimer.singleShot(1800, self._check_update_on_startup)
            elif self.config_mgr.get("show_qq_group_popup", True):
                QTimer.singleShot(1800, self._show_qq_group_popup)
            if not self.config_mgr.get("activity_intro_shown", False):
                QTimer.singleShot(180000, self._announce_activity_log)

    def _announce_activity_log(self):
        """Once: tell the user about "我的标签" (it is off until they turn it on)."""
        if self.config_mgr.get("activity_intro_shown", False) or self.activity.enabled():
            return
        if self._is_analyzing or getattr(self, "_is_sleeping", False):
            QTimer.singleShot(60000, self._announce_activity_log)
            return
        self.config_mgr.save({"activity_intro_shown": True})
        self.critique_ready.emit(tr("[curious] 新功能喵！本喵可以帮你记下爱看什么、玩了多久，整理成你的专属标签。"
                                 "默认是关着的，数据只存在你电脑上，想试试就去设置中心「我的标签」打开~"))

    def _bind_pet_signals(self, pet):
        companion.attach(self, pet)
        if hasattr(pet, "set_audio_playing_checker"):
            pet.set_audio_playing_checker(self.speaker.is_playing)
        pet.switch_states = lambda: {"tts": bool(self.speaker.enabled), "auto": bool(self.auto_mode), "live": bool(live_of(self)), "seen": self.picture.seen(),
                                     "stopped": self.desktop_actor.stopped}
        pet.open_settings.connect(self.show_settings)
        pet.request_critique.connect(self.trigger_manual_critique)
        pet.ask_picture.connect(self.picture.from_menu)
        pet.open_full_control.connect(self._open_full_control)
        pet.see_picture.connect(self.picture.show_last)
        pet.user_replied.connect(self.handle_user_reply)
        pet.interaction_dialog.opened.connect(self.engine.expect_reply)
        pet.bubble.reply_bar.hovered.connect(self.engine.expect_reply)
        pet.toggle_tts.connect(self.toggle_tts)
        pet.toggle_auto.connect(self.toggle_auto)
        pet.toggle_step_back.connect(self.toggle_step_back)
        pet.toggle_click_through.connect(self.toggle_click_through)
        pet.toggle_voice_only.connect(self.toggle_voice_only)
        if self._click_through:
            click_through.apply(pet, True)
        pet.toggle_live_watch.connect(lambda: self.live.toggle())
        pet.enter_sleep_mode.connect(self._enter_sleep_from_pet)
        pet.quit_app.connect(self.quit)
        if hasattr(pet, "toggle_lock_move"):
            pet.toggle_lock_move.connect(self.toggle_move_lock)
        if hasattr(pet, "focus_arrived"):
            pet.focus_arrived.connect(self._on_focus_arrived)
        if hasattr(pet, "voice_input_start"):
            pet.voice_input_start.connect(self._start_voice_input)
            pet.voice_input_start.connect(self.engine.expect_reply)
        if hasattr(pet, "voice_input_stop"):
            pet.voice_input_stop.connect(self._finish_voice_recording)
        if hasattr(pet, "dev_action_requested"):
            pet.dev_action_requested.connect(self._handle_dev_action)
        touch.listen(self, pet)
        if hasattr(pet, "wake_from_sleep"):
            pet.wake_from_sleep.connect(lambda: self.set_sleep_mode(False) if self._is_sleeping else None)

    def _handle_dev_action(self, action: str):
        if action == "restore_windows":
            from perception.window_interaction import restore_moved_windows
            cnt = restore_moved_windows()
            msg = tr("已帮你把 {cnt} 个被移动的窗口放回原位喵~", cnt=cnt) if cnt > 0 else tr("目前没有需要恢复原位的窗口喵~")
            self.logger.info(f"[DevAgent] {msg}")
            self.critique_ready.emit(f"[relieved] {msg}")
        elif action == "abort_all":
            self.desktop_actor.stop()
            self.click_consent.cancel()
            if self._code_dialog:
                self._code_dialog.finish(code_idea_dialog.NO)
            self.pointer_overlay.clear()
            if hasattr(self.pet, "abort_dev_actions"):
                self.pet.abort_dev_actions()
            self.critique_ready.emit(tr("[relieved] 已紧急停止所有 Dev 互动动作喵！"))
        elif action == "resume":
            self.desktop_actor.resume()
            self.critique_ready.emit(tr("[happy] 好耶，本喵又可以动手啦，不过还是会先问你的喵~"))

    @staticmethod
    def _to_logical(x: float, y: float) -> QPoint:
        """A physical desktop pixel (screenshots, the mouse) in Qt's own coordinates."""
        for s in QGuiApplication.screens():
            g, k = s.geometry(), s.devicePixelRatio() or 1.0
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k:
                return QPoint(int(round(g.x() + (x - g.x()) / k)), int(round(g.y() + (y - g.y()) / k)))
        return QPoint(int(x), int(y))

    @staticmethod
    def _on_screenshot(spot, region) -> tuple:
        """A spot (0..1 of the screenshot) in physical desktop pixels."""
        return (int(region["left"] + spot[0] * region["width"]), int(region["top"] + spot[1] * region["height"]))

    def _dispatch_dev_tags(self, text: str) -> tuple:
        """(text without [WANT] [POINT] [CLICK] [CARRY_WINDOW], whether she is about to click something)."""
        carry = "[CARRY_WINDOW]" in text
        clean, tags = desktop_want.parse_tags(text)
        shot, self._click_shot = self._click_shot, None      # only an answer to the user has one
        desk, self._desktop_shot = self._desktop_shot, None
        asked, self._system_for = self._system_for, None
        cfg = self.config_mgr
        if not (cfg.get("dev_desktop_agent_enabled", False) and cfg.get("dev_agent_disclaimer_accepted", False)):
            return clean, False
        if carry and cfg.get("window_carry_enabled", False) and hasattr(self.pet, "trigger_window_carry"):
            self.pet.trigger_window_carry()
        if tags.get("want") and self.engine.may_click():
            self._want = desktop_want.Want(tags["want"])
            self.logger.scene(f"她想点开看看：「{tags['want']}」（等主人答应）")
        if tags.get("danmu") and shot and shot.get("danmu"):
            why = self._ask_danmu(tags["danmu"], shot)
            if not why:
                return clean, True
            self.logger.warning(f"没有发弹幕：{why}。")
            return f"{clean}（这次没发：{why}）", False
        if tags.get("open") and desk:
            why = self._ask_open(tags["open"], desk)
            if not why:
                return clean, True
            self.logger.warning(f"没有打开桌面上的「{tags['open']}」：{why}。")
            return f"{clean}（这次没打开：{why}）", False
        if tags.get("sys") and asked:
            why = self._ask_system(tags["sys"], asked)
            if not why:
                return clean, self.click_consent.pending()
            self.logger.warning(f"没有做系统操作：{why}。")
            return f"{clean}（这次没做：{why}）", False
        if tags.get("click") and shot:
            why = self._ask_click(tags["click"], shot)
            if not why:
                return clean, True
            self.logger.warning(f"没有点「{tags['click'][2]}」：{why}。")
            clean = f"{clean}（这次没点：{why}）"
        if tags.get("point") and self._intent_region:
            p = self._to_logical(*self._on_screenshot(tags["point"], self._intent_region))
            self.pointer_overlay.point_at(p.x(), p.y(), label=tags["point"][2] or "这里喵！", duration_ms=5000)
        return clean, False

    def _ask_click(self, spot, shot: dict) -> str:
        """She answered the user that she will open something: circle it, then ask or count down.
        Returns why not, or ""."""
        what = spot[2] or "这个"
        x, y = self._on_screenshot(spot, shot["region"])
        if self.desktop_actor.stopped:
            return "已经紧急停止，在右键菜单「互动」里可以恢复"
        window = self.desktop_actor.look_under(x, y)
        element, secret = element_at(x, y) if window.get("hwnd") else ("", False)
        verdict, why = judge(window, element, secret, what, self.config_mgr.get("dev_agent_permission_level", "observe_only"),
                             refused=desktop_want.says_no(shot["comment"]), blocklist=self.activity.blocklist())
        if verdict == "no":
            return why
        if not shot.get("over") and self._screen_changed(x, y, shot):
            return "画面已经变了"
        if verdict == "auto" and window_at(x, y).get("is_self"):
            verdict, why = "ask", "她自己挡在前面，看不准那里是什么"
        self.logger.info(f"她要点开「{what}」({x}, {y})，" + (f"先问主人：{why}。" if verdict == "ask" else "倒数中，按 Esc 可以取消。"))
        p = self._to_logical(x, y)
        wait = int((ASK_SECONDS if verdict == "ask" else COUNTDOWN) * 1000)
        self.pointer_overlay.point_at(p.x(), p.y(), label=what, duration_ms=wait + 500)
        if shot.get("over"):
            shot = {**shot, "aim": self._aim_at_button(x, y, what, window, shot)}
        text = f"让她点「{what}」吗？" if verdict == "ask" else f"她要点「{what}」"

        def answered(yes):
            self.pointer_overlay.clear()
            if yes == OTHER:
                self._always_count_down()
            if yes and shot.get("over"):
                QTimer.singleShot(150, lambda: self._click_player(x, y, window, what, shot))
            elif yes:                               # once the circle is off the screen
                QTimer.singleShot(150, lambda: self._click_now(x, y, window["hwnd"], what, shot))
            else:
                self.logger.info(f"没有点「{what}」：主人没有同意。")
        self.click_consent.start(text, p, verdict == "ask", answered, other="以后自动点" if self._asks_by_setting(verdict) else "")
        return ""

    def _asks_by_setting(self, verdict: str) -> bool:
        return verdict == "ask" and self.config_mgr.get("dev_agent_permission_level") == "confirm_each"

    def _always_count_down(self):
        self.config_mgr.save({"dev_agent_permission_level": "trusted_auto"})
        self.logger.info("主人选了以后倒数 3 秒自动点（设置中心可以改回来）。")

    def _ask_open(self, name: str, desk: dict) -> str:
        """She answered the user that she will open something on the desktop: circle its icon if it can be
        seen, then ask or count down. Returns why not, or ""."""
        if self.desktop_actor.stopped:
            return "已经紧急停止，在右键菜单「互动」里可以恢复"
        item = desktop_items.find(desk["items"], name)
        if item is None:
            return "桌面上没有找到它"
        verdict, why = desktop_items.judge_open(item, self.config_mgr.get("dev_agent_permission_level", "observe_only"),
                                                refused=desktop_want.says_no(desk["comment"]))
        if verdict == "no":
            return why
        self.logger.info(f"她要打开桌面上的「{item.name}」（{item.kind}），"
                         + (f"先问主人：{why}。" if verdict == "ask" else "倒数中，按 Esc 可以取消。"))
        spot = desktop_items.spot_of(item, desk["spots"])
        if spot:
            p = self._to_logical(*spot)
            wait = int((ASK_SECONDS if verdict == "ask" else COUNTDOWN) * 1000)
            self.pointer_overlay.point_at(p.x(), p.y(), label=item.name[:20], duration_ms=wait + 500)
            if hasattr(self.pet, "apply_intent"):
                self.pet.apply_intent({"do": "none"}, spot)              # she looks at it
        else:
            p = self.pet.geometry().center()
        shown = item.name if len(item.name) <= 30 else item.name[:29] + "…"
        text = f"让她打开{item.kind}「{shown}」吗？" if verdict == "ask" else f"她要打开「{shown}」"

        def answered(yes):
            self.pointer_overlay.clear()
            if yes == OTHER:
                self._always_count_down()
            if yes:
                self._open_now(item)
            else:
                self.logger.info(f"没有打开「{item.name}」：主人没有同意。")
        self.click_consent.start(text, p, verdict == "ask", answered, yes="让她开",
                                 other="以后自动开" if self._asks_by_setting(verdict) else "")
        return ""

    def _ask_system(self, tags, asked: dict, done: str = "") -> str:
        """The user wants something done to the computer: at once if it is easily undone, else after a
        countdown or a yes. Returns why not, or "". done: what she says afterwards."""
        if self.desktop_actor.stopped:
            return "已经紧急停止，在右键菜单「互动」里可以恢复"
        orders = system_actions.pick(tags)
        if not orders:
            return "这个本喵不会"
        window, level = asked["window"], self.config_mgr.get("dev_agent_permission_level", "observe_only")
        verdicts = [system_actions.judge(k, level, desktop_want.says_no(asked["comment"]), window.get("scene") == "game") for k, _ in orders]
        for wanted in ("no", "ask", "count", "now"):            # the strictest of them counts
            verdict, why = next((v for v in verdicts if v[0] == wanted), ("", ""))
            if verdict:
                break
        if verdict == "no":
            return why
        if window.get("is_self") and any(system_actions.ACTIONS[k].how == "window" for k, _ in orders):
            return "没看清你说的是哪个窗口，先点一下那个窗口再叫我"
        if any(k.startswith("tab_") for k, _ in orders) and process_stem(window.get("process", "")) not in BROWSERS:
            return "前面的窗口不是浏览器"
        what = "、".join(system_actions.title(*o) for o in orders)
        if any(k in ("window_close", "tab_close") for k, _ in orders) and window.get("title"):
            what += f"「{window['title'][:24]}」"
        if verdict == "now":
            self._do_system(orders, window, done)
            return ""
        self.logger.info(f"她要{what}，" + (f"先问主人：{why}。" if verdict == "ask" else "倒数中，按 Esc 可以取消。"))

        def answered(yes):
            if yes == OTHER:
                self._always_count_down()
            if yes:
                self._do_system(orders, window, done)
            else:
                self.logger.info(f"没有{what}：主人没有同意。")
        self.click_consent.start(f"让她{what}吗？" if verdict == "ask" else f"她要{what}", self.pet.geometry().center(), verdict == "ask",
                                 answered, yes="可以", other="以后不用问" if self._asks_by_setting(verdict) else "")
        return ""

    def _do_system(self, orders, window: dict, done: str = ""):
        def worker():
            time.sleep(0.3)                         # the box the user typed in is closing
            for key, number in orders:
                if self.desktop_actor.stopped:
                    return
                what = system_actions.title(key, number)
                why = system_actions.run(key, number, window.get("hwnd") or 0)
                if why:
                    self.logger.warning(f"没有做成「{what}」：{why}。")
                    self.critique_ready.emit(f"[helpless] 欸，「{what}」没弄成喵，{why}…")
                    return
                self.logger.info(f"[DevAgent] {what}")
                time.sleep(0.4)
            if done:
                self.critique_ready.emit(done)
        threading.Thread(target=worker, daemon=True).start()

    def _open_now(self, item):
        if self.desktop_actor.stopped:
            return
        self._want = None
        self._opened_turn += 1
        before = front_window_info()
        front = (before.get("hwnd"), before.get("title"), self._opened_turn)

        def worker():                               # a network drive or a virus scan may take its time
            why = desktop_items.open_item(item)
            if why:
                self.logger.warning(f"没有打开「{item.name}」：{why}。")
                self.critique_ready.emit(f"[helpless] 欸，没打开喵，{why}…")
                return
            self.logger.info(f"[DevAgent] 打开了桌面上的「{item.name}」")
            # What is in the user's own papers and folders is only looked at if she looks at everything anyway
            if self.auto_mode or item.kind not in (desktop_items.DOCUMENT, desktop_items.FOLDER, desktop_items.OTHER, desktop_items.SCRIPT):
                self.opened_on_desktop.emit(item.name, front)
        threading.Thread(target=worker, daemon=True).start()

    def _wait_for_opened(self, what: str, front: tuple, tries: int = 6):
        """Programs take a while to show their window: she says nothing about the one that was there before."""
        if front[2] != self._opened_turn:
            return
        info = front_window_info()
        if (info.get("hwnd"), info.get("title")) == front[:2] or info.get("is_self") or not info.get("title") or desktop_items.is_desktop(info):
            if tries:
                QTimer.singleShot(2500, lambda: self._wait_for_opened(what, front, tries - 1))
            return
        QTimer.singleShot(2000, lambda: self._look_at_opened(what, front[2]))

    DANMU_ASK_SECONDS = 40.0      # to read it, too

    def _ask_danmu(self, tag, shot: dict) -> str:
        """She proposes a bullet comment: show it word for word, and send it only after a yes.
        Returns why not, or ""."""
        text = tag[2]
        x, y = self._on_screenshot(tag, shot["region"])
        if self.desktop_actor.stopped:
            return "已经紧急停止，在右键菜单「互动」里可以恢复"
        window = self.desktop_actor.look_under(x, y)
        why = judge_danmu(window, self.desktop_actor.control_under(x, y),
                          self.config_mgr.get("dev_agent_permission_level", "observe_only"), self.activity.blocklist())
        if why:
            return why
        self.logger.info(f"她想发弹幕「{text}」({x}, {y})，等主人同意。")
        p = self._to_logical(x, y)
        self.pointer_overlay.point_at(p.x(), p.y(), label="弹幕输入框", duration_ms=int(self.DANMU_ASK_SECONDS * 1000) + 500)

        def send():
            self._danmu_asked = None
            QTimer.singleShot(150, lambda: self._send_danmu(x, y, window["hwnd"], text))
        self._danmu_asked = (time.time(), send)     # "发吧" is a yes too, though speaking closes the bar

        def answered(answer):
            self.pointer_overlay.clear()
            if answer == OTHER:
                self.handle_user_reply("换一句弹幕吧，刚才那句不太合适")
            elif answer:                            # once the circle is off the screen
                send()
            else:
                self.logger.info("还没有发弹幕：主人没有点「发送」。")
        self.click_consent.start(f"用您的账号发弹幕：「{text}」", p, True, answered, yes="发送", other="换一句",
                                 seconds=self.DANMU_ASK_SECONDS)
        return ""

    DANMU_RESULTS = {"sent": "[happy] 「{text}」发出去啦喵！",
                     "typed": "[confident] 字已经帮你打好啦，{why}，主人自己按一下回车就能发喵~",
                     "unsure": "[helpless] 本喵按了发送，可是{why}，可能是没登录或者发太快了，主人看一眼喵~",
                     "no": "[helpless] 弹幕没发出去喵，{why}…"}

    def _send_danmu(self, x: int, y: int, hwnd: int, text: str):
        def worker():
            try:
                result, why = self.desktop_actor.send_danmu(x, y, hwnd, text)
            except Exception as e:
                self.logger.error(f"发弹幕出错: {e}")
                result, why = "no", "出了点问题"
            if result != "sent":
                self.logger.warning(f"弹幕「{text}」没有确认发出（{result}）：{why}。")
            self.critique_ready.emit(relationship.say(self.DANMU_RESULTS[result]).format(text=text, why=why))
        threading.Thread(target=worker, daemon=True).start()

    def _screen_changed(self, x: int, y: int, shot: dict) -> bool:
        """Whether the target no longer looks as on the screenshot; not told while she stands in front of it."""
        return not window_at(x, y).get("is_self") and looks_changed(shot["jpeg"], shot["region"], x, y)

    def _aim_at_button(self, x: int, y: int, what: str, window: dict, shot: dict):
        """Looks at an enlarged piece of the picture for the exact place of a small player button, while the
        countdown runs: next to it is the progress bar. Returns what waits for the place (None: not found),
        or None if she clicks on the picture itself, which is large enough."""
        r = shot["region"]
        height = (y - r["top"]) / max(1, r["height"])
        if desktop_want.toggles_play(what, shot["comment"]) and not desktop_want.is_live(window.get("title", "")) and 0.15 < height < 0.7:
            return None
        found = []

        def look():
            try:
                image, part = enlarge(shot.get("full") or shot["jpeg"], r, x, y)
                spot = self.engine.locate_button(image, what)
                if spot:
                    found.append((int(part["left"] + spot[0] * part["width"]), int(part["top"] + spot[1] * part["height"])))
            except Exception as e:
                self.logger.error(f"找按钮的位置时出错: {e}")
        t = threading.Thread(target=look, daemon=True)
        t.start()

        def wait():
            t.join(self.AIM_SECONDS)
            return found[0] if found else None
        return wait

    AIM_SECONDS = 10.0            # after the countdown; it usually has the place by then

    def _click_player(self, x: int, y: int, window: dict, what: str, shot: dict):
        def worker():
            nonlocal x, y
            if shot.get("aim"):
                turn, spot = self._opened_turn, shot["aim"]()
                if turn != self._opened_turn:
                    return                      # the user said something else meanwhile
                if spot is None:
                    self.logger.warning(f"没有点「{what}」：放大以后没有找到这个按钮。")
                    self.critique_ready.emit("[helpless] 唔，本喵没看准按钮在哪，怕点歪，就先没点喵~")
                    return
                x, y = spot
            try:
                ok, why = self.desktop_actor.click_player(x, y, window, shot["over"], what)
            except Exception as e:
                ok, why = False, f"出了点问题 ({e})"
            if not ok:
                self.logger.warning(f"没有点「{what}」：{why}。")
                self.critique_ready.emit("[helpless] 欸，画面变了，本喵怕点错，就先没点喵~")
        self._want = None
        threading.Thread(target=worker, daemon=True).start()

    def _click_now(self, x: int, y: int, hwnd: int, what: str, shot: dict):
        changed = self._screen_changed(x, y, shot)
        if not changed:
            cx, cy = screens.spot(x, y)
            self.guide_overlay.highlight_box((cx - 26, cy - 26, 52, 52), label=what or "", tone="accent", duration_ms=1600)
        ok, why = (False, "画面已经变了") if changed else self.desktop_actor.click(x, y, hwnd, what)
        if not ok:
            self.logger.warning(f"没有点「{what}」：{why}。")
            self.critique_ready.emit("[helpless] 欸，画面变了，本喵怕点错，就先没点喵~")
            return
        self._want = None
        self._opened_turn += 1
        turn = self._opened_turn
        QTimer.singleShot(self.OPEN_WAIT_MS, lambda: self._look_at_opened(what, turn))

    OPEN_WAIT_MS = 4500           # for the page to load

    def _look_at_opened(self, what: str, turn: int, tries: int = 4):
        """After her click: remember what she is watching, and say something about it."""
        if turn != self._opened_turn:
            return                              # the user has moved on ("换一个")
        if self._is_analyzing or self._voice_recording or self._voice_transcribing or self.click_consent.pending():
            if tries:
                QTimer.singleShot(3000, lambda: self._look_at_opened(what, turn, tries - 1))
            return
        info = front_window_info()
        title, process = info.get("title", ""), info.get("process", "")
        if info.get("is_self") or not title or is_private(process, title, self.activity.blocklist()):
            return
        self.engine.watching = desktop_want.Watching(what, title)
        self.logger.scene(f"正在看她点开的「{what}」：{title}")
        self._start_critique_task(info["scene"], title, process, rect=info.get("rect"), force=True, opened=what)

    def _enter_sleep_from_pet(self):
        self.set_sleep_mode(True)

    def _cycle_next_outfit(self):
        if self.pet and hasattr(self.pet, "cycle_next_outfit"):
            self.pet.cycle_next_outfit()

    def _set_pet_thinking(self, thinking: bool):
        if self.pet and hasattr(self.pet, "set_thinking"):
            self.pet.set_thinking(thinking)

    def switch_pet_mode(self, new_mode: str):
        new_mode = "static" if str(new_mode).strip().lower() == "static" else "dynamic"
        if new_mode == self.pet_mode:
            return

        old_pet = self.pet
        old_pos = old_pet.pos() if old_pet else None
        was_visible = old_pet.isVisible() if old_pet else False

        # Tear down old pet and free its textures
        if old_pet is not None:
            try:
                old_pet.hide()
                if hasattr(old_pet, "bubble") and old_pet.bubble:
                    old_pet.bubble.hide()
                    old_pet.bubble.close()
                if hasattr(old_pet, "interaction_dialog") and old_pet.interaction_dialog:
                    old_pet.interaction_dialog.hide()
                    old_pet.interaction_dialog.close()
                if hasattr(old_pet, "face_capture"):
                    old_pet.face_capture.stop()
                old_pet.close()
                old_pet.deleteLater()
            except Exception as e:
                self.logger.warning(f"切换模式清理旧立绘时出错: {e}")

        self.pet = None
        gc.collect()
        if sys.platform == "win32":
            try:
                ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
            except Exception:
                pass

        # Create & bind new pet widget
        self.pet_mode = new_mode
        new_pet = create_pet_widget(new_mode, self.config_mgr)
        self.pet = new_pet
        self._bind_pet_signals(new_pet)

        if old_pos is not None:
            screen_obj = QGuiApplication.screenAt(old_pos) or QGuiApplication.primaryScreen()
            if screen_obj:
                geom = screen_obj.availableGeometry()
                nx = max(geom.x(), min(old_pos.x(), geom.x() + geom.width() - new_pet.width()))
                ny = max(geom.y(), min(old_pos.y(), geom.y() + geom.height() - new_pet.height()))
                new_pet.move(nx, ny)
            else:
                new_pet.move(old_pos)

        sprite_on = self._sprite_on() and not self._is_sleeping
        new_pet.set_sprite_enabled(sprite_on)
        if sprite_on and (was_visible or True):
            new_pet.show()
            new_pet.raise_()

        mode_label = "动态立绘模式" if new_mode == "dynamic" else "经典静态立绘模式"
        self.logger.info(f"已热切换至{mode_label}！")

    def _show_qq_group_popup(self):
        try:
            from ui.qq_group_dialog import QQGroupPopupDialog
            self._qq_popup = QQGroupPopupDialog(config_mgr=self.config_mgr)
            TitleBar(self._qq_popup)
            self._qq_popup.show()
            self._qq_popup.raise_()
        except Exception as e:
            self.logger.warning(f"弹出 QQ 群提示失败: {e}")

    def _check_update_on_startup(self):
        try:
            from update_checker import UpdateChecker
            self._startup_checker = UpdateChecker(current_version=VERSION, parent=self)
            def on_finished(data, is_newer, err):
                if is_newer and not err:
                    new_tag = data.get("tag_name") or ""
                    body = data.get("body") or ""
                    self.logger.info(f"发现新版本 {new_tag}！")
                    try:
                        from ui.update_dialog import UpdateDialog
                        update_mode = self.config_mgr.get("auto_update_mode", "download_prompt")
                        self._startup_update_dlg = UpdateDialog(
                            preloaded_data=data,
                            update_mode=update_mode,
                        )
                        TitleBar(self._startup_update_dlg)
                        self._startup_update_dlg.show()
                        self._startup_update_dlg.raise_()
                    except Exception as e:
                        self.logger.warning(f"弹出更新窗口失败: {e}")
                    def summarize_and_notify():
                        summary = ""
                        try:
                            summary = self.engine.summarize_release_notes(new_tag, body)
                        except Exception:
                            pass
                        if summary:
                            msg = tr("[HAPPY] 发现新版本 {new_tag}！{summary} 有问题欢迎加 QQ 群 1135775083 反馈哦~", new_tag=new_tag, summary=summary)
                        else:
                            msg = tr("[HAPPY] 发现新版本 {new_tag} 啦！快去托盘或设置中心更新吧，有问题欢迎加 QQ 群 1135775083 反馈~", new_tag=new_tag)
                        self.critique_ready.emit(msg)
                    threading.Thread(target=summarize_and_notify, daemon=True).start()
                elif self.config_mgr.get("show_qq_group_popup", True):
                    self._show_qq_group_popup()
            self._startup_checker.check_finished.connect(on_finished)
            self._startup_checker.check_async()
        except Exception as e:
            self.logger.warning(f"后台检查更新出错: {e}")
            if self.config_mgr.get("show_qq_group_popup", True):
                self._show_qq_group_popup()

    def show_settings(self, page: str = ""):
        """page: the (Chinese) name of the page to open it at."""
        if not self.settings_win.isVisible():      # (open already: keep ticks not saved yet)
            self.settings_win.sync_move_settings()
        if page:
            self.settings_win.open_page(page)
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def _on_appearance_preview(self, height: int, bubble_scale: int, bubble_font_size: int):
        if self._sprite_on():
            self.pet.update_size(height)
            self.pet.show()
            self.pet.raise_()
        if hasattr(self.pet, "bubble") and hasattr(self.pet.bubble, "apply_style_settings"):
            self.pet.bubble.apply_style_settings(bubble_scale=bubble_scale, bubble_font_size=bubble_font_size)
        if self.config_mgr.get("enable_bubble", True) and self.config_mgr.get("enable_pet_sprite", True):
            self.pet.show_critique(
                tr("实时预览：立绘 {height}px · 泡泡 {bubble_scale}% · 字体 {bubble_font_size}pt喵~", height=height, bubble_scale=bubble_scale, bubble_font_size=bubble_font_size),
                duration_ms=5000,
            )

    def reload_settings(self):
        self.config_mgr.load()
        cfg = self.config_mgr.config
        self.tray.write_labels()                # (the language may have changed)
        self.picture.name_entry()
        self.pet.interaction_dialog.write_labels()
        self._auto_paused = self._auto_paused and bool(cfg.get("auto_mode", True))
        self.auto_mode = cfg.get("auto_mode", True) and not self._auto_paused
        self.rate_limiter.cooldown_seconds = float(cfg.get("cooldown_seconds", 45))
        self.rate_limiter.adaptive = bool(cfg.get("smart_talk_enabled", True))

        self.speaker.update_config(
            voice=cfg.get("tts_voice", "zh-CN-XiaoyiNeural"),
            rate=cfg.get("tts_rate", "+10%"),
            pitch=cfg.get("tts_pitch", "+10Hz"),
            enabled=cfg.get("enable_tts", True),
            engine_type=cfg.get("tts_engine", "edge_tts"),
            api_url=cfg.get("tts_api_url", ""),
            api_key=cfg.get("tts_api_key", ""),
            model=cfg.get("tts_model", ""),
            gemini_api_key=cfg.get("api_key", ""),
            gemini_voice=cfg.get("gemini_tts_voice", "Aoede"),
            gemini_model=cfg.get("gemini_tts_model", "gemini-3.8-flash-tts"),
            hachimic_url=cfg.get("hachimic_url", "http://127.0.0.1:8794"),
            hachimic_voice=cfg.get("hachimic_voice", "kimi"),
            hachimic_speed=cfg.get("hachimic_speed", 1.0),
            volume=cfg.get("tts_volume", 100)
        )

        # Hot-switch render mode if changed
        target_mode = str(cfg.get("pet_mode", "dynamic")).strip().lower()
        if target_mode not in ("dynamic", "static"):
            target_mode = "dynamic"
        if target_mode != self.pet_mode:
            self.switch_pet_mode(target_mode)
        else:
            new_height = int(cfg.get("target_height", 250))
            self.pet.update_size(new_height)
            if hasattr(self.pet, "bubble") and hasattr(self.pet.bubble, "apply_style_settings"):
                self.pet.bubble.apply_style_settings()
            if hasattr(self.pet, "set_dynamic_fps"):
                self.pet.set_dynamic_fps(int(cfg.get("dynamic_fps", 15)))
            sprite_on = self._sprite_on()
            if sprite_on:
                if hasattr(self.pet, "reload_textures"):
                    self.pet.reload_textures()
                elif hasattr(self.pet, "reload_outfits"):
                    self.pet.reload_outfits()
            self.pet.set_sprite_enabled(sprite_on)

        # Walking or flying ticked in the settings: she may move. Both unticked: remember what was on
        # for 恢复移动 in the menu.
        before, self._move_settings = self._move_settings, self.config_mgr.move_settings()
        if any(self._move_settings):
            if self.config_mgr.get("move_locked", False):
                self.config_mgr.save({"move_locked": False})
                self._sync_move_lock()
        elif any(before):
            self.config_mgr.save({"move_restore": list(before)})
        if hasattr(self, "hotkeys"):
            self.hotkeys.update_voice_hotkey(cfg.get("voice_hotkey", "Ctrl+F1"))
            self.hotkeys.update_picture_hotkey(cfg.get("picture_hotkey", "Ctrl+Alt+S"))

    # Scenes she may comment on by herself (a critique asked for always works)
    SCENE_SWITCHES = {
        "game": ("comment_on_games", "打游戏战况锐评"),
        "video": ("comment_on_videos", "看视频/直播弹幕互动"),
        "work": ("comment_on_work", "码字/写代码摸鱼抓包"),
    }

    def _check_desktop_state(self):
        info = None
        if self.activity.enabled():
            info = get_foreground_window_info()
            self.activity.feed(info)
        else:
            self.activity.feed({})              # closes a running session when it was just turned off
        if getattr(self, "_is_sleeping", False) or not self.auto_mode or self._is_analyzing or self._voice_recording or self._voice_transcribing or live_of(self):
            return
        if self.click_consent.pending() or companion.keeps_quiet(self):     # she would talk about her own countdown
            return
        info = info or get_foreground_window_info()
        scene = info["scene"]
        title = info["title"]
        proc = info["process"]
        if info.get("is_self", False):
            self._note_auto_pause(f"前台是哈Gemi自己的窗口「{title or '桌宠'}」，她不点评自己")
            return
        if not title:
            self._note_auto_pause("读不到前台窗口（可能锁屏、电脑休眠或屏幕关闭）")
            return
        if shows_keys(proc, title):
            self._note_auto_pause("配置文件开着，里面有 API Key，她不看")
            return
        if is_private(proc, title, self.activity.blocklist()):
            self._note_auto_pause("前台像是隐私窗口（登录、密码、银行、邮箱等），她不看")
            return
        if self._game_hwnd and not self.speaker.enabled:
            self._note_auto_pause("退到后台了，语音也关着，说了主人也不知道")
            return
        switch, label = self.SCENE_SWITCHES.get(scene, (None, ""))
        if switch and not bool(self.config_mgr.get(switch, True)):
            self._note_auto_pause(f"设置里关掉了「{label}」")
            return
        if self.rate_limiter.adaptive and scene not in ("video", "game"):
            idle = last_input_idle_seconds()        # films and gamepads leave the keyboard alone too
            if idle is not None and idle >= self.AWAY_SECONDS:
                self._note_auto_pause("主人离开了电脑（一段时间没有碰键盘鼠标）")
                return
        self._note_auto_pause(None)

        if self.rate_limiter.should_trigger_auto(scene, title, proc):
            walk_on, fly_on = self.config_mgr.move_modes()
            if self.pet_mode == "dynamic" and hasattr(self.pet, "move_to_focus") and (walk_on or fly_on) and not getattr(self.pet, "_nav_state", None):
                import random
                from perception.focus_navigator import pick_focus_target
                screen_obj = self.pet.screen() or QGuiApplication.primaryScreen()
                if screen_obj:
                    geom = screen_obj.availableGeometry()
                    prefer_walk = (not fly_on) or (walk_on and random.random() < 0.4)
                    tx, ty, sub_rect = pick_focus_target(
                        info.get("rect"), geom.x(), geom.y(), geom.width(), geom.height(),
                        self.pet.width(), self.pet.height(), current_y=self.pet.y(), prefer_bottom_walk=prefer_walk
                    )
                    if not walk_on and abs(ty - self.pet.y()) < 140:
                        pass
                    else:
                        self.rate_limiter.record_critique(scene, title, proc)
                        self._pending_focus_ctx = (scene, title, proc)
                        self.logger.scene(f"准备移动至焦点局部区域观察: [{scene}] {title} -> ({tx}, {ty}) 区域={sub_rect}")
                        self.pet.move_to_focus(tx, ty, focus_rect=sub_rect)
                        return
            self.logger.scene(f"自动捕获场景: [{scene}] 窗口: {title} ({proc})")
            self._start_critique_task(scene, title, proc, rect=info.get("rect"), auto=True)

    PRIVATE_AGAIN_SECONDS = 30.0  # asked again within this time, she does look at a private window
    AWAY_SECONDS = 180.0          # no keyboard or mouse for this long: nobody is there to talk to
    AUTO_PAUSE_LOG_AFTER = 10.0   # seconds; a quick click on the pet is not worth a log line

    def _note_auto_pause(self, reason):
        """Log when auto-observation keeps being skipped, and why; log again when it resumes.

        reason: why this check was skipped, or None when the foreground is a normal window."""
        now = time.time()
        cur = self._auto_pause
        if reason is None:
            if cur is not None and cur["logged"]:
                gone = int(now - cur["since"])
                self.logger.info(f"自动观察恢复（暂停了 {gone // 60} 分 {gone % 60} 秒）。")
            self._auto_pause = None
            return
        if cur is None:
            cur = self._auto_pause = {"reason": reason, "since": now, "logged": False}
        elif cur["reason"] != reason:
            cur["reason"] = reason
            if cur["logged"]:
                self.logger.info(f"自动观察仍暂停：{reason}。")
        if not cur["logged"] and now - cur["since"] >= self.AUTO_PAUSE_LOG_AFTER:
            cur["logged"] = True
            self.logger.info(f"自动观察暂停：{reason}。")

    def _on_focus_arrived(self, sub_rect):
        if (not self._pending_focus_ctx or self.click_consent.pending() or self._is_analyzing or self._voice_recording or self._voice_transcribing
                or companion.keeps_quiet(self)):
            self._pending_focus_ctx = None
            return
        ctx = self._pending_focus_ctx
        self._pending_focus_ctx = None
        info = get_foreground_window_info()
        if not is_private(info.get("process", ""), info.get("title", ""), self.activity.blocklist()):     # (opened while she was on her way)
            scene, title, proc = ctx
        else:
            scene = info.get("scene", "general")
            title = info.get("title", "")
            proc = info.get("process", "")
        self.logger.scene(f"抵达焦点位置，开始局部锐评: [{scene}] {title} 区域={sub_rect}")
        self._start_critique_task(scene, title, proc, rect=sub_rect, force=True, auto=True)

    def trigger_manual_critique(self):
        if live_of(self) and self.live.look_now():
            return
        if getattr(self, "_is_sleeping", False) or self._is_analyzing:
            return
        self.click_consent.cancel()
        info = get_foreground_window_info()
        if info.get("is_self", False):
            info["scene"] = "general"
            info["rect"] = None
        private = is_private(info["process"], info["title"], self.activity.blocklist())
        self.logger.info(f"手动快捷键召唤锐评: {'（隐私窗口）' if private else info['title']}")
        self._start_critique_task(info["scene"], info["title"], info["process"], rect=info.get("rect"), force=True)

    def _on_analyze_watchdog_timeout(self):
        if self._is_analyzing:
            self._stop_thinking()
            self.logger.warning("分析请求超时未返回，已自动解除锁定并恢复待机。")

    # ---- the user comes first ----
    def _stop_thinking(self):
        """The running request is void: its answer is dropped by its number."""
        self._analyze_seq += 1
        self._is_analyzing = False
        self._analyze_watchdog.stop()
        self._set_pet_thinking(False)

    def make_way_for_user(self) -> bool:
        """The user is about to speak, or has written something: every voice stops, and what she wanted to say of her own is
        void. An answer the user waits for still comes. True: recording may begin."""
        if live_of(self):                       # 陪看 has its own way of being interrupted
            return not self._is_analyzing
        if self._is_analyzing and not self._unanswered:
            self._stop_thinking()
        self._pending_focus_ctx, self._idle_thinking = None, False
        if hasattr(self.speaker, "cut_off"):
            self.speaker.cut_off()
        else:
            self.speaker.clear_queue()
            self.speaker.stop()
        if hasattr(self.pet, "stop_speaking"):
            self.pet.stop_speaking()
        if getattr(self, "second_pet", None):
            self.second_pet.hush()
        return True

    def _open_full_control(self):
        if self.auto_mode:
            self.auto_mode, self._auto_paused = False, True
            self.logger.info("进入全程操控模式，自动感知先暂停，退出后恢复（也可随时在菜单手动打开）。")
        self.full_control_bar.open_bar()

    def _full_control_left(self):
        """She looks and talks by herself again, unless the user switched that off."""
        if self._auto_paused:
            self.auto_mode, self._auto_paused = True, False
            self.logger.info("已退出全程操控，自动感知已恢复。")

    def _prewarm_fast_path(self):
        try:
            if str(self.config_mgr.get("asr_provider", "tencent") or "").strip() == "local_asr":
                from perception.local_asr import warm_up
                from perception.voice_controller import _language
                warm_up(_language(self.config_mgr))
        except Exception:
            pass
        try:
            self.engine.expect_reply()
        except Exception:
            pass

    def _on_answer(self, seq: int, text: str):
        if seq == self._analyze_seq:            # otherwise the user has said something since
            self._is_analyzing = False
            self._on_critique_ready(text)
            try:
                self.engine.expect_reply()      # recycle a warm agy process for quick follow-ups
            except Exception:
                pass

    def _start_critique_task(self, scene: str, title: str, proc: str, rect=None, force: bool = False, auto: bool = False,
                             opened: str = ""):
        """force: do not count it for the cooldown (already counted, or asked for by the user).
        auto: her own idea, so she may also decide that there is nothing to say.
        opened: what she has just clicked on."""
        if live_of(self):                       # she is watching along and talks there
            return
        if shows_keys(proc, title):
            self.logger.info("配置文件开着，里面有 API Key，这次不截图。")
            if not auto:
                self.critique_ready.emit("[guilty] 这个文件里有你的 API Key，本喵把眼睛捂上，不看喵！")
            return
        allow = None
        if is_private(proc, title, self.activity.blocklist()):
            asked, self._private_asked = getattr(self, "_private_asked", None), None
            if auto or not asked or asked[:2] != (proc, title) or time.time() - asked[2] > self.PRIVATE_AGAIN_SECONDS:
                if not auto:
                    self._private_asked = (proc, title, time.time())
                    self.logger.info("前台像是隐私窗口，没有截图；再按一次才看。")
                    self.critique_ready.emit("[shy] 这好像是隐私窗口，本喵先捂住眼睛喵。真要我看，就再叫我一次~")
                return
            allow = (proc, title)               # asked for twice: the user means it
        self._is_analyzing, self._unanswered = True, ""
        self._analyze_seq += 1
        seq = self._analyze_seq
        self._analyze_watchdog.start((self.engine.timeout + 15) * 1000)
        self._set_pet_thinking(True)
        if not force:
            self.rate_limiter.record_critique(scene, title, proc)
        silence = "never"
        if auto and self.rate_limiter.adaptive:
            silence = "allowed" if self.rate_limiter.may_stay_silent() else "over"

        def worker():
            try:
                max_w = 1440 if scene == "video" else 1280
                cap = capture_screen_jpeg(max_width=max_w, quality=80, crop_rect=rect, allow=allow)
                image_b64 = cap[1] if cap else None
                self._intent_region = last_capture_region() if cap else None

                text = self.engine.generate_critique(scene, title, proc, image_b64, silence=silence, opened=opened,
                                                     wanted=lambda: seq == self._analyze_seq)
                if seq != self._analyze_seq:
                    return
                if auto and is_failure(text) and self.engine.at_home():
                    self.logger.info("本机的模型没开或者没有回答，这次不说话。")
                    self.answer_ready.emit(seq, "")
                    return
                if silence != "never":
                    quiet, rest = split_silent(str(text or ""))
                    self.rate_limiter.record_outcome(quiet)
                    if quiet:
                        self.logger.scene("看了一眼，没有新鲜事，这次不说话。")
                        self.answer_ready.emit(seq, rest)   # no words: at most an action, no bubble
                        return
                if text and str(text).strip():
                    self.answer_ready.emit(seq, str(text))
                else:
                    self.answer_ready.emit(seq, tr("[relieved] 喵呜，这次没组织好语言，等会儿再看你喵~"))
            except Exception as e:
                self.logger.error(f"分析出错: {e}")
                self.answer_ready.emit(seq, tr("[shocked] 喵呜，网络开小差了喵…"))

        threading.Thread(target=worker, daemon=True).start()

    # ---- What she would change in the user's code (brain/code_ideas.py) ----
    CODE_TALK_SECONDS = 600.0

    def _wants_code_review(self, comment: str, info: dict) -> bool:
        coding = info.get("scene") == "work" or code_ideas.code_in_title(info.get("title", "")) or time.time() - self._code_at < self.CODE_TALK_SECONDS
        return (bool(self.config_mgr.get("code_ideas_enabled", False)) and self.engine._dev_agent_on()
                and code_ideas.asks_review(comment, coding))

    def _answered_about_code(self, comment: str) -> bool:
        """These words answer her open suggestion, or take the last one back."""
        if self._code_dialog:
            answer = code_ideas.answer_to_idea(comment)
            if answer:
                self._code_dialog.finish(answer)
                return True
        elif self._code_edit and time.time() - self._code_at < 3600 and code_ideas.asks_undo(comment):
            self._undo_code()
            return True
        return False

    def _review_code(self, comment: str, info: dict, seq: int):
        """Runs with _is_analyzing set for `seq`; ends in code_idea_ready."""
        folder = self.config_mgr.get("code_folder", "") or ""
        if not os.path.isdir(folder):
            self._is_analyzing = False
            self._analyze_watchdog.stop()
            self._set_pet_thinking(False)
            self._ask_code_folder(comment)
            return
        if self._code_dialog:
            self._code_dialog.finish(code_idea_dialog.NO)
        self._code_words, self._code_at, self._reviewing = comment, time.time(), seq
        self._analyze_watchdog.start((max(self.engine.timeout, 60) * 2 + 15) * 1000)
        avoid = tuple(self._code_refused[-5:])

        def worker():
            try:
                idea, why = self.engine.suggest_code(folder, info.get("title", ""), comment, avoid)
            except Exception as e:
                self.logger.error(f"锐评代码出错: {e}")
                idea, why = None, "出了点问题"
            if seq == self._analyze_seq:
                self._is_analyzing = False
                self.code_idea_ready.emit(idea, why)
        threading.Thread(target=worker, daemon=True).start()

    def _ask_code_folder(self, comment: str):
        def answered(yes):
            if not yes:
                return
            folder = QFileDialog.getExistingDirectory(None, "选择让她看代码的项目文件夹")
            if folder:
                self.config_mgr.save({"code_folder": folder})
                self.logger.info(f"主人让她看这个文件夹里的代码：{folder}")
                self.handle_user_reply(comment)
        self._on_critique_ready("[excited] 想听本喵锐评代码？先告诉我看哪个项目文件夹喵！")
        self.click_consent.start("选一个项目文件夹，她只读那里面的代码，看的那段会发给您选的 AI", self.pet.geometry().center(), True, answered,
                                 yes="选文件夹", seconds=40)

    def _on_code_idea(self, idea, why: str):
        if idea is None:
            self.logger.warning(f"这次没有给出改法：{why}。")
            self._on_critique_ready(f"[helpless] 唔，这次没改成喵，{why}~")
            return
        if self.desktop_actor.stopped:
            self._on_critique_ready("[helpless] 已经紧急停止啦，恢复以后本喵再说喵~")
            return
        self._on_critique_ready(idea.line)
        shown = idea._replace(line=split_emotion(idea.line)[1])
        self.logger.info(f"她想改 {idea.source.name} 第 {idea.start + 1} 行起的 {len(idea.old)} 行，等主人看对比。")
        self._code_dialog = code_idea_dialog.CodeIdeaDialog(shown, lambda answer: self._answer_code_idea(shown, answer),
                                                            self.pet.geometry().center())
        self._code_dialog.show()
        self._code_dialog.raise_()

    CODE_REFUSED = ("[angry] 哼！不改就不改，你会后悔的喵！", "[sad] 本喵想了好久的说…行吧，留着你的旧代码喵。",
                    "[smirk] 这次放过它，本喵记住这一行了喵~", "[helpless] 不懂猫的审美，没救了喵~")

    def _answer_code_idea(self, idea, answer: str):
        self._code_dialog, self._code_at = None, time.time()
        if answer != code_idea_dialog.YES:
            self._code_refused = (self._code_refused + [f"{idea.source.name}：{idea.line}"[:120]])[-5:]
            self.logger.info(f"主人没有同意改 {idea.source.name}。")
            if answer == code_idea_dialog.OTHER:
                self.handle_user_reply(self._code_words)
            elif not self.desktop_actor.stopped:
                self._on_critique_ready(random.choice(self.CODE_REFUSED))
            return
        edit, why = code_ideas.apply(idea, self.config_mgr.get("code_folder", "") or "", os.path.join(USER_DATA_DIR, "code_backups"))
        if edit is None:
            self.logger.warning(f"没有改 {idea.source.name}：{why}。")
            self._on_critique_ready(f"[helpless] 欸，没改成喵，{why}…")
            return
        self._code_edit = edit
        self.logger.info(f"主人同意了，已改 {edit.name}；原来的备份在 {edit.backup}")
        self._on_critique_ready("[excited] 改好啦喵！后悔的话说一声「改回来」~")
        self.click_consent.start(f"已经改了 {os.path.basename(edit.path)}，要改回来吗？", self.pet.geometry().center(), True,
                                 lambda yes: self._undo_code() if yes else None, yes="改回来", seconds=20)

    def _undo_code(self):
        edit, why = self._code_edit, "没有可以改回来的"
        if edit:
            why = code_ideas.undo(edit)
        if why:
            self.logger.warning(f"没有改回来：{why}。" + (f"原来的备份在 {edit.backup}" if edit else ""))
            self._on_critique_ready(f"[helpless] 改不回来喵，{why}，原来的备份在 code_backups 文件夹里~")
            return
        self._code_edit = None
        self.click_consent.cancel()
        self.logger.info(f"已把 {edit.name} 改回原样。")
        self._on_critique_ready("[sad] 改回去了喵…明明本喵的更可爱。")

    REPLY_TO_SECONDS = 600.0      # a reply this soon after her last line is about that line

    def _danmu_said_yes(self, comment: str) -> bool:
        """Sends the bullet comment she just proposed if these words are a yes to it."""
        asked, self._danmu_asked = self._danmu_asked, None      # anything else said is about something new
        if not asked or time.time() - asked[0] > self.DANMU_ASK_SECONDS + 20 or not desktop_want.says_send(comment):
            return False
        self.click_consent.cancel()
        self.logger.info(f"主人同意发弹幕: \"{comment}\"")
        asked[1]()
        return True

    def handle_user_reply(self, user_comment: str, context: dict = None):
        web = getattr(self, "web", None)
        if web and web.opens(user_comment):
            return
        self.make_way_for_user()
        user_comment = desktop_want.heard(user_comment)
        if self._danmu_said_yes(user_comment) or self._answered_about_code(user_comment) or companion.takes_reply(self, user_comment):
            return
        if getattr(self, "picture", None) and self.picture.takes_reply(user_comment):
            return
        hands = getattr(self, "hands", None)
        if hands and hands.takes(user_comment, context):
            return
        if live_of(self) and self.live.say(user_comment):
            return
        second = getattr(self, "second_pet", None)
        if second and second.takes_reply(user_comment):
            self.rate_limiter.user_engaged()
            return
        picture = getattr(self, "picture", None)
        if picture and picture.asking():
            picture.also(user_comment)
            return
        before = self._unanswered if self._is_analyzing else ""      # she answers that as well, in one go
        if before and self._reviewing == self._analyze_seq:
            before = ""
            self.pet.show_critique("代码先放一放，先回你这句。想看再叫我喵~")
        self._is_analyzing = True
        self._analyze_seq += 1
        seq = self._analyze_seq
        self._analyze_watchdog.start((self.engine.timeout + 15) * 1000)
        self._set_pet_thinking(True)
        line, said_at = self._last_line
        reply_to = line if time.time() - said_at <= self.REPLY_TO_SECONDS else ""
        self.click_consent.cancel()             # whatever the user says now comes first
        info = context or front_window_info()
        if info.get("is_self", False):
            info["scene"] = "general"
        self.logger.info(f"主人回复互动: \"{without_secrets(user_comment)}\"" + ("（上一句还没回，两句一起回）" if before else ""))
        self._unanswered = f"{before}\n{user_comment}" if before else user_comment
        if self._wants_code_review(user_comment, info):
            self._review_code(user_comment, info, seq)
            return
        if is_private(info.get("process", ""), info.get("title", ""), self.activity.blocklist()):
            info = {**info, "title": "隐私窗口（没有给你看）", "process": "", "scene": "general"}      # not even its title is sent
        self.rate_limiter.user_engaged()
        self._opened_turn += 1
        self._intent_region = self._click_shot = self._desktop_shot = self._system_for = None
        if web and web.takes(user_comment, info, seq, before):
            return
        user_comment = self._unanswered
        want = self._want if self._want and self._want.fresh() else None
        may_system = (desktop_want.about_system(user_comment) and sys.platform == "win32" and self.engine.may_click()
                      and not self.desktop_actor.stopped)
        look = self._reply_needs_screen(user_comment, info, want) and not (may_system and want is None and desktop_want.only_system(user_comment))
        may_click = look and info.get("scene") != "game" and self.engine.may_click() and not self.desktop_actor.stopped
        may_danmu = may_click and desktop_want.asks_danmu(user_comment) and has_danmu(info.get("process", ""), info.get("title", ""))
        over = self._over_video(info) if may_click and desktop_want.about_player(user_comment) else None
        on_desktop = desktop_items.is_desktop(info)
        whole_desktop = desktop_want.about_desktop(user_comment) or (on_desktop and (want is not None or desktop_want.about_screen(user_comment)))
        may_open = ((whole_desktop or want is not None or desktop_want.asks_open(user_comment)) and info.get("scene") != "game"
                    and self.engine.may_click() and not self.desktop_actor.stopped)

        def worker():
            try:
                image_b64 = shot = desk = None
                to = desktop_want.output_order(user_comment) if may_system and not before else ""
                if to:
                    text = system_actions.answer_output(to)
                    if seq == self._analyze_seq:
                        self._system_for = {"comment": user_comment, "window": info}
                        self.answer_ready.emit(seq, text)
                    return
                if may_open:
                    items = desktop_items.worth_telling(desktop_items.scan(self.activity.blocklist()),
                                                        f"{user_comment} {want.what if want else ''}", whole_desktop)
                    if items:
                        desk = {"items": items, "spots": desktop_items.icon_spots(), "comment": user_comment}
                if look:
                    time.sleep(0.25)            # the box the user typed in is closing
                    with (self.desktop_actor.hovering(*over, info["hwnd"]) if over else nullcontext(False)) as woken:
                        cap = capture_screen_jpeg(max_width=1440, quality=80, crop_rect=info.get("rect"))
                        full = capture_screen_jpeg(max_width=10000, quality=90, crop_rect=info.get("rect")) if woken else None
                    if cap:
                        image_b64 = cap[1]
                        shot = {"jpeg": cap[0], "region": last_capture_region(), "comment": user_comment,
                                "danmu": may_danmu, "over": over if woken else None, "full": full[0] if full else None}
                        if may_danmu:               # wakes the browser: it tells about its text boxes from the second time on
                            r = shot["region"]
                            control_at(r["left"] + r["width"] // 2, r["top"] + r["height"] // 2)
                text = self.engine.generate_interactive_reply(
                    info.get("scene", "general"),
                    info.get("title", ""),
                    info.get("process", ""),
                    user_comment,
                    image_b64=image_b64,
                    reply_to=reply_to,
                    want=want,
                    may_click=bool(may_click and shot),
                    may_danmu=bool(may_danmu and shot),
                    desktop=desk["items"] if desk else (),
                    wanted=lambda: seq == self._analyze_seq,
                    system=(system_actions.menu(info.get("scene") == "game"), system_actions.status(desktop_want.about_output(user_comment))) if may_system else ()
                )
                if seq != self._analyze_seq:
                    return
                self._intent_region = shot["region"] if shot else None
                self._click_shot = shot if may_click else None
                self._desktop_shot = desk
                self._system_for = {"comment": user_comment, "window": info} if may_system else None
                self._timed = str(text) if timers.names_time(user_comment) else ""      # only this answer may set a timer
                if text and str(text).strip():
                    self.answer_ready.emit(seq, str(text))
                else:
                    self.answer_ready.emit(seq, tr("[relieved] 喵呜，刚才没听清，再说一次吧~"))
                if web:                             # the rest goes on behind the talk
                    web.goes_on(user_comment, str(text or ""), info, seq)
            except Exception as e:
                self.logger.error(f"互动出错: {e}")
                self.answer_ready.emit(seq, tr("[shocked] 喵呜，网络开小差了，刚才没回上你喵…"))

        threading.Thread(target=worker, daemon=True).start()

    @staticmethod
    def _over_video(info: dict):
        """A point most likely over the picture of a page or player, where moving the mouse shows its buttons."""
        r = info.get("rect") or {}
        if process_stem(info.get("process", "")) not in BROWSERS | PLAYERS or not info.get("hwnd") or not r.get("width"):
            return None
        return int(r["left"] + 0.42 * r["width"]), int(r["top"] + 0.42 * r["height"])

    def _reply_needs_screen(self, comment: str, info: dict, want) -> bool:
        """Whether to send a fresh screenshot with the user's words (only with the Dev switch on)."""
        if not self.engine._dev_agent_on() or not info.get("title") or info.get("is_self"):
            return False
        if is_private(info.get("process", ""), info.get("title", ""), self.activity.blocklist()):
            return False
        return want is not None or desktop_want.about_screen(comment) or web_search.about_seen(comment)

    QUICK_REPLY_MS = 14000

    MORE_MS = 25000                             # time to read what is only shown

    def _on_critique_ready(self, raw_text: str, buttons=(), more: str = ""):
        """buttons: answers to a question of the program's own, shown whatever the setting for quick replies.
        more: for the bubble alone; not spoken, not logged and never sent to the AI."""
        if not self._is_analyzing:              # (else this is something in between, and she goes on thinking)
            self._analyze_watchdog.stop()
            self._set_pet_thinking(False)
        emotion, clean_text = split_emotion(tr(raw_text))
        clean_text, replies = parse_replies(clean_text)
        clean_text, other = pet_duo.split(clean_text)
        clean_text, intent = parse_intent(clean_text)
        if intent and intent.get("do") == "push" and "SYS" in clean_text:
            intent.pop("do")                    # she arranges the window through Windows this time
        if raw_text and raw_text == getattr(self, "_timed", ""):
            self._timed = ""
            clean_text = companion.heard_by_ai(self, clean_text)
        clean_text, clicking = self._dispatch_dev_tags(clean_text)
        if clicking and intent:
            intent.pop("go", None)              # she must not walk in front of what she points at
        if clean_text:
            self._last_line = (clean_text, time.time())
        self._last_ai_at = time.time()

        if clean_text:
            self.logger.critique(f"[{emotion.upper()}] {clean_text}")
            # Kept on her face about as long as the line takes to read; speech, once it starts, sets the end
            self.pet.set_emotion(emotion, max(8000 if self.speaker.enabled else 4000, 2500 + int(130 * len(clean_text) / info().room)))
        self._apply_intent(intent)
        if not clean_text:
            return
        if self._sprite_on():
            if not self.pet.isVisible():
                self.pet.show()
            if sys.platform != "darwin":
                self.pet.raise_()

        base_sec = float(self.config_mgr.get("bubble_duration", 8))
        base_ms = max(4000, int(base_sec * 1000))
        tts_active = self.speaker.enabled
        initial_duration = max(base_ms + 10000, 18000) if tts_active else max(base_ms, 6000 + int(len(clean_text) * 70 / info().room))

        if buttons:
            replies, initial_duration = list(buttons), max(initial_duration, companion.Companion.BUTTONS_MS)
        elif replies and self.config_mgr.get("quick_replies_enabled", True):
            initial_duration = max(initial_duration, self.QUICK_REPLY_MS)     # time to read and choose
        else:
            replies = []
        if more:
            initial_duration = max(initial_duration, self.MORE_MS)
            self._keep_out_of_pictures(True)
        self.pet.show_critique(f"{clean_text}\n{more}" if more else clean_text, duration_ms=initial_duration, replies=replies)
        if not more:
            self._keep_out_of_pictures(False)
        if not (live_of(self) or getattr(self, "_voice_recording", False) or getattr(self, "_voice_transcribing", False)):      # one voice at a time
            self.speaker.speak_async(clean_text)
        if other:
            self.second_pet.answers(other[:1] if buttons else other, clean_text, replies)

    def _keep_out_of_pictures(self, on: bool):
        """Her bubble, and the window that opens its text again, are blacked out in the pictures the AI gets."""
        for name in ("bubble", "interaction_dialog"):
            w = getattr(self.pet, name, None)
            if isinstance(w, QWidget) and (on or not (name == "interaction_dialog" and w.isVisible())):
                private_view.keep_out(int(w.winId()), on)

    def _on_speech_started(self, duration_ms: int):
        base_sec = float(self.config_mgr.get("bubble_duration", 8))
        base_ms = max(4000, int(base_sec * 1000))
        target_ms = max(base_ms, duration_ms + 1800)
        self.pet.bubble.extend_duration(target_ms)
        if hasattr(self.pet, "set_speaking"):
            active_ms = getattr(self.speaker, "last_speech_active_ms", 0) or max(0, duration_ms - 650)
            self.pet.set_speaking(active_ms)  # lip flaps trimmed to active speech length

    def _apply_intent(self, intent):
        """Hands the model's chosen look / go / do to the pet (dynamic mode, config: ai_intent_enabled)."""
        if not intent or self.pet_mode != "dynamic" or not hasattr(self.pet, "apply_intent"):
            return
        if not bool(self.config_mgr.get("ai_intent_enabled", True)) or self._is_sleeping:
            return
        look = None
        region = self._intent_region
        if intent.get("look") and region:
            look = (region["left"] + intent["look"][0] * region["width"],
                    region["top"] + intent["look"][1] * region["height"])
        parts = []
        if look:
            parts.append(f"看 ({int(look[0])}, {int(look[1])})")
        if intent.get("go"):
            parts.append(f"去 {intent['go']}")
        if intent.get("do"):
            parts.append(f"做 {intent['do']}")
        if parts:
            self.logger.scene("AI 行动意图：" + "，".join(parts))
        self.pet.apply_intent(intent, look)

    # ---- Idle thoughts: what she wants to do on her own ----
    IDLE_THINK_MIN_GAP = 60.0   # never closer than this after any other AI call (s)

    @staticmethod
    def _user_idle_seconds():
        if sys.platform != "win32":
            return None
        try:
            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
            li = LASTINPUTINFO()
            li.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(li)):
                return None
            return max(0.0, (ctypes.windll.kernel32.GetTickCount() - li.dwTime) / 1000.0)
        except Exception:
            return None

    def _pet_state_text(self):
        pet = self.pet
        if getattr(pet, "_is_peeking", False):
            state = "倒挂在屏幕顶上，只露出耳朵和呆毛" if pet._hanging() else "躲在屏幕边上偷看"
        elif getattr(pet, "_sit_state", None) is not None:
            state = "坐着" if (pet._sit_state or {}).get("edge") == "floor" else "坐在窗口边上"
        elif getattr(pet, "_perched_hwnd", 0):
            state = "站在一个窗口顶上"
        else:
            state = "站着"
        where = "中间"
        scr = pet.screen() or QGuiApplication.primaryScreen()
        if scr:
            g = scr.availableGeometry()
            cx = pet.x() + pet.width() / 2.0
            where = "左边" if cx < g.x() + g.width() / 3 else ("右边" if cx > g.x() + g.width() * 2 / 3 else "中间")
            where += "底部" if pet.y() >= g.y() + g.height() - pet.height() - 20 else "高处"
        return state, where

    def _maybe_idle_think(self):
        cfg = self.config_mgr
        if not bool(cfg.get("ai_idle_think_enabled", False)) or not bool(cfg.get("ai_intent_enabled", True)):
            return
        if self.pet_mode != "dynamic" or not hasattr(self.pet, "apply_intent") or not self.auto_mode or companion.keeps_quiet(self) or live_of(self):
            return
        if (self._is_sleeping or self._is_analyzing or self._idle_thinking or self._pending_focus_ctx
                or getattr(self, "_voice_recording", False) or getattr(self, "_voice_transcribing", False)):
            return
        pet = self.pet
        if (not pet.isVisible() or getattr(pet, "is_dragging", False) or getattr(pet, "_carry_state", None)
                or (hasattr(pet, "_is_moving_nav") and pet._is_moving_nav())):
            return
        try:
            minutes = max(2.0, float(cfg.get("ai_idle_think_minutes", 8)))
        except (TypeError, ValueError):
            minutes = 8.0
        since = time.time() - self._last_ai_at
        if since < max(minutes * 60.0, self.IDLE_THINK_MIN_GAP):
            return
        info = get_foreground_window_info()
        idle = self._user_idle_seconds()
        state, where = self._pet_state_text()
        recent = [h.get("text", "") for h in self.engine.context_memory.visible_history()[-3:]]
        ctx = {"title": "" if info.get("is_self") else info.get("title", ""),
               "process": "" if info.get("is_self") else info.get("process", ""),
               "user_idle_min": int(idle // 60) if idle is not None else None,
               "state": state, "where": where, "recent": recent}
        self._idle_thinking = True
        self._last_ai_at = time.time()
        self.logger.info(f"自由活动：问问她接下来想做什么（{state}，{where}）")

        def worker():
            try:
                text = self.engine.generate_idle_thought(ctx)
                self.idle_thought_ready.emit(str(text or ""))
            except Exception as e:
                self.logger.error(f"自由活动请求出错: {e}")
                self.idle_thought_ready.emit("")

        threading.Thread(target=worker, daemon=True).start()

    def _on_idle_thought_ready(self, raw_text: str):
        wanted, self._idle_thinking = self._idle_thinking, False       # not after the user has said something
        if not wanted or not raw_text.strip() or self._is_sleeping or self._is_analyzing or companion.keeps_quiet(self):
            return
        if is_failure(raw_text):
            return                                  # an error/busy line, not her own idea
        self._intent_region = None                  # no screenshot this time: ignore any look
        clean, intent = parse_intent(desktop_want.strip_tags(parse_replies(split_emotion(raw_text)[1])[0]))
        if clean:
            self.engine.context_memory.record_critique("general", "自由活动", clean,
                                                       pet_name=self.config_mgr.get("pet_name", "哈Gemi"))
            self.critique_ready.emit(raw_text)      # speaks, shows the bubble and applies the intent
        elif intent:
            self._apply_intent(intent)
        else:
            self.logger.info("自由活动：她这次没想好做什么。")

    def toggle_tts(self):
        status = self.speaker.toggle()
        msg = tr("语音播报已开启喵~") if status else tr("语音播报已静音喵！")
        self.critique_ready.emit(msg)

    def toggle_auto(self):
        self.auto_mode, self._auto_paused = not self.auto_mode, False
        msg = tr("自动感知已开启喵！") if self.auto_mode else tr("自动感知已休眠（按 Ctrl+F9 手动唤醒）！")
        self.critique_ready.emit(msg)

    def toggle_move_lock(self):
        """The menu's 禁止移动 / 恢复移动: the same switch as walking and flying in the settings."""
        moving = not any(self.config_mgr.move_settings())
        self.config_mgr.set_moving(moving)
        self._move_settings = self.config_mgr.move_settings()
        self._sync_move_lock()
        self.settings_win.sync_move_settings()
        if moving:
            names = [n for n, on in zip((tr("漫步"), tr("飞行")), self._move_settings) if on]
            msg = tr("已恢复移动喵~ 现在开着：{names}", names=joined(names))
        else:
            msg = tr("已禁止移动，先乖乖站在这里喵~")
        self.logger.info(msg)
        self.critique_ready.emit(msg)

    def _sync_move_lock(self):
        if hasattr(self.pet, "set_move_locked"):
            self.pet.set_move_locked(bool(self.config_mgr.get("move_locked", False)))

    def toggle_sleep_mode(self):
        self.set_sleep_mode(not getattr(self, "_is_sleeping", False))

    def set_sleep_mode(self, sleeping: bool):
        sleeping = bool(sleeping)
        self._is_sleeping = sleeping
        if sleeping:
            if hasattr(self, "monitor_timer") and self.monitor_timer.isActive():
                self.monitor_timer.stop()
            self.activity.feed({})              # sleeping pauses the activity log too: close the session
            if live_of(self):
                self.live.stop("睡觉去了", say=False)
            if getattr(self, "_voice_recording", False):
                self._finish_voice_recording()
            try:
                if hasattr(self.speaker, "stop"):
                    self.speaker.stop()
            except Exception:
                pass
            if self.pet_mode == "dynamic" and hasattr(self.pet, "enter_sleep_animation") and self._sprite_on():
                self.pet.enter_sleep_animation()
            else:
                self.pet.set_sprite_enabled(False)
            gc.collect()
            if sys.platform == "win32":
                try:
                    ctypes.windll.psapi.EmptyWorkingSet(ctypes.windll.kernel32.GetCurrentProcess())
                except Exception:
                    pass
            self.tray.set_sleep_state(True)
            self.logger.info("已进入睡眠模式（已切换至睡眠动画并暂停感知）。")
        else:
            if self.pet_mode == "dynamic" and hasattr(self.pet, "wake_from_sleep_animation") and self._sprite_on():
                self.pet.wake_from_sleep_animation()
            else:
                self.pet.set_sprite_enabled(self._sprite_on())
            if hasattr(self, "monitor_timer") and not self.monitor_timer.isActive():
                self.monitor_timer.start(2500)
            self.tray.set_sleep_state(False)
            self.logger.info("已退出睡眠模式，哈Gemi 恢复运行。")
            if self.config_mgr.get("enable_pet_sprite", True):
                self.critique_ready.emit(tr("[HAPPY] 呼~ 睡醒啦，我回来陪你喵！"))

    # ---- Stepping back while a full-screen game is in front ----
    _game_hwnd = 0                # the game she has stepped back for
    _game_seen = (0, 0)           # (what was seen last, how many times running)
    _game_shown = 0               # the user called her back over this one

    def _sprite_on(self) -> bool:
        return bool(self.config_mgr.get("enable_pet_sprite", True)) and not self._game_hwnd

    def _voice_only(self) -> bool:
        return not self.config_mgr.get("enable_pet_sprite", True)

    def toggle_voice_only(self):
        """Only her voice, or her drawing, her bubble and her voice."""
        on = not self._voice_only()
        self.config_mgr.save({"enable_pet_sprite": not on, "enable_bubble": not on, "enable_tts": True})
        self.speaker.enabled = True
        self.settings_win.sync_voice()
        self.logger.info("只听声音：" + ("开（不显示立绘和气泡）" if on else "关"))
        if on:
            self.pet.interaction_dialog.hide()
            self.pet.set_sprite_enabled(False)
        else:
            self._show_her()
        if not self._is_sleeping:
            self.critique_ready.emit(tr("本喵先藏起来，只出声喵。想看本喵，就右键任务栏的小图标~") if on else tr("本喵回来啦喵~"))

    def _show_her(self):
        if self._sprite_on() and not (self._is_sleeping and self.pet_mode != "dynamic"):
            self.pet.set_sprite_enabled(True)
            if self._is_sleeping:
                self.pet.enter_sleep_animation()

    def toggle_step_back(self):
        on = not self.config_mgr.get("fullscreen_step_back", False)
        self.config_mgr.save({"fullscreen_step_back": on})
        self._game_shown = 0
        self.logger.info("全屏游戏时退到后台：" + ("开（不显示立绘和气泡，其他照常）" if on else "关"))
        self.pet.show_critique(tr("好喵，你全屏打游戏时本喵就退到后台，退出全屏再回来~") if on else tr("那本喵就一直待在你前面喵~"), duration_ms=5000)

    _click_through = False        # not kept: after a start she can always be clicked

    def toggle_click_through(self):
        self._click_through = on = not self._click_through
        click_through.apply(self.pet, on)
        self.tray.act_through.setChecked(on)
        self.logger.info("鼠标穿透：" + ("开（在右下角托盘图标的右键菜单里关）" if on else "关"))
        self.pet.show_critique(tr("好喵，现在点本喵会点到后面的东西。想恢复的话，右键右下角的托盘图标，再点一次「鼠标穿透」~") if on
                               else tr("本喵又能被摸到啦喵~"), duration_ms=9000 if on else 4000)

    def _clear_cache(self):
        if (self.config_mgr.get("cache_autoclear", False) and not self._game_hwnd and not self._is_analyzing
                and time.time() - self._cache_cleared > 1800):
            self._cache_cleared = time.time()
            agy_cache.clear_quietly(self.engine.antigravity_helper._agy_bin, self.logger)

    def _watch_fullscreen_game(self):
        if getattr(self, "picture", None) and self.picture.busy or not self._game_hwnd and not self.config_mgr.get("fullscreen_step_back", False):
            return                              # (her own window is in front of the game, or it is just coming back)
        game = 0
        if self.config_mgr.get("fullscreen_step_back", False):
            try:
                game = game_in_front(int(self.pet.winId()), self._game_hwnd)
            except Exception as e:
                self.logger.warning(f"看不出有没有全屏游戏: {e}")
        if game and game == self._game_shown:
            game = 0
        elif game:
            self._game_shown = 0
        self._game_seen = (game, self._game_seen[1] + 1 if game == self._game_seen[0] else 1)
        if bool(game) == bool(self._game_hwnd):
            self._game_hwnd = game
        elif self._game_seen[1] >= 2:           # not for something that fills the screen for a moment
            self._step_back(game)

    def _hides_on(self) -> set:
        """The screen where a game is that she steps back for: there the ground need not go down before she is out of sight."""
        if not self.config_mgr.get("fullscreen_step_back", False):
            return set()
        try:
            game = self._game_hwnd or game_in_front(int(self.pet.winId()))
        except Exception:                       # (_watch_fullscreen_game says so in the log)
            game = 0
        return {self.pet._here(screens.now()).key} if game and game != self._game_shown else set()

    def _step_back(self, game: int):
        """Out of sight for the window `game`, or back again (0). Looking, listening and speaking go on."""
        self._game_hwnd = game
        self.logger.info("全屏游戏开着，退到后台：不显示立绘和气泡。" if game else "退出全屏了，回到桌面。")
        if game:
            self.pet.interaction_dialog.hide()
            self.pet.set_sprite_enabled(False)
        else:
            self._show_her()
        if not game and getattr(self, "picture", None):
            self.picture.tell_late()

    def call_back(self):
        """From the tray: she stays for this game."""
        if self._game_hwnd:
            self._game_shown = self._game_hwnd
            self._step_back(0)

    def quit(self):
        if not self.settings_win.may_close():
            return
        self.logger.info("退出哈Gemi")
        self.picture.stop()
        self._cleanup_voice_input()
        self.live.stop("退出程序", say=False, wait=True)
        self.engine.antigravity_helper.session.close()
        if hasattr(self, "monitor_timer") and self.monitor_timer.isActive():
            self.monitor_timer.stop()
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        self.second_pet.close()
        self.neighbour.close()
        self.companion.close()
        self.guide_overlay.clear()
        self.guide_overlay.close()
        self.full_control_bar.stop_and_close()
        if self.pet:
            if hasattr(self.pet, "face_capture"):
                self.pet.face_capture.stop()
            self.pet.close()
        self.settings_win.close()
        QApplication.quit()


def main():
    # Single Instance Guard (Win32 Mutex on Windows / File Lock on macOS & Linux)
    mutex = None
    lock_file = None
    if sys.platform == "win32":
        ERROR_ALREADY_EXISTS = 183
        mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "HaGemi_SingleInstance_Mutex_9911")
        last_err = ctypes.windll.kernel32.GetLastError()
        if last_err == ERROR_ALREADY_EXISTS:
            print("[Main] 哈Gemi 已在后台运行中，禁止重复启动多实例。", flush=True)
            sys.exit(0)
    else:
        import fcntl
        import tempfile
        lock_path = os.path.join(tempfile.gettempdir(), "hagemi_single_instance.lock")
        try:
            lock_file = open(lock_path, "w")
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (IOError, OSError):
            print("[Main] 哈Gemi 已在后台运行中，禁止重复启动多实例。", flush=True)
            sys.exit(0)

    # Fix fractional DPI scaling rasterization issues on layered transparent windows
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    cfg_mgr = ConfigManager()
    first_start(cfg_mgr)
    if bool(cfg_mgr.get("enable_bubble", True)) != bool(cfg_mgr.get("enable_pet_sprite", True)):
        cfg_mgr.save({"enable_bubble": bool(cfg_mgr.get("enable_pet_sprite", True))})      # one switch now (toggle_voice_only)
    pet_mode = _resolve_initial_pet_mode(cfg_mgr)

    pet = create_pet_widget(pet_mode, cfg_mgr)
    if cfg_mgr.get("enable_pet_sprite", True):
        pet.show()
        pet.raise_()
    else:
        pet.set_sprite_enabled(False)

    tray = DesktopPetTray(icon_path=ICON_PATH)
    tray.show()

    settings_win = SettingsWindow(is_dynamic=(pet_mode == "dynamic"))
    controller = DesktopPetController(pet, tray, settings_win, pet_mode=pet_mode)

    print(f"[SUCCESS] 哈Gemi ({VERSION}, 模式: {pet_mode}) 启动就位！", flush=True)
    if "--auto-close" in sys.argv:
        QTimer.singleShot(2500, app.quit)

    exit_code = app.exec()
    try:
        ActivityLog.instance().close()
    except Exception as e:
        print(f"[ActivityLog] close failed: {e}", flush=True)

    if sys.platform == "win32" and mutex:
        ctypes.windll.kernel32.CloseHandle(mutex)
        antigravity_watch.hand_over()
    elif lock_file:
        try:
            import fcntl
            fcntl.flock(lock_file, fcntl.LOCK_UN)
            lock_file.close()
        except Exception:
            pass

    os._exit(exit_code)


if __name__ == "__main__":
    main()
