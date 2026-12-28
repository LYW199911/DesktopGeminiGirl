"""Orders about herself: be quiet, talk less, sleep, a focus session, 陪看, and the way back. Understood here by their
wording, so they are done at once instead of only being promised by the AI.

Strict on purpose, like brain/timers.py: every part of the sentence has to be such an order (or a word like 「好了」, or
the reason: 「我在开会」). 「他让我别说话」 is talk and goes to the AI. ui/self_orders.py carries them out.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

from perception.simplified import simplified

from .timers import number

QUIET, SPEAK, LESS, MORE, SLEEP, WAKE = "quiet", "speak", "less", "more", "sleep", "wake"
FOCUS, FOCUS_END, WATCH, WATCH_END = "focus", "focus end", "watch", "watch end"


class SelfOrder(NamedTuple):
    kind: str
    minutes: int = 0                # how long, 0: not said
    until_told: bool = False        # quiet for good


_N = r"(?:\d{1,3}|[一二两三四五六七八九十]{1,3})"
_LONG = rf"(?:{_N}个半(?:小时|钟头)|(?:{_N}|半)个?(?:小时|钟头)半?(?:零?{_N}分钟?)?|{_N}分钟?|[一三]刻钟)"
_WHILE = r"(?:一?会儿?|一小会儿?|一下下?|一阵子?|片刻)"
_GOOD = r"(?:一直|以后|从现在开始|今天|今晚|今天晚上)"
_TO_HER = r"(?:你们(?:俩|两个|两只)?|你|请|麻烦|拜托|能不能|可不可以|能|可以|给我|帮我|先|那|就|快点?|赶紧|现在|喂|嘿|嘘|乖乖|乖|都|也|再|暂时|稍微|好好)*"
_ME = r"(?:你|请|我们?|咱们?|要|想|准备|打算|来|陪我|陪着我|帮我|给我|能不能|可不可以|能|可以|一起|先|那|就|现在|再)*"
_END = r"(?:吧|啦|啊|呀|哦|喔|嘛|呗|喵|好吗|好不好|行吗|行不行|可以吗|谢谢你?|拜托)*"

_HUSH = (r"(?:(?:保持)?安静(?:一?点儿?|些|下来)?|清静点?|静一静|消停点?|[闭住]嘴|闭麦|收声|不说话"
         r"|(?:别|不要|不许|不准|不用|停止)再?(?:说话|讲话|出声|吭声|插嘴|唠叨|叨叨|啰嗦|吵我?|打扰我?|烦我)"
         r"|(?:别|不要|不许|不准)再?[说讲叫](?:了|话了)|让我(?:安静|清静|静静))")
_MODES = r"(?:模式|时间|计时)?"
_WORK = r"(?:工作|学习|写代码|干活|看书|写作业)?"
_SEE = r"(?:一?会儿?|一下|个|这个|这场|这集)?(?:视频|电影|直播|剧|番剧?|动漫|动画片?|比赛|球赛?|纪录片)"

_SHAPES = tuple((kind, re.compile(shape + _END)) for kind, shape in (
    (QUIET, rf"{_TO_HER}(?P<good>{_GOOD})?(?P<before>{_LONG}|{_WHILE})?(?:之内|以内|内|里)?{_TO_HER}{_HUSH}了?"
            rf"(?:先|都)?(?P<long>{_LONG}|{_WHILE})?(?:{_HUSH}(?P<long2>{_LONG}|{_WHILE})?)?了?"),
    (SPEAK, r"(?:你们?俩?|现在|好了|那)*(?:(?:可以|能|继续|接着|恢复)(?:再|开始|继续|出来)?(?:说话|讲话|出声|开口|吐槽)|(?:不用|别)再?安静"
            r"|(?:解除|结束|取消)安静|出来说话|说话)了?"),
    (LESS, rf"{_TO_HER}(?:以后|平时)?(?:都|就|也|你)*(?:少[说讲](?:一?点儿?|几句|两句|些)?话?|话少一?[点些]"
           r"|(?:别|不要)(?:那么|这么|总是?|老是?|一直)(?:多话|话多|话痨|爱说话|说话))了?"),
    (MORE, rf"{_TO_HER}(?:以后|平时)?(?:都|就|也|你)*(?:多[说讲](?:一?点儿?|几句|两句|些)?话|话多一?[点些]|不用少说话?)了?"),
    (MORE, rf"{_TO_HER}(?:以后|平时)(?:都|就|也|你)*多[说讲](?:一?点儿?|几句|两句|些)"),
    (SLEEP, rf"{_TO_HER}(?:早点)?(?:去睡(?:觉|{_WHILE}|{_LONG})?|睡觉去|(?:进入|开启|打开)?(?:睡眠|休眠)模式|(?:进入|开始)(?:睡眠|休眠))"),
    # 「去睡觉了」 may be the user who goes; with 你 it is for her
    (SLEEP, rf"(?=.*你){_TO_HER}(?:早点)?(?:去睡觉?了|睡觉?(?:去|{_WHILE}|{_LONG})?(?=吧|好))"),
    (SLEEP, r"你(?:现在)?可以(?:去)?睡觉?了"),
    (WAKE, r"(?:你|快点?|赶紧|该|可以|能)*(?:醒醒|醒一醒|醒来|起床|起来|(?:别|不要)再?睡|睡醒|(?:退出|结束|关闭)(?:睡眠|休眠)(?:模式)?)了?"),
    (FOCUS, rf"{_ME}(?:开始|开启|打开|进入|启动|来一?个|来一?轮|开一?个|开一?轮|来){_ME}(?:专注|番茄钟){_MODES}{_WORK}(?P<long>{_LONG})?"),
    (FOCUS, rf"{_ME}(?:专注|番茄钟){_MODES}{_WORK}(?P<long>{_LONG})"),
    (FOCUS, rf"{_ME}(?:开始|来一?个?|开一?个?)?(?P<long>{_LONG})的?(?:专注|番茄钟)(?:模式)?"),
    (FOCUS, rf"(?:专注模式|番茄钟|{_ME}专注(?:一下|{_WHILE}))"),
    (FOCUS_END, r"(?:你|帮我|给我|把|先|我|可以|那|就)*(?:(?:结束|停止|停掉|停下|取消|退出|关掉|关闭)(?:专注|番茄钟)(?:模式|计时)?|(?:专注|番茄钟)(?:模式|计时)?(?:结束|停止|取消|关掉|停)"
                r"|(?:不|不用|不想|别)再?专注)了?"),
    (WATCH, rf"{_ME}(?:开始|开启|打开|进入|启动)?{_ME}陪看(?:模式|{_WHILE})?"),
    (WATCH, rf"(?=.*陪我){_ME}(?:一起|一块)?看{_SEE}"),
    (WATCH_END, r"(?:你|帮我|先|可以|那|就)*(?:(?:结束|停止|停掉|取消|退出|关掉|关闭)陪看(?:模式)?|陪看(?:模式)?(?:结束|停止|关掉)|(?:不|不用|别)再?陪看|不用陪我看)了?"),
))
_FILLER = re.compile(r"(?:好了?|好的|行了?|乖|嘘|喂|嘿|嗯+|呃+|那个|拜托|求你|听话|够了|谢谢你?|晚安|[太好]吵了?|吵死了?|好吗|行吗|好不好)" + _END)
_REASON = re.compile(r"我(?:们)?(?:现在|正|先|还)?(?:在|要|得|想|有点|准备)(?!.*(?:[说讲喊叫让告骂]|怎么|什么|吗)).{1,12}")
# What speech recognition makes of 专注 and 陪看
_MISHEARD = ((re.compile(r"(?:专[住著驻]|转[注住]|砖注)(?=模式|计时|\d|[一二两三四五六七八九十半])"), "专注"), (re.compile(r"[培赔配](?=看模式|看$)"), "陪"))


def _minutes(text: Optional[str]) -> int:
    """「半小时」 → 30; 0 for 「一会儿」."""
    t = text or ""
    if not re.fullmatch(_LONG, t):
        return 0
    if t.endswith("刻钟"):
        return 45 if t[0] == "三" else 15
    hours, _, rest = re.sub("钟头", "小时", t).partition("小时") if re.search("小时|钟头", t) else ("", "", t)
    total = 0.0
    if hours:
        half = hours.endswith("个半")
        n = hours.removesuffix("个半").removesuffix("个")
        total = 30 if n == "半" else (number(n) or 0) * 60
        total += 30 * (half + rest.startswith("半"))
    m = re.search(rf"({_N})分", rest)
    return int(total + (number(m[1]) or 0 if m else 0))


def _part(c: str) -> Optional[SelfOrder]:
    if c.endswith("吗") and not re.search(r"能|可以|可不可以|好吗$|行吗$", c):
        return None                                 # 「你去睡觉吗」
    asks = bool(re.search(r"(?:能|可以).*[^好行以]吗$", c))
    if asks:
        c = c[:-1]
    for kind, shape in _SHAPES:
        m = shape.fullmatch(c)
        if m and not (asks and kind == SPEAK):      # 「你能说话吗」
            g = m.groupdict()
            return SelfOrder(kind, max(_minutes(g.get(k)) for k in ("before", "long", "long2")), bool(g.get("good")))
    return None


def read(text: str, name: str = "") -> Optional[SelfOrder]:
    """The order in the user's words; None: they are about something else. name: hers, which may stand before it."""
    c = simplified(text or "").strip().lower()
    if not c or len(c) > 40:
        return None
    for wrong, right in _MISHEARD:
        c = wrong.sub(right, c)
    called = r"哈\s*(?:gemini|gemi|jemi|吉米|杰米|基米)" + (f"|{re.escape(name.strip().lower())}" if name.strip() else "")
    c = re.sub(rf"^\W*(?:{called})|(?:{called})\W*$", "，", c)
    found, others = [], False
    for part in re.split(r"[，,。.!！?？~～…、;；:：—\-\r\n]+", c):
        part = re.sub(r"\s+", "", part)
        if not part:
            continue
        o = _part(part)
        if o:
            found.append(o)
        elif not (_FILLER.fullmatch(part) or _REASON.fullmatch(part)):
            return None
        elif _REASON.fullmatch(part):
            others = True
    kinds = {o.kind for o in found}
    for less, more in ((QUIET, FOCUS), (WAKE, FOCUS), (WAKE, WATCH), (WAKE, SPEAK)):     # the second does the first as well
        if kinds == {less, more}:
            found, kinds = [o for o in found if o.kind == more], {more}
    if len(kinds) != 1 or others and kinds & {SPEAK, WAKE, MORE}:
        return None
    return SelfOrder(found[0].kind, max(o.minutes for o in found), any(o.until_told for o in found))
