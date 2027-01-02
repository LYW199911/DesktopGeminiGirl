"""Autonomous multi-step desktop control loop (Skye-inspired Full Control Mode).

Perceive (screenshot + foreground window) -> Decide (JSON action or batch) -> Safety Gate ->
Execute smoothly (Bezier glide + Unicode typing + hotkeys) -> Repeat until done or stopped.
"""
from __future__ import annotations

import asyncio
import io
import json
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from typing import Callable, List, Optional, Tuple

from brain.activity_log import PRIVATE_PROCESSES, is_private, process_stem
from brain.control_memory import memory_block
from lang import later, tr
from perception.screen_capture import capture_screen_jpeg, last_capture_region
from perception.smooth_input import (
    HumanStopGuard,
    click_at,
    drag_to,
    get_cursor_pos,
    press_hotkey,
    scroll_at,
    type_unicode,
    long_press_at,
)
from perception.window_tracker import get_foreground_window_info

MAX_STEPS = 15

SYSTEM_PROMPT = """你正在「全程自主操控模式」下帮主人完成一个 Windows 桌面任务。
每次你会收到：主人的目标、当前前台窗口信息、之前已执行的步骤摘要，以及当前屏幕截图。

请只输出**一个合法的 JSON 对象**（不要输出多余解释、不要加多余文字）。
单个动作格式：
- {"action": "click", "x": 0.5, "y": 0.5, "label": "点击输入框"}          // x, y 为 0.0~1.0 相对坐标
- {"action": "double_click", "x": 0.5, "y": 0.5, "label": "双击打开"}
- {"action": "right_click", "x": 0.5, "y": 0.5, "label": "右键菜单"}
- {"action": "type", "text": "要输入的文字", "label": "输入文字"}       // 仅在输入框已聚焦时使用
- {"action": "hotkey", "keys": ["ctrl", "l"], "label": "聚焦地址栏"}
- {"action": "scroll", "x": 0.5, "y": 0.5, "delta": -10, "label": "向下滚动"}  // delta 范围 -24~24，长列表用 ±10~18
- {"action": "long_press", "x": 0.5, "y": 0.5, "seconds": 3.0, "label": "长按点赞"}  // 长按鼠标左键（如B站一键三连）
- {"action": "drag", "x1": 0.2, "y1": 0.2, "x2": 0.6, "y2": 0.6, "label": "拖拽"}
- {"action": "wait", "seconds": 0.8, "label": "等待加载"}
- {"action": "done", "message": "已完成任务"}
- {"action": "ask_user", "message": "需要主人确认或接管的原因"}

也可以把连续确定性的 2~4 个小动作合并成一步批量输出，减少等待：
- {"steps": [{"action": "click", "x": 0.4, "y": 0.3, "label": "点搜索框"}, {"action": "type", "text": "abc", "label": "输入"}, {"action": "hotkey", "keys": ["enter"], "label": "回车"}], "label": "搜索 abc"}

安全与规范：
1. 仅在涉及钱财（付款/转账/下单/发红包）、关机/重启、或全部/彻底删除文件时必须返回 ask_user 请主人确认；正常的发消息、关闭标签页/窗口、保存、点击设置等主人明确要求的操作可以直接执行。
2. 如果目标软件已经在任务栏或已打开窗口列表中，优先直接点击任务栏对应图标切换，不要去开始菜单或搜索栏里反复搜索。
3. 优先选择界面上最直接高效的交互方式（如搜索框、字母/目录索引、拖动滚动条、Ctrl+F / PageDown / Home / End 快捷键等），不要机械重复小步试探；需要滚动时根据目标距离自行估算合适幅度（delta 范围 -24~24）。
4. 每步都对照新截图检查上一步是否真正生效；如果画面没往目标推进或几乎没变化，立刻换方向、换位置或换操作方式。
5. "label" 和 "message" 必须用简短自然的中文描述，不要出现英文参数名。
6. 目标达成后立即返回 done。
7. 主人只是提问、确认或聊天、并没有让你操作电脑时，不做任何动作，直接返回 done，把回答（1~2 句）写进 message。"""

_MONEY_OR_SHUTDOWN_RE = re.compile(
    r"付款|支付|购买|下单|结算|充值|转账|提现|红包|打赏|"
    r"关机|重启|格式化|全部删除|删除全部|彻底删除|清空回收站|清空全部|"
    r"(?<![a-z])(?:buy|pay|purchase|checkout|order|transfer|shut ?down|reboot)(?![a-z])|"
    r"rm\s+-rf|git\s+push\s+--force|format\s+[a-z]:|regedit",
    re.I,
)
_FINANCE_TITLE_RE = re.compile(
    r"网上银行|网银|支付宝|信用卡|银行|(?<![a-z])(?:online banking|alipay|paypal|credit card)(?![a-z])",
    re.I,
)

_ACTION_CN = {
    "click": "点击",
    "double_click": "双击",
    "right_click": "右键",
    "type": "输入文字",
    "hotkey": "按键",
    "scroll": "滚动",
    "drag": "拖拽",
    "long_press": "长按",
    "wait": "等待",
    "done": "已完成",
    "ask_user": "需要确认",
}

