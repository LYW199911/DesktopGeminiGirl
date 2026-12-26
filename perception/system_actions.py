"""Small things she may do to Windows itself when the user asks: volume, Bluetooth, the start menu, settings pages…

The model only names a key of ACTIONS ([SYS: key] or [SYS: key=30]); what that does is written here, so it
cannot make up a command. Nothing here shuts down, restarts, signs out, sleeps, deletes or installs.
"""
import ctypes
import os
import re
import subprocess
import sys
import time
from typing import Dict, List, NamedTuple, Optional, Tuple, Union

from .desktop_actor import LEVELS

IS_WIN = sys.platform == "win32"
WIN, CTRL, ALT, SHIFT = 0x5B, 0x11, 0x12, 0x10
LEFT, UP, RIGHT, DOWN = 0x25, 0x26, 0x27, 0x28

AT_ONCE, COUNT, ASK = "at once", "count down", "ask"


class Action(NamedTuple):
    title: str                     # 她要「…」
    how: str                       # keys | open | window | volume | mic | brightness | radio | theme
    what: object
    care: str = AT_ONCE            # easily undone; else count down first, or always ask


def _keys(title, *codes):
    return Action(title, "keys", codes)


def _open(title, target):
    return Action(title, "open", target)


def _page(title, name):
    return Action(f"{title}设置", "open", f"ms-settings:{name}")


