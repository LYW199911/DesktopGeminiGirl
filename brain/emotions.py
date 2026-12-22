"""The emotion at the start of every line, e.g. "[shy] 才没有呢": the model picks it, the pet shows it."""
import re
from typing import Tuple

DEFAULT = "confident"           # no tag, or one nobody knows

# name -> when the model should use it
EMOTIONS = {
    "happy": "开心、替主人高兴、元气满满",
    "love": "喜欢、想贴贴、感谢主人、撒娇",
    "excited": "兴奋得两眼放光：抽到稀有角色、终于通关、中大奖、超级期待",
    "touched": "感动、被主人的好意或剧情打动",
    "confident": "得意、傲娇嘴硬、毒舌调侃",
    "smirk": "坏笑、抓到主人摸鱼、想捉弄人",
    "curious": "疑惑、好奇、琢磨不透",
    "idea": "灵光一闪、想到好办法或好点子",
    "shocked": "震惊、离谱翻车、炸毛",
    "helpless": "无语、叹气、扶额、拿主人没办法",
    "disgusted": "嫌弃、看不下去的烂代码和下饭操作",
    "shy": "害羞、被肉麻话弄得不好意思",
    "angry": "气鼓鼓、抗议、吃醋（可爱地生气，不是真骂人）",
    "sad": "难过、委屈、心疼主人",
    "sleepy": "犯困、打哈欠、深夜陪着主人熬",
    "guilty": "心虚：说错话、认错东西、被主人抓包",
    "hungry": "嘴馋、看到好吃的流口水",
    "dizzy": "晕头转向：满屏报错、信息太多、画面转得太快",
}
_ALIASES = {
    "relieved": "helpless",     # what [helpless] was called; custom prompts and error lines still use it
    "surprised": "shocked", "smug": "confident", "proud": "confident", "moved": "touched", "disgust": "disgusted",
    "mischievous": "smirk", "teasing": "smirk", "embarrassed": "shy",
    "speechless": "helpless", "annoyed": "angry", "worried": "sad", "crying": "sad", "thinking": "curious",
    "loving": "love", "affectionate": "love", "tired": "sleepy", "drowsy": "sleepy", "inspired": "idea", "eureka": "idea",
    "sorry": "guilty", "apologetic": "guilty", "nervous": "guilty", "craving": "hungry",
    "drooling": "hungry", "confused": "dizzy", "overwhelmed": "dizzy",
    "开心": "happy", "高兴": "happy", "得意": "confident", "自信": "confident", "好奇": "curious", "疑惑": "curious",
    "震惊": "shocked", "惊讶": "shocked", "无奈": "helpless", "无语": "helpless", "害羞": "shy",
    "喜欢": "love", "兴奋": "excited", "激动": "excited", "感动": "touched", "坏笑": "smirk", "嫌弃": "disgusted",
    "犯困": "sleepy", "困": "sleepy", "灵光一闪": "idea",
    "心虚": "guilty", "嘴馋": "hungry", "馋": "hungry", "头晕": "dizzy", "晕": "dizzy",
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
