"""The pets' names as speech recognition writes them, turned back into the names in the settings.

A recogniser does not know them: 小Gemi becomes 小鸡米 or 小jamy, 哈Gemi 海基米 or hi jammy, 小樱 小英. Those can be ordinary words
as well (小鸡米花, the 哈基米 of the videos), so they are only taken for a name where somebody is spoken to or asked about."""
import bisect
import re
from typing import Callable, List, Optional

from brain.pet_duo import NAME as SECOND
from brain.plain_orders import type_order

MAIN = "哈Gemi"

# The first character of every syllable in GB 2312, whose 3755 common characters are in the order of their sounds
_SYLLABLES = (
    "啊埃鞍肮凹芭白斑邦苞杯奔崩逼鞭标鳖彬兵玻哺擦猜餐苍操厕层插拆搀昌超车郴撑吃充抽初揣川疮吹春戳疵聪凑粗蹿摧村磋搭呆耽当刀德蹬堤颠碉跌丁"
    "丢东兜都端堆墩掇蛾恩而发藩坊菲芬丰佛否夫噶该干冈篙哥给根耕工钩辜刮乖棺光瑰辊锅哈骸酣夯壕呵嘿痕哼轰喉呼花槐欢荒灰荤豁击嘉歼僵蕉揭巾荆"
    "炯揪鞠捐撅均喀开刊康考坷肯坑空抠枯夸块宽匡亏坤括垃莱蓝琅捞勒雷棱厘俩联粮撩列琳玲溜龙楼芦驴峦掠抡萝妈埋瞒芒猫么玫门萌眯棉苗蔑民明谬摸"
    "谋拇拿氖南囊挠呢馁嫩能妮蔫娘鸟捏您柠牛脓奴女暖虐挪哦欧啪拍攀乓抛呸喷砰坯篇飘撇拼乒坡扑期掐牵枪橇切钦青琼秋趋圈缺裙然瓤饶惹壬扔日戎揉"
    "茹软蕊闰若撒腮三桑搔瑟森僧莎筛珊墒梢奢砷声师收蔬刷摔栓霜谁吮说斯松搜嗽酸虽孙蓑塌胎坍汤掏特藤梯天挑贴厅通偷凸湍推吞拖挖歪豌汪威瘟嗡挝"
    "巫昔瞎掀相萧楔薪星兄休墟轩靴勋压焉殃邀椰一茵英哟拥幽淤鸳曰耘匝栽咱赃遭责贼怎增扎摘瞻樟招遮珍蒸芝中舟珠抓拽专桩椎谆捉兹鬃邹租钻嘴尊昨")
_STARTS = [int.from_bytes(c.encode("gb2312"), "big") for c in _SYLLABLES]
_LAST = 0xD7F9


def _code(char: str) -> int:
    try:
        code = int.from_bytes(char.encode("gb2312"), "big")
    except UnicodeEncodeError:
        return 0
    return code if _STARTS[0] <= code <= _LAST else 0


def same_sound(char: str) -> str:
    """The common characters that sound like this one, whatever the tone; only itself if it is not a common one."""
    code = _code(char)
    if not code:
        return char
    i = bisect.bisect(_STARTS, code)
    end = _STARTS[i] if i < len(_STARTS) else _LAST + 1
    raw = (n.to_bytes(2, "big") for n in range(_STARTS[i - 1], end) if 0xA1 <= n & 0xFF <= 0xFE)
    return "".join(b.decode("gb2312") for b in raw)


# ---- what a name may have become
_GEMI = r"(?:[吉基鸡几机激极急集及即金今杰洁捷詹]\s*[米咪]|[吉基]\s*[密蜜]|ja\s*米|(?:j[aeiy]{0,2}m+(?:y|ie?|ey)|g[ei]m+(?:y|ie?)|gemini)(?![a-z]))"
_HA = r"(?<!哈)(?:[哈海嗨]|(?<![a-z])h[ai]|(?<!你)好(?=\s*[a-z]))(?!(?<=[^哈])\s*gemini)"       # 「嗨 Gemini」 is somebody else


