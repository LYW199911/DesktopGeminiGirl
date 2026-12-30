"""Quick replies: short answers the model offers the user, shown as buttons under her line.

The model appends one tag to its reply, for example   [REPLIES: 才没有|展开说说|帮我看看]
"""
from __future__ import annotations

import re
from typing import List, Tuple

from lang import room

MAX_REPLIES = 3
MAX_LEN = 12
_TAG = re.compile(r"[\[【]\s*REPLIES\s*[:：]?\s*([^\]】]*)[\]】]", re.IGNORECASE)
_CUT_OFF = re.compile(r"[\[【]\s*REPLIES\b[^\]】]*$", re.IGNORECASE)      # the answer ended inside the tag
_SPLIT = re.compile(r"[|｜/]")
_EDGE = " \t\r\n\"'“”‘’「」『』<>《》·-—。，,、;；"

PROMPT = """【给主人的快捷回复】
说完后，在最末尾附一个标签，给出 3 句主人可以直接点的回话，用 | 隔开：
[REPLIES: 回话1|回话2|回话3]
- 站在主人的角度、用主人的口气说，是回应你刚说的这句话；不要带“喵”，不要替主人答应做什么事。
- 每句 2 到 8 个字，三句态度要不同，例如一句反驳或接梗，一句追问，一句顺着说或换话题。
- 要贴着刚才的内容，不要每次都是同一套；标签不算在字数限制里，也不要在正文里提到它。"""

# For a small model on this computer: asked by itself, after her line. Along with everything else it has to think of,
# it offered 「有什么推荐吗」「随便看看」 whatever she had said.
OWN_PROMPT = """下面是桌宠刚对主人说的话。替主人想 3 句可以直接点的回话。
- 这是主人回她的话，像朋友斗嘴发微信：嘴硬、反咬一口、自嘲、装傻、歪理都行，要让人想点。不要带“喵”，不要替主人答应做什么事。
- 抓住她那句里最好笑的那个词或比喻，顺着它往下编；换到别的话题也能用的就是不合格，比如“有什么推荐吗”“随便看看”“你懂什么”“休息一下吧”。
- 每句 2 到 10 个字，三句套路不同，最多一句是问句。
- 例子（学思路，别照抄）：
  “这报错是给程序装了劝退按钮吗” → [REPLIES: 被劝退的是我|按钮是你装的吧|我这叫极简风]
  “又充值，这个月喝西北风吧” → [REPLIES: 西北风零卡|这叫投资|你也得陪着喝]
  “都两点了，黑眼圈能当国宝了” → [REPLIES: 国宝不用上班|你不也没睡|那给我发竹子]
只输出一行：[REPLIES: 回话1|回话2|回话3]"""


def strip_replies(text: str) -> str:
    return _CUT_OFF.sub("", _TAG.sub("", text or "")).strip()


def parse_replies(text: str) -> Tuple[str, List[str]]:
    """(text without the tag, up to MAX_REPLIES usable replies; fewer than two are not worth showing)."""
    out: List[str] = []
    for m in _TAG.finditer(text or ""):
        out = []
        for part in _SPLIT.split(m.group(1)):
            part = re.sub(r"\s+", " ", part).strip(_EDGE)
            if part and len(part) <= room(MAX_LEN) and part not in out:
                out.append(part)
    return strip_replies(text), out[:MAX_REPLIES] if len(out) >= 2 else []
