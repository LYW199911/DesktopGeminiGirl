import sys
import time
from typing import Callable, Optional, Tuple

IS_WIN = sys.platform == "win32"

if IS_WIN:
    import ctypes
    _user32 = ctypes.windll.user32
    _MOUSEEVENTF_LEFTDOWN = 0x0002
    _MOUSEEVENTF_LEFTUP = 0x0004
    _MOUSEEVENTF_RIGHTDOWN = 0x0008
    _MOUSEEVENTF_RIGHTUP = 0x0010
else:
    _user32 = None


DEV_DISCLAIMER_TEXT = (
    "【Dev 实验性功能 · 安全与免责声明】\n\n"
    "您正在启用「桌面互动与 Agent 控制（Dev 实验性功能）」，该功能可能包含：\n"
    "1. 在屏幕任意位置绘制高亮指点标注；\n"
    "2. 移动/推走/扛起桌面非最大化应用窗口（支持一键归位）；\n"
    "3. 在您明确授权的权限级别下，执行模拟鼠标点击操作。\n\n"
    "安全约束与免责条款：\n"
    "• 默认权限为「仅观察与指点（禁止点击）」，不会执行任何真实键鼠操作；\n"
    "• 若开启「每次点击前弹窗确认」或「低风险自动点击」，仍请您自行核对目标位置，\n"
    "  切勿在银行/支付、系统设置、删除文件等敏感界面下放任自动点击；\n"
    "• 随时可按 Esc 或在右键/托盘菜单中一键急停并关闭本功能；\n"
    "• 本功能处于 Dev 开发测试阶段，因误操作、窗口位移或第三方软件兼容性造成的\n"
    "  任何数据丢失或操作后果，需由使用者自行承担。\n\n"
    "点击「我已知晓并同意」即表示您理解上述风险并自愿开启。"
)


class DesktopActor:
    """
    Permission-gated, rate-limited desktop input controller.
    Default mode is 'observe_only' (zero real clicks allowed).
    """

    VALID_LEVELS = ("observe_only", "confirm_each", "trusted_auto")

    def __init__(self, logger=None, min_click_interval: float = 1.5):
        self.logger = logger
        self.min_click_interval = max(0.5, float(min_click_interval))
        self._last_click_ts = 0.0
        self._aborted = False

    def abort_all(self):
        self._aborted = True
        if self.logger:
            self.logger.warning("[DevAgent] 已触发紧急停止，后续自动动作已中止。")

    def reset_abort(self):
        self._aborted = False

    def _log_info(self, msg: str):
        if self.logger:
            self.logger.info(msg)

    def _log_warn(self, msg: str):
        if self.logger:
            self.logger.warning(msg)

    def click_at(
        self,
        x: int,
        y: int,
        *,
        button: str = "left",
        double_click: bool = False,
        reason: str = "",
        permission_level: str = "observe_only",
        dev_enabled: bool = False,
        disclaimer_accepted: bool = False,
        confirm_fn: Optional[Callable[[str, int, int], bool]] = None,
    ) -> Tuple[bool, str]:
        """
        Safely perform a mouse click at global screen coordinates (x, y)
        strictly gated by dev_enabled, disclaimer_accepted, permission_level,
        confirmation callback, and rate limiting.
        """
        if self._aborted:
            return False, "已处于紧急停止状态，拒绝执行点击。"
        if not dev_enabled or not disclaimer_accepted:
            return False, "未开启 Dev 实验性功能或未同意免责声明，已拦截点击。"

        level = permission_level if permission_level in self.VALID_LEVELS else "observe_only"
        if level == "observe_only":
            self._log_warn(f"[DevAgent] 权限为 observe_only，已拦截点击 ({x}, {y}) {reason}")
            return False, "当前权限为「仅观察与指点」，已拦截真实点击。"

        # Rate limit protection against runaway loops
        now = time.monotonic()
        if (now - self._last_click_ts) < self.min_click_interval:
            return False, "点击冷却中，已拦截高频连续点击。"

        # Right-click and double-click always require confirmation even in trusted_auto
        needs_confirm = (level == "confirm_each") or (button != "left") or double_click
        if needs_confirm:
            if confirm_fn is None:
                return False, "缺少用户二次确认回调，已安全拦截点击。"
            desc = reason or f"点击坐标 ({x}, {y})"
            if not confirm_fn(desc, int(x), int(y)):
                self._log_info(f"[DevAgent] 用户取消了点击操作: {desc} ({x}, {y})")
                return False, "用户取消了本次点击操作。"

        if self._aborted:
            return False, "操作前触发急停，已取消。"

        if not IS_WIN or not _user32:
            return False, "当前系统暂不支持底层模拟点击。"

        try:
            _user32.SetCursorPos(int(x), int(y))
            down_flag = _MOUSEEVENTF_RIGHTDOWN if button == "right" else _MOUSEEVENTF_LEFTDOWN
            up_flag = _MOUSEEVENTF_RIGHTUP if button == "right" else _MOUSEEVENTF_LEFTUP
            repeats = 2 if double_click else 1
            for _ in range(repeats):
                _user32.mouse_event(down_flag, 0, 0, 0, 0)
                _user32.mouse_event(up_flag, 0, 0, 0, 0)
                if repeats > 1:
                    time.sleep(0.06)
            self._last_click_ts = time.monotonic()
            self._log_info(f"[DevAgent] 已执行{button}{'双击' if double_click else '点击'}: ({x}, {y}) {reason}")
            return True, f"已点击 ({x}, {y})"
        except Exception as e:
            self._log_warn(f"[DevAgent] 执行点击失败: {e}")
            return False, f"执行点击失败: {e}"
