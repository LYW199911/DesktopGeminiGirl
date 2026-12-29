"""AI intent: lets the model decide where she looks, where she goes and what she does.

The model appends one optional tag to its reply, for example
    [INTENT: look=620,410; go=near; do=sit]
look  - a point on the screenshot (0-1000 on each axis) she turns her eyes and head to
go    - where to walk/fly to (see SPOTS)
do    - an action to play once there (see ACTIONS)
The program decides how: walking, legs, turning, safety limits and the user's switches.
"""
from __future__ import annotations

import re
import time
from typing import Optional

from lang import room
from .emotions import TAGS

SPOTS = {
    "stay": "原地不动",
    "near": "走到 look 指的那个位置旁边（必须同时给 look）",
    "window": "坐到前台窗口的上沿或下沿",
    "floor": "回到屏幕底部地面",
    "left": "去屏幕最左边",
    "right": "去屏幕最右边",
    "closer": "靠近主人的鼠标",
    "away": "躲远一点（闹别扭、不想理人）",
}
ACTIONS = {
    "none": "不做额外动作",
    "sit": "坐下来（窗口边或地上）",
    "peek": "躲到屏幕边缘探头偷看",
    "push": "调皮地推一下前台窗口",
    "happy": "开心地蹦跳",
    "shocked": "吓一跳",
    "think": "托腮思考",
    "wave": "挥手打招呼或道别",
    "hips": "双手叉腰，得意或数落主人",
    "heart": "比心，表达喜欢或鼓励",
    "shy": "双手捂脸害羞（被夸、说了肉麻话）",
    "point": "伸手指向 look 的位置（最好同时给 look）",
    "rps": "和主人玩石头剪刀布",
    "poke": "伸手指戳戳主人，求关注",
    "hide": "捂住眼睛又偷看（害怕、不敢看）",
    "rub": "揉眼睛犯困",
    "sneeze": "打喷嚏",
    "cry": "哭（委屈、感动、输惨了）",
    "sign": "举牌子，可加 text=牌子上的字（最多6个字）",
    "flag": "挥小旗加油",
    "game": "站着打手柄游戏",
    "read": "捧着书看",
    "inspect": "拿放大镜仔细检查（找 bug、看细节）",
    "popcorn": "吃爆米花看戏、看视频",
    "fish": "吃小鱼干",
    "tea": "喝热可可休息",
    "work": "坐在地上抱着笔记本电脑敲键盘，陪主人一起工作",
    "hug": "抱膝坐在地上，委屈、寂寞或安静陪着",
}

_TAG = re.compile(r"\[\s*INTENT\s*[:：]?\s*([^\]]*)\]", re.IGNORECASE)
_LOOK = re.compile(r"look\s*[=:：]\s*(\d{1,4})\s*[,，\s]\s*(\d{1,4})", re.IGNORECASE)
_KEY = re.compile(r"(go|do)\s*[=:：]\s*([a-zA-Z_]+)", re.IGNORECASE)
_TEXT = re.compile(r"text\s*[=:：]\s*[\"“']?([^;；\]\"”']+)", re.IGNORECASE)
_EMOTION = re.compile(r"^\s*\[([a-zA-Z]+)\]\s*")


def strip_intent(text: str) -> str:
    return _TAG.sub("", text or "").strip()


def parse_intent(text: str) -> tuple[str, Optional[dict]]:
    """Removes every [INTENT ...] tag; returns (clean text, intent of the last valid tag or None)."""
    intent = None
    for m in _TAG.finditer(text or ""):
        body = m.group(1)
        it = {}
        lm = _LOOK.search(body)
        if lm:
            x, y = int(lm.group(1)), int(lm.group(2))
            if 0 <= x <= 1000 and 0 <= y <= 1000:
                it["look"] = (x / 1000.0, y / 1000.0)
        for km in _KEY.finditer(body):
            key, val = km.group(1).lower(), km.group(2).lower()
            table = SPOTS if key == "go" else ACTIONS
            if val in table:
                it[key] = val
        if it.get("do") == "rub":
            it["do"] = "rub_eye"
        tm = _TEXT.search(body)
        if tm and it.get("do") == "sign":
            it["text"] = tm.group(1).strip()[:room(6)]
        if it.get("go") == "near" and "look" not in it:
            it.pop("go")
        if it:
            intent = it
    return strip_intent(text), intent