_FAST_HOTKEYS = {
    "返回桌面": (["win", "d"], "返回桌面"),
    "回到桌面": (["win", "d"], "返回桌面"),
    "最小化所有": (["win", "d"], "最小化所有窗口"),
    "最小化全部": (["win", "d"], "最小化所有窗口"),
    "打开任务管理器": (["ctrl", "shift", "esc"], "打开任务管理器"),
    "打开文件管理器": (["win", "e"], "打开文件管理器"),
    "打开我的电脑": (["win", "e"], "打开文件管理器"),
    "打开设置": (["win", "i"], "打开系统设置"),
    "复制": (["ctrl", "c"], "复制"),
    "粘贴": (["ctrl", "v"], "粘贴"),
    "撤销": (["ctrl", "z"], "撤销"),
    "保存": (["ctrl", "s"], "保存"),
    "全选": (["ctrl", "a"], "全选"),
    "刷新": (["f5"], "刷新页面"),
    "关闭窗口": (["alt", "f4"], "关闭当前窗口"),
    "暂停视频": (["media_play_pause"], "切换播放/暂停"),
    "暂停": (["media_play_pause"], "切换播放/暂停"),
    "暂停播放": (["media_play_pause"], "切换播放/暂停"),
    "继续播放": (["media_play_pause"], "切换播放/暂停"),
    "播放视频": (["media_play_pause"], "切换播放/暂停"),
    "恢复播放": (["media_play_pause"], "切换播放/暂停"),
    "下一首": (["media_next"], "下一首"),
    "切歌": (["media_next"], "下一首"),
    "上一首": (["media_prev"], "上一首"),
    "静音": (["volume_mute"], "切换静音"),
    "取消静音": (["volume_mute"], "切换静音"),
    "调大音量": (["volume_up"], "调大音量"),
    "音量大一点": (["volume_up"], "调大音量"),
    "大声一点": (["volume_up"], "调大音量"),
    "调小音量": (["volume_down"], "调小音量"),
    "音量小一点": (["volume_down"], "调小音量"),
    "小声一点": (["volume_down"], "调小音量"),
}

_FAST_APPS = {
    "打开记事本": ("notepad.exe", "已打开记事本"),
    "打开计算器": ("calc.exe", "已打开计算器"),
    "打开画图": ("mspaint.exe", "已打开画图"),
}

_FAST_URLS = {
    "打开浏览器": ("https://www.google.com", "已打开浏览器"),
    "打开谷歌": ("https://www.google.com", "已打开谷歌"),
    "打开百度": ("https://www.baidu.com", "已打开百度"),
    "打开b站": ("https://www.bilibili.com", "已打开哔哩哔哩"),
    "打开哔哩哔哩": ("https://www.bilibili.com", "已打开哔哩哔哩"),
}

_SEARCH_RE = [
    (re.compile(r"^(?:用|在|打开)?(?:谷歌|google)(?:给我|帮我)?(?:搜一下|搜索|搜|查一下|查找)\s*(.+)$", re.I),
     "https://www.google.com/search?q=", "谷歌搜索"),
    (re.compile(r"^(?:用|在|打开)?百度(?:给我|帮我)?(?:搜一下|搜索|搜|查一下|查找)\s*(.+)$", re.I),
     "https://www.baidu.com/s?wd=", "百度搜索"),
    (re.compile(r"^(?:用|在|打开)?(?:b站|哔哩哔哩|bilibili)(?:给我|帮我)?(?:搜一下|搜索|搜|找一下|查找)\s*(.+)$", re.I),
     "https://search.bilibili.com/all?keyword=", "B站搜索"),
    (re.compile(r"^(?:帮我|给我)?(?:搜一下|搜索|搜)\s*(.+)$", re.I),
     "https://www.google.com/search?q=", "网页搜索"),
]


def clean_display_text(text: str, fallback: str = "") -> str:
    """Strip markdown fences and raw JSON keys (quoted or unquoted) so UI never shows raw code."""
    s = (text or "").strip()
    if not s:
        return fallback
    s = re.sub(r"```(?:json)?", "", s, flags=re.I).replace("```", "").strip()
    for key in ("message", "label"):
        m = re.search(rf'"{key}"\s*:\s*"([^"]+)"', s)
        if m and m.group(1).strip():
            return m.group(1).strip()
        m2 = re.search(rf'\b{key}\s*:\s*([^,\}}\]]+)', s)
        if m2 and m2.group(1).strip():
            return m2.group(1).strip().strip('"\'')
    if re.search(r'(?:"?(?:action|steps|message|label)"?\s*:)', s) or (
        (s.startswith("{") or s.startswith("[")) and any(k in s for k in ("action", "steps", "message", "x:", "y:"))
    ):
        return fallback
    s = re.sub(r'\{[^{}]*(?:action|message|label|steps)[^{}]*\}', "", s).strip()
    if not s or re.search(r'\b(?:action|steps|message)\s*:', s):
        return fallback
    return s[:120]


def try_fast_local_action(goal: str) -> Optional[Tuple[str, str]]:
    """Handle exact, deterministic everyday voice commands locally in <50ms without LLM round-trips."""
    raw = (goal or "").strip().strip("。！？!?.,， ")
    norm = re.sub(r"[。！？!?.,，\s]+", "", raw).lower()
    if not norm:
        return None
    if norm in _FAST_HOTKEYS:
        keys, label = _FAST_HOTKEYS[norm]
        return ("hotkey", json.dumps({"keys": keys, "label": label}, ensure_ascii=False))
    if norm in _FAST_APPS:
        exe, label = _FAST_APPS[norm]
        return ("app", json.dumps({"exe": exe, "label": label}, ensure_ascii=False))
    if norm in _FAST_URLS:
        url, label = _FAST_URLS[norm]
        return ("url", json.dumps({"url": url, "label": label}, ensure_ascii=False))
    for pat, base_url, prefix in _SEARCH_RE:
        m = pat.match(raw)
        if m:
            q = m.group(1).strip("。！？!?.,， ")
            if q:
                url = base_url + urllib.parse.quote_plus(q)
                return ("url", json.dumps({"url": url, "label": f"{prefix}：{q}"}, ensure_ascii=False))
    return None


