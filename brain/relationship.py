"""What she is to the user, and what she calls them.

Everywhere in the code, the prompts and her stored memories the user is called 「主人」. That word is
only a stand-in: just before a prompt is sent, a local line is said or a log line is written, it is
replaced by what the user chose in the settings (人设 → 你们的关系). With the defaults nothing is replaced.

    say()        a line of her own, spoken to the user            主人，喝水啦 → 小明，喝水啦 / 喝水啦
    reword()     a finished prompt; words of others stay as they are
    about()      a sentence about the user, for the log           主人同意了 → 小明同意了 / 对方同意了
    canonical()  what the model noted about the user, back to 「主人」 before it is stored
"""
from __future__ import annotations

import re
from typing import Callable, Dict, Iterable, NamedTuple, Optional

from lang import info, original, room, tr

DEFAULT = "主人"
MAX_ADDRESS = 12
MAX_CUSTOM = 200


class Kind(NamedTuple):
    title: str          # in the settings
    address: str        # what she calls them, unless they chose something else
    prompt: str         # how she behaves


KINDS: Dict[str, Kind] = {
    "master": Kind("主人与猫娘", DEFAULT, ""),
    "friend": Kind("朋友", "你", "你们是平起平坐的好朋友。随意聊天、互相吐槽、一起起哄，也真心为对方着想；不要用仆从的口气，也不把对方当主人。"),
    "family": Kind("家人", "你", "你们像住在一起的一家人。亲近、放松，会唠叨对方吃饭睡觉，也会撒娇耍赖；关心是自然的，不客套，不把对方当主人。"),
    "lover": Kind("恋人", "亲爱的", "你们是恋人。亲昵、会撒娇、偶尔吃点小醋，惦记对方累不累、有没有好好休息；最多说到牵手、抱抱、想你这种程度。"),
    "custom": Kind("自定义", "你", ""),
}
LIMIT = "不管是什么关系，说的话都要老少皆宜：可以亲近，绝不涉及性或露骨的内容。"
_PRONOUNS = ("你", "您")
_WORD = "主人(?![公翁])"               # 主人公 is the hero of a story
_Get = Callable[..., object]


def _config() -> _Get:
    from config_manager import ConfigManager
    return ConfigManager().get


def kind(get: Optional[_Get] = None) -> str:
    k = str((get or _config())("relationship", "master") or "master")
    return k if k in KINDS else "master"


def clean_address(text) -> str:
    """One short word: it goes into the middle of sentences and prompts."""
    text = re.sub(r"[\[\]【】{}<>「」『』“”\"'|@#:：，,。.!！?？;；/\\]+", "", str(text or "")).strip()
    return re.sub(r"(?<![A-Za-z])\s+|\s+(?![A-Za-z])", "", re.sub(r"\s+", " ", text))[:room(MAX_ADDRESS)]    # "my lady" keeps its space


def address(get: Optional[_Get] = None) -> str:
    """What she calls the user."""
    get = get or _config()
    return clean_address(get("user_address", "")) or KINDS[kind(get)].address


def noun(get: Optional[_Get] = None) -> str:
    """The user in a sentence about them: 「你」 would mean her there."""
    a = address(get)
    return "对方" if a in _PRONOUNS or a.endswith("的") else a


def is_default(get: Optional[_Get] = None) -> bool:
    get = get or _config()
    return kind(get) == "master" and address(get) == DEFAULT


def _put(text: str, a: str) -> str:
    return re.sub(_WORD + "(的?)", lambda m: a if a.endswith("的") else a + m.group(1), text)


def _speak(text: str, a: str) -> str:
    """A line said to the user, with 「主人」 replaced by `a`."""
    if a in _PRONOUNS:                                      # nobody is called over with "you"
        text = re.sub(r"主人(?=[你您])", "", text)
        text = re.sub(r"(^|[，,。！!？?~～、…\s])主人[，,]\s*", r"\1", text)
        text = re.sub(r"[，,]\s*主人(?=[。！!？?~～…\s]|喵|$)", "", text)
    return _put(text, a)


def say(text: str, get: Optional[_Get] = None) -> str:
    """One of her own lines, as she says it to this user."""
    if not original():
        return _say_translated(tr(text or ""), get or _config())
    a = address(get)
    return text if a == DEFAULT or DEFAULT not in (text or "") else _speak(text, a)


