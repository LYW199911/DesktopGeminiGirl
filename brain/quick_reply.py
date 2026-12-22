"""Quick replies: short answers the model offers the user, shown as buttons under her line.

The model appends one tag to its reply, for example   [REPLIES: 才没有|展开说说|帮我看看]
"""
from __future__ import annotations

import re
from typing import List, Tuple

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


def strip_replies(text: str) -> str:
    return _CUT_OFF.sub("", _TAG.sub("", text or "")).strip()


def parse_replies(text: str) -> Tuple[str, List[str]]:
    """(text without the tag, up to MAX_REPLIES usable replies; fewer than two are not worth showing)."""
    out: List[str] = []
    for m in _TAG.finditer(text or ""):
        out = []
        for part in _SPLIT.split(m.group(1)):
            part = re.sub(r"\s+", " ", part).strip(_EDGE)
            if part and len(part) <= MAX_LEN and part not in out:
                out.append(part)
    return strip_replies(text), out[:MAX_REPLIES] if len(out) >= 2 else []