def intent_prompt(with_screenshot: bool, can_walk: bool, can_fly: bool, window_fun: bool, can_push: bool) -> str:
    """Instructions appended to the system prompt."""
    spots = ["stay"]
    if can_walk or can_fly:
        spots += ["near", "floor", "left", "right", "closer", "away"]
        if window_fun:
            spots.insert(2, "window")
    acts = ["none", "sit", "peek", "happy", "shocked", "think", "wave", "hips", "heart", "shy", "rps", "poke", "hide", "rub",
            "sneeze", "cry", "sign", "flag", "game", "read", "inspect", "popcorn", "fish", "tea", "work", "hug"]
    if with_screenshot:
        acts.insert(acts.index("shy") + 1, "point")
    if can_push:
        acts.insert(4, "push")
    if not (can_walk or can_fly):               # 「禁止移动」: only what she can do where she is
        acts = [a for a in acts if a not in ("peek", "push")]
    lines = [
        "【桌面行动意图（可选）】",
        "你在桌面上有一个可以走动的身体。说完这句话后你想看哪里、去哪里、做什么，由你自己决定，"
        "可以在回复最末尾附一个标签（不要解释它，也不要每次都动，按心情和情景自然选择）：",
        "[INTENT: look=x,y; go=位置; do=动作]   三项都可省略，不想动就不加标签。",
    ]
    if with_screenshot:
        lines.append("- look=x,y：你想盯着看的画面位置（截图上的坐标，0~1000），例如报错那一行、弹幕、血条、主人正在看的东西。")
    lines.append("- go 可选：" + "；".join(f"{k}={SPOTS[k]}" for k in spots))
    lines.append("- do 可选：" + "；".join(f"{k}={ACTIONS[k]}" for k in acts))
    ex = []
    if with_screenshot:
        ex.append("look=612,388")
    if "near" in spots and with_screenshot:
        ex.append("go=near")
    elif len(spots) > 1:
        ex.append("go=floor")
    ex.append("do=think")
    lines.append("示例：[INTENT: " + "; ".join(ex) + "]")
    return "\n".join(lines)


def _part_of_day(hour: int) -> str:
    if hour < 5:
        return "深夜"
    if hour < 9:
        return "早上"
    if hour < 12:
        return "上午"
    if hour < 14:
        return "中午"
    if hour < 18:
        return "下午"
    if hour < 23:
        return "晚上"
    return "深夜"


def idle_think_prompt(ctx: dict, pet_name: str) -> str:
    """Text-only prompt asking what she wants to do on her own (no screenshot)."""
    now = time.localtime()
    idle_min = ctx.get("user_idle_min")
    idle_line = (f"主人已经 {idle_min} 分钟没碰键盘鼠标了。" if idle_min is not None and idle_min >= 2
                 else "主人正在用电脑。")
    recent = ctx.get("recent") or []
    recent_block = ("\n你最近说过的话：\n" + "\n".join(f"- {r}" for r in recent[-3:])) if recent else ""
    return f"""【自由活动时间】
现在是{_part_of_day(now.tm_hour)} {now.tm_hour:02d}:{now.tm_min:02d}。{idle_line}
主人的前台窗口：{ctx.get('title') or '（桌面）'}（{ctx.get('process') or '未知'}）
你现在的状态：{ctx.get('state') or '站着'}，在屏幕{ctx.get('where') or '底部'}。{recent_block}

没有人叫你，这是你自己的时间。按你的性格决定接下来想做什么：
1. 必须在回复里给出一个 [INTENT: go=位置; do=动作] 标签（这次没有截图，不要给 look）。
2. 大多数时候安静地自己玩，只输出标签就好；偶尔（大约四次里一次）想跟主人说话时，在标签前面写一句不超过 20 字的话，开头带情绪标签（{TAGS}）。
3. 主人很久没动时可以去坐着、躲起来、或者凑过去；深夜可以劝主人睡觉；不要重复最近说过的话。"""


def has_emotion_prefix(text: str) -> bool:
    return bool(_EMOTION.match(text or ""))
