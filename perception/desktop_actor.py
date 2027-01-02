"""Clicks for her, one at a time, and only after `judge` let it through.

The model may be fooled by what is written on the screen, so nothing here relies on what it says:
the window and the control really under the point decide whether a click is refused, needs the
user's own yes, or may follow a countdown the user can stop.
"""
import os
import re
import sys
import time
from contextlib import contextmanager
from typing import List, Tuple

from brain.activity_log import is_private, process_stem
from .smooth_input import HumanStopGuard, cubic_bezier_points

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    from ctypes import wintypes
    _user32 = ctypes.windll.user32
    _MOUSEEVENTF_LEFTDOWN = 0x0002
    _MOUSEEVENTF_LEFTUP = 0x0004
    _GWL_EXSTYLE = -20
    _WS_EX_TRANSPARENT = 0x20
    _WS_EX_LAYERED = 0x80000
else:
    _user32 = None

LEVELS = ("observe_only", "confirm_each", "trusted_auto")

WHAT_SHE_CAN_DO = (
    "【可以这样跟她说】\n"
    "• 她说想看什么时，回一句「那你看看」；\n"
    "• 「暂停一下」「帮我点全屏」「帮我发个弹幕」；\n"
    "• 「打开桌面上的…」「桌面上随便挑一个玩」；\n"
    "• 「音量调到 30」「声音切到耳机」「打开蓝牙」「屏幕暗一点」「打开开始菜单」「把窗口放左边」「帮我截图」「打开任务管理器」；\n"
    "• 「打开B站」「在B站上搜原神」「用谷歌搜显卡」「打开 github.com」；\n"
    "• 点好输入框说「输入 我晚点到」，或「帮我在 QQ 上输入 我晚点到」：她只帮您打字，发送由您自己按。\n"
    "倒数时按 Esc 或点「取消」都能停下。"
)

DEV_DISCLAIMER_TEXT = (
    "【Dev 实验性功能 · 安全与免责声明】\n\n"
    "您正在启用「桌面互动与 Agent 控制（Dev 实验性功能）」，该功能可能包含：\n"
    "1. 在屏幕上圈出她说的位置；\n"
    "2. 移动/推走/扛起桌面非最大化应用窗口（支持一键归位）；\n"
    "3. 您答应之后，她替您点一下鼠标左键，打开她想看的东西；\n"
    "4. 您让她发弹幕时，她用您在网页上登录的账号发一条，发之前一定先给您看原文；\n"
    "5. 您让她打开桌面上的东西时，她替您打开（和双击图标一样）；\n"
    "6. 您让她调音量、亮度，切换声音输出，开关蓝牙和 Wi-Fi，摆放窗口，打开系统面板、工具和设置页面时，她替您做；\n"
    "7. 您让她输入文字时，她把您说的话写进 QQ、微信等窗口的输入框，不会替您发送。\n\n"
    "安全约束：\n"
    "• 默认权限为「只看不点」，不会有任何真实点击；\n"
    "• 她自己观察屏幕时只能说想看，只有在回应您说的话时才可能去点；\n"
    "• 每次都会先圈出位置。「倒数后自动点」只用于浏览器和播放器，倒数时按 Esc、点「取消」\n"
    "  或对她说话都能停下；付款、登录、删除、发送、下载等按钮和其他软件一律先问您；\n"
    "• 弹幕是公开的：不管选哪种权限，每一条都要您看过原文、点「发送」才会发；只在视频和直播页面里发；\n"
    "• 游戏、密码管理器、网银、邮箱和登录页面里不会点击；\n"
    "• 右键菜单「互动 → 紧急停止」之后不再点击，直到您在同一处恢复；\n"
    "• 桌面上的东西她只会打开，不会移动、改名或删除；脚本和安装程序这类一律先问您；\n"
    "• 系统操作只有一张固定的清单：能马上改回来的直接做，关蓝牙、锁屏、关窗口先倒数，断开 Wi-Fi 先问您；\n"
    "  她不会关机、重启、睡眠、注销，也不会删除文件、清空回收站或卸载软件。您说到耳机、扬声器或声音输出时，会把这些设备的名字发送给您所选的 AI 服务；\n"
    "• 替您输入的文字不会发送给 AI，也不写进日志；密码框、隐私窗口和游戏里她不输入；\n"
    "• 您提到桌面、或者让她打开什么时，会把桌面上的名字（文件名，不含内容）发送给您所选的 AI 服务，\n"
    "  名字看着像隐私的不发；打开之后她会看一眼画面再聊；\n"
    "• 您回应她、而且提到屏幕上的东西时，会随这句话发送一张当前窗口的截图给您所选的 AI 服务。\n\n"
    "她可能认错位置，请留意圈出的地方。因误操作、窗口位移或第三方软件兼容性造成的\n"
    "任何数据丢失或操作后果，需由使用者自行承担。\n\n"
    "点击「我已知晓并同意」即表示您理解上述风险并自愿开启。"
)