GROUPS: Dict[str, Dict[str, Action]] = {
    "声音和播放": {
        "volume_up": Action("调高音量", "volume", "up"),
        "volume_down": Action("调低音量", "volume", "down"),
        "volume_set": Action("设置音量", "volume", "set"),
        "mute": Action("电脑静音", "volume", "mute"),
        "unmute": Action("取消静音", "volume", "unmute"),
        "audio_output": Action("切换声音输出", "output", None),
        "mic_off": Action("麦克风静音", "mic", True),
        "mic_on": Action("打开麦克风", "mic", False, COUNT),
        "media_play_pause": _keys("暂停或继续播放音乐", 0xB3),
        "media_next": _keys("下一首", 0xB0),
        "media_prev": _keys("上一首", 0xB1),
    },
    "屏幕和连接": {
        "brightness_up": Action("调亮屏幕", "brightness", "up"),
        "brightness_down": Action("调暗屏幕", "brightness", "down"),
        "brightness_set": Action("设置屏幕亮度", "brightness", "set"),
        "dark_mode": Action("换成深色模式", "theme", False),
        "light_mode": Action("换成浅色模式", "theme", True),
        "bluetooth_on": Action("打开蓝牙", "radio", ("Bluetooth", "On")),
        "bluetooth_off": Action("关闭蓝牙", "radio", ("Bluetooth", "Off"), COUNT),
        "wifi_on": Action("打开 Wi-Fi", "radio", ("WiFi", "On")),
        "wifi_off": Action("关闭 Wi-Fi", "radio", ("WiFi", "Off"), ASK),
        "project": _keys("打开投影和第二屏幕", WIN, 0x50),
        "cast": _keys("打开无线投屏", WIN, 0x4B),
    },
    "面板和工具": {
        "start_menu": _keys("打开开始菜单", WIN),
        "search": _keys("打开搜索", WIN, 0x53),
        "quick_settings": _keys("打开快速设置", WIN, 0x41),
        "notifications": _keys("打开通知中心", WIN, 0x4E),
        "clipboard": _keys("打开剪贴板历史", WIN, 0x56),
        "emoji": _keys("打开表情面板", WIN, 0xBE),
        "dictation": _keys("打开语音输入", WIN, 0x48),
        "snip": _open("框选截图", "ms-screenclip:"),
        "screenshot": _keys("截下整个屏幕", WIN, 0x2C),
        "game_bar": _keys("打开录屏工具", WIN, 0x47),
        "onscreen_keyboard": _open("打开屏幕键盘", "osk.exe"),
        "magnifier": _open("打开放大镜", "magnify.exe"),
        "lock": Action("锁定电脑", "lock", None, COUNT),
    },
    "窗口": {
        "show_desktop": _keys("显示桌面", WIN, 0x44),
        "task_view": _keys("打开任务视图", WIN, 0x09),
        "window_minimize": Action("最小化窗口", "window", "minimize"),
        "window_maximize": Action("最大化窗口", "window", "maximize"),
        "window_restore": Action("还原窗口", "window", "restore"),
        "window_left": Action("把窗口靠左放", "window", LEFT),
        "window_right": Action("把窗口靠右放", "window", RIGHT),
        "window_close": Action("关闭窗口", "window", "close", COUNT),
        "tab_close": Action("关掉这个标签页", "window", "tab", COUNT),
        "tab_reopen": Action("找回刚关掉的标签页", "window", "reopen"),
        "desktop_new": _keys("新建虚拟桌面", WIN, CTRL, 0x44),
        "desktop_next": _keys("切到右边的虚拟桌面", WIN, CTRL, RIGHT),
        "desktop_prev": _keys("切到左边的虚拟桌面", WIN, CTRL, LEFT),
    },
    "程序和文件夹": {
        "task_manager": _open("打开任务管理器", "taskmgr.exe"),
        "calculator": _open("打开计算器", "calc.exe"),
        "notepad": _open("打开记事本", "notepad.exe"),
        "paint": _open("打开画图", "mspaint.exe"),
        "camera": _open("打开相机", "microsoft.windows.camera:"),
        "clock": _open("打开闹钟和时钟", "ms-clock:"),
        "browser": _open("打开浏览器", "https://www.bing.com/"),
        "explorer": _open("打开文件资源管理器", "explorer.exe"),
        "downloads": _open("打开下载文件夹", "shell:Downloads"),
        "documents": _open("打开文档文件夹", "shell:Personal"),
        "pictures": _open("打开图片文件夹", "shell:My Pictures"),
        "recycle_bin": _open("打开回收站看看", "shell:RecycleBinFolder"),
        "control_panel": _open("打开控制面板", "control.exe"),
    },
    "设置页面": {
        "settings": _open("打开 Windows 设置", "ms-settings:"),
        "settings_bluetooth": _page("蓝牙", "bluetooth"),
        "settings_network": _page("网络", "network-status"),
        "settings_airplane": _page("飞行模式", "network-airplanemode"),
        "settings_display": _page("显示", "display"),
        "settings_nightlight": _page("夜间模式（护眼）", "nightlight"),
        "settings_sound": _page("声音", "sound"),
        "settings_mixer": _page("各软件音量", "apps-volume"),
        "settings_focus": _page("勿扰和专注", "quiethours"),
        "settings_notifications": _page("通知", "notifications"),
        "settings_power": _page("电源", "powersleep"),
        "settings_storage": _page("存储空间", "storagesense"),
        "settings_wallpaper": _page("壁纸", "personalization-background"),
        "settings_taskbar": _page("任务栏", "taskbar"),
        "settings_apps": _page("已安装的应用", "appsfeatures"),
        "settings_startup": _page("开机启动项", "startupapps"),
        "settings_mouse": _page("鼠标", "mousetouchpad"),
        "settings_language": _page("语言和输入法", "regionlanguage"),
        "settings_time": _page("日期和时间", "dateandtime"),
        "settings_printers": _page("打印机", "printers"),
        "settings_update": _page("Windows 更新", "windowsupdate"),
    },
}
ACTIONS: Dict[str, Action] = {k: a for group in GROUPS.values() for k, a in group.items()}
WITH_NUMBER = {"volume_up", "volume_down", "volume_set", "brightness_up", "brightness_down", "brightness_set"}
STEP, MAX_AT_ONCE = 10, 3
NOT_IN_GAMES = ("keys", "window")


def menu(in_game: bool = False) -> str:
    """The list for the model."""
    lines = []
    for name, group in GROUPS.items():
        usable = [f"{k} {a.title}" for k, a in group.items() if not (in_game and a.how in NOT_IN_GAMES)]
        if usable:
            lines.append(f"{name}：" + "，".join(usable))
    return "\n".join(lines)


def pick(tags) -> List[Tuple[str, Union[int, str, None]]]:
    """The known ones among [(key, number text)], at most three and none twice."""
    out = []
    for key, number in tags or ():
        key = key.strip().lower()
        if key == "audio_output":                   # which one is a name, not a number
            name = (number or "").strip().strip("\"“”「」").strip()[:120]
            if name and all(key != k for k, _ in out):
                out.append((key, name))
            continue
        m = re.fullmatch(r"\s*(\d{1,3})\s*%?\s*", number or "")
        n = min(100, int(m.group(1))) if m else None
        if key in ACTIONS and all(key != k for k, _ in out) and not (key.endswith("_set") and n is None):
            out.append((key, n if key in WITH_NUMBER else None))
    return out[:MAX_AT_ONCE]


