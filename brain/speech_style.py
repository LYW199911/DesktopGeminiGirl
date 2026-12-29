"""Keeps her lines varied: which openers she used lately, what to avoid, and when to say nothing.

The prompt asks the model to vary itself; `drop_repeated_opener` makes sure of the most visible
part, since models copy a catchphrase to the front of nearly every line however they are asked.
"""
from __future__ import annotations

import random
import re
import time
from typing import Dict, List, Optional, Tuple

from lang import anyhow, original

RECENT_SECONDS = 30 * 60      # lines older than this no longer count as "just said"
OPENER_WINDOW = 4             # an opener may come back after this many other lines
USER_PREFIX = "主人: "

_EMOTION = re.compile(r"^\s*\[[a-zA-Z]+\]\s*")
# a short interjection and the punctuation that sets it off: "盯——", "哼~", "哇啊！", "喵呜，"
_OPENER = re.compile(r"^\s*([^\W\d_]{1,3})\s*([~～—\-…,，、。！!？?\s]+)")
_SILENT = re.compile(r"[\[【(（]\s*SILENT\s*[\]】)）]", re.IGNORECASE)
_MIN_REST = 8                 # never cut a line down to a fragment

# Ways into a line, so that two in a row do not have the same shape
ANGLES = (
    "直接说出画面里最具体的一个细节",
    "提一个具体的小问题",
    "打一个好笑的比方",
    "猜一猜接下来会发生什么",
    "说说你自己此刻的感受或小心思",
    "给一句有用的小建议或提醒",
    "真心夸一处做得好的地方",
    "接着你之前说过的话，讲讲有什么变化",
)


def is_failure(text: str) -> bool:
    """One of the engine's own lines about a call that went wrong, not something the model said."""
    return (text or "").startswith(anyhow("[relieved] 喵呜"))


def not_set_up(text: str) -> bool:
    """The same for a key or a project that is still missing."""
    return (text or "").startswith(anyhow("[curious] 喵？"))


def opener_of(text: str) -> str:
    """The interjection a line starts with ("盯——居然…" → "盯"), or ""."""
    m = _OPENER.match(_EMOTION.sub("", text or ""))
    if not m or not original() and m.group(1).isascii() and m.group(2).isspace():       # "The cat", "I am"
        return ""
    word = m.group(1)
    return word[0] if len(set(word)) == 1 else word     # 哼哼 = 哼, 哈哈哈 = 哈


def pet_lines(history: List[Dict], limit: int = 6, now: Optional[float] = None) -> List[str]:
    """Her latest lines in any window, oldest first, without the name in front."""
    now = time.time() if now is None else now
    out = []
    for h in reversed(history or []):
        text = str(h.get("text", ""))
        if text.startswith(USER_PREFIX) or h.get("who") or now - float(h.get("time", 0) or 0) > RECENT_SECONDS:
            continue
        out.append(text.split(": ", 1)[1] if ": " in text else text)
        if len(out) >= limit:
            break
    return out[::-1]


def _worn(keep: str, recent: List[str]) -> List[str]:
    """Words the user taught her (in `keep`) that are in both of her last two lines."""
    if len(recent) < 2:
        return []
    found = []
    for run in re.findall(r"[\u4e00-\u9fff]+|[A-Za-z]{2,}", keep):
        i = 0
        while i < len(run) - 1:
            n = next((n for n in range(min(8, len(run) - i), 1, -1)
                      if all(run[i:i + n] in t for t in recent[-2:])), 0)
            if n and run[i:i + n] not in found and run[i:i + n] not in ("主人", "本喵"):
                found.append(run[i:i + n])
            i += max(1, n)
    return found[:3]


def style_hint(recent: List[str], already_shown: Optional[List[str]] = None, custom: bool = False,
               angle: bool = True, rng=random, keep: str = "") -> str:
    """Prompt block: openers not to use now, what she just said in other windows, a way in.

    keep: what the user taught her to say; an opener in there may come back as often as she likes."""
    lines = []
    used = []
    for t in recent[-OPENER_WINDOW:]:
        o = opener_of(t)
        if o and o not in used and o not in keep:
            used.append(o)
    if used:
        lines.append("- 这次不要用这些字开头（最近刚用过）：" + "、".join(used)
                     + ("。人设里明确规定的开头除外。" if custom else "。换一种说法，也可以不用感叹词、直接说内容。"))
    worn = _worn(keep, recent)
    if worn:
        lines.append("- 你刚连着几句都说了" + "、".join(f"“{w}”" for w in worn) + "，这句先不要说，隔几句再用。")
    shown = " ".join(already_shown or [])
    other = [t for t in recent if t and t not in shown]
    if other:
        lines.append("- 你最近在别的窗口还说过下面这些，同一件事、同一个梗不要再说一遍：\n"
                     + "\n".join(f"  · {t[:60]}" for t in other[-4:]))
    if angle and recent and not custom:
        lines.append(f"- 这句可以试试：{rng.choice(ANGLES)}（不合适就换别的）。")
    return "【说话要有变化】\n" + "\n".join(lines) if lines else ""


def drop_repeated_opener(text: str, recent: List[str], keep: str = "") -> str:
    """Takes the interjection off the front if she opened one of her last lines with it."""
    m = _EMOTION.match(text or "")
    tag, body = (text[:m.end()], text[m.end():]) if m else ("", text or "")
    used = {opener_of(t) for t in recent[-OPENER_WINDOW:]}
    for _ in range(3):                                  # they come stacked: "盯——哼~才不是呢"
        if opener_of(body) not in used - {""} or opener_of(body) in keep:
            break
        rest = body[_OPENER.match(body).end():].lstrip()
        if len(re.sub(r"\[[^\]]*\]", "", rest).strip()) < _MIN_REST:
            break
        body = rest
    return tag + body


# ---------------------------------------------------------------------- saying nothing
SILENT_RULE = ("【可以不说话】\n如果画面和你之前说的相比没有新内容，或者只能把说过的事再说一遍，"
               "就不要硬说：只输出 [SILENT]（后面仍可附行动意图标签），不要写别的字。"
               "有新画面、新进展、有趣或需要提醒的事，就照常说。")
SPEAK_RULE = "【这次要说话】\n你已经安静了好一会儿。换一个没说过的话题，可以关心一下主人，或者聊聊你自己。"


def split_silent(text: str) -> Tuple[bool, str]:
    """(she chose to say nothing, text without the marker). A line with real words is still spoken."""
    if not _SILENT.search(text or ""):
        return False, text or ""
    rest = _SILENT.sub("", text).strip()
    words = re.sub(r"\[[^\]]*\]", "", rest)             # emotion and intent tags are not words
    if re.search(r"\w", words):
        return False, rest
    return True, _EMOTION.sub("", rest).strip()