def _say_translated(text: str, get: _Get) -> str:
    """The same for a line in another language, where a translation has the word of `lang` for 「主人」."""
    usual = info().master
    word = clean_address(get("user_address", "")) or {"master": usual, "lover": info().darling}.get(kind(get), "")
    if word == usual or usual not in text:
        return text
    if word:
        return text.replace(usual, word)
    if usual.isascii():                                     # ", Master" is left out, and the letter after it stays a capital
        text = re.sub(rf"\b{usual}'s\b", "your", re.sub(rf"\s*,\s*{usual}\b(?!')", "", text))
        text = re.sub(rf"\b{usual},\s*(\w)", lambda m: m[1].upper(), text)
        return re.sub(rf"\b{usual}\b", "you", text)
    return re.sub(f"{usual}[、，]?(?!の|が|を|に|は|も|と)", "", text).replace(usual, "キミ")


def about(text: str, get: Optional[_Get] = None) -> str:
    """A sentence about the user (the log); what stands in quotes was said or named by someone else."""
    if DEFAULT not in (text or ""):
        return text
    n = noun(get)
    return text if n == DEFAULT else re.sub(r'「[^」]*」|"[^"]*"|' + _WORD, lambda m: n if m.group(0) == DEFAULT else m.group(0), text)


def _spoken(pet_name: str) -> "re.Pattern":
    """The places of a prompt where she herself speaks: samples in quotes, lines with an emotion or her name in front."""
    return re.compile(r"'[^'\n]*'|(?m:^\[[a-z]+\] [^\n]*)|你刚刚说的是：“[^”\n]*”|" + re.escape(pet_name or "哈Gemi") + r": [^\n]*")


def reword(prompt: str, get: Optional[_Get] = None, keep: Iterable[str] = ()) -> str:
    """A finished prompt with 「主人」 replaced. keep: words that are not ours (window titles, what the
    user said, file names, code); they stay exactly as they are."""
    get = get or _config()
    if is_default(get) or DEFAULT not in (prompt or ""):
        return prompt
    a, n = address(get), noun(get)
    kept = sorted({k for k in keep if k and DEFAULT in k and k != DEFAULT}, key=len, reverse=True)
    speech = _spoken(str(get("pet_name", "") or ""))

    def ours(part: str) -> str:
        if a != n:
            part = speech.sub(lambda m: _speak(m.group(0), a), part)
        return _put(part, n)
    if not kept:
        return ours(prompt)
    pieces = re.split("(" + "|".join(re.escape(k) for k in kept) + ")", prompt)
    return "".join(p if i % 2 else ours(p) for i, p in enumerate(pieces))


def prompt(get: Optional[_Get] = None, custom_persona: bool = False) -> str:
    """For the system prompt, or "" with the defaults.
    custom_persona: the user wrote her whole character, so only the form of address is added."""
    get = get or _config()
    if is_default(get):
        return ""
    k, a, n = kind(get), address(get), noun(get)
    lines = []
    if not custom_persona:
        what = str(get("relationship_custom", "") or "").strip()[:MAX_CUSTOM] if k == "custom" else KINDS[k].prompt
        if what:
            lines += [what, LIMIT]
    if a in _PRONOUNS:
        lines.append(f"下面说的「{n}」就是坐在电脑前的这个人。跟{n}说话时直接说「{a}」，不要叫「主人」，也不要叫「{n}」。")
    elif a != DEFAULT:
        who = "" if n == a else f"下面说的「{n}」就是坐在电脑前的这个人。"
        lines.append(f"{who}你叫{n}「{a}」，不要叫「主人」；不用每句都叫，自然就好。")
    return f"【你和{n}的关系】\n" + "\n".join(lines) if lines else ""


def canonical(note: str, get: Optional[_Get] = None) -> str:
    """A note of the model about the user as it is stored, so that it fits whatever she calls them later."""
    n = noun(get)
    if n == DEFAULT or not note:
        return note
    if n == "对方" or len(n) < 2:                             # an everyday word: only as the subject in front
        return DEFAULT + note[len(n):] if note.startswith(n) else note
    return note.replace(n, DEFAULT)
