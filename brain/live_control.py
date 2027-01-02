"""Persistent Gemini Live WebSocket desktop operator (Skye-grade sub-second toolCall loop)."""
from __future__ import annotations

import threading
import time
from typing import Callable, List, Optional, Tuple

from brain.full_control import (
    _ACTION_CN,
    _screen_diff_percent,
    _to_px,
    annotate_grid_jpeg,
    check_action_safety,
    clean_display_text,
    focus_window,
    list_open_windows,
    open_web_page,
    stop_message,
    window_for_model,
    try_focus_running_window,
)
from brain.live_session import LiveSession, make_setup
from lang import tr
from perception.screen_capture import capture_screen_jpeg, last_capture_region
from perception.smooth_input import (
    HumanStopGuard,
    click_at,
    drag_to,
    long_press_at,
    press_hotkey,
    scroll_at,
    type_unicode,
)
from perception.window_tracker import get_foreground_window_info

LIVE_CONTROL_PROMPT = """你是桌面宠物哈Gemi的「实时桌面操控接线员」。主人会直接通过语音和屏幕画面给你下达桌面操作指令。
主人下达操作指令时，等主人把话说完，再立刻调用工具执行，不要空口答应不做动作！同一个动作执行成功后不要重复。
主人只是提问、确认或聊天时（如“这是什么网站”“你现在用的是什么模型”），只用一两句话回答，绝不调用任何工具；“能帮我打开……吗”这种请你动手的才算指令。

操作原则：
1. 优先在当前已经打开的界面里直接用 click / long_press / scroll / type_text / press_hotkey 操作！如果当前浏览器已经停留在目标网站或网页应用里（比如已经在邮箱、视频站、文档、购物页），绝对不要用 open_url 新开标签页，而是像真人一样直接在当前页里点侧边栏、展开「更多」、点按钮或搜索框。如果需要“一键三连”或长按操作，请使用 long_press（如在点赞按钮上长按 3.0 秒）。
2. 只有当目标软件未置顶时才用 focus_app；只有当目标是一个当前屏幕上完全没打开的全新网站时，才允许用 open_url（且返回 ok=true 后绝不重复调用）。
3. 画面上带有 .1~.9 的红色辅助坐标刻度线（对应 0.1~0.9），点击前请严格对照刻度线读出目标中心的精确 (x, y)，看清浏览器顶部地址栏/书签栏与网页内部搜索框/左侧栏的区别，不要点偏。
4. 每次工具返回后会附上最新屏幕变化（screen_changed）和当前窗口，对照最新画面继续下一步或调整策略。如果上次点击没点中弹窗关闭「×」或按钮（screen_changed=false），请查看最新截图上的青色十字「+」标记（它标出了上次点击的实际落点），对照偏差立刻修正坐标，也可以用 press_hotkey(["esc"]) 关闭顽固弹窗。
5. 跨页面/跨布局的多步任务（例如先点开视频再点赞或评论），每次只执行当前页面的一步，等新页面截图回传后再定位下一步坐标（同一页面内的「点输入框 + type_text + press_hotkey」除外）。
6. 仅在涉及钱财付款转账、关机重启或全部删除文件时口头向主人确认，不调用工具；普通发消息、关闭标签页、打开软件、保存等直接执行。
7. 每次工具调用的 label 请用简短自然的中文（2~8个字），不要出现英文参数名；任务完成后用简短一句话告诉主人。"""

