"""Her languages. The Chinese sentence itself is the key: tr("保存") gives "Save" in English, and the Chinese where a translation is missing.

A new language: a file like en.py (KEY = TEXT), an entry in LANGUAGES and a line in _words(). `python tools/translations.py`
lists what is not translated yet. What is saved in config.json / memory.json, or compared in the code, stays as it is:
only what is shown goes through tr().
"""
from __future__ import annotations

import re
import string
from typing import Dict, Iterable, List, NamedTuple, Tuple

ORIGINAL = "zh"


class Language(NamedTuple):
    name: str                   # as its own speakers write it
    prompt: str                 # what the AI is told to speak, in Chinese and in English
    english: str
    voice: str                  # Edge-TTS
    pet_name: str
    asr: str                    # for the recognition on this computer, and the saved value
    tencent: str                # Tencent's engine
    live: str                   # languageCode of the Gemini Live API
    room: float                 # how much longer than Chinese the same sentence gets, in characters
    master: str                 # 「主人」, and 「亲爱的」, when she calls the user
    darling: str
    catchphrases: Dict[str, str]        # persona_style -> what she likes to say


LANGUAGES: Dict[str, Language] = {
    "zh": Language("中文", "中文", "Chinese", "zh-CN-XiaoyiNeural", "哈Gemi", "zh", "16k_zh", "zh-Hans", 1.0, "主人", "亲爱的", {
        "元气毒舌 (默认)": "喵~, 喵？！, 哼~, 盯——",
        "傲娇大小姐": "哼~, 笨蛋！, 才没有在关心你呢, 盯——",
        "软萌治愈猫娘": "喵呜~, 主人最棒啦, 蹭蹭~, 喵~",
        "高冷毒舌监工": "呵。, 愚蠢。, 还不去干活？, 盯——"}),
    "en": Language("English", "英语", "English", "en-US-AnaNeural", "HaGemi", "en", "16k_en", "en-US", 2.6, "Master", "darling", {
        "元气毒舌 (默认)": "meow~, mya?!, hmph~, staaare",
        "傲娇大小姐": "hmph~, dummy!, it's not like I care, staaare",
        "软萌治愈猫娘": "mew~, you're the best, *nuzzles*, meow~",
        "高冷毒舌监工": "Hah., Foolish., Back to work., staaare"}),
    "ja": Language("日本語", "日语", "Japanese", "ja-JP-NanamiNeural", "ハジェミ", "ja", "16k_ja", "ja-JP", 1.6, "ご主人", "ダーリン", {
        "元气毒舌 (默认)": "にゃ～, にゃっ？！, ふんっ, じーっ",
        "傲娇大小姐": "ふんっ, バカっ！, べ、別に心配してないし, じーっ",
        "软萌治愈猫娘": "にゃ～ん, ご主人すごいにゃ, すりすり～, にゃ～",
        "高冷毒舌监工": "ふっ。, 愚かね。, 仕事は？, じーっ"}),
}


def _words(code: str) -> Dict[str, str]:
    """Imported when first needed. (Written out, so that PyInstaller finds them.)"""
    if code == "en":
        from .en import TEXT
    elif code == "ja":
        from .ja import TEXT
    else:
        TEXT = {}
    return TEXT


def current() -> str:
    from config_manager import ConfigManager
    code = ConfigManager().get("language", ORIGINAL)
    return code if code in LANGUAGES else ORIGINAL


def info(code: str = "") -> Language:
    return LANGUAGES[code or current()]


def original() -> bool:
    return current() == ORIGINAL


class _Format(string.Formatter):
    """str.format, and {n:voice|voices} for one and for more."""

    def format_field(self, value, spec):
        if "|" in spec:
            one, more = spec.split("|", 1)
            return one if value in (1, "1") else more
        return super().format_field(value, spec)


_format = _Format()


def tr(text: str, /, **values) -> str:
    """`text`, written in Chinese in the code, in the language in use; {name} takes its value from `values`.
    What has no translation (or is translated already) comes back as it is."""
    out = _words(current()).get(text, text)
    return _format.vformat(out, (), values) if values else out


def later(text: str) -> str:
    """Only marks `text` for tools/translations.py: tr() gets it out of a variable, where it is shown."""
    return text


def anyhow(text: str) -> Tuple[str, ...]:
    """`text` in every language: to recognise something she said or showed, whatever the language was then."""
    return tuple(dict.fromkeys([text, *(_words(code).get(text, text) for code in LANGUAGES)]))


def room(chars: int) -> int:
    """A limit made for Chinese characters, for the language in use."""
    return round(chars * info().room)


def fonts(*families: str) -> List[str]:
    """In front of the usual ones, what draws kanji the Japanese way (直, 骨, 今 look different in a Chinese font)."""
    return [*(("Yu Gothic UI", "Meiryo", "Hiragino Sans") if current() == "ja" else ()), *families]


def styled(qss: str) -> str:
    """fonts() for a style sheet."""
    ours = "".join(f"'{f}', " for f in fonts())
    return re.sub(r"(font-family:\s*)", lambda m: m[1] + ours, qss) if ours else qss


def joined(parts: Iterable[str]) -> str:
    """A list inside a sentence."""
    return ("、" if current() in ("zh", "ja") else ", ").join(parts)


def sentences(*parts: str) -> str:
    """One after the other: English wants a space between two."""
    return ("" if current() in ("zh", "ja") else " ").join(p for p in parts if p)


# ---- what goes with the language, until the user has chosen something else

def _defaults(code: str, style: str) -> Dict[str, object]:
    lang = info(code)
    return {"tts_voice": lang.voice, "pet_name": lang.pet_name,
            "second_pet_name": _words(code).get("小Gemi", "小Gemi"), "asr_language": lang.asr,
            "catchphrases": [c.strip() for c in lang.catchphrases.get(style, next(iter(lang.catchphrases.values()))).split(",")]}


def follow(values: Dict[str, object], old: str, new: str) -> Dict[str, object]:
    """What to change in `values` (settings) when the language goes from `old` to `new`: only what still is as `old` has it."""
    style = str(values.get("persona_style", ""))
    before, after = _defaults(old, style), _defaults(new, style)
    return {k: v for k, v in after.items() if values.get(k) == before[k] and v != before[k]}


def of_system() -> str:
    """The language of the system's own windows; English where she does not speak it."""
    from PyQt6.QtCore import QLocale
    for name in QLocale.system().uiLanguages():
        code = name.replace("_", "-").split("-")[0].lower()
        if code in LANGUAGES:
            return code
    return "en"


def first_start(config_mgr) -> None:
    """Without any settings yet: as the system. Whoever had her before keeps Chinese."""
    import os
    import config_manager
    if os.path.exists(config_manager.CONFIG_FILE):
        return
    new = of_system()
    if new != ORIGINAL:
        config_mgr.config.update(follow(config_mgr.config, ORIGINAL, new), language=new)