BROWSERS = {"chrome", "msedge", "firefox", "brave", "opera", "vivaldi", "arc", "chromium", "360se", "360chrome",
            "qqbrowser", "sogouexplorer"}
EMULATORS = {"mumunxdevice", "mumuplayer", "nemuplayer", "dnplayer", "ldplayer", "nox", "bluestacks", "hd-player"}
PLAYERS = {"bilibili", "potplayermini64", "potplayer64", "potplayer", "vlc", "mpv"}

# Buttons that do more than open something to look at
_RISKY = re.compile(
    r"付款|支付|购买|下单|结算|充值|转账|提现|红包|打赏|投币|点赞|关注|订阅|评论|发送|发布|提交|删除|清空|卸载|安装|下载|运行|"
    r"允许|授权|同意|接受|登录|登陆|登出|退出|注销|注册|密码|验证|确认|确定|保存|关机|重启|设置|关闭|"
    r"(?<![a-z])(?:buy|pay|purchase|checkout|order|subscribe|follow|send|post|publish|submit|delete|remove|uninstall|install|"
    r"download|run|allow|authori[sz]e|agree|accept|sign ?(?:in|up|out)|log ?(?:in|out)|register|password|confirm|ok|save|close|"
    r"shut ?down|restart|settings?)(?![a-z])", re.I)


# Where bullet comments are sent, by window title; and what is not a box for them
_DANMU_SITE = re.compile(r"哔哩哔哩|bilibili|斗鱼|虎牙|抖音|快手|acfun|twitch|youtube|ニコニコ|niconico|网易cc|直播", re.I)
_NOT_DANMU = re.compile(r"评论|回复|私信|消息|搜索|搜一搜|标题|地址|(?<![a-z])(?:comment|reply|message center|search|address)(?![a-z])", re.I)


def has_danmu(process: str, title: str) -> bool:
    """Whether this window can be a video or live page with bullet comments."""
    stem = process_stem(process)
    if stem in ("bilibili", "哔哩哔哩"):
        return True
    return stem in BROWSERS and bool(_DANMU_SITE.search(title or "")) and not re.search(r"私信|消息中心|我的消息", title or "")


def judge_danmu(window: dict, control: dict, level: str = "observe_only", blocklist=()) -> str:
    """Why she may not write a bullet comment there, or "". She always asks the user first."""
    if level not in LEVELS or level == "observe_only":
        return "设置里是「只看不点」"
    title, process = window.get("title", ""), window.get("process", "")
    if not window.get("hwnd") or window.get("is_self"):
        return "没有找到弹幕输入框"
    if control.get("secret") or is_private(process, title, blocklist):
        return "那里是隐私窗口"
    if not has_danmu(process, title):
        return "那里不是视频或直播页面"
    if _NOT_DANMU.search(control.get("name") or ""):
        return "那里不是弹幕输入框"
    if control.get("value"):
        return "输入框里已经有字了，怕弄丢您写的"
    return ""