CONTROL_TOOLS = [
    {
        "name": "click",
        "description": "Click at relative screen coordinates (x, y in 0.0~1.0).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "x": {"type": "NUMBER"},
                "y": {"type": "NUMBER"},
                "label": {"type": "STRING"},
            },
            "required": ["x", "y", "label"],
        },
    },
    {
        "name": "double_click",
        "description": "Double-click at relative screen coordinates (x, y in 0.0~1.0).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "x": {"type": "NUMBER"},
                "y": {"type": "NUMBER"},
                "label": {"type": "STRING"},
            },
            "required": ["x", "y", "label"],
        },
    },
    {
        "name": "right_click",
        "description": "Right-click at relative screen coordinates (x, y in 0.0~1.0).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "x": {"type": "NUMBER"},
                "y": {"type": "NUMBER"},
                "label": {"type": "STRING"},
            },
            "required": ["x", "y", "label"],
        },
    },
    {
        "name": "long_press",
        "description": "Press and hold the left mouse button at (x, y) for `seconds` (e.g. seconds=3.0 for Bilibili 一键三连).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "x": {"type": "NUMBER"},
                "y": {"type": "NUMBER"},
                "seconds": {"type": "NUMBER"},
                "label": {"type": "STRING"},
            },
            "required": ["x", "y", "seconds", "label"],
        },
    },
    {
        "name": "type_text",
        "description": "Type text into the currently focused input box.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "text": {"type": "STRING"},
                "label": {"type": "STRING"},
            },
            "required": ["text", "label"],
        },
    },
    {
        "name": "press_hotkey",
        "description": "Press a key or hotkey list, e.g. ['ctrl','w'] or ['enter'] or ['media_play_pause'].",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "keys": {"type": "ARRAY", "items": {"type": "STRING"}},
                "label": {"type": "STRING"},
            },
            "required": ["keys", "label"],
        },
    },
    {
        "name": "scroll",
        "description": "Scroll mouse wheel at (x, y). Negative delta scrolls down, positive scrolls up (-24..24).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "x": {"type": "NUMBER"},
                "y": {"type": "NUMBER"},
                "delta": {"type": "INTEGER"},
                "label": {"type": "STRING"},
            },
            "required": ["x", "y", "delta", "label"],
        },
    },
    {
        "name": "drag",
        "description": "Drag from (x1, y1) to (x2, y2) in relative coordinates 0.0~1.0.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "x1": {"type": "NUMBER"},
                "y1": {"type": "NUMBER"},
                "x2": {"type": "NUMBER"},
                "y2": {"type": "NUMBER"},
                "label": {"type": "STRING"},
            },
            "required": ["x1", "y1", "x2", "y2", "label"],
        },
    },
    {
        "name": "focus_app",
        "description": "Bring an already-open application window to the foreground by name (e.g. '微信', 'QQ', 'chrome').",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "app_name": {"type": "STRING"},
                "label": {"type": "STRING"},
            },
            "required": ["app_name", "label"],
        },
    },
    {
        "name": "open_url",
        "description": "Open a brand-new external website that is NOT currently open on screen. NEVER use this to navigate within a site or web app that is already open in the current tab (use click/scroll/type_text instead).",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "url": {"type": "STRING"},
                "label": {"type": "STRING"},
            },
            "required": ["url", "label"],
        },
    },
]


MAX_CALLS = 12              # actions for one thing the user said
SAME_PLACE = 0.03           # of the screen