def title(key: str, number: Union[int, str, None] = None) -> str:
    text = ACTIONS[key].title
    if key == "audio_output":
        return f"把声音切到「{number}」"
    return text if number is None else f"{text}到 {number}%" if key.endswith("_set") else f"{text} {number}%"


def judge(key: str, level: str = "observe_only", refused: bool = False, in_game: bool = False) -> Tuple[str, str]:
    """("no" | "ask" | "count" | "now", why). refused: the user's words hold a no."""
    a = ACTIONS[key]
    if level not in LEVELS or level == "observe_only":
        return "no", "设置里是「只看不点」"
    if in_game and a.how in NOT_IN_GAMES:
        return "no", "你在打游戏，本喵不往游戏里发按键"
    if level == "confirm_each":
        return "ask", "设置里是「每次都先问我」"
    if a.care == ASK or (refused and a.care == COUNT):
        return "ask", "关掉 Wi-Fi 可能会断网" if key == "wifi_off" else "主人的话像是不同意"
    return ("count" if a.care == COUNT else "now"), ""


# ---------------------------------------------------------------- doing it
def _com(work):
    """Runs work() with COM ready on this thread."""
    started = ctypes.windll.ole32.CoInitializeEx(None, 0) >= 0
    try:
        return work()
    finally:
        if started:
            ctypes.windll.ole32.CoUninitialize()