_APP_ALIASES = {
    "微信": ("wechat", "weixin", "微信"),
    "企业微信": ("wxwork", "企业微信"),
    "qq": ("qq", "tim"),
    "浏览器": ("chrome", "msedge", "firefox", "brave", "arc"),
    "谷歌": ("chrome", "google chrome"),
    "网易云": ("cloudmusic", "网易云音乐"),
    "网易云音乐": ("cloudmusic", "网易云音乐"),
    "b站": ("bilibili", "哔哩哔哩"),
    "哔哩哔哩": ("bilibili", "哔哩哔哩"),
    "记事本": ("notepad", "记事本"),
    "vscode": ("code", "visual studio code"),
    "飞书": ("feishu", "lark", "飞书"),
    "钉钉": ("dingtalk", "钉钉"),
    "明日方舟": ("mumu", "arknights", "明日方舟"),
    "steam": ("steam",),
    "spotify": ("spotify",),
}

_OPEN_APP_RE = re.compile(
    r"^(?:能|可以|帮我|请|给我)?(?:打开|切到|切换到|唤起|显示)(.+?)(?:吗|呀|啊|一下|好吗)?[。！？!?.,，\s]*$",
    re.I,
)
# Going back to a window that is there already ("回到QQ的窗口"): never starts anything
_BACK_TO_RE = re.compile(
    r"^(?:你|请|能|可以|能不能|帮我|给我|麻烦|再|先|现在)*(?:切换回到?|切换到|切回到?|切到|回到|返回到?|跳回到?|跳到|转到)"
    r"(.+?)(?:那个|这个)?(?:的?(?:窗口|界面|软件|程序))?(?:里面|里|去|来)?(?:吗|呀|啊|吧|一下|好吗)*[。！？!?.,，\s]*$",
    re.I,
)
# Places within a program, not programs: a tab is often called "首页"
_NOT_A_WINDOW = re.compile(r"桌面|首页|主页|顶部|底部|开头|上一|上个|下一|下个|刚才|刚刚|之前|原来|前面|第.+[个页集]|^.$")