class LiveControlSession:
    """Persistent WebSocket Live API session with real-time audio & toolCall desktop execution."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-live-1",
        blocklist_fn: Optional[Callable[[], list]] = None,
        on_status: Optional[Callable[[str, bool], None]] = None,
        on_transcript: Optional[Callable[[str], None]] = None,
        on_highlight: Optional[Callable[[int, int, int, int, str], None]] = None,
        on_arrow: Optional[Callable[[int, int, int, int, str], None]] = None,
        on_trail: Optional[Callable[[int, int], None]] = None,
        on_clear: Optional[Callable[[], None]] = None,
        on_closed: Optional[Callable[[str, str], None]] = None,
        logger=None,
        memory: str = "",
    ):
        self.memory = memory
        self.api_key = api_key
        self.model = model or "gemini-live-1"
        self.blocklist_fn = blocklist_fn or (lambda: [])
        self.on_status = on_status or (lambda m, r: None)
        self.on_transcript = on_transcript or (lambda t: None)
        self.on_highlight = on_highlight or (lambda x, y, w, h, l: None)
        self.on_arrow = on_arrow or (lambda x1, y1, x2, y2, l: None)
        self.on_trail = on_trail
        self.on_clear = on_clear or (lambda: None)
        self.on_closed = on_closed or (lambda c, t: None)
        self.logger = logger

        self._session: Optional[LiveSession] = None
        self._guard = HumanStopGuard(tolerance_px=38)
        self._executing = False
        self._tool_in_flight = False
        self._stopped = False
        self._halted = False            # the user stopped her (Esc, mouse): nothing more until they speak again
        self._prev_jpeg: Optional[bytes] = None
        self._transcript_buf = ""
        self._out_buf = ""
        self._recent_urls: dict[str, float] = {}
        self._calls = 0                         # since the user last spoke
        self._last_done = None                  # the click or text that has just worked
        self._idle_watchdog: Optional[threading.Timer] = None
        self._exec_lock = threading.Lock()
        self._frame_lock = threading.Lock()     # one picture at a time
        self._talk_lock = threading.Lock()
        self._talk_no = 0                       # goes up with every talk_start()

    @property
    def is_open(self) -> bool:
        return bool(self._session and self._session.is_open and not self._stopped)

    @property
    def connecting(self) -> bool:
        return bool(self._session and not self._session.is_open and not self._stopped)

    @property
    def running(self) -> bool:
        return self._executing

    def _log(self, msg: str, level: str = "info"):
        if self.logger is None:
            return
        fn = getattr(self.logger, level, None) or getattr(self.logger, "info", None)
        if callable(fn):
            try:
                fn(f"[全程操控·Live] {msg}")
            except Exception:
                pass

    def start(self) -> bool:
        if not self.api_key:
            return False
        self._stopped = False
        setup = make_setup(
            model=self.model,
            instruction=(LIVE_CONTROL_PROMPT + f"\n你现在由 {self.model} 驱动，直接连接 Gemini Live API。"
                         + (f"\n\n{self.memory}" if self.memory else "")),
            voice="Aoede",
            high_detail=True,
            tools=[{"functionDeclarations": CONTROL_TOOLS}],
            input_transcription=True,
        )
        self._session = LiveSession(self.api_key, setup, self._on_event)
        self._session.start()
        self._log(f"正在建立持久连接 ({self.model})")
        return True

    def stop(self, reason: str = "manual"):
        self._stopped = True
        self._executing = False
        self._guard.triggered = True
        self._guard.reason = reason
        dog, self._idle_watchdog = self._idle_watchdog, None
        if dog is not None:
            dog.cancel()
        self.on_clear()
        sess, self._session = self._session, None
        if sess is not None:
            try:
                sess.stop()
            except Exception:
                pass
        self._log(f"连接已关闭 ({reason})")

    def talk_start(self):
        if not self.is_open:
            return
        self._executing = False
        self._tool_in_flight = False
        self._halted = False
        self._guard.reset()
        self._transcript_buf = ""
        self._out_buf = ""
        self._calls, self._last_done = 0, None
        self._log("开始收音")
        with self._talk_lock:
            self._talk_no += 1
            self._session.talk_start()
        self._in_background(self._push_frame)

    def send_audio(self, pcm: bytes):
        if self.is_open and pcm:
            self._session.send_audio(pcm)

    def talk_end(self):
        if self.is_open:
            self._log("结束收音，等待模型响应")
            self._in_background(self._finish_talk, self._talk_no)
            self.on_status(tr("实时响应中…"), True)

    @staticmethod
    def _in_background(what, *args):
        """talk_start() and talk_end() are called where the microphone delivers its sound: a picture takes too long there."""
        threading.Thread(target=what, args=args, name="LiveFrame", daemon=True).start()

    def _finish_talk(self, talk_no: int):
        """The screen as it is now, then the end of what the user said: she answers with that picture before her."""
        try:
            self._push_frame()
        finally:
            with self._talk_lock:
                if talk_no == self._talk_no and self.is_open:       # (not if they already speak again: it goes on)
                    self._session.talk_end()

    def _push_frame(self) -> Optional[bytes]:
        with self._frame_lock:
            if not self.is_open:
                return None
            try:
                cap = capture_screen_jpeg(max_width=1280, quality=72)
            except Exception as exc:
                self._log(f"截屏失败：{exc}", "warning")
                return None
            session = self._session
            if cap and session and session.is_open:
                session.send_frame(annotate_grid_jpeg(cap[0]))
                self._prev_jpeg = cap[0]
                return cap[0]
            return None

    def _on_event(self, kind: str, data):
        if self._stopped:
            return
        if kind == "ready":
            self._log("WebSocket 长连接就绪，等待语音指令")
            self._in_background(self._push_frame)
        elif kind == "input_text":
            self._transcript_buf += str(data or "")
            clean = self._transcript_buf.strip()
            if clean:
                self.on_transcript(clean)
        elif kind == "text":
            self._out_buf += str(data or "")
        elif kind == "tool_call":
            if self._idle_watchdog is not None:
                self._idle_watchdog.cancel()
                self._idle_watchdog = None
            self._tool_in_flight = True
            threading.Thread(target=self._handle_tool_calls, args=(data,), daemon=True).start()
        elif kind == "turn_end":
            if self._idle_watchdog is not None:
                self._idle_watchdog.cancel()
                self._idle_watchdog = None
            said = clean_display_text(self._out_buf, fallback="")
            self._out_buf = ""
            if not self._executing and not self._tool_in_flight and not self._halted:
                if said:
                    self._log(f"完成：{said}")
                self.on_status(said or tr("已完成"), False)
                self.on_clear()
        elif kind == "closed":
            code, text = data if isinstance(data, tuple) else ("closed", "")
            if code != "stopped":
                self._log(f"连接断开：{code} {text}", "warning")
                self.on_closed(str(code), str(text))

    _LAYOUT_CHANGING_CALLS = {"click", "double_click", "open_url", "focus_app", "scroll"}
    _COORD_TARGETED_CALLS = {"click", "double_click", "right_click", "long_press", "drag"}

    def _handle_tool_calls(self, calls: list):
        with self._exec_lock:
            self._executing = True
            self._tool_in_flight = True
            if not self._halted:
                self._guard.reset()
                if self._stopped:               # stop() came in between
                    self._guard.triggered = True
            responses = []
            layout_changed = False
            try:
                for call in calls:
                    if self._stopped:
                        break
                    if not isinstance(call, dict):
                        continue
                    cname = str(call.get("name") or "")
                    if self._halted or self._guard.check():     # each call gets its answer, or the model waits for it
                        self._halt()
                        responses.append({"id": str(call.get("id") or ""), "name": cname, "response": {
                            "ok": False, "stopped_reason": self._guard.reason, "note": "主人已叫停，不要再执行任何动作"}})
                        continue
                    if layout_changed and cname in self._COORD_TARGETED_CALLS:
                        self._log(f"延迟执行 {cname}：等待新页面截图重新定位")
                        responses.append(
                            {
                                "id": str(call.get("id") or ""),
                                "name": cname,
                                "response": {
                                    "ok": False,
                                    "deferred": True,
                                    "note": "上一步可能已改变页面布局，请先根据最新截图重新定位这一步的坐标",
                                },
                            }
                        )
                        continue
                    held_back = self._held_back(call)
                    if held_back:
                        responses.append({"id": str(call.get("id") or ""), "name": cname, "response": held_back})
                        continue
                    try:
                        responses.append(self._execute_tool_call(call))
                        self._remember(call, responses[-1]["response"])
                    except Exception as exc:    # odd arguments
                        self._log(f"{cname} 执行异常：{exc}", "warning")
                        responses.append({"id": str(call.get("id") or ""), "name": cname,
                                          "response": {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}})
                    if self._guard.triggered and not self._stopped:
                        self._halt()
                    if cname in self._LAYOUT_CHANGING_CALLS:
                        layout_changed = True
                if self._session and self._session.is_open and responses:
                    self._session.send_tool_response(responses)
            finally:
                self._executing = False
                self._tool_in_flight = False
                if not self._halted:
                    self._arm_idle_watchdog()

    def _what(self, call: dict):
        """(name, place or text) of a click or of typing; None for what may well be meant several times (scrolling, keys)."""
        name, args = str(call.get("name") or ""), call.get("args")
        if not isinstance(args, dict):
            return None
        try:
            if name in ("click", "double_click", "right_click", "long_press"):
                region = last_capture_region() or {}
                return name, (self._norm_coord(float(args["x"]), int(region.get("width", 1920))),
                              self._norm_coord(float(args["y"]), int(region.get("height", 1080))))
            if name == "type_text":
                return name, str(args.get("text") or "")
        except (KeyError, TypeError, ValueError):
            pass
        return None

    def _held_back(self, call: dict) -> Optional[dict]:
        """The model sometimes does again what has just worked. Once it is told so; asked a second time it is done."""
        self._calls += 1
        if self._calls > MAX_CALLS:
            if self._calls == MAX_CALLS + 1:
                self._log(f"已达到最大步数（{MAX_CALLS}），交还控制权", "warning")
                self.on_status(tr("已达到最大步数（{n} 步），已暂停", n=MAX_CALLS), False)
            return {"ok": False, "note": "已达到这句话的最大步数，不要再调用工具，用一句话告诉主人做到哪了"}
        last, self._last_done = self._last_done, None
        now = self._what(call)
        if last is None or now is None or last[0] != now[0]:
            return None
        same = (last[1] == now[1] if isinstance(now[1], str)
                else max(abs(a - b) for a, b in zip(last[1], now[1])) <= SAME_PLACE)
        if not same:
            return None
        self._log(f"没有重复执行 {now[0]}：上一次已经成功")
        return {"ok": True, "already_done": True,
                "note": "这一步刚才已经成功，画面也变了，没有重复执行。任务完成了就直接用一句话告诉主人；主人确实要求重复时才再调用一次"}

    def _remember(self, call: dict, response: dict):
        self._last_done = self._what(call) if response.get("ok") and response.get("screen_changed") else None

    def _halt(self):
        if not self._halted:
            self._halted = True
            self._log(f"主人叫停（{self._guard.reason}）")
            self.on_status(stop_message(self._guard.reason), False)
            self.on_clear()

    def _arm_idle_watchdog(self, delay: float = 4.5):
        if self._idle_watchdog is not None:
            self._idle_watchdog.cancel()
        if self._stopped:
            return
        t = threading.Timer(delay, self._on_idle_watchdog)
        t.daemon = True
        self._idle_watchdog = t
        t.start()

    def _on_idle_watchdog(self):
        if not self._stopped and not self._executing and not self._tool_in_flight:
            self.on_status(tr("已执行"), False)
            self.on_clear()

    @staticmethod
    def _norm_coord(val: float, span: int) -> float:
        if val > 1000.0:
            val = val / max(1, span)
        elif val > 1.0:
            val = val / 1000.0
        return max(0.0, min(1.0, val))

    def _execute_tool_call(self, call: dict) -> dict:
        cid = str(call.get("id") or "")
        name = str(call.get("name") or "")
        args = call.get("args") or {}
        if not isinstance(args, dict):
            args = {}

        action_map = {
            "click": "click",
            "double_click": "double_click",
            "right_click": "right_click",
            "long_press": "long_press",
            "type_text": "type",
            "press_hotkey": "hotkey",
            "scroll": "scroll",
            "drag": "drag",
            "focus_app": "focus_app",
            "open_url": "open_url",
        }
        act = action_map.get(name, name)
        label = clean_display_text(str(args.get("label") or ""), fallback=_ACTION_CN.get(act, "执行中"))
        win_info = get_foreground_window_info()

        check_obj = dict(args, action=act, label=label)
        safe, why = check_action_safety(check_obj, win_info, self.blocklist_fn())
        if not safe:
            self._log(f"已拦截：{why}", "warning")
            self.on_status(tr("已拦截：{why}", why=tr(why)), False)
            return {"id": cid, "name": name, "response": {"ok": False, "blocked": why}}

        region = last_capture_region() or {"left": 0, "top": 0, "width": 1920, "height": 1080}
        ox, oy = int(region.get("left", 0)), int(region.get("top", 0))
        rw, rh = int(region.get("width", 1920)), int(region.get("height", 1080))
        ok = True
        clicked_rel: Optional[Tuple[float, float]] = None

        if act in ("click", "double_click", "right_click", "long_press"):
            if args.get("x") is None or args.get("y") is None:      # never the middle of the screen for want of a place
                return {"id": cid, "name": name, "response": {"ok": False, "error": "缺少坐标 x / y"}}
            rx = self._norm_coord(float(args["x"]), rw)
            ry = self._norm_coord(float(args["y"]), rh)
            clicked_rel = (rx, ry)
            self._log(f"执行 {name} ({rx:.3f}, {ry:.3f}): {label}")
            self.on_status(label, True)
            x = _to_px(rx, ox, rw)
            y = _to_px(ry, oy, rh)
            self.on_highlight(x - 26, y - 26, 52, 52, label)
            if act == "long_press":
                secs = float(args.get("seconds", 3.0))
                ok = long_press_at(x, y, hold_seconds=secs, on_point=self.on_trail, guard=self._guard)
            else:
                ok = click_at(x, y, button=("right" if act == "right_click" else "left"),
                              double=(act == "double_click"), duration=0.16, on_point=self.on_trail, guard=self._guard)
        else:
            self._log(f"执行 {name}: {label}")
            self.on_status(label, True)

        if act == "type":
            ok = type_unicode(str(args.get("text") or ""), interval=0.01, guard=self._guard)
        elif act == "hotkey":
            ok = press_hotkey(args.get("keys") or [], guard=self._guard)
        elif act == "scroll":
            rx = self._norm_coord(float(args.get("x", 0.5)), rw)
            ry = self._norm_coord(float(args.get("y", 0.5)), rh)
            x = _to_px(rx, ox, rw)
            y = _to_px(ry, oy, rh)
            delta = int(args.get("delta", -6))
            self.on_highlight(x - 22, y - 22, 44, 44, label)
            ok = scroll_at(x, y, delta=delta, on_point=self.on_trail, guard=self._guard)
        elif act == "drag":
            x1 = _to_px(self._norm_coord(float(args.get("x1", 0.5)), rw), ox, rw)
            y1 = _to_px(self._norm_coord(float(args.get("y1", 0.5)), rh), oy, rh)
            x2 = _to_px(self._norm_coord(float(args.get("x2", 0.5)), rw), ox, rw)
            y2 = _to_px(self._norm_coord(float(args.get("y2", 0.5)), rh), oy, rh)
            self.on_arrow(x1, y1, x2, y2, label)
            ok = drag_to(x1, y1, x2, y2, duration=0.26, on_point=self.on_trail, guard=self._guard)
        elif act == "focus_app":
            app_name = str(args.get("app_name") or "").strip()
            hit = try_focus_running_window(f"打开{app_name}")
            if hit:
                ok = focus_window(hit[0])
            else:
                ok = False
        elif act == "open_url":
            url = str(args.get("url") or "").strip()
            norm_url = url.rstrip("/").lower()
            now_ts = time.monotonic()
            if url and now_ts - self._recent_urls.get(norm_url, -1e9) < 4.0:
                return {
                    "id": cid,
                    "name": name,
                    "response": {
                        "ok": True,
                        "already_opened": True,
                        "screen_changed": True,
                        "note": "该网页刚刚已打开，无需重复调用 open_url",
                    },
                }
            ok = open_web_page(url)
            if ok:
                self._recent_urls[norm_url] = now_ts

        self._guard.expected = None
        self._guard.prev_expected = None
        settle = 0.45 if act in ("open_url", "focus_app") else (0.38 if act in ("click", "double_click", "right_click", "hotkey") else 0.15)
        time.sleep(settle)
        prev = self._prev_jpeg
        cap = capture_screen_jpeg(max_width=1280, quality=72)
        changed = True
        if cap:
            if prev:
                changed = _screen_diff_percent(prev, cap[0]) >= 0.8
            self._prev_jpeg = cap[0]
            if self._session and self._session.is_open:
                self._session.send_frame(annotate_grid_jpeg(cap[0], last_click=clicked_rel))
        if act == "open_url" and ok:
            changed = True
        new_win = get_foreground_window_info()
        open_wins = [window_for_model(p, t, self.blocklist_fn(), ":", 14) for _, p, t in list_open_windows()[:6]]
        resp = {
            "ok": bool(ok),
            "stopped_reason": self._guard.reason if not ok else "",
            "screen_changed": changed,
            "active_window": window_for_model(str(new_win.get("process") or ""), str(new_win.get("title") or ""), self.blocklist_fn()),
            "open_windows": open_wins,
        }
        if act == "open_url" and ok:
            resp["note"] = "已打开网页，不要重复调用 open_url"
        elif clicked_rel is not None and not changed:
            resp["note"] = "画面几乎未变化，请看最新截图上的青色十字标记确认上次点击落点并修正坐标，若是弹窗也可尝试按 Esc"
        return {"id": cid, "name": name, "response": resp}