def _endpoint(flow: int, use):
    """use(IAudioEndpointVolume) for the default speaker (0) or microphone (1)."""
    from .ui_element import _GUID, _method, _release
    made, device, volume = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()

    def work():
        try:
            ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 23,
                                                 ctypes.byref(_GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")), ctypes.byref(made))
            _method(made, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(made, flow, 1, ctypes.byref(device))
            _method(device, 3, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)(
                device, ctypes.byref(_GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")), 23, None, ctypes.byref(volume))
            return use(volume, _method)
        finally:
            for p in (volume, device, made):
                _release(p)
    return _com(work)


def get_volume(flow: int = 0) -> Tuple[int, bool]:
    """(percent, muted)."""
    def use(v, method):
        level, muted = ctypes.c_float(), ctypes.c_int()
        method(v, 9, ctypes.c_void_p)(v, ctypes.byref(level))
        method(v, 15, ctypes.c_void_p)(v, ctypes.byref(muted))
        return round(level.value * 100), bool(muted.value)
    return _endpoint(flow, use)


def set_volume(percent: Optional[int] = None, muted: Optional[bool] = None, flow: int = 0):
    def use(v, method):
        if percent is not None:
            method(v, 7, ctypes.c_float, ctypes.c_void_p)(v, max(0, min(100, percent)) / 100.0, None)
        if muted is not None:
            method(v, 14, ctypes.c_int, ctypes.c_void_p)(v, int(muted), None)
    _endpoint(flow, use)


def _volume(what: str, number: Optional[int]) -> str:
    if what in ("mute", "unmute"):
        set_volume(muted=what == "mute")
        return ""
    now, _ = get_volume()
    step = STEP if number is None else number
    set_volume(number if what == "set" else now + step if what == "up" else now - step, muted=False if what != "down" else None)
    return ""


class Output(NamedTuple):
    name: str                      # as the sound settings show it
    kind: str
    id: str
    now: bool                      # sound comes out of it at present


_FORMS = {1: "扬声器", 2: "线路输出", 3: "耳机", 5: "耳机", 6: "听筒", 8: "数字输出", 9: "显示器或电视"}
_VIRTUAL = re.compile(r"virtual|cable|voicemeeter|虚拟", re.I)


def outputs() -> List[Output]:
    """What is connected and can play sound."""
    from .ui_element import _GUID, _method, _release

    class Key(ctypes.Structure):
        _fields_ = [("guid", _GUID), ("n", ctypes.c_uint32)]

    class Value(ctypes.Structure):
        _fields_ = [("type", ctypes.c_uint16), ("pad", ctypes.c_uint16 * 3), ("p", ctypes.c_void_p), ("q", ctypes.c_void_p)]
    ole = ctypes.windll.ole32

    def ident(device):
        p = ctypes.c_void_p()
        _method(device, 5, ctypes.c_void_p)(device, ctypes.byref(p))
        try:
            return ctypes.wstring_at(p.value)
        finally:
            ole.CoTaskMemFree(p)

    def read(store, guid, n):
        key, v = Key(_GUID(guid), n), Value()
        _method(store, 5, ctypes.c_void_p, ctypes.c_void_p)(store, ctypes.byref(key), ctypes.byref(v))
        try:
            return ctypes.wstring_at(v.p) if v.type == 31 else (v.p or 0) & 0xFFFFFFFF if v.type == 19 else None
        finally:
            ole.PropVariantClear(ctypes.byref(v))

    def work():
        made, found, default = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
        out = []
        try:
            ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}")), None, 23,
                                                 ctypes.byref(_GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")), ctypes.byref(made))
            _method(made, 3, ctypes.c_int, ctypes.c_uint32, ctypes.c_void_p)(made, 0, 1, ctypes.byref(found))        # speakers, active
            now = ""
            try:
                _method(made, 4, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)(made, 0, 1, ctypes.byref(default))
                now = ident(default)
            except OSError:
                pass
            count = ctypes.c_uint32()
            _method(found, 3, ctypes.c_void_p)(found, ctypes.byref(count))
            for i in range(count.value):
                device, store = ctypes.c_void_p(), ctypes.c_void_p()
                try:
                    _method(found, 4, ctypes.c_uint32, ctypes.c_void_p)(found, i, ctypes.byref(device))
                    _method(device, 4, ctypes.c_uint32, ctypes.c_void_p)(device, 0, ctypes.byref(store))
                    name = read(store, "{A45C254E-DF1C-4EFD-8020-67D146A850E0}", 14) or ""
                    form = read(store, "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E}", 0)
                    name = re.sub(r"[\[\]【】\r\n｜]", " ", name).strip()                   # (would break the tag)
                    if name:
                        this = ident(device)
                        out.append(Output(name, "虚拟声卡" if _VIRTUAL.search(name) else _FORMS.get(form, "其他"), this, this == now))
                except OSError:
                    continue
                finally:
                    _release(store)
                    _release(device)
            return out
        finally:
            for p in (default, found, made):
                _release(p)
    return _com(work)


def _use_output(device_id: str):
    """Makes it the default, as the sound settings do. Windows has no documented call for this."""
    from .ui_element import _GUID, _method, _release

    def work():
        policy = ctypes.c_void_p()
        try:
            ctypes.oledll.ole32.CoCreateInstance(ctypes.byref(_GUID("{870AF99C-171D-4F9E-AF0D-E63DF40C2BC9}")), None, 23,
                                                 ctypes.byref(_GUID("{F8679F50-850A-41CF-9C72-430F290290C8}")), ctypes.byref(policy))
            for role in (0, 1, 2):                  # everything, music and videos, calls
                _method(policy, 13, ctypes.c_wchar_p, ctypes.c_int)(policy, device_id, role)
        finally:
            _release(policy)
    _com(work)


def find_output(found: List[Output], name: str) -> Optional[Output]:
    """By name, or by its kind if there is only one of that kind."""
    def key(text):
        return re.sub(r"[\W_]+", "", text or "").lower()
    want = key(name)
    if not want:
        return None
    for same in (lambda o: o.name == name, lambda o: key(o.name) == want, lambda o: want in key(o.name) and o.kind != "虚拟声卡",
                 lambda o: want in key(o.name), lambda o: want in o.kind):
        hits = [o for o in found if same(o)]
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None


def answer_output(kind: str) -> str:
    """Her answer to a plain order to switch the sound to a kind of device, with the tag that does it."""
    found = [o for o in outputs() if o.kind != "虚拟声卡"]
    o, short = find_output(found, kind), lambda o: re.sub(r"\s*\(.*", "", o.name) or o.name
    if o is None:
        some = [o for o in found if kind in o.kind or kind in o.name]
        if some:
            return f"[curious] 有 {len(some)} 个都像：" + "、".join(o.name for o in some[:4]) + "。要哪一个？把名字说给本喵听喵~"
        return f"[curious] 没看到能出声的{kind}，可能没连上，或者没开机喵。"
    if o.now:
        return f"[smirk] 声音现在就是从{kind}「{short(o)}」出来的喵~"
    return f"[confident] 好，声音换到{kind}「{short(o)}」喵~ [SYS: audio_output={o.name}]"


def _output(_what, name: str) -> str:
    o = find_output(outputs(), name)
    if o is None:
        return "没有找到这个输出设备，可能没连上或者没开机"
    if not o.now:
        _use_output(o.id)
        if not any(x.now and x.id == o.id for x in outputs()):
            return "系统没有切过去"
    return ""


def _powershell(script: str, seconds: float = 20) -> str:
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True,
                       timeout=seconds, errors="replace", stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.strip()


_RADIO = r"""
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as=([System.WindowsRuntimeSystemExtensions].GetMethods()|?{$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'})[0]
function Await($op,$type){$t=$as.MakeGenericMethod($type).Invoke($null,@($op));[void]$t.Wait(8000);$t.Result}
[void][Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
[void][Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime]
[void][Windows.Devices.Radios.RadioState,Windows.System.Devices,ContentType=WindowsRuntime]
[void](Await ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]))
$all=Await ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]])
$r=$all|?{$_.Kind -eq '%KIND%'}|Select-Object -First 1
if(-not $r){'none';exit}
if('%STATE%' -and "$($r.State)" -ne '%STATE%'){[void](Await ($r.SetStateAsync('%STATE%')) ([Windows.Devices.Radios.RadioAccessStatus]))}
"$($r.State)"
"""


def radio(kind: str, state: str = "") -> str:
    """"On", "Off" or "Disabled" after setting it to state ("" only asks); "none": this computer has none."""
    return _powershell(_RADIO.replace("%KIND%", kind).replace("%STATE%", state))


def _switch_radio(what, _number) -> str:
    kind, state = what
    name, got = {"WiFi": "Wi-Fi"}.get(kind, "蓝牙"), radio(kind, state)
    if got == state:
        return ""
    if got == "none":
        return f"没有找到这台电脑的{name}"
    return f"{name}没有切换成功，可能被飞行模式或电脑上的开关关着"


def _monitors(change=None) -> List[int]:
    """Brightness in percent of every monitor that can be told through its cable. change(percent) -> new percent."""
    from ctypes import wintypes

    class Physical(ctypes.Structure):
        _fields_ = [("handle", wintypes.HANDLE), ("name", wintypes.WCHAR * 128)]
    user, dx, screens, out = ctypes.windll.user32, ctypes.windll.dxva2, [], []
    dx.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, ctypes.c_void_p]
    dx.GetPhysicalMonitorsFromHMONITOR.argtypes = [wintypes.HMONITOR, wintypes.DWORD, ctypes.c_void_p]
    dx.GetMonitorBrightness.argtypes = [wintypes.HANDLE] + [ctypes.c_void_p] * 3
    dx.SetMonitorBrightness.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    dx.DestroyPhysicalMonitor.argtypes = [wintypes.HANDLE]
    visit = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.c_void_p, wintypes.LPARAM)(
        lambda m, *_: screens.append(m) or 1)
    user.EnumDisplayMonitors(None, None, visit, 0)
    for m in screens:
        n = wintypes.DWORD()
        if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(m, ctypes.byref(n)) or not n.value:
            continue
        found = (Physical * n.value)()
        if not dx.GetPhysicalMonitorsFromHMONITOR(m, n.value, found):
            continue
        for p in found:
            low, cur, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            if dx.GetMonitorBrightness(p.handle, ctypes.byref(low), ctypes.byref(cur), ctypes.byref(high)) and high.value > low.value:
                span = high.value - low.value
                now = round((cur.value - low.value) * 100 / span)
                if change:
                    now = max(0, min(100, change(now)))
                    dx.SetMonitorBrightness(p.handle, low.value + round(now * span / 100))
                out.append(now)
            dx.DestroyPhysicalMonitor(p.handle)
    return out


def _brightness(what: str, number: Optional[int]) -> str:
    step = STEP if number is None else number
    if _monitors(lambda now: number if what == "set" else now + step if what == "up" else now - step):
        return ""
    want = str(number) if what == "set" else f"$b.CurrentBrightness{'+' if what == 'up' else '-'}{step}"      # a notebook's own screen
    got = _powershell("$b=Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness -ErrorAction SilentlyContinue|Select-Object -First 1;"
                      f"if($b){{$v=[Math]::Max(0,[Math]::Min(100,{want}));Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods|"
                      "Select-Object -First 1|Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=1;Brightness=[byte]$v}|Out-Null;'ok'}")
    return "" if got == "ok" else "这台显示器不让软件调亮度，得按显示器上的按钮"


def _theme(light: bool, _number) -> str:
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
        for name in ("AppsUseLightTheme", "SystemUsesLightTheme"):
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, int(light))
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, ctypes.c_wchar_p("ImmersiveColorSet"), 2, 1000, None)
    return ""