def is_risky(*texts: str) -> bool:
    return any(_RISKY.search(t or "") for t in texts)


def judge(window: dict, element: str = "", secret: bool = False, what: str = "", level: str = "observe_only",
          refused: bool = False, blocklist=()) -> Tuple[str, str]:
    """("no" | "ask" | "auto", why) for a click on `element` in `window`. refused: the user's words hold a no."""
    if level not in LEVELS or level == "observe_only":
        return "no", "设置里是「只看不点」"
    title, process = window.get("title", ""), window.get("process", "")
    if not window.get("hwnd"):
        return "no", "认不出那里是哪个窗口"
    if window.get("is_self"):
        return "no", "那里是哈Gemi自己的窗口"
    if secret or is_private(process, title, blocklist):
        return "no", "那里是隐私窗口"
    stem = process_stem(process)
    if stem in EMULATORS or (window.get("scene") == "game" and stem not in BROWSERS):
        return "no", "游戏里她只动嘴不动手"
    if level == "confirm_each":
        return "ask", "设置里是「每次都问我」"
    if refused:
        return "ask", "主人的话像是不同意"
    if is_risky(element, what):
        return "ask", "那个按钮不只是打开来看"
    if stem not in BROWSERS | PLAYERS:
        return "ask", "那里不是浏览器或播放器"
    return "auto", ""


