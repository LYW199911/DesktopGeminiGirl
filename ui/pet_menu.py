"""What the menus of the moving and of the still pet have in common: the same entries, names and order in both."""
from __future__ import annotations

import sys

from PyQt6.QtGui import QAction

from lang import tr
from . import companion


def add(menu, pet, title: str, slot, ticked=None) -> QAction:
    """ticked: None for a plain entry, else whether it has its tick now."""
    a = QAction(title, pet)
    if ticked is not None:
        a.setCheckable(True)
        a.setChecked(bool(ticked))
    a.triggered.connect(lambda _checked=False: slot())
    menu.addAction(a)
    return a


def begin(menu, pet):
    """The upper part; returns the submenu 互动, for what only this kind of pet can do."""
    state = pet.switch_states()
    add(menu, pet, tr("呼叫锐评 (Ctrl+F9)"), pet.request_critique.emit)
    add(menu, pet, tr("结束陪看") if state.get("live") else tr("开始陪看（看屏幕、聊天）"), pet.toggle_live_watch.emit)
    if sys.platform == "win32" and bool(pet.config_mgr.get("full_control_enabled", False)):
        add(menu, pet, tr("全程操控（语音/任务）"), pet.open_full_control.emit)
    companion.add_menu(menu, pet)
    play = menu.addMenu(tr("互动"))
    key = pet.config_mgr.get("picture_hotkey", "Ctrl+Alt+S")
    add(play, pet, tr("定住画面问她") + (f" ({key})" if key else ""), pet.ask_picture.emit)
    if state.get("seen"):
        add(play, pet, state["seen"], pet.see_picture.emit)
    add(play, pet, tr("打开刚才的评论"), pet.reopen_last_bubble)
    return play


def end(menu, pet):
    """The switches, the settings and the way out."""
    state = pet.switch_states()
    menu.addSeparator()
    moves = hasattr(pet, "toggle_lock_move")            # (the still one never walks)
    if moves:       # Says what a click does; still = walking and flying both unticked in the settings
        add(menu, pet, tr("禁止移动") if any(pet.config_mgr.move_settings()) else tr("恢复移动"), pet.toggle_lock_move.emit)
    add(menu, pet, tr("鼠标穿透（点不到她）"), pet.toggle_click_through.emit)
    more = menu.addMenu(tr("快捷开关"))
    add(more, pet, tr("语音播报 (Ctrl+F10)"), pet.toggle_tts.emit, state["tts"])
    add(more, pet, tr("只听声音（藏起立绘和气泡）"), pet.toggle_voice_only.emit, not pet.config_mgr.get("enable_pet_sprite", True))
    add(more, pet, tr("自动感知"), pet.toggle_auto.emit, state["auto"])
    if sys.platform == "win32":
        add(more, pet, tr("全屏游戏时退到后台"), pet.toggle_step_back.emit, pet.config_mgr.get("fullscreen_step_back", False))
    if moves:
        anti = pet.gravity_mode() == "anti"
        add(more, pet, tr("反重力（拖到哪里就站在哪里）"), lambda: pet.set_gravity_mode("normal" if anti else "anti"), anti)
    more.addSeparator()
    add(more, pet, tr("睡眠模式 (关闭立绘与感知)"), pet.enter_sleep_mode.emit)
    menu.addSeparator()
    add(menu, pet, tr("设置中心"), pet.open_settings.emit)
    add(menu, pet, tr("退出程序"), pet.quit_app.emit)