_EXTENDED = {WIN, LEFT, UP, RIGHT, DOWN, 0x2C, 0xB0, 0xB1, 0xB3}       # need that flag to be taken for themselves


def _press(codes, _number=None) -> str:
    """Presses the keys together and lets go of them."""
    steps = [(c, 0) for c in codes] + [(c, 2) for c in reversed(codes)]
    for code, up in steps:
        ctypes.windll.user32.keybd_event(code, 0, up | (1 if code in _EXTENDED else 0), 0)
        time.sleep(0.02)
    return ""


def _start(target: str, _number=None) -> str:
    try:
        os.startfile(target)
    except OSError:
        return "这台电脑上打不开它"
    return ""


_SHELL = ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "")


def _window(what, hwnd: int) -> str:
    user = ctypes.windll.user32
    if not hwnd or not user.IsWindow(ctypes.c_void_p(hwnd)):
        return "没有找到刚才的窗口"
    h, name = ctypes.c_void_p(hwnd), ctypes.create_unicode_buffer(64)
    user.GetClassNameW(h, name, 64)
    if name.value in _SHELL:                        # closing the desktop would bring up the box that shuts Windows down
        return "前面是桌面，不是窗口"
    if what == "close":
        user.PostMessageW(h, 0x10, 0, 0)            # as its own X does: it still asks about unsaved work
    elif what in ("minimize", "maximize", "restore"):
        user.ShowWindowAsync(h, {"minimize": 6, "maximize": 3, "restore": 9}[what])
    else:
        user.SetForegroundWindow(h)
        time.sleep(0.15)
        if user.GetForegroundWindow() != hwnd:
            return "没能把那个窗口拿到前面"
        _press({"tab": (CTRL, 0x57), "reopen": (CTRL, SHIFT, 0x54)}.get(what) or (WIN, what))
    return ""


