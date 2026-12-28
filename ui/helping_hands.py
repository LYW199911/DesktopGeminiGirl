"""Carries out the plain orders: opens websites, writes the user's words into a chat (brain/plain_orders.py), and does
small things to the computer like the volume (brain/computer_orders.py)."""
from __future__ import annotations

import os
import threading
import time

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices

from brain import computer_orders, plain_orders, relationship
from brain.activity_log import process_stem
from brain.plain_orders import CHATS, TypeOrder, WebOrder, type_order, web_order
from brain.user_profile import without_secrets
from perception import desktop_items, system_actions, text_entry
from perception.window_tracker import front_window_info
from ui.live_watch import live_of


class HelpingHands:
    def __init__(self, owner):
        self.owner = owner
        self._typing = threading.Lock()
        get = owner.config_mgr.get
        plain_orders.names = lambda: (str(get("pet_name", "") or ""), str(get("second_pet_name", "") or ""))

    def takes(self, comment: str, context: dict = None) -> bool:
        order = type_order(comment)
        if order:
            self.owner.click_consent.cancel()
            self._type(order, context)
            return True
        orders = () if live_of(self.owner) or not system_actions.IS_WIN else computer_orders.read(comment)
        if orders:
            self.owner.click_consent.cancel()
            self._do(orders, comment, context)
            return True
        order = web_order(comment)
        if not order or order.plain and self._on_desktop(order.called):
            return False                            # the program of that name is opened as before
        self.owner.click_consent.cancel()
        self._open(order)
        return True

    def _say(self, line: str):
        self.owner.critique_ready.emit(relationship.say(line, self.owner.config_mgr.get))

    # ------------------------------------------------------------------ the computer
    def _do(self, orders, comment: str, context: dict):
        """By the same switches and rules as what the AI asks for."""
        o = self.owner
        o.logger.info(f"电脑小命令：{'、'.join(x.key for x in orders)}")
        if not o.engine.may_click():
            return self._say("[helpless] 帮你弄电脑要先在设置的「说话与互动」里打开「帮你动手」，权限也别选「只看不点」喵~")
        if any(x.key in ("screenshot", "snip") for x in orders):
            o.pet.bubble.hide_bubble()              # not in the picture
        done = relationship.say(computer_orders.tell(orders, system_actions.STEP), o.config_mgr.get)
        why = o._ask_system([(x.key, "" if x.number is None else str(x.number)) for x in orders],
                            {"comment": comment, "window": context or front_window_info()}, done)
        if why:
            o.logger.warning(f"没有做系统操作：{why}。")
            self._say(f"[helpless] 这个没弄成喵，{why}~")

    # ------------------------------------------------------------------ websites
    @staticmethod
    def _on_desktop(called: str) -> bool:
        called = called.replace(" ", "").lower()
        for folder in desktop_items.desktop_dirs():
            try:
                if any(called in n.replace(" ", "").lower() and n.lower().endswith((".lnk", ".url", ".exe")) for n in os.listdir(folder)):
                    return True
            except OSError:
                pass
        return False

    def _open(self, order: WebOrder):
        o = self.owner
        o.logger.info(f"打开网页：{order.title}" + (f"，搜「{without_secrets(order.query)}」" if order.query else ""))
        if not QDesktopServices.openUrl(QUrl(order.url)):
            self._say("[helpless] 欸，浏览器没有打开喵，主人看看电脑有没有设默认浏览器？")
        elif order.query:
            self._say(f"[happy] 在{order.title}上搜「{order.query[:30]}」，给你打开啦喵~")
        else:
            self._say(f"[happy] {order.title}，打开啦喵~")

    # ------------------------------------------------------------------ writing
    def _type(self, order: TypeOrder, context: dict):
        o = self.owner
        if not order.text:
            return self._say("[curious] 要输入什么呀？连内容一起说，比如「帮我在 QQ 上输入 我晚点到」喵~")
        if not o.engine.may_click():
            return self._say("[helpless] 帮你打字要先在设置的「说话与互动」里打开「帮你动手」，权限也别选「只看不点」喵~")
        if o.desktop_actor.stopped:
            return self._say("[helpless] 已经紧急停止啦，在右键菜单「互动」里恢复之后本喵才能动手喵~")
        threading.Thread(target=self._work, args=(order, context), name="write-down", daemon=True).start()

    def _work(self, order: TypeOrder, context: dict):
        o = self.owner
        if not self._typing.acquire(blocking=False):
            return
        try:
            time.sleep(0.25)                        # the box the user typed in is closing
            if order.programs:
                window = text_entry.find_window(order.programs)
                if not window:
                    return self._say(f"[helpless] 没找到打开着的{order.app}喵，先把聊天窗口打开再叫我~")
            else:
                window = context if context and context.get("hwnd") and not context.get("is_self") else front_window_info()
            why = text_entry.judge(window, o.config_mgr.get("dev_agent_permission_level", "observe_only"), o.activity.blocklist())
            how = "no"
            if not why:
                how, why = text_entry.write(window["hwnd"], order.text, process_stem(window.get("process", "")) in CHATS, order.search_box,
                                            stop=lambda: o.desktop_actor.stopped or o.desktop_actor.escape_pressed())
            where = order.app or "输入框"
            o.logger.info(f"帮主人输入：{where}，{len(order.text)} 个字，结果 {how}{'：' + why if why else ''}。")       # not the words
            self._say({
                "typed": "[happy] 打好啦，看一眼没错就自己按发送喵~" if not order.send else "[confident] 字打好啦，不过发送得主人自己按，本喵可不敢乱发喵~",
                "unsure": f"[curious] 往{where}里打了，不过本喵看不到打没打进去，主人瞧一眼？没有的话先点一下输入框再叫我喵~",
            }.get(how, f"[helpless] 没打进去喵，{why}。先点一下要输入的地方，再叫我一次~"))
        except Exception as e:
            o.logger.error(f"帮主人输入出错: {type(e).__name__}")
            self._say("[helpless] 欸，没打进去喵，出了点小问题…")
        finally:
            self._typing.release()
