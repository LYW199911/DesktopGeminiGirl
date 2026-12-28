"""Small orders to the computer: the volume, mute, the next song, pause, a screenshot. Understood here by their wording, so
they are done at once; perception/system_actions.py does them and still decides whether they are allowed.

Strict, like brain/self_orders.py: every part of the sentence has to be such an order, a word like 「好了」, or the reason
(「我在开会」). 「他让我把声音调小」, 「昨天截图了」 and 「你说话小声点」 (her own voice) go to the AI.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional, Tuple

from perception.simplified import simplified

from .plain_orders import without_names
from .self_orders import FILLER, REASON
from .timers import number


class ComputerOrder(NamedTuple):
    key: str                        # of system_actions.ACTIONS
    number: Optional[int] = None    # percent


_ASK = r"(?:请|麻烦|拜托|帮我|帮忙|给我|替我|能不能|可不可以|可以|能|你|现在|快点?|赶紧|先|再|直接|把|将)*"
_END = r"(?:一?下|吧|啦|啊|呀|哦|喔|嘛|呗|喵|好吗|好不好|行吗|行不行|可以吗|谢谢你?)*"
_VOL = r"(?:(?:电脑|系统|整体|音乐|视频|歌曲?|媒体|windows)的?)?(?:声音|音量)"
_N = r"(?:百分之)?(?P<n>\d{1,3}|一百|[零一二两三四五六七八九十]{1,3})%?"
_BIT = r"(?:一点点?儿?|点儿?|一些|些|一?下)"
_SET = r"(?:调整?|设置?|开|放|弄|改|升|降|加|减|提高|降低)?(?:大|小|高|低)?(?:到|成|为|至)"
_DO = r"(?:调整?|开|放|弄)"
_SONG = r"(?:歌曲?|音乐|曲子?)"
_WHAT = rf"(?:这首|这个|当前)?的?(?:{_SONG}|视频|电影)"

_SHAPES = tuple((key, re.compile(f"{_ASK}(?:{shape}){_END}")) for key, shape in (
    ("volume_set", rf"{_VOL}{_SET}(?:{_N}|(?P<half>一半)|(?P<full>最大|最高|最响)|(?P<none>最小|最低))"),
    ("volume_set", rf"(?:调整?|设置?){_VOL}(?:到|成|为|至){_N}"),
    ("volume_set", rf"音量{_N}"),
    ("volume_up", rf"{_VOL}(?:再|稍微)*(?:{_DO}(?:大|高|响){_BIT}?|(?:大|高|响){_BIT}|(?:{_DO}(?:大|高)|增加|加大?|提高|升高){_N})"),
    ("volume_up", rf"(?:{_DO}(?:大|高|响)|增大|加大|提高){_BIT}?{_VOL}(?:{_BIT}|{_N})?"),
    ("volume_down", rf"{_VOL}(?:再|稍微)*(?:{_DO}(?:小|低|轻){_BIT}?|(?:小|低|轻){_BIT}|(?:{_DO}(?:小|低)|减小?|减少|降低?){_N})"),
    ("volume_down", rf"(?:{_DO}(?:小|低|轻)|减小|降低){_BIT}?{_VOL}(?:{_BIT}|{_N})?"),
    ("unmute", rf"(?:取消|解除|关闭|关掉|退出|结束)(?:电脑|系统)?的?静音(?:模式)?|(?:别|不要|不用)再?静音了|(?:打开|开启|恢复){_VOL}|{_VOL}(?:打开|开启|恢复)"),
    ("mute", rf"(?:电脑|系统|{_VOL})?(?:调成?|开|设为|设成|打开|开启)?静音(?:模式)?|(?:关掉|关闭|关上|关了){_VOL}|{_VOL}(?:关掉|关闭|关上)|(?<=把){_VOL}关了"),
    ("media_next", rf"(?:播放?|放|切换?到?|换到?|跳到?|听|来)?(?:音乐)?下一?[首曲](?:{_SONG})?|切{_SONG}|(?<=把){_SONG}切(?:了|掉)|[切换]一?[首下个]{_SONG}?(?<![下个])|跳过这一?首{_SONG}?"),
    ("media_prev", rf"(?:播放?|放|切换?到?|换到?|跳到?|回到?|听)?(?:音乐)?上一?[首曲](?:{_SONG})?"),
    ("media_play_pause", rf"暂停(?:一?下)?(?:播放)?(?:{_WHAT})?|(?:{_WHAT}|播放)先?(?:暂停|停(?:一下|掉)?)|(?<=把){_WHAT}停了|(?:停止|停掉|停下|停一下)(?:播放|(?:播放)?{_WHAT})"
                         rf"|(?:别|不要)再?[放播](?:了|{_SONG}了?)|(?:继续|接着|恢复|开始)(?:播放|[放播])(?:{_WHAT})?|播放(?:{_WHAT})?|放音乐"),
    ("screenshot", r"(?:全屏|屏幕|整个屏幕)?截[图屏](?:一?张)?|截(?:一?[个张]|一?下|取)?(?:全屏|(?:整个|当前)?屏幕?|图)|(?:整个)?屏幕截(?:图|屏)?(?:下来|一下)"),
    ("snip", r"(?:框选|区域|局部|选区|部分)截[图屏]|截(?:一?个|一)?(?:部分|局部|区域)"),
))
_HERS = re.compile(r"你的?(?:这个|那个)?(?:声音|音量|说话|嗓门|语音)")       # her own voice
_FOR_THE_USER = re.compile(r"把|将|帮|给我|替我|电脑|系统|调")
_THEN = re.compile(r"[，,。.!！?？~～…、;；:：—\-\r\n]+|然后|接着(?![播放])|顺便|并且")


def _part(c: str) -> Optional[ComputerOrder]:
    if _HERS.search(c):
        return None
    if c.endswith("吗") and not re.search(r"好吗$|行吗$|可以吗$", c):
        if not re.match(r"你?(?:能|可以)", c) or not re.search(r"把|将|帮|给我|替我|截个|一下", c):
            return None                             # 「能截图吗」 is a question
        c = c[:-1]
    for key, shape in _SHAPES:
        m = shape.fullmatch(c)
        if not m:
            continue
        if "你" in c and key in ("volume_up", "volume_down", "mute", "unmute") and not _FOR_THE_USER.search(c):
            return None                             # 「你静音吧」
        g = m.groupdict()
        n = 50 if g.get("half") else 100 if g.get("full") else 0 if g.get("none") else None
        if n is None and g.get("n"):
            n = 100 if g["n"] == "一百" else number(g["n"])
            if n is None:
                return None
        return ComputerOrder(key, None if n is None else min(100, n))
    return None


def read(text: str) -> Tuple[ComputerOrder, ...]:
    """The orders in the user's words, in their order; (): they are about something else."""
    c = without_names(simplified(text or "").strip().lower(), at_the_end=True)
    if not c or len(c) > 40 or re.search(r"[?？]\s*$", c) and not re.search(r"吗|能|可以|好不好|行不行", c):
        return ()
    found = []
    for part in _THEN.split(c):
        part = re.sub(r"\s+", "", part)
        o = _part(part) if part else None
        if o:
            found.append(o)
        elif part and not (FILLER.fullmatch(part) or REASON.fullmatch(part)):
            return ()
    return tuple(found) if len(found) <= 3 and len({o.key for o in found}) == len(found) else ()


_DONE = {"volume_set": "音量调到 {n}%", "volume_up": "音量调高了 {n}%", "volume_down": "音量调低了 {n}%", "mute": "电脑静音了", "unmute": "声音打开了",
         "media_next": "按了「下一首」", "media_prev": "按了「上一首」", "media_play_pause": "按了「播放／暂停」", "snip": "框一下要截的地方",
         "screenshot": "截好了，在「图片」的「屏幕截图」文件夹里"}


def tell(orders, step: int) -> str:
    """What she says once they are done. step: how far 「大一点」 goes."""
    return f"[confident] {'，'.join(_DONE[o.key].format(n=step if o.number is None else o.number) for o in orders)}喵~"