def list_open_windows() -> List[Tuple[int, str, str]]:
    """Return `(hwnd, process_stem, title)` for visible/minimized top-level app windows on Windows."""
    if sys.platform != "win32":
        return []
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        psapi = ctypes.windll.psapi
        kernel32 = ctypes.windll.kernel32
        out: List[Tuple[int, str, str]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            title = buf.value.strip()
            if not title or title in ("Program Manager", "Windows Input Experience"):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc = ""
            hproc = kernel32.OpenProcess(0x0410, False, pid.value)
            if hproc:
                try:
                    pbuf = ctypes.create_unicode_buffer(260)
                    if psapi.GetModuleBaseNameW(hproc, None, pbuf, 260):
                        proc = process_stem(pbuf.value)
                finally:
                    kernel32.CloseHandle(hproc)
            if proc in ("applicationframehost", "shellexperiencehost", "searchhost", "textinputhost"):
                return True
            out.append((int(hwnd), proc, title))
            return True

        user32.EnumWindows(_cb, 0)
        return out
    except Exception:
        return []


def focus_window(hwnd: int) -> bool:
    """Restore a minimized window if needed and bring it to the foreground. False when it did not get there."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes

        from perception.text_entry import bring
        ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), 9 if ctypes.windll.user32.IsIconic(ctypes.c_void_p(hwnd)) else 5)
        return bring(hwnd, 0.15)        # Windows may refuse it to a program in the background: says what came of it
    except Exception:
        return False


def try_focus_running_window(goal: str) -> Optional[Tuple[int, str]]:
    """If the user asks to open/switch to an app that is already running on taskbar/desktop, match it."""
    back = back_to_window(goal)
    if back:
        return back
    m = _OPEN_APP_RE.match((goal or "").strip())
    return _find_window(m.group(1)) if m else None


def back_to_window(goal: str) -> Optional[Tuple[int, str]]:
    """The open window meant by "回到QQ的窗口", or None when it is another wish or no such window is open."""
    m = _BACK_TO_RE.match((goal or "").strip())
    if not m or _NOT_A_WINDOW.search(m.group(1).strip()):
        return None
    return _find_window(m.group(1))


def _find_window(name: str) -> Optional[Tuple[int, str]]:
    """The window of this program. Its main window goes before its others, and the program before a page named like it."""
    target = re.sub(r"\s+", "", name or "").lower()
    if not target:
        return None
    keys = _APP_ALIASES.get(target, (target,))
    best = None
    for hwnd, proc, title in list_open_windows():
        low_title = title.lower()
        rank = (3 if proc in keys and low_title in keys else 2 if proc in keys else
                1 if any(k in proc for k in keys) else 0 if any(k in low_title for k in keys) else -1)
        if rank >= 0 and (best is None or rank > best[0]):      # equal ones: the one further in front
            best = (rank, hwnd, title or proc)
    return best[1:] if best else None


def _ask_gemini_fast_rest(api_key: str, sys_prompt: str, user_prompt: str, image_b64: str,
                          model: str = "gemini-3.8-flash") -> str:
    """Direct Gemini Flash REST call (~1-2s) using header auth and zero thinking."""
    import requests

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    headers = {"x-goog-api-key": api_key}
    payload = {
        "systemInstruction": {"parts": [{"text": sys_prompt}]},
        "contents": [{
            "parts": [
                {"inlineData": {"mimeType": "image/jpeg", "data": image_b64}},
                {"text": user_prompt},
            ]
        }],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 512, "thinkingConfig": {"thinkingBudget": 0}},
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    parts = ((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text") or "" for p in parts if not p.get("thought")).strip()


def _ask_gemini_live_text(api_key: str, model: str, sys_prompt: str, user_prompt: str, image_b64: str) -> str:
    """Single-turn text+image decision over Gemini Live WebSocket API (websockets or aiohttp)."""
    from brain.live_session import LIVE_URL

    live_model = model if "live" in (model or "").lower() else "gemini-2.0-flash-live-001"
    setup = {
        "setup": {
            "model": f"models/{live_model}",
            "generationConfig": {"responseModalities": ["TEXT"]},
            "systemInstruction": {"parts": [{"text": sys_prompt}]},
        }
    }
    turn = {
        "clientContent": {
            "turns": [{
                "role": "user",
                "parts": [
                    {"inlineData": {"mimeType": "image/jpeg", "data": image_b64}},
                    {"text": user_prompt},
                ],
            }],
            "turnComplete": True,
        }
    }
    headers = {"x-goog-api-key": api_key}

    async def _run_websockets():
        import websockets
        async with websockets.connect(LIVE_URL, additional_headers=headers, open_timeout=10, close_timeout=2) as ws:
            await ws.send(json.dumps(setup))
            await asyncio.wait_for(ws.recv(), timeout=8)
            await ws.send(json.dumps(turn))
            chunks = []
            while True:
                raw_msg = await asyncio.wait_for(ws.recv(), timeout=15)
                msg = json.loads(raw_msg)
                sc = msg.get("serverContent") or {}
                for part in (sc.get("modelTurn") or {}).get("parts") or []:
                    if part.get("text"):
                        chunks.append(part["text"])
                if sc.get("turnComplete"):
                    break
            return "".join(chunks).strip()

    async def _run_aiohttp():
        import aiohttp
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(LIVE_URL, headers=headers, timeout=15) as ws:
                await ws.send_str(json.dumps(setup))
                await ws.receive(timeout=8)
                await ws.send_str(json.dumps(turn))
                chunks = []
                while True:
                    msg_ws = await ws.receive(timeout=15)
                    if msg_ws.type in (aiohttp.WSMsgType.TEXT, aiohttp.WSMsgType.BINARY):
                        raw_str = msg_ws.data if isinstance(msg_ws.data, str) else msg_ws.data.decode("utf-8", "ignore")
                        msg = json.loads(raw_str)
                        sc = msg.get("serverContent") or {}
                        for part in (sc.get("modelTurn") or {}).get("parts") or []:
                            if part.get("text"):
                                chunks.append(part["text"])
                        if sc.get("turnComplete"):
                            break
                    elif msg_ws.type in (aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                        break
                return "".join(chunks).strip()

    try:
        import websockets  # noqa: F401
        return asyncio.run(_run_websockets())
    except ImportError:
        return asyncio.run(_run_aiohttp())


def parse_action(raw_text: str) -> dict:
    """Extract a single JSON action or batched steps dict from model output, tolerating code fences."""
    text = (raw_text or "").strip()
    if not text:
        return {"action": "ask_user", "message": "没有收到下一步指令，请再说一次喵"}
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    candidate = m.group(1) if m else ""
    if not candidate:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            candidate = text[start:end + 1]
    if candidate:
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                if isinstance(obj.get("steps"), list) and obj["steps"]:
                    return obj
                if obj.get("action"):
                    return obj
        except ValueError:
            pass
    cleaned = clean_display_text(text, fallback="没有理解下一步指令，请再说具体一点喵")
    return {"action": "ask_user", "message": cleaned}


def check_action_safety(action: dict, window_info: dict, blocklist=()) -> Tuple[bool, str]:
    """Local safety gate before executing any autonomous step."""
    if isinstance(action.get("steps"), list):
        for sub in action["steps"]:
            if isinstance(sub, dict):
                ok, why = check_action_safety(sub, window_info, blocklist)
                if not ok:
                    return False, why
        return True, ""

    act = str(action.get("action") or "").lower()
    if act in ("done", "ask_user", "wait"):
        return True, ""

    title = str(window_info.get("title") or "")
    proc = str(window_info.get("process") or "")
    stem = process_stem(proc)
    low = title.lower()
    if stem in PRIVATE_PROCESSES or _FINANCE_TITLE_RE.search(title) or any(
        str(w).strip().lower() in low or str(w).strip().lower() in stem for w in (blocklist or ()) if str(w).strip()
    ):
        return False, later("当前是银行或密码管理窗口，已自动拦截")

    label = str(action.get("label") or "")
    text = str(action.get("text") or "")
    keys = " ".join(str(k) for k in (action.get("keys") or [])) if isinstance(action.get("keys"), list) else str(action.get("keys") or "")
    if _MONEY_OR_SHUTDOWN_RE.search(f"{label} {text} {keys}"):
        return False, f"检测到高风险操作「{label or text or keys}」，已拦截并交还给你"
    return True, ""


def may_not_read(window_info: dict) -> bool:
    """A window whose picture is blacked out (perception/private_view.py): the names of its controls stay here too."""
    return is_private(str(window_info.get("process") or ""), str(window_info.get("title") or ""))


def window_for_model(process: str, title: str, blocklist: Optional[list] = None, sep: str = " | ", limit: int = 0) -> str:
    """A window as the model may know it: of a private one (sign-in, bank, passwords, the user's own list) not even the title."""
    if is_private(process, title, blocklist):
        return "（隐私窗口，不提供名称）"
    return f"{process}{sep}{title[:limit] if limit else title}"


def stop_message(reason: str) -> str:
    return {"esc": tr("已按 Esc 停止"), "mouse": tr("检测到鼠标移动，已停止")}.get(reason) or tr("已手动停止")


_APP_NAME_RE = re.compile(r"[\w .+\-]{1,60}")
_NOT_TO_LAUNCH = {"cmd", "powershell", "pwsh", "wt", "windowsterminal", "bash", "wsl", "regedit", "reg", "shutdown", "diskpart",
                  "format", "taskkill", "wscript", "cscript", "mshta", "rundll32", "msiexec", "schtasks", "sc", "net", "python", "pythonw"}


def gemini_key(engine) -> str:
    """The key for Google's own service. All providers share one field: OpenRouter's key must not go to Google."""
    key = getattr(engine, "api_key", "")
    key = key.strip() if isinstance(key, str) else ""
    other = getattr(engine, "provider", "") == "openai_compatible" or key.startswith("sk-")
    return "" if other else key


def launch_app(name: str) -> bool:
    """Start a program by its plain name. The name comes from a model that reads the screen: never through a shell."""
    name = (name or "").strip()
    stem = re.sub(r"\.exe$", "", name, flags=re.I).strip().lower()
    if not _APP_NAME_RE.fullmatch(name) or stem in _NOT_TO_LAUNCH or re.search(r"\.(?!exe$)[a-z0-9]{2,4}$", name, re.I):
        return False
    if sys.platform != "win32":
        return False
    import os
    try:
        door = _front_door(stem)
        if door:
            subprocess.Popen([door])
        else:
            os.startfile(name)
        return True
    except OSError:
        return False


def _front_door(stem: str) -> str:
    """Where Windows itself starts a program of its own or of the Store; "" if there is no such place.
    By name alone (os.startfile) Windows may take the file inside the package, which cannot run like that:
    Notepad then says that Microsoft.UI.Windowing.Core.dll is missing."""
    import os
    windows = os.environ.get("SystemRoot") or r"C:\Windows"
    places = [os.path.join(windows, d, stem + ".exe") for d in ("System32", "")] if stem in ("notepad", "calc", "mspaint", "explorer") else []
    places.append(os.path.join(os.environ.get("LOCALAPPDATA") or "", "Microsoft", "WindowsApps", stem + ".exe"))
    return next((p for p in places if os.path.lexists(p)), "")      # (lexists: what the Store puts there is a link of its own kind)


def open_web_page(url: str) -> bool:
    """Web pages only: no file:, no links that start other programs."""
    try:
        parts = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return False
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return False
    webbrowser.open((url or "").strip())
    return True


def _screen_diff_percent(prev_jpeg: bytes, curr_jpeg: bytes) -> float:
    """Fast (<2ms) 64x36 grayscale screen change percentage between two JPEG captures."""
    if not prev_jpeg or not curr_jpeg:
        return 100.0
    try:
        from PIL import Image, ImageChops

        im1 = Image.open(io.BytesIO(prev_jpeg)).convert("L").resize((64, 36))
        im2 = Image.open(io.BytesIO(curr_jpeg)).convert("L").resize((64, 36))
        diff = ImageChops.difference(im1, im2)
        px = list(diff.getdata())
        return (sum(px) / (len(px) * 255.0)) * 100.0
    except Exception:
        return 100.0


def annotate_grid_jpeg(
    jpeg_bytes: bytes,
    quality: int = 72,
    last_click: Optional[Tuple[float, float]] = None,
) -> bytes:
    """Overlay subtle 0.05-step minor & 0.1-step major coordinate grid with 4-edge ticks and optional last-click crosshair."""
    if not jpeg_bytes:
        return jpeg_bytes
    try:
        from PIL import Image, ImageDraw

        base = Image.open(io.BytesIO(jpeg_bytes)).convert("RGBA")
        w, h = base.size
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(ov)
        minor_col = (255, 110, 110, 36)
        line_col = (255, 70, 70, 96)
        bg_col = (20, 20, 28, 185)
        txt_col = (255, 235, 120, 240)
        for i in range(1, 20):
            frac = i / 20.0
            gx, gy = int(round(w * frac)), int(round(h * frac))
            if i % 2 == 1:
                draw.line([(gx, 0), (gx, h)], fill=minor_col, width=1)
                draw.line([(0, gy), (w, gy)], fill=minor_col, width=1)
                continue
            draw.line([(gx, 0), (gx, h)], fill=line_col, width=1)
            draw.line([(0, gy), (w, gy)], fill=line_col, width=1)
            lbl = f".{i // 2}"
            draw.rectangle([gx + 2, 2, gx + 22, 14], fill=bg_col)
            draw.text((gx + 4, 2), lbl, fill=txt_col)
            draw.rectangle([gx + 2, h - 15, gx + 22, h - 3], fill=bg_col)
            draw.text((gx + 4, h - 15), lbl, fill=txt_col)
            draw.rectangle([2, gy + 2, 22, gy + 14], fill=bg_col)
            draw.text((4, gy + 2), lbl, fill=txt_col)
            draw.rectangle([w - 23, gy + 2, w - 3, gy + 14], fill=bg_col)
            draw.text((w - 21, gy + 2), lbl, fill=txt_col)
        if last_click is not None:
            try:
                rx, ry = float(last_click[0]), float(last_click[1])
                if 0.0 <= rx <= 1.0 and 0.0 <= ry <= 1.0:
                    cx, cy = int(round(w * rx)), int(round(h * ry))
                    draw.ellipse([cx - 11, cy - 11, cx + 11, cy + 11], outline=(0, 0, 0, 190), width=3)
                    draw.ellipse([cx - 10, cy - 10, cx + 10, cy + 10], outline=(0, 255, 220, 240), width=2)
                    draw.line([(cx - 14, cy), (cx + 14, cy)], fill=(0, 0, 0, 190), width=3)
                    draw.line([(cx, cy - 14), (cx, cy + 14)], fill=(0, 0, 0, 190), width=3)
                    draw.line([(cx - 14, cy), (cx + 14, cy)], fill=(0, 255, 220, 245), width=2)
                    draw.line([(cx, cy - 14), (cx, cy + 14)], fill=(0, 255, 220, 245), width=2)
            except Exception:
                pass
        out = Image.alpha_composite(base, ov).convert("RGB")
        buf = io.BytesIO()
        out.save(buf, format="JPEG", quality=quality)
        return buf.getvalue()
    except Exception:
        return jpeg_bytes


def _action_signature(action: dict) -> tuple:
    act = str(action.get("action") or "").lower()
    bx = int(round(float(action.get("x", 0.5)) * 10)) if "x" in action else -1
    by = int(round(float(action.get("y", 0.5)) * 10)) if "y" in action else -1
    delta = int(action.get("delta", 0)) if act == "scroll" else 0
    d_sign = 1 if delta > 0 else (-1 if delta < 0 else 0)
    return (act, bx, by, d_sign)


def _to_px(val, origin: int, span: int) -> int:
    f = float(val)
    if 0.0 <= f <= 1.0:
        return int(round(origin + f * span))
    return int(round(f))


class FullControlRunner:
    """Background multi-step perceive -> decide -> act runner with instant human stop."""

    def __init__(
        self,
        engine,
        max_steps: int = MAX_STEPS,
        blocklist_fn: Optional[Callable[[], list]] = None,
        on_status: Optional[Callable[[str, bool], None]] = None,
        on_highlight: Optional[Callable[[int, int, int, int, str], None]] = None,
        on_arrow: Optional[Callable[[int, int, int, int, str], None]] = None,
        on_trail: Optional[Callable[[int, int], None]] = None,
        on_clear: Optional[Callable[[], None]] = None,
        logger=None,
    ):
        self.engine = engine
        self.max_steps = max(1, int(max_steps))
        self.blocklist_fn = blocklist_fn or (lambda: [])
        self.on_status = on_status or (lambda msg, running: None)
        self.on_highlight = on_highlight or (lambda x, y, w, h, lbl: None)
        self.on_arrow = on_arrow or (lambda x1, y1, x2, y2, lbl: None)
        self.on_trail = on_trail
        self.on_clear = on_clear or (lambda: None)
        self.logger = logger

        self._stop_event = threading.Event()
        self._guard = HumanStopGuard(tolerance_px=38)
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._stop_reason = ""
        self._missed = ""               # what a step could not find; the model is asked again

    @property
    def running(self) -> bool:
        return self._running

    def _log(self, msg: str, level: str = "info"):
        if self.logger is None:
            return
        fn = getattr(self.logger, level, None) or getattr(self.logger, "info", None)
        if callable(fn):
            try:
                fn(f"[全程操控] {msg}")
            except Exception:
                pass

    def start(self, goal: str) -> bool:
        goal = (goal or "").strip()
        if not goal or self._running:
            return False
        self._stop_event.clear()
        self._guard.reset()
        self._stop_reason = ""
        self._running = True
        self._log(f"开始任务：{goal}")
        self.on_status(tr("准备执行…"), True)
        self._thread = threading.Thread(target=self._run_loop, args=(goal,), daemon=True)
        self._thread.start()
        return True

    def stop(self, reason: str = "manual"):
        self._stop_reason = reason
        self._stop_event.set()
        self._guard.triggered = True
        self._guard.reason = reason
        self.on_clear()

    def _stopped(self) -> bool:
        return self._stop_event.is_set() or self._guard.check()

    def _run_loop(self, goal: str):
        history: List[str] = []
        try:
            fast = try_fast_local_action(goal)
            if fast is not None:
                kind, payload = fast
                info = json.loads(payload)
                label = info.get("label", "已完成")
                win_info = get_foreground_window_info()
                if kind == "hotkey":
                    safe, why = check_action_safety({"action": "hotkey", "keys": info["keys"], "label": label}, win_info, self.blocklist_fn())
                    if not safe:
                        self._log(f"已拦截：{why}", "warning")
                        self.on_status(tr("已拦截：{why}", why=tr(why)), False)
                        return
                    self._log(f"本地极速执行：{label} ({info['keys']})")
                    self.on_status(f"1/1 · {label}", True)
                    if press_hotkey(info["keys"], guard=self._guard):
                        self.on_status(label, False)
                    else:
                        self._finish_stopped()
                    return
                if kind == "app":
                    self._log(f"本地极速启动：{label} ({info['exe']})")
                    self.on_status(f"1/1 · {label}", True)
                    if not launch_app(info["exe"]):
                        raise OSError(tr("没能打开「{name}」", name=label))
                    self.on_status(label, False)
                    return
                if kind == "url":
                    self._log(f"本地极速打开：{label} ({info['url']})")
                    self.on_status(f"1/1 · {label}", True)
                    webbrowser.open(info["url"])
                    self.on_status(label, False)
                    return

            win_hit = try_focus_running_window(goal)
            if win_hit is not None:
                hwnd, wtitle = win_hit
                self._log(f"本地极速切换已打开窗口：{wtitle} (hwnd={hwnd})")
                self.on_status("1/1 · " + tr("已切换到 {title}", title=wtitle), True)
                if focus_window(hwnd):
                    self.on_status(tr("已切换到 {title}", title=wtitle), False)
                else:
                    self._log("窗口没能切到前面", "warning")
                    self.on_status(tr("这一步没有成功，已停止"), False)
                return

            prev_jpeg: Optional[bytes] = None
            last_sig = None
            repeat_count = 0

            for step_idx in range(1, self.max_steps + 1):
                if self._stopped():
                    self._finish_stopped()
                    return

                self.on_status(f"{step_idx}/{self.max_steps} · " + tr("观察屏幕…"), True)
                win_info = get_foreground_window_info()
                safe, why = check_action_safety({"action": "observe"}, win_info, self.blocklist_fn())
                if not safe:                    # not even looked at
                    self._log(f"已拦截：{why}", "warning")
                    self.on_status(tr("已拦截：{why}", why=tr(why)), False)
                    return
                cap = capture_screen_jpeg(max_width=1024, quality=64)
                if not cap:
                    self._log("截屏失败，任务停止", "warning")
                    self.on_status(tr("截屏失败，已停止喵"), False)
                    return
                region = last_capture_region() or {"left": 0, "top": 0, "width": 1920, "height": 1080}

                elements = []
                img_b64 = cap[1]
                try:
                    from perception.uia_som import (
                        extract_foreground_elements,
                        format_elements_manifest,
                        render_som_jpeg,
                    )

                    elements = [] if may_not_read(win_info) else extract_foreground_elements(
                        hwnd=int(win_info.get("hwnd") or 0),
                        region=region,
                        timeout_ms=120,
                        max_elements=80,
                    )
                    if elements:
                        import base64 as _b64

                        som_bytes = render_som_jpeg(cap[0], elements, region=region, quality=68)
                        img_b64 = _b64.b64encode(som_bytes).decode("ascii")
                except Exception:
                    elements = []

                feedback_notes = []
                if prev_jpeg is not None:
                    diff_pct = _screen_diff_percent(prev_jpeg, cap[0])
                    if diff_pct < 0.8:
                        feedback_notes.append(
                            f"视觉反馈：上一步执行后屏幕几乎无变化（差异 {diff_pct:.1f}%），说明未生效、已到边界或位置不对。请立即更换策略（如换交互位置、使用搜索框/索引/拖动滚动条/快捷键或反方向），不要重复上一步。"
                        )
                if repeat_count >= 2:
                    feedback_notes.append("警告：你已连续两次执行几乎相同的动作，请立刻换用其他方法或更直接的控件。")
                prev_jpeg = cap[0]

                open_wins = ", ".join(window_for_model(p, t, self.blocklist_fn(), ":", 16) for _, p, t in list_open_windows()[:8]) or "（无）"
                hist_text = "\n".join(f"- {h}" for h in history[-5:]) if history else "（无）"
                fb_text = ("\n" + "\n".join(feedback_notes) + "\n") if feedback_notes else "\n"
                som_text = f"\n{format_elements_manifest(elements, max_elements=60)}\n（点击/长按控件时可直接写 \"som_id\": 编号 精准命中中心）\n" if elements else ""
                user_prompt = (
                    f"主人目标：{goal}\n"
                    f"当前前台窗口：{window_for_model(str(win_info.get('process') or ''), str(win_info.get('title') or ''), self.blocklist_fn())}\n"
                    f"桌面已打开窗口：{open_wins}\n"
                    f"已执行步骤：\n{hist_text}{fb_text}{som_text}\n"
                    "请看截图并给出下一步 JSON（可包含 2~4 步 steps 批量动作）。"
                )

                t0 = time.monotonic()
                cfg = getattr(self.engine, "config_mgr", None)
                use_live = bool(cfg and cfg.get("full_control_engine", "auto") == "live")
                api_key = gemini_key(self.engine)
                raw = ""
                memory = memory_block(self.engine, cfg) if cfg else ""
                system = f"{SYSTEM_PROMPT}\n\n{memory}" if memory else SYSTEM_PROMPT
                if use_live and api_key:
                    try:
                        raw = _ask_gemini_fast_rest(api_key, system, user_prompt, img_b64)
                        if step_idx == 1:
                            self._log("使用 Gemini 3.8 Flash 极速直连通道")
                    except Exception as exc:
                        self._log(f"极速直连回退常规模型：{type(exc).__name__}", "warning")
                        raw = ""
                if not raw:
                    raw = self.engine.ask_raw_vision(
                        system, user_prompt, image_b64=img_b64, wanted=lambda: not self._stopped()
                    )
                elapsed_ms = int((time.monotonic() - t0) * 1000)
                try:
                    self.engine.expect_reply()
                except Exception:
                    pass
                if self._stopped():
                    self._finish_stopped()
                    return

                action = parse_action(raw)
                proc_name = win_info.get("process") or "unknown"
                if isinstance(action.get("steps"), list):
                    summary = f"批量({len(action['steps'])}步): " + clean_display_text(str(action.get("label") or ""), fallback="连续操作")
                else:
                    summary = f"{action.get('action', '')}: " + clean_display_text(
                        str(action.get("label") or action.get("message") or ""), fallback=""
                    )
                self._log(f"第 {step_idx}/{self.max_steps} 步 ({elapsed_ms}ms) 窗口={proc_name} -> {summary}")
                safe, why = check_action_safety(action, win_info, self.blocklist_fn())
                if not safe:
                    self._log(f"已拦截：{why}", "warning")
                    self.on_status(tr("已拦截：{why}", why=tr(why)), False)
                    return

                if isinstance(action.get("steps"), list):
                    for sub in action["steps"][:4]:
                        if not isinstance(sub, dict):
                            continue
                        sub_act = str(sub.get("action") or "").lower()
                        if sub_act == "done":
                            msg = clean_display_text(str(sub.get("message") or ""), fallback="任务已完成")
                            self._log(f"任务完成：{msg}")
                            self.on_status(msg, False)
                            return
                        if sub_act == "ask_user":
                            msg = clean_display_text(str(sub.get("message") or ""), fallback="需要主人确认一下")
                            self._log(f"等待确认：{msg}")
                            self.on_status(tr("需要确认：{msg}", msg=msg), False)
                            return
                        sub_lbl = clean_display_text(str(sub.get("label") or ""), fallback=_ACTION_CN.get(sub_act, "执行中"))
                        self.on_status(f"{step_idx}/{self.max_steps} · {sub_lbl}", True)
                        self._missed = ""
                        if sub is not action["steps"][0]:       # the step before may have brought another window
                            safe, why = check_action_safety(sub, get_foreground_window_info(), self.blocklist_fn())
                            if not safe:
                                self._log(f"已拦截：{why}", "warning")
                                self.on_status(tr("已拦截：{why}", why=tr(why)), False)
                                return
                        ok = self._execute(sub, region, elements=elements)
                        self._guard.expected = None
                        self._guard.prev_expected = None
                        if self._missed and not self._stopped():
                            history.append(f"第{step_idx}步 {sub_lbl}：失败，{self._missed}")
                            break
                        if not ok or self._stopped():
                            self._finish_stopped()
                            return
                        history.append(f"第{step_idx}步 {sub_lbl}")
                    settle = 4
                    for _ in range(settle):
                        if self._stopped():
                            self._finish_stopped()
                            return
                        time.sleep(0.05)
                    continue

                act = str(action.get("action") or "").lower()
                if act == "done":
                    msg = clean_display_text(str(action.get("message") or ""), fallback="任务已完成")
                    self._log(f"任务完成：{msg}")
                    self.on_status(msg, False)
                    return
                if act == "ask_user":
                    msg = clean_display_text(str(action.get("message") or ""), fallback="需要主人确认一下")
                    self._log(f"等待确认：{msg}")
                    self.on_status(tr("需要确认：{msg}", msg=msg), False)
                    return

                label = clean_display_text(str(action.get("label") or ""), fallback=_ACTION_CN.get(act, "执行中"))
                sig = _action_signature(action)
                repeat_count = (repeat_count + 1) if sig == last_sig else 1
                last_sig = sig
                self.on_status(f"{step_idx}/{self.max_steps} · {label}", True)
                self._missed = ""
                ok = self._execute(action, region, elements=elements)
                self._guard.expected = None
                self._guard.prev_expected = None
                if self._missed and not self._stopped():
                    history.append(f"第{step_idx}步 {label}：失败，{self._missed}")
                    continue
                if self._stopped() or not ok:
                    self._finish_stopped()
                    return

                history.append(f"第{step_idx}步 {label}")
                settle = 3 if act in ("type", "hotkey") else 5
                for _ in range(settle):
                    if self._stopped():
                        self._finish_stopped()
                        return
                    time.sleep(0.05)

            self._log(f"已达到最大步数（{self.max_steps} 步），暂停交还控制权")
            self.on_status(tr("已达到最大步数（{n} 步），已暂停", n=self.max_steps), False)
        except Exception as e:
            self._log(f"执行异常：{e}", "error")
            self.on_status(tr("执行出错：{exc}", exc=e), False)
        finally:
            self._running = False
            self.on_clear()

    def _finish_stopped(self):
        why = self._stop_reason or self._guard.reason
        if why == "esc":
            self._log("已按 Esc 停止")
        elif why == "mouse":
            self._log(f"检测到鼠标移动，已停止 (actual={self._guard.last_actual}, expected={self._guard.expected})")
        else:
            self._log("已手动停止" if self._guard.triggered else "这一步没有成功")
        self.on_status(stop_message(why) if self._guard.triggered else tr("这一步没有成功，已停止"), False)

    def _execute(self, action: dict, region: dict, elements: Optional[list] = None) -> bool:
        act = str(action.get("action") or "").lower()
        label = clean_display_text(str(action.get("label") or ""), fallback=_ACTION_CN.get(act, ""))
        ox, oy = int(region.get("left", 0)), int(region.get("top", 0))
        rw, rh = int(region.get("width", 1920)), int(region.get("height", 1080))

        def _xy():
            if elements and action.get("som_id") is not None:
                try:
                    from perception.uia_som import lookup_som_center

                    c = lookup_som_center(elements, int(action["som_id"]))
                    if c is not None:
                        return c
                except Exception:
                    pass
            if action.get("x") is None or action.get("y") is None:
                return None                     # never the middle of the screen for want of a place
            return (_to_px(action["x"], ox, rw), _to_px(action["y"], oy, rh))

        if act in ("click", "double_click", "right_click", "long_press") and _xy() is None:
            self._missed = f"没有找到要操作的控件（som_id={action.get('som_id')}）"
            return False

        if act in ("click", "double_click", "right_click"):
            x, y = _xy()
            self.on_highlight(x - 26, y - 26, 52, 52, label)
            btn = "right" if act == "right_click" else "left"
            return click_at(
                x, y, button=btn, double=(act == "double_click"),
                duration=0.18, on_point=self.on_trail, guard=self._guard,
            )
        if act == "long_press":
            x, y = _xy()
            secs = float(action.get("seconds", 3.0))
            self.on_highlight(x - 26, y - 26, 52, 52, label)
            return long_press_at(x, y, hold_seconds=secs, on_point=self.on_trail, guard=self._guard)
        if act == "drag":
            x1 = _to_px(action.get("x1", 0.5), ox, rw)
            y1 = _to_px(action.get("y1", 0.5), oy, rh)
            x2 = _to_px(action.get("x2", 0.5), ox, rw)
            y2 = _to_px(action.get("y2", 0.5), oy, rh)
            self.on_arrow(x1, y1, x2, y2, label)
            return drag_to(x1, y1, x2, y2, duration=0.28, on_point=self.on_trail, guard=self._guard)
        if act == "scroll":
            x = _to_px(action.get("x", 0.5), ox, rw)
            y = _to_px(action.get("y", 0.5), oy, rh)
            delta = int(action.get("delta", -3))
            self.on_highlight(x - 22, y - 22, 44, 44, label)
            return scroll_at(x, y, delta=delta, on_point=self.on_trail, guard=self._guard)
        if act == "type":
            return type_unicode(str(action.get("text") or ""), interval=0.012, guard=self._guard)
        if act == "hotkey":
            return press_hotkey(action.get("keys") or [], guard=self._guard)
        if act == "wait":
            secs = max(0.1, min(3.0, float(action.get("seconds", 1.0))))
            steps = max(1, int(secs / 0.05))
            for _ in range(steps):
                if self._stopped():
                    return False
                time.sleep(0.05)
            return True
        return True
