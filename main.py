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
import re
import threading
import time
import ctypes

# Force UTF-8 on Windows
if sys.stdout:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
if sys.stderr:
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import antigravity_watch

if antigravity_watch.FLAG in sys.argv:       # waits for Antigravity, without loading Qt
    sys.exit(antigravity_watch.run())

from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, pyqtSignal, QTimer, Qt
from PyQt6.QtGui import QGuiApplication

from app_paths import BASE_DIR, ASSETS_DIR, ICON_PATH
from config_manager import ConfigManager
from log_manager import get_log_manager
from brain.gemini_client import GeminiCritiqueEngine
from brain.rate_limiter import CritiqueRateLimiter
from tts.edge_speaker import EdgeSpeaker
from perception.window_tracker import get_foreground_window_info
from perception.screen_capture import capture_screen_jpeg, last_capture_region
from brain.emotions import split_emotion
from brain.intent import parse_intent
from brain.activity_log import ActivityLog, last_input_idle_seconds
from brain.user_profile import without_secrets
from brain.quick_reply import parse_replies
from brain.speech_style import split_silent
from perception.hotkey_listener import GlobalHotkeyManager
from perception.voice_controller import VoiceInputMixin

from ui.pet_widget import DesktopPetWidget
from ui.dynamic_pet_widget import DynamicDesktopPetWidget
from ui.screen_pointer_overlay import ScreenPointerOverlay
from ui.tray_icon import DesktopPetTray
from ui.settings_window import SettingsWindow
from perception.desktop_actor import DesktopActor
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
    idle_thought_ready = pyqtSignal(str)
    speech_started = pyqtSignal(int)
    voice_toggle_requested = pyqtSignal()
    voice_result_ready = pyqtSignal(bool, str)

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
        self._is_analyzing = False
        self._analyze_seq = 0
        self._auto_task = False                 # the running request is her own look, not the user's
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
        self.desktop_actor = DesktopActor(logger=self.logger)

        # Connect controller signals
        self.critique_ready.connect(self._on_critique_ready)
        self.idle_thought_ready.connect(self._on_idle_thought_ready)
        self.speech_started.connect(self._on_speech_started)
        self._init_voice_input()

        # Bind pet signals
        self._bind_pet_signals(self.pet)

        # Tray signals (delegated through controller methods so pet hot-swap stays valid)
        self.tray.open_settings.connect(self.show_settings)
        self.tray.open_update_dialog.connect(self.settings_win.open_update_dialog)
        self.tray.toggle_pet_visibility.connect(self.toggle_visibility)
        self.tray.toggle_tts.connect(self.toggle_tts)
        self.tray.toggle_sleep_mode.connect(self.toggle_sleep_mode)
        self.tray.quit_requested.connect(self.quit)

        # Settings window signals
        self.settings_win.settings_applied.connect(self.reload_settings)
        self.settings_win.appearance_preview.connect(self._on_appearance_preview)
        self.settings_win.request_manual_critique.connect(self.trigger_manual_critique)

        # Global Hotkeys
        self.hotkeys = GlobalHotkeyManager(
            on_trigger_critique=self.trigger_manual_critique,
            on_toggle_mute=self.toggle_tts,
            on_switch_outfit=self._cycle_next_outfit,
            on_toggle_voice_input=self.voice_toggle_requested.emit,
            voice_hotkey=self.config_mgr.get("voice_hotkey", "Ctrl+F1")
        )
        self.hotkeys.start()

        # "我的标签": what is in the foreground and for how long (off unless the user turns it on)
        self.activity = ActivityLog.instance()

        # Desktop perception timer (2.5s)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self._check_desktop_state)
        self.monitor_timer.start(2500)

        # Her own free time: now and then she decides by herself what to do (config: ai_idle_think_enabled)
        self.idle_think_timer = QTimer(self)
        self.idle_think_timer.timeout.connect(self._maybe_idle_think)
        self.idle_think_timer.start(30000)

        # Startup Log & Greet
        pet_name = self.config_mgr.get("pet_name", "哈Gemi")
        mem_count = len(self.engine.context_memory.history)
        mode_label = "动态立绘" if self.pet_mode == "dynamic" else "经典静态立绘"
        if mem_count > 0:
            greet_msg = f"{pet_name}已就位喵~ 已加载 {mem_count} 条前情记忆，随时按 Ctrl+F9 呼叫锐评吧！"
            self.logger.info(f"{pet_name} 启动就位！(版本: {VERSION}, 模式: {mode_label}, 已加载 {mem_count} 条前情记忆) 双击托盘图标或右键桌宠可打开设置中心。")
        else:
            greet_msg = f"{pet_name}已就位！随时按 Ctrl+F9 接受本喵的锐评吧！"
            self.logger.info(f"{pet_name} 启动就位！(版本: {VERSION}, 模式: {mode_label}) 双击托盘图标或右键桌宠可打开设置中心。")
        QTimer.singleShot(1000, lambda: self.critique_ready.emit(greet_msg))

        # Startup flow: check update first (priority), otherwise show QQ group popup if enabled
        if "--auto-close" not in sys.argv:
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
        self.critique_ready.emit("[curious] 新功能喵！本喵可以帮你记下爱看什么、玩了多久，整理成你的专属标签。"
                                 "默认是关着的，数据只存在你电脑上，想试试就去设置中心「我的标签」打开~")

    def _bind_pet_signals(self, pet):
        if hasattr(pet, "set_audio_playing_checker"):
            pet.set_audio_playing_checker(self.speaker.is_playing)
        pet.switch_states = lambda: {"tts": bool(self.speaker.enabled), "auto": bool(self.auto_mode)}
        pet.open_settings.connect(self.show_settings)
        pet.request_critique.connect(self.trigger_manual_critique)
        pet.user_replied.connect(self.handle_user_reply)
        pet.interaction_dialog.opened.connect(self.engine.expect_reply)
        pet.bubble.reply_bar.hovered.connect(self.engine.expect_reply)
        pet.toggle_tts.connect(self.toggle_tts)
        pet.toggle_auto.connect(self.toggle_auto)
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
        if hasattr(pet, "wake_from_sleep"):
            pet.wake_from_sleep.connect(lambda: self.set_sleep_mode(False) if self._is_sleeping else None)

    def _handle_dev_action(self, action: str):
        if action == "restore_windows":
            from perception.window_interaction import restore_moved_windows
            cnt = restore_moved_windows()
            msg = f"已帮你把 {cnt} 个被移动的窗口放回原位喵~" if cnt > 0 else "目前没有需要恢复原位的窗口喵~"
            self.logger.info(f"[DevAgent] {msg}")
            self.critique_ready.emit(f"[relieved] {msg}")
        elif action == "abort_all":
            self.desktop_actor.abort_all()
            self.pointer_overlay.clear()
            if hasattr(self.pet, "abort_dev_actions"):
                self.pet.abort_dev_actions()
            self.critique_ready.emit("[relieved] 已紧急停止所有 Dev 互动动作喵！")

    def _confirm_dev_click(self, desc: str, x: int, y: int) -> bool:
        from PyQt6.QtWidgets import QMessageBox
        self.pointer_overlay.point_at(x, y, label=f"待确认点击: {desc}", duration_ms=8000)
        reply = QMessageBox.question(
            None,
            "Dev Agent 点击确认",
            f"哈Gemi 请求执行鼠标点击：\n\n说明：{desc}\n坐标：({x}, {y})\n\n是否允许执行？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _dispatch_dev_tags(self, text: str) -> str:
        """Parse optional [POINT:x,y,label], [CLICK:x,y,reason], [CARRY_WINDOW] tags when Dev mode is enabled."""
        if not bool(self.config_mgr.get("dev_desktop_agent_enabled", False)):
            return text
        if not bool(self.config_mgr.get("dev_agent_disclaimer_accepted", False)):
            return text

        screen = QGuiApplication.primaryScreen()
        geom = screen.availableGeometry() if screen else None

        def _to_px(vx: int, vy: int):
            if geom and 0 <= vx <= 1000 and 0 <= vy <= 1000:
                return (
                    geom.x() + int(round(geom.width() * (vx / 1000.0))),
                    geom.y() + int(round(geom.height() * (vy / 1000.0))),
                )
            return vx, vy

        # [POINT:x,y,label]
        m_pt = re.search(r'\[POINT:\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([^\]]+))?\]', text)
        if m_pt:
            px, py = _to_px(int(m_pt.group(1)), int(m_pt.group(2)))
            lbl = (m_pt.group(3) or "这里喵！").strip()
            self.pointer_overlay.point_at(px, py, label=lbl, duration_ms=5000)
            text = text[:m_pt.start()] + text[m_pt.end():]

        # [CLICK:x,y,reason]
        m_ck = re.search(r'\[CLICK:\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([^\]]+))?\]', text)
        if m_ck:
            cx, cy = _to_px(int(m_ck.group(1)), int(m_ck.group(2)))
            reason = (m_ck.group(3) or "AI 请求点击").strip()
            self.desktop_actor.reset_abort()
            self.desktop_actor.click_at(
                cx, cy,
                reason=reason,
                permission_level=self.config_mgr.get("dev_agent_permission_level", "observe_only"),
                dev_enabled=True,
                disclaimer_accepted=True,
                confirm_fn=self._confirm_dev_click,
            )
            text = text[:m_ck.start()] + text[m_ck.end():]

        # [CARRY_WINDOW]
        if "[CARRY_WINDOW]" in text:
            if bool(self.config_mgr.get("window_carry_enabled", False)) and hasattr(self.pet, "trigger_window_carry"):
                self.pet.trigger_window_carry()
            text = text.replace("[CARRY_WINDOW]", "")

        return text.strip()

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

        sprite_on = bool(self.config_mgr.get("enable_pet_sprite", True)) and not self._is_sleeping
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
                            msg = f"[HAPPY] 发现新版本 {new_tag}！{summary} 有问题欢迎加 QQ 群 1135775083 反馈哦~"
                        else:
                            msg = f"[HAPPY] 发现新版本 {new_tag} 啦！快去托盘或设置中心更新吧，有问题欢迎加 QQ 群 1135775083 反馈~"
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

    def show_settings(self):
        if not self.settings_win.isVisible():      # (open already: keep ticks not saved yet)
            self.settings_win.sync_move_settings()
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

    def _on_appearance_preview(self, height: int, bubble_scale: int, bubble_font_size: int):
        if self.config_mgr.get("enable_pet_sprite", True):
            self.pet.update_size(height)
            self.pet.show()
            self.pet.raise_()
        if hasattr(self.pet, "bubble") and hasattr(self.pet.bubble, "apply_style_settings"):
            self.pet.bubble.apply_style_settings(bubble_scale=bubble_scale, bubble_font_size=bubble_font_size)
        if self.config_mgr.get("enable_bubble", True) and self.config_mgr.get("enable_pet_sprite", True):
            self.pet.show_critique(
                f"实时预览：立绘 {height}px · 泡泡 {bubble_scale}% · 字体 {bubble_font_size}pt喵~",
                duration_ms=5000,
            )

    def reload_settings(self):
        self.config_mgr.load()
        cfg = self.config_mgr.config
        self.auto_mode = cfg.get("auto_mode", True)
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
            sprite_on = bool(cfg.get("enable_pet_sprite", True))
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
        if getattr(self, "_is_sleeping", False) or not self.auto_mode or self._is_analyzing or self._voice_recording or self._voice_transcribing:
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
        if self._is_analyzing or self._voice_recording or self._voice_transcribing:
            self._pending_focus_ctx = None
            return
        ctx = self._pending_focus_ctx
        self._pending_focus_ctx = None
        if ctx:
            scene, title, proc = ctx
        else:
            info = get_foreground_window_info()
            scene = info.get("scene", "general")
            title = info.get("title", "")
            proc = info.get("process", "")
        self.logger.scene(f"抵达焦点位置，开始局部锐评: [{scene}] {title} 区域={sub_rect}")
        self._start_critique_task(scene, title, proc, rect=sub_rect, force=True, auto=True)

    def trigger_manual_critique(self):
        if getattr(self, "_is_sleeping", False) or self._is_analyzing:
            return
        info = get_foreground_window_info()
        if info.get("is_self", False):
            info["scene"] = "general"
            info["rect"] = None
        self.logger.info(f"手动快捷键召唤锐评: {info['title']}")
        self._start_critique_task(info["scene"], info["title"], info["process"], rect=info.get("rect"), force=True)

    def _on_analyze_watchdog_timeout(self):
        if self._is_analyzing:
            self._analyze_seq += 1
            self._is_analyzing = False
            self._set_pet_thinking(False)
            self.logger.warning("分析请求超时未返回，已自动解除锁定并恢复待机。")

    def _start_critique_task(self, scene: str, title: str, proc: str, rect=None, force: bool = False, auto: bool = False):
        """force: do not count it for the cooldown (already counted, or asked for by the user).
        auto: her own idea, so she may also decide that there is nothing to say."""
        self._is_analyzing = True
        self._auto_task = auto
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
                cap = capture_screen_jpeg(max_width=max_w, quality=80, crop_rect=rect)
                image_b64 = cap[1] if cap else None
                self._intent_region = last_capture_region() if cap else None

                text = self.engine.generate_critique(scene, title, proc, image_b64, silence=silence)
                if seq != self._analyze_seq:
                    return
                if silence != "never":
                    quiet, rest = split_silent(str(text or ""))
                    self.rate_limiter.record_outcome(quiet)
                    if quiet:
                        self.logger.scene("看了一眼，没有新鲜事，这次不说话。")
                        self.critique_ready.emit(rest)      # no words: at most an action, no bubble
                        return
                if text and str(text).strip():
                    self.critique_ready.emit(str(text))
                else:
                    self.critique_ready.emit("[relieved] 喵呜，这次没组织好语言，等会儿再看你喵~")
            except Exception as e:
                self.logger.error(f"分析出错: {e}")
                if seq == self._analyze_seq:
                    self.critique_ready.emit("[shocked] 喵呜，网络开小差了喵…")
            finally:
                if seq == self._analyze_seq:
                    self._is_analyzing = False

        threading.Thread(target=worker, daemon=True).start()

    REPLY_TO_SECONDS = 600.0      # a reply this soon after her last line is about that line

    def handle_user_reply(self, user_comment: str, context: dict = None):
        if self._is_analyzing and not self._auto_task:
            self.logger.info("她还在想上一句，这条回复先跳过。")
            return
        self._is_analyzing = True               # an automatic look gives way: its answer is dropped by seq
        self._auto_task = False
        self._analyze_seq += 1
        seq = self._analyze_seq
        self._analyze_watchdog.start((self.engine.timeout + 15) * 1000)
        self._set_pet_thinking(True)
        line, said_at = self._last_line
        reply_to = line if time.time() - said_at <= self.REPLY_TO_SECONDS else ""
        info = context or get_foreground_window_info()
        if info.get("is_self", False):
            info["scene"] = "general"
        self.logger.info(f"主人回复互动: \"{without_secrets(user_comment)}\"")
        self.rate_limiter.user_engaged()
        self._intent_region = None          # replies have no screenshot

        def worker():
            try:
                text = self.engine.generate_interactive_reply(
                    info.get("scene", "general"),
                    info.get("title", ""),
                    info.get("process", ""),
                    user_comment,
                    reply_to=reply_to
                )
                if seq != self._analyze_seq:
                    return
                if text and str(text).strip():
                    self.critique_ready.emit(str(text))
                else:
                    self.critique_ready.emit("[relieved] 喵呜，刚才没听清，再说一次吧~")
            except Exception as e:
                self.logger.error(f"互动出错: {e}")
                if seq == self._analyze_seq:
                    self.critique_ready.emit("[shocked] 喵呜，网络开小差了，刚才没回上你喵…")
            finally:
                if seq == self._analyze_seq:
                    self._is_analyzing = False

        threading.Thread(target=worker, daemon=True).start()

    QUICK_REPLY_MS = 14000

    def _on_critique_ready(self, raw_text: str):
        self._analyze_watchdog.stop()
        self._set_pet_thinking(False)
        emotion, clean_text = split_emotion(raw_text)
        clean_text, replies = parse_replies(clean_text)
        clean_text = self._dispatch_dev_tags(clean_text)
        clean_text, intent = parse_intent(clean_text)
        if clean_text:
            self._last_line = (clean_text, time.time())
        self._last_ai_at = time.time()

        if clean_text:
            self.logger.critique(f"[{emotion.upper()}] {clean_text}")
            # Kept on her face about as long as the line takes to read; speech, once it starts, sets the end
            self.pet.set_emotion(emotion, max(8000 if self.speaker.enabled else 4000, 2500 + 130 * len(clean_text)))
        self._apply_intent(intent)
        if not clean_text:
            return
        if self.config_mgr.get("enable_pet_sprite", True):
            if not self.pet.isVisible():
                self.pet.show()
            if sys.platform != "darwin":
                self.pet.raise_()

        base_sec = float(self.config_mgr.get("bubble_duration", 8))
        base_ms = max(4000, int(base_sec * 1000))
        tts_active = self.speaker.enabled
        initial_duration = max(base_ms + 10000, 18000) if tts_active else max(base_ms, 6000 + len(clean_text) * 70)

        if replies and self.config_mgr.get("quick_replies_enabled", True):
            initial_duration = max(initial_duration, self.QUICK_REPLY_MS)     # time to read and choose
        else:
            replies = []
        self.pet.show_critique(clean_text, duration_ms=initial_duration, replies=replies)
        self.speaker.speak_async(clean_text)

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
            state = "躲在屏幕边上偷看"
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
        if self.pet_mode != "dynamic" or not hasattr(self.pet, "apply_intent") or not self.auto_mode:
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
        recent = [h.get("text", "") for h in self.engine.context_memory.history[-3:]]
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
        self._idle_thinking = False
        if not raw_text.strip() or self._is_sleeping or self._is_analyzing:
            return
        if raw_text.startswith("[relieved] 喵呜"):
            return                                  # an error/busy line, not her own idea
        self._intent_region = None                  # no screenshot this time: ignore any look
        clean, intent = parse_intent(parse_replies(split_emotion(raw_text)[1])[0])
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
        msg = "语音播报已开启喵~" if status else "语音播报已静音喵！"
        self.critique_ready.emit(msg)

    def toggle_auto(self):
        self.auto_mode = not self.auto_mode
        msg = "自动感知已开启喵！" if self.auto_mode else "自动感知已休眠（按 Ctrl+F9 手动唤醒）！"
        self.critique_ready.emit(msg)

    def toggle_move_lock(self):
        """The menu's 禁止移动 / 恢复移动: the same switch as walking and flying in the settings."""
        moving = not any(self.config_mgr.move_settings())
        self.config_mgr.set_moving(moving)
        self._move_settings = self.config_mgr.move_settings()
        self._sync_move_lock()
        self.settings_win.sync_move_settings()
        if moving:
            names = [n for n, on in zip(("漫步", "飞行"), self._move_settings) if on]
            msg = f"已恢复移动喵~ 现在开着：{'、'.join(names)}"
        else:
            msg = "已禁止移动，先乖乖站在这里喵~"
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
            if getattr(self, "_voice_recording", False):
                self._finish_voice_recording()
            try:
                if hasattr(self.speaker, "stop"):
                    self.speaker.stop()
            except Exception:
                pass
            if self.pet_mode == "dynamic" and hasattr(self.pet, "enter_sleep_animation") and bool(self.config_mgr.get("enable_pet_sprite", True)):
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
            if self.pet_mode == "dynamic" and hasattr(self.pet, "wake_from_sleep_animation") and bool(self.config_mgr.get("enable_pet_sprite", True)):
                self.pet.wake_from_sleep_animation()
            else:
                self.pet.set_sprite_enabled(bool(self.config_mgr.get("enable_pet_sprite", True)))
            if hasattr(self, "monitor_timer") and not self.monitor_timer.isActive():
                self.monitor_timer.start(2500)
            self.tray.set_sleep_state(False)
            self.logger.info("已退出睡眠模式，哈Gemi 恢复运行。")
            if self.config_mgr.get("enable_pet_sprite", True):
                self.critique_ready.emit("[HAPPY] 呼~ 睡醒啦，我回来陪你喵！")

    def toggle_visibility(self):
        if self.pet.isVisible():
            self.pet.hide()
            self.pet.bubble.hide()
            self.pet.interaction_dialog.hide()
        else:
            self.pet.show()

    def quit(self):
        self.logger.info("退出哈Gemi")
        self._cleanup_voice_input()
        self.engine.antigravity_helper.session.close()
        if hasattr(self, "monitor_timer") and self.monitor_timer.isActive():
            self.monitor_timer.stop()
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        if self.pet:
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
