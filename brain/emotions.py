"""The emotion at the start of every line, e.g. "[shy] 才没有呢": the model picks it, the pet shows it."""
import re
from typing import Tuple

DEFAULT = "confident"           # no tag, or one nobody knows

# name -> when the model should use it
EMOTIONS = {
    "happy": "开心、被夸、撒娇、替主人高兴、元气满满",
    "confident": "得意、傲娇嘴硬、毒舌调侃",
    "curious": "疑惑、好奇、琢磨不透、抓现行摸鱼",
    "shocked": "震惊、离谱翻车、炸毛",
    "helpless": "无语、叹气、扶额、拿主人没办法",
    "shy": "害羞、被肉麻话弄得不好意思",
    "angry": "气鼓鼓、抗议、吃醋（可爱地生气，不是真骂人）",
    "sad": "难过、委屈、心疼主人",
}
_ALIASES = {
    "relieved": "helpless",     # what [helpless] was called; custom prompts and error lines still use it
    "surprised": "shocked", "smug": "confident", "proud": "confident", "excited": "happy", "embarrassed": "shy",
    "speechless": "helpless", "annoyed": "angry", "worried": "sad", "crying": "sad", "thinking": "curious",
    "开心": "happy", "高兴": "happy", "得意": "confident", "自信": "confident", "好奇": "curious", "疑惑": "curious",
    "震惊": "shocked", "惊讶": "shocked", "无奈": "helpless", "无语": "helpless", "害羞": "shy",
    "生气": "angry", "难过": "sad", "委屈": "sad",
}
_TAG = re.compile(r"^\s*[\[【]\s*([A-Za-z]{2,16}|[\u4e00-\u9fff]{1,4})\s*[\]】]\s*")

TAGS = "/".join(f"[{name}]" for name in EMOTIONS)
RULES = "\n".join(f"- [{name}]：{when}；" for name, when in EMOTIONS.items())


def known(name: str) -> str:
    """One of EMOTIONS, whatever the model called it."""
    name = (name or "").strip().lower()
    return name if name in EMOTIONS else _ALIASES.get(name, DEFAULT)


def split_emotion(text: str) -> Tuple[str, str]:
    """(emotion, the line without its tag)"""
    m = _TAG.match(text or "")
    if not m or not (m.group(1).isascii() or m.group(1) in _ALIASES):
        return DEFAULT, text or ""
    return known(m.group(1)), text[m.end():].strip()