def run(key: str, number: Union[int, str, None] = None, hwnd: int = 0) -> str:
    """Does it. Returns why not, or "". Not for the GUI thread."""
    if not IS_WIN:
        return "这个系统还不支持"
    a = ACTIONS[key]
    try:
        if a.how == "window":
            return _window(a.what, hwnd)
        if a.how == "lock":
            return "" if ctypes.windll.user32.LockWorkStation() else "没有锁上"
        if a.how == "mic":
            set_volume(muted=a.what, flow=1)
            return ""
        return {"keys": _press, "open": _start, "volume": _volume, "brightness": _brightness, "radio": _switch_radio, "output": _output,
                "theme": _theme}[a.how](a.what, number)
    except (OSError, subprocess.SubprocessError) as e:
        return {"volume": "没有找到能调的扬声器", "output": "系统不让切换声音输出", "mic": "没有找到麦克风"}.get(a.how, f"系统没有答应（{type(e).__name__}）")


def status(with_outputs: bool = False) -> str:
    """What the user may ask about, in a line for the model. Not for the GUI thread."""
    if not IS_WIN:
        return ""
    parts = [time.strftime("现在 %H:%M")]
    try:
        level, muted = get_volume()
        parts.append(f"音量 {level}%" + ("（静音中）" if muted else ""))
    except OSError:
        pass

    class Power(ctypes.Structure):
        _fields_ = [("line", ctypes.c_byte), ("flag", ctypes.c_ubyte), ("percent", ctypes.c_ubyte), ("saver", ctypes.c_byte),
                    ("left", ctypes.c_uint32), ("full", ctypes.c_uint32)]
    p = Power()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p)) and p.percent <= 100 and not p.flag & 128:
        parts.append(f"电量 {p.percent}%" + ("，正在充电" if p.line == 1 else ""))
    line = "，".join(parts) + "。"
    if with_outputs:
        try:
            line += "\n声音输出设备（名字｜种类）：" + "；".join(f"{o.name}｜{o.kind}{'（现在用的）' if o.now else ''}" for o in outputs()) + "。"
        except OSError:
            pass
    return line
