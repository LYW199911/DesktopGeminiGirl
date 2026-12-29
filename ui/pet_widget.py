import math
import os
import sys
import time
from typing import Optional
from PyQt6.QtWidgets import QWidget, QLabel, QMenu, QApplication
from PyQt6.QtCore import Qt, QPoint, QRect, pyqtSignal, QTimer
from PyQt6.QtGui import QAction, QImage, QImageReader, QPainter, QPixmap
from lang import info, styled, tr
from . import companion
from .bubble_place import PlacesBubble
from .bubble_widget import SpeechBubble
from .hidpi import for_screen
from .interaction_dialog import InteractionDialog
from .mic_overlay import draw_listening_mic
from .pet_travel import StaysInSight
from .screens import saved_screen
from .touch import Touch, by_height
from brain.emotions import known
from config_manager import ConfigManager
from app_paths import ASSETS_DIR

EMOTION_MAP = {
    "confident": "avatar_standing.png",
    "curious": "avatar_bust.png",
    "shocked": "avatar_shocked.png",
    "relieved": "avatar_relieved.png"
}

# The four drawings stand for all of brain.emotions.EMOTIONS
DRAWING_FOR = {"happy": "confident", "helpless": "relieved", "shy": "relieved", "sad": "relieved", "angry": "shocked",
               "love": "confident", "idea": "confident", "sleepy": "relieved", "excited": "confident", "touched": "relieved",
               "smirk": "confident", "disgusted": "relieved", "guilty": "relieved", "hungry": "confident", "dizzy": "shocked"}

OUTFIT_LABELS = {
    "confident": "自信傲娇立绘",
    "curious": "呆萌疑惑Q版",
    "shocked": "抱头震惊表情",
    "relieved": "害羞无语擦汗"
}

WIDE = 1.44         # wider pictures (width : height) than this are made less high, to look about as large