class DesktopActor:
    """Left clicks, no closer together than `min_click_interval`, and none after an emergency stop."""

    def __init__(self, logger=None, min_click_interval: float = 1.5, on_trail=None):
        self.logger = logger
        self.min_click_interval = max(0.5, float(min_click_interval))
        self._last_click_ts = 0.0
        self.stopped = False
        self.on_trail = on_trail

    def stop(self):
        self.stopped = True
        if self.logger:
            self.logger.warning("[DevAgent] 紧急停止：在右键菜单里恢复之前，不会再点击。")

    def resume(self):
        self.stopped = False
        if self.logger:
            self.logger.info("[DevAgent] 已恢复桌面操作。")

    @staticmethod
    def escape_pressed() -> bool:
        return bool(IS_WIN and (_user32.GetAsyncKeyState(0x1B) & 0x8000) == 0x8000)

    @staticmethod
    def _own_windows_at(x: int, y: int) -> List[Tuple[int, int]]:
        """Lets a click through her own body and bubble at this point; returns what `_restore` needs."""
        changed = []
        _user32.WindowFromPoint.argtypes, _user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
        _user32.GetAncestor.restype = wintypes.HWND
        for _ in range(6):
            hwnd = _user32.WindowFromPoint(wintypes.POINT(x, y))
            hwnd = _user32.GetAncestor(wintypes.HWND(hwnd), 2) if hwnd else None
            pid = wintypes.DWORD()
            _user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
            style = _user32.GetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE) if hwnd else 0
            if not hwnd or pid.value != os.getpid() or not style & _WS_EX_LAYERED or style & _WS_EX_TRANSPARENT:
                break
            _user32.SetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE, style | _WS_EX_TRANSPARENT)
            changed.append((hwnd, style))
        return changed

    @staticmethod
    def _restore(changed):
        for hwnd, style in changed:
            _user32.SetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE, style)

    def look_under(self, x: int, y: int) -> dict:
        """The window at this point, seen through her own body."""
        if not IS_WIN:
            return {}
        from .window_tracker import window_at
        changed = self._own_windows_at(x, y)
        try:
            return window_at(x, y)
        finally:
            self._restore(changed)

    def _glide(self, x: int, y: int, duration: float = 0.26, arc: float = 0.14) -> Tuple[bool, str]:
        """Smoothly move the cursor to `(x, y)` along a cubic Bezier curve, halting immediately on Esc or human nudge."""
        if not IS_WIN:
            return False, "这个系统还不支持点击"
        if self.stopped:
            return False, "已经紧急停止"
        if self.escape_pressed():
            return False, "您让我停下了"
        x, y = int(x), int(y)
        cur = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(cur))
        cx, cy = int(cur.x), int(cur.y)
        if abs(x - cx) + abs(y - cy) < 8:
            _user32.SetCursorPos(x, y)
            if self.on_trail is not None:
                self.on_trail(x, y)
            return True, ""

        def _cur() -> Tuple[int, int]:
            pt = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(pt))
            return (int(pt.x), int(pt.y))

        guard = HumanStopGuard(tolerance_px=18, cursor_fn=_cur, esc_fn=self.escape_pressed)
        guard.expect(cx, cy)
        dur = max(0.05, float(duration))
        steps = max(12, min(42, int(dur * 120)))
        pts = cubic_bezier_points((cx, cy), (x, y), steps=steps, arc=arc)
        dt = dur / max(1, len(pts) - 1)
        winmm = getattr(ctypes.windll, "winmm", None)
        if winmm is not None:
            winmm.timeBeginPeriod(1)
        try:
            for px, py in pts:
                if self.stopped:
                    return False, "已经紧急停止"
                if guard.check():
                    return False, "您按了 Esc，已立刻停下" if guard.reason == "esc" else "您动了鼠标，已立刻停下"
                _user32.SetCursorPos(px, py)
                guard.expect(px, py)
                if self.on_trail is not None:
                    self.on_trail(px, py)
                time.sleep(dt)
            return True, ""
        finally:
            if winmm is not None:
                winmm.timeEndPeriod(1)

    @contextmanager
    def hovering(self, x: int, y: int, hwnd: int, pause: float = 0.45):
        """Moves the mouse a little over this point so that a player shows its buttons, and keeps it there
        for the `with` block. Gives whether it did. The mouse goes back, unless the user took it."""
        from .window_tracker import window_at
        if not IS_WIN or self.stopped:
            yield False
            return
        x, y = int(x), int(y)
        before, now = wintypes.POINT(), wintypes.POINT()
        changed = self._own_windows_at(x, y)
        moved = False
        try:
            if window_at(x, y).get("hwnd") == hwnd:
                _user32.GetCursorPos(ctypes.byref(before))
                ok, _ = self._glide(x, y, duration=0.18 if pause > 0 else 0.05)
                if ok:
                    moved = True
                    for dx in (-24, -12, 0, 12, 0):
                        _user32.SetCursorPos(x + dx, y)
                        time.sleep(0.03)
                    time.sleep(pause)
            yield moved
        finally:
            if moved:
                _user32.GetCursorPos(ctypes.byref(now))
                if abs(now.x - x) + abs(now.y - y) < 8:
                    self._glide(before.x, before.y, duration=0.14 if pause > 0 else 0.05)
            self._restore(changed)

    def click_player(self, x: int, y: int, window: dict, over: Tuple[int, int], what: str = "") -> Tuple[bool, str]:
        """Clicks a button that only shows while the mouse is over the picture (`over`). The picture behind
        it moves, so the page is told by its title. Takes about a second: not for the GUI thread."""
        from .window_tracker import window_at
        with self.hovering(*over, window["hwnd"]) as on:
            if not on:
                return False, "已经紧急停止" if self.stopped else "那里已经换成别的窗口了"
            if self.escape_pressed():
                return False, "您让我停下了"
            if window_at(*over).get("title") != window.get("title"):
                return False, "画面已经变了"
            if is_risky(self.control_under(x, y)["name"]):
                return False, "那个按钮不只是播放器的按钮"
            return self.click(x, y, window["hwnd"], what)

    def control_under(self, x: int, y: int) -> dict:
        """ui_element.control_at, seen through her own body."""
        from .ui_element import control_at
        if not IS_WIN:
            return control_at(x, y)
        changed = self._own_windows_at(x, y)
        try:
            return control_at(x, y)
        finally:
            self._restore(changed)

    @staticmethod
    def _type(hwnd: int, text: str):
        """Characters for this window alone: were the user to switch programs, nothing lands elsewhere.
        A page takes them only while one of its text boxes has the caret."""
        raw = text.encode("utf-16-le")
        for i in range(0, len(raw), 2):
            _user32.PostMessageW(wintypes.HWND(hwnd), 0x0102, raw[i] | raw[i + 1] << 8, 1)           # WM_CHAR

    @staticmethod
    def _press_enter(hwnd: int):
        _user32.PostMessageW(wintypes.HWND(hwnd), 0x0100, 0x0D, 1 | 28 << 16)                        # WM_KEYDOWN
        _user32.PostMessageW(wintypes.HWND(hwnd), 0x0101, 0x0D, wintypes.LPARAM(0xC0000001 | 28 << 16).value)

    def send_danmu(self, x: int, y: int, hwnd: int, text: str, pause: float = 0.5) -> Tuple[str, str]:
        """Writes `text` into the box at this point and sends it. Takes a second or two: not for the GUI thread.

        ("sent" | "typed" | "unsure" | "no", why). typed: it is in the box, but that could not be read
        back, so Enter is left to the user. unsure: Enter was pressed and the text is still there."""
        ok, why = self.click(x, y, hwnd, "弹幕输入框")
        if not ok:
            return "no", why
        time.sleep(pause)
        box = self.control_under(x, y)
        if box["secret"] or _NOT_DANMU.search(box["name"]):
            return "no", "那里不是弹幕输入框"
        if box["value"]:
            return "no", "输入框里已经有字了，怕弄丢您写的"
        if self.stopped or self.escape_pressed():
            return "no", "您让我停下了"
        self._type(hwnd, text)
        time.sleep(pause)
        value = self.control_under(x, y)["value"]
        if value is None:
            return "typed", "读不到输入框里的内容"
        if value.strip() != text:
            return "no", "字没有好好输进去"
        if self.stopped or self.escape_pressed():
            return "typed", "您让我停下了"
        self._press_enter(hwnd)
        time.sleep(pause)
        if self.logger:
            self.logger.info(f"[DevAgent] 发了弹幕「{text}」")
        return ("unsure", "字还在输入框里") if (self.control_under(x, y)["value"] or "").strip() == text else ("sent", "")

    def click(self, x: int, y: int, hwnd: int, what: str = "") -> Tuple[bool, str]:
        """One left click at a physical point, if that still belongs to window `hwnd`."""
        if self.stopped:
            return False, "已经紧急停止"
        if not IS_WIN:
            return False, "这个系统还不支持点击"
        if time.monotonic() - self._last_click_ts < self.min_click_interval:
            return False, "刚刚才点过"
        from .window_tracker import window_at
        x, y = int(x), int(y)
        changed = self._own_windows_at(x, y)
        try:
            if window_at(x, y).get("hwnd") != hwnd:
                return False, "那里已经换成别的窗口了"
            before = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(before))
            ok, why = self._glide(x, y, duration=0.22)
            if not ok:
                return False, why
            if window_at(x, y).get("hwnd") != hwnd:
                return False, "那里已经换成别的窗口了"
            _user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            _user32.mouse_event(_MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            self._last_click_ts = time.monotonic()
            time.sleep(0.05)                        # delivered before her windows take the mouse again
            now = wintypes.POINT()
            _user32.GetCursorPos(ctypes.byref(now))
            if abs(now.x - x) + abs(now.y - y) <= 18:
                self._glide(before.x, before.y, duration=0.14)
            if self.logger:
                self.logger.info(f"[DevAgent] 点开了「{what}」({x}, {y})")
            return True, ""
        finally:
            self._restore(changed)