class _Name:
    def __init__(self, name: str):
        self.name, plain = name, re.sub(r"\s+", "", name).lower()
        gemi = re.fullmatch(r"([\u4e00-\u9fff]?)gemi(?:ni)?", plain)
        self.odd = bool(gemi)           # no ordinary word is quite like it
        self.like: Optional[str] = None
        if gemi:
            first = _HA if gemi[1] == "哈" else f"[{same_sound(gemi[1])}]" if gemi[1] else r"(?<![a-z\u4e00-\u9fff])"
            self.like = rf"{first}\s*{_GEMI}"
        elif re.fullmatch(r"[\u4e00-\u9fff]{2,}", plain):
            self.like = "".join(f"[{same_sound(c)}]" for c in plain)


# ---- where it is a name
_FILL = (r"^[\s，,。.!！?？~～、]*(?:(?:嘿|喂|哎|诶|欸|嗯+|呃+|那个|hello|哈喽|你好|悄悄地?|偷偷地?|小声地?|跟|和|对|告诉|我?问问?|让|叫|请)[\s，,、]*){0,3}")
_CALLED = r"(?=\s*(?:[，,。.!！?？~～、:：你]|$))"
_SPOKEN_TO = (r"(?=\s*(?:[，,。.!！?？~～、:：]|$|[你您妳我帮给快来别早晚看听说讲想要停把陪]|不要|不许|能不能|可以|可不可以|会不会|在吗|在干|在不在|今天|明天|昨天|现在|刚才|告诉"
              r"|觉得|喜欢|过来|为什么|怎么了|去|打开|关|提醒|一起|安静|闭嘴|谢谢))")
_ASKED = r"(?:(?<=[问叫喊让找请])|(?<=告诉)|(?<=觉得))\s*"
_THING = r"(?!\s*(?:[花饭粒粥线糕粉酒油汤的]|这个|是什么|是啥|什么意思|视频|表情|音乐|梗|有关|相关|模型))"
# The words themselves matter here: what is to be written, looked up or explained stays as it was heard
_WORDS = re.compile(r"搜|查[一找个下]|翻译|输入|打字|是什么|是啥|什么意思|视频|梗")


def _names(cfg) -> List[_Name]:
    names = [str(cfg.get("pet_name", "") or "").strip() or MAIN]
    if cfg.get("second_pet_enabled", False):
        second = str(cfg.get("second_pet_name", "") or "").strip() or SECOND
        if second.lower() != names[0].lower():
            names.append(second)
    return [_Name(n) for n in names]


def corrector(cfg) -> Callable[[str], str]:
    """What puts the names in the settings back into a recognised text."""
    names = _names(cfg)
    known = {re.sub(r"\s+", "", n.name).lower(): n.name for n in names}
    names = [n for n in names if n.like]
    odd = [n for n in names if n.odd]

    def put(n: _Name, text: str, before: str, after: str) -> str:
        def one(m):
            heard = known.get(re.sub(r"\s+", "", m[2]).lower(), n.name)        # the other one's own name stays hers
            return m[1] + (m[2] if heard != n.name else n.name)
        return re.sub(f"({before})({n.like}){after}", one, text, flags=re.I)

    def correct(text: str) -> str:
        for n in names:                                     # at the beginning: she is called
            text = put(n, text, _FILL, _THING + _SPOKEN_TO if n.odd else _CALLED)
        if type_order(text) or _WORDS.search(text):
            return text
        for n in names:                                     # at the end
            text = put(n, text, r"[，,。.!！?？]\s*", r"(?=[\s。.!！?？~～]*$)")
        for n in odd:                                       # she is talked about
            text = put(n, text, _ASKED, _THING)
        if len(odd) > 1 and all(re.search(n.like + _THING, text, re.I) for n in odd):      # both of them: it is about the pets
            for n in odd:
                text = put(n, text, "", _THING)
        return text
    return correct