class DesktopPetWidget(PlacesBubble, StaysInSight, QWidget):
    open_settings = pyqtSignal()
    request_critique = pyqtSignal()
    ask_picture = pyqtSignal()
    see_picture = pyqtSignal()
    user_replied = pyqtSignal(str)
    toggle_tts = pyqtSignal()
    toggle_auto = pyqtSignal()
    toggle_step_back = pyqtSignal()
    toggle_click_through = pyqtSignal()
    toggle_live_watch = pyqtSignal()
    enter_sleep_mode = pyqtSignal()
    quit_app = pyqtSignal()
    voice_input_start = pyqtSignal()
    voice_input_stop = pyqtSignal()

    def __init__(self, avatar_path: str = None, target_height: int = 250, parent=None):
        super().__init__(parent)
        self.config_mgr = ConfigManager()

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus |
            Qt.WindowType.NoDropShadowWindowHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.target_height = target_height
        if not avatar_path:
            outfits = self.config_mgr.get("outfits", {})
            fn = outfits.get("confident", "avatar_standing.png")
            avatar_path = os.path.join(ASSETS_DIR, fn)

        self.avatar_path = avatar_path
        self.current_filename = os.path.basename(avatar_path)
        self._drag_pos = QPoint()
        self._hover_offset = 0.0
        self._hover_direction = 1.0
        self._facing_left = False
        self._base_pixmap = None
        self._drawings = {}         # the last few, as she changes her expression often
        self._nudged = None         # (her place, where she is now) while a large picture does not fit there
        self._wander_dir = -1
        self._wander_pause_ticks = 0

        # UI: Avatar Label (kept hidden when custom QPainter rendering is active)
        self.avatar_label = QLabel(self)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_label.hide()
        self._load_avatar(avatar_path)

        # Bubble (Passive Comic Speech Bubble with Typewriter effect)
        self.bubble = SpeechBubble()
        self.bubble.clicked.connect(self.reopen_last_bubble)
        self.bubble.quick_reply.connect(self.user_replied.emit)

        # Interaction Dialog (Interactive reply card)
        self.interaction_dialog = InteractionDialog()
        self.interaction_dialog.user_replied.connect(self.user_replied.emit)

        # Place initially at bottom-right corner of screen
        self._place_at_bottom_right()
        self._init_sight()

        # Subtle hovering animation, eye tracking & wandering timer
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._step_hover)
        self._anim_timer.start(80)
        self._sprite_enabled = True
        self.touch, self._pressed_at, self._touched = Touch(self), None, None
        self.setMouseTracking(True)             # (stroked without a button held)

        self._is_voice_listening = False
        self._right_long_pressed = False
        self._right_press_timer = QTimer(self)
        self._right_press_timer.setSingleShot(True)
        self._right_press_timer.timeout.connect(self._on_right_long_press)

    def _load_avatar(self, path: str):
        self.avatar_path = path
        self.current_filename = os.path.basename(path)
        size = QImageReader(path).size()
        if not size.isEmpty():
            w, h = self._picture_size(size.width(), size.height())
            self._base_pixmap = self._drawing(w, h)
            self._apply_facing_pixmap()
            self.avatar_label.resize(w, h)
            self._resize_in_view(w + 12, h + 14)
            self.avatar_label.move(6, 7)
        else:
            pet_name = self.config_mgr.get("pet_name", "哈Gemi")
            self.avatar_label.setText(pet_name)
            self.avatar_label.resize(160, 220)
            self.resize(160, 220)

    def _drawing(self, w: int, h: int) -> QPixmap:
        """Her picture at w x h for the screen she is on."""
        key = (self.avatar_path, w, h, self.devicePixelRatioF() or 1.0)
        if key not in self._drawings:
            pix = for_screen(QImage(self.avatar_path), w, h, key[-1])
            if pix.isNull():
                return pix
            if len(self._drawings) >= len(EMOTION_MAP):
                del self._drawings[next(iter(self._drawings))]
            self._drawings[key] = pix
        return self._drawings[key]

    def _picture_size(self, img_w: int, img_h: int) -> tuple:
        """Her size for a picture: the height that was set. Wide pictures get the same area instead (but no
        less than 360 px if they were that wide at full height), and none more than the screen has room for."""
        shape = img_w / img_h
        w = self.target_height * shape
        if shape > WIDE:
            w = max(min(w, 360.0), self.target_height * math.sqrt(WIDE * shape))
        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            area = screen.availableGeometry()
            w = min(w, area.width() / 2 - 12, (area.height() - 14) * shape)
        return max(1, round(w)), max(1, round(w / shape))

    def _resize_in_view(self, w: int, h: int):
        """Another picture may be larger: she makes room for it if it would leave the screen, and goes
        back to her place with the next one that fits there."""
        before = self.geometry()
        self.resize(w, h)
        screen = QApplication.screenAt(before.center())
        nudged = self._nudged is not None and self._nudged[1] == self.pos()
        place = self._nudged[0] if nudged else self.pos()
        self._nudged = None
        if screen and (nudged or screen.availableGeometry().contains(before)):      # else the user put her there
            self._move_into(screen.availableGeometry(), place)

    def _move_into(self, area: QRect, place: QPoint):
        """To her place, or as near to it as she is wholly in the area."""
        at = QPoint(max(area.x(), min(place.x(), area.x() + area.width() - self.width())),
                    max(area.y(), min(place.y(), area.y() + area.height() - self.height())))
        self.move(at)
        if at != place:
            self._nudged = (place, at)

    def update_size(self, new_height: int):
        self.target_height = new_height
        self._load_avatar(self.avatar_path)

    def set_emotion(self, emotion: str, hold_ms: int = 0):
        """Automatically switch outfit/expression based on critique emotion."""
        cfg_outfits = self.config_mgr.get("outfits", {})
        key = known(emotion)
        key = DRAWING_FOR.get(key, key)
        filename = cfg_outfits.get(key, EMOTION_MAP[key])
        full_path = os.path.join(ASSETS_DIR, filename)
        if os.path.exists(full_path) and self.current_filename != filename:
            print(f"[DesktopPet] Emotion triggered avatar switch: [{emotion}] -> {filename}", flush=True)
            self._load_avatar(full_path)

    # ---- touched by the mouse (ui/touch.py): another of her pictures for a moment ----
    def touch_voice(self) -> str:
        return "main"

    def touch_part(self, pos) -> str:
        return by_height(pos.y(), 7.0, self.height() - 7.0)

    def may_be_stroked(self) -> bool:
        return self._sprite_enabled and not self.switch_states().get("live")

    def touch_react(self, part: str, how: str, dx: float, dy: float):
        if how == "end":
            return
        if self._touched is None:
            before = self.avatar_path
            self.set_emotion("shy" if part == "head" else "shocked")
            if self.avatar_path == before:
                return
            self._touched = 0.0, self.current_filename, before
        self._touched = time.perf_counter() + 2.0, *self._touched[1:]

    def switch_states(self) -> dict:
        """What the menu ticks; the controller replaces this with the live states."""
        return {"tts": self.config_mgr.get("enable_tts", True), "auto": self.config_mgr.get("auto_mode", True)}

    def cycle_next_outfit(self):
        """Cycle to the next outfit/expression."""
        cfg_outfits = self.config_mgr.get("outfits", {})
        filenames = [cfg_outfits.get(k, EMOTION_MAP[k]) for k in ["confident", "curious", "shocked", "relieved"]]
        try:
            curr_idx = filenames.index(self.current_filename)
            next_idx = (curr_idx + 1) % len(filenames)
        except ValueError:
            next_idx = 0
        self.change_outfit(filenames[next_idx])

    def change_outfit(self, filename: str):
        full_path = os.path.join(ASSETS_DIR, filename)
        if os.path.exists(full_path):
            self._load_avatar(full_path)

    def _place_at_bottom_right(self):
        # (as narrow as she mostly is: the middle of a wide picture could be on the next screen already)
        screen_obj = saved_screen(self.config_mgr, min(self.width(), self.height()), self.height()) or self.screen() or QApplication.primaryScreen()
        geom = screen_obj.availableGeometry() if screen_obj else None
        saved_x = self.config_mgr.get("pet_pos_x", None)
        saved_y = self.config_mgr.get("pet_pos_y", None)

        if saved_x is not None and saved_y is not None and geom:
            try:
                sx, sy = int(saved_x), int(saved_y)
                if geom.x() - 100 <= sx <= geom.x() + geom.width() - 50 and \
                   geom.y() - 100 <= sy <= geom.y() + geom.height() - 50:
                    self.move(sx, sy)
                    if self.width() > self.height():        # she may have been put there with a narrower picture
                        self._move_into(geom, QPoint(sx, sy))
                    print(f"[DesktopPet] Restored saved pet position at ({sx}, {sy})", flush=True)
                    return
            except (ValueError, TypeError):
                pass

        if geom:
            x = geom.x() + geom.width() - self.width() - 80
            y = geom.y() + geom.height() - self.height() - 110
        else:
            x, y = 1400, 700
        self.move(x, y)
        print(f"[DesktopPet] Placed pet at ({x}, {y})", flush=True)

    def _apply_facing_pixmap(self):
        self.update()

    def _step_hover(self):
        self._hover_offset += 0.35 * self._hover_direction
        if abs(self._hover_offset) >= 2.5:
            self._hover_direction *= -1
        self.touch.tick()
        if self._touched and time.perf_counter() > self._touched[0]:
            (_, shown, before), self._touched = self._touched, None
            if self.current_filename == shown:  # (else she has changed it herself since)
                self._load_avatar(before)

        # Static edition stays stationary (gentle breathing hover only; wandering is exclusive to Dynamic Edition)
        self._facing_left = False

        self.update()

    def paintEvent(self, event):
        if not self._base_pixmap or self._base_pixmap.isNull():
            return

        ratio = self.devicePixelRatioF() or 1.0
        if abs(self._base_pixmap.devicePixelRatio() - ratio) > 0.01:        # she is on another screen now
            pix = self._drawing(self.width() - 12, self.height() - 14)
            if not pix.isNull():
                self._base_pixmap = pix

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)

        logical_sz = self._base_pixmap.deviceIndependentSize().toSize()
        w = logical_sz.width()
        h = logical_sz.height()
        ox = 6.0
        oy = 7.0 + self._hover_offset

        if self._facing_left:
            painter.translate(ox + w / 2.0, oy + h / 2.0)
            painter.scale(-1.0, 1.0)
            painter.translate(-(ox + w / 2.0), -(oy + h / 2.0))

        painter.drawPixmap(int(ox), int(oy), self._base_pixmap)

        if self._is_voice_listening:
            draw_listening_mic(painter, self.width(), time.perf_counter())

    def set_voice_listening(self, active: bool):
        self._is_voice_listening = bool(active)
        self.update()

    def _on_right_long_press(self):
        self._right_long_pressed = True
        self.voice_input_start.emit()

    def showEvent(self, event):
        super().showEvent(event)
        from ui.macos_window import apply_macos_always_on_top
        apply_macos_always_on_top(self)
        if sys.platform != "darwin":
            self.raise_()

    def set_sprite_enabled(self, enabled: bool):
        """Enables or disables the pet sprite to save resources while keeping tray & TTS active."""
        enabled = bool(enabled)
        self._sprite_enabled = enabled
        if not enabled:
            self.bubble.hide()
            self.interaction_dialog.hide()
            self.hide()
        else:
            if sys.platform == "darwin":
                from ui.macos_window import apply_macos_always_on_top
                apply_macos_always_on_top(self)
            self.show()
            if sys.platform != "darwin":
                self.raise_()

    def _bubble_anchor(self):
        x, y, w, h = self.x(), self.y(), self.width(), self.height()
        return QPoint(x + w // 2 - 8, y + 6), QRect(x + int(w * 0.12), y + 6, int(w * 0.76), h - 12)

    def show_critique(self, text: str, duration_ms: Optional[int] = None, replies=None):
        """replies: quick answers shown as buttons under the text."""
        self.bubble._full_text = text
        if not getattr(self, "_sprite_enabled", True) or not self.config_mgr.get("enable_bubble", True):
            return
        if sys.platform != "darwin":
            self.raise_()
        self.bubble.set_replies(replies)
        bw, bh = self.bubble.fit(text)

        bx, by = self._calc_bubble_pos(bw, bh, new=True)
        self.bubble.move(bx, by)
        self.bubble.show_text(text, duration_ms=duration_ms)
        if sys.platform != "darwin" and not bool(self.config_mgr.get("diag_disable_bubble_raise", False)):
            self.bubble.raise_()

    def reopen_last_bubble(self):
        """Reopens the last critique in the interaction dialog for chatting."""
        last_text = self.bubble._full_text
        if not last_text or not last_text.strip():
            self.show_critique(tr("刚才还没有锐评记录喵~ 点击我或按 Ctrl+F9 呼叫锐评吧！"))
            return

        self.bubble.hide()
        self.interaction_dialog.open_for_critique(last_text, self.pos())

    # Mouse drag & click & wheel events
    def wheelEvent(self, event):
        """Scroll mouse wheel over pet to cycle outfits instantly!"""
        self.cycle_next_outfit()
        event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self._pressed_at = event.globalPosition().toPoint()
            self.touch.end()
            event.accept()
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.cycle_next_outfit()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._right_long_pressed = False
            self._right_press_timer.start(350)
            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton:
            new_pos = event.globalPosition().toPoint() - self._drag_pos
            self.move(new_pos)
            if self._pressed_at is not None and (event.globalPosition().toPoint() - self._pressed_at).manhattanLength() > 6:
                self._pressed_at = None         # carried, not clicked
            if self.bubble.isVisible():
                self.bubble.move(*self._calc_bubble_pos(self.bubble.width(), self.bubble.height()))
                if sys.platform != "darwin":
                    self.bubble.raise_()
            if self.interaction_dialog.isVisible():
                dw = self.interaction_dialog.width()
                dh = self.interaction_dialog.height()
                self.interaction_dialog.move(new_pos.x() - dw + 45, new_pos.y() - dh - 10)
            event.accept()
        elif event.buttons() == Qt.MouseButton.NoButton:
            self.touch.moved(event.position(), event.globalPosition())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.config_mgr.save({
                "pet_pos_x": self.x(),
                "pet_pos_y": self.y()
            })
            if self._pressed_at is not None and self.touch.on:
                self.touch.click(event.position())
            self._pressed_at = None
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._right_press_timer.stop()
            if self._right_long_pressed:
                self._right_long_pressed = False
                self.voice_input_stop.emit()
            else:
                self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.touch.forget()                 # no words about the first click
            self.request_critique.emit()
            event.accept()

    def _show_context_menu(self, pos: QPoint):
        menu = QMenu(self)
        menu.setStyleSheet(styled("""
            QMenu {
                background-color: rgba(30, 25, 45, 245);
                color: #ffffff;
                border: 1.5px solid #ff4e88;
                border-radius: 10px;
                padding: 6px;
                font-family: "Microsoft YaHei";
            }
            QMenu::item {
                padding: 6px 20px;
                border-radius: 4px;
            }
            QMenu::item:selected {
                background-color: #ff4e88;
                color: #ffffff;
            }
        """))

        act_settings = QAction(tr("控制台与设置中心"), self)
        act_settings.triggered.connect(self.open_settings.emit)
        menu.addAction(act_settings)

        menu.addSeparator()

        pet_name = self.config_mgr.get("pet_name", "") or info().pet_name
        act_critique = QAction(tr("呼叫{pet_name}锐评 (Ctrl+F9)", pet_name=pet_name), self)
        act_critique.triggered.connect(self.request_critique.emit)
        menu.addAction(act_critique)

        act_picture = QAction(tr("定住画面问她") + (f" ({key})" if (key := self.config_mgr.get("picture_hotkey", "Ctrl+Alt+S")) else ""), self)
        act_picture.triggered.connect(self.ask_picture.emit)
        menu.addAction(act_picture)
        if seen := self.switch_states().get("seen"):
            menu.addAction(seen).triggered.connect(lambda _checked=False: self.see_picture.emit())

        act_reopen = QAction(tr("打开刚才的评论"), self)
        act_reopen.triggered.connect(self.reopen_last_bubble)
        menu.addAction(act_reopen)

        companion.add_menu(menu, self)

        act_live = QAction(tr("结束陪看") if self.switch_states().get("live") else tr("开始陪看（实时看屏幕、聊天）"), self)
        act_live.triggered.connect(self.toggle_live_watch.emit)
        menu.addAction(act_live)

        # Outfit submenu
        outfit_menu = menu.addMenu(tr("切换造型 (滚轮/中键/Ctrl+F11)"))
        outfit_menu.setStyleSheet(menu.styleSheet())

        cfg_outfits = self.config_mgr.get("outfits", {})
        for emo in ["confident", "curious", "shocked", "relieved"]:
            fn = cfg_outfits.get(emo, EMOTION_MAP[emo])
            label = tr(OUTFIT_LABELS.get(emo, emo))
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(self.current_filename == fn)
            action.triggered.connect(lambda checked=False, target_fn=fn: self.change_outfit(target_fn))
            outfit_menu.addAction(action)
        self.add_screen_entries(menu)

        menu.addSeparator()

        state = self.switch_states()
        switch_menu = menu.addMenu(tr("快捷开关"))
        switch_menu.setStyleSheet(menu.styleSheet())
        for title, on, sig in ((tr("语音播报 (Ctrl+F10)"), state["tts"], self.toggle_tts), (tr("自动感知"), state["auto"], self.toggle_auto)):
            a = QAction(title, self)
            a.setCheckable(True)
            a.setChecked(bool(on))
            a.triggered.connect(lambda _checked=False, sig=sig: sig.emit())
            switch_menu.addAction(a)
        if sys.platform == "win32":
            a = QAction(tr("全屏游戏时退到后台"), self)
            a.setCheckable(True)
            a.setChecked(bool(self.config_mgr.get("fullscreen_step_back", False)))
            a.triggered.connect(lambda _checked=False: self.toggle_step_back.emit())
            switch_menu.addAction(a)
        a = QAction(tr("鼠标穿透（点不到她）"), self)
        a.triggered.connect(lambda _checked=False: self.toggle_click_through.emit())
        switch_menu.addAction(a)

        act_sleep = QAction(tr("睡眠模式 (关闭立绘与感知)"), self)
        act_sleep.triggered.connect(self.enter_sleep_mode.emit)
        menu.addAction(act_sleep)

        menu.addSeparator()

        act_quit = QAction(tr("退出程序"), self)
        act_quit.triggered.connect(self.quit_app.emit)
        menu.addAction(act_quit)

        menu.exec(pos)

    def closeEvent(self, event):
        self.bubble.close()
        self.interaction_dialog.close()
        super().closeEvent(event)
