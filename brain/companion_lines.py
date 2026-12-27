"""What she says about breaks, focus and the week, without asking an AI.

Written with 「主人」, which brain/relationship.py turns into whatever she calls the user.
{span} is a length of time, {clock} the time of day. Cheeky, never scolding.
"""
from __future__ import annotations

import random
from collections import deque
from typing import Dict, Iterable, Tuple

LINES: Dict[str, Tuple[str, ...]] = {
    "water": (
        "[happy] 主人，喝口水再继续嘛，杯子都等得无聊了喵~",
        "[curious] 你的杯子是装饰品吗？拿起来喝一口，本喵看着呢。",
        "[smirk] 考考你，上一口水是什么时候喝的？答不上来就现在喝。",
        "[happy] 喝水时间到！本喵舔爪子，你喝水，很公平喵。",
        "[confident] 猫一天都要喝好几次水，主人不会连猫都比不过吧？",
        "[curious] 喂喂，嘴唇是不是有点干？去倒杯水吧喵~",
        "[love] 给你递一杯看不见的水，看得见的那杯得自己去倒哦。",
        "[helpless] 咖啡和奶茶不算水，主人别想糊弄本喵。",
        "[happy] 咕嘟咕嘟，本喵替你配好音了，就差你喝了。",
        "[smirk] 听说多喝水会变聪明，本喵建议你立刻试试喵。",
        "[confident] 发布一个超简单的任务：喝三口水。奖励是本喵的一句夸奖。",
        "[curious] 花渴了会蔫，主人渴了只会发呆，快去喝点水吧。",
        "[happy] 起来接杯水，顺便让眼睛和屁股都透透气喵~",
        "[idea] 本喵有个主意：你去倒水，屏幕我来守着，谁也别想动。",
        "[excited] 叮咚，本喵的喝水小铃铛响啦，举杯！",
        "[touched] 忙归忙，水还是要喝的，本喵会惦记你喵。",
    ),
    "sit": (
        "[curious] 主人，你都坐了{span}了，椅子说它也想歇会儿喵。",
        "[happy] 坐了{span}啦，站起来伸个懒腰，学本喵这样，喵——",
        "[smirk] 再坐下去就要和椅子长在一起了，起来走两步嘛。",
        "[idea] 去窗边看看今天的云长什么样，回来告诉本喵。",
        "[confident] 本喵一天要伸二十次懒腰，你今天伸了几次？",
        "[helpless] {span}没挪窝，本喵都换了好几个姿势了，你也动动喵。",
        "[love] 主人的腰是要用很多年的，起来扭一扭，心疼它一下。",
        "[happy] 起立！转转肩膀，抬抬胳膊，好，本喵批准你继续了。",
        "[curious] 你的腿还记得自己会走路吗？带它们去溜达一圈吧。",
        "[excited] 活动时间！去接水、去开窗、去摸摸真的猫，随便选一个。",
        "[smirk] 本喵赌你站起来的时候会“嘎嘣”响一声，来，验证一下。",
        "[idea] 去上个厕所也算运动，本喵不挑的喵。",
        "[touched] 连着坐了{span}，辛苦啦，起来晃两分钟再战。",
        "[confident] 主人，把背挺直，对，就是现在。再站起来走一圈就更好了。",
        "[happy] 屏幕不会跑的，先起来活动两分钟，本喵帮你盯着。",
        "[curious] 听见没有，你的脊椎在小声喊救命喵，起来救救它。",
    ),
    "eyes": (
        "[happy] 主人，抬头看看远处，数二十下再回来喵~",
        "[curious] 眼睛是不是有点涩？闭上，本喵帮你数到二十。",
        "[idea] 找找窗外最远的那个东西是什么，看它二十秒就行。",
        "[smirk] 盯屏幕比盯本喵还久，本喵要吃醋了，看看别处嘛。",
        "[happy] 眨眼时间！眨、眨、眨，好，再看看远处。",
        "[confident] 猫眼睛好是因为常常发呆，你也发二十秒的呆试试。",
        "[love] 你的眼睛那么好看，别累坏啦，歇一小会儿喵。",
        "[curious] 屏幕上的字又不会跑，先看看六米外的墙嘛。",
        "[helpless] 本喵都看出重影了，主人肯定也累了，闭眼歇一下。",
        "[idea] 来玩个游戏：二十秒不看屏幕，忍得住算你赢。",
        "[happy] 把手搓热，捂在眼睛上，是不是舒服多了喵？",
        "[touched] 看了这么久屏幕，眼睛辛苦了，让它放个小假吧。",
        "[smirk] 天花板有没有什么新变化？抬头检查一下。",
        "[excited] 眼保健操，本喵版：看左边，看右边，再看一眼本喵！",
    ),
    "sleep": (
        "[sleepy] 主人，{clock}啦，本喵的眼皮开始打架了，一起睡吧。",
        "[sleepy] 哈啊……该睡觉啦，剩下的交给明天的你喵。",
        "[love] 被窝在呼唤你，本喵听得清清楚楚，快去吧。",
        "[smirk] 明早被闹钟叫醒的时候，你会感谢现在就去睡的自己。",
        "[curious] 都{clock}了，月亮都坐累了，主人还不困吗？",
        "[sleepy] 本喵先打个哈欠，你跟着打一个，然后就去睡，说好了喵。",
        "[touched] 今天已经很努力了，关机睡觉，本喵给你站岗。",
        "[helpless] 再看五分钟的五分钟，本喵已经数到第三个了喵。",
        "[love] 去洗漱吧，出来的时候世界就安静下来了，晚安预备。",
        "[confident] 猫熬夜是天性，人熬夜是逞强，快去睡。",
        "[sleepy] 灯关一关，手机放远点，本喵在梦里等你哦。",
        "[happy] 收工收工！保存好文件，明天再来折腾喵~",
    ),
    "done": (
        "[happy] 真乖，奖励你一个隔空摸头喵~",
        "[excited] 好耶！本喵给你记一朵小红花。",
        "[love] 嘿嘿，听话的时候最可爱了。",
        "[confident] 不愧是本喵看上的人，继续吧。",
        "[happy] 收到！那本喵也去伸个懒腰。",
        "[touched] 你有在好好照顾自己，本喵放心了喵。",
        "[smirk] 这么快？本喵姑且信你一次。",
        "[happy] 好哒，下次到点了再来找你。",
    ),
    "later": (
        "[helpless] 好吧，{span}以后本喵再来敲门。",
        "[confident] 行，{span}，本喵可是会数数的喵。",
        "[smirk] 说好了哦，{span}以后不许赖账。",
        "[happy] 那先忙你的，{span}以后见喵~",
        "[curious] 真的只是等会儿吗？{span}以后本喵来验收。",
        "[happy] 收到，本喵先去玩{span}的尾巴。",
    ),
    "goodnight": (
        "[love] 晚安，做个有小鱼干的梦喵~",
        "[sleepy] 晚安晚安，本喵也蜷起来睡了。",
        "[happy] 真棒，明天见！记得盖好被子喵。",
        "[touched] 今天也辛苦啦，好梦，本喵守着你。",
        "[sleepy] 嗯……那本喵关灯啦，晚安。",
    ),
    # Timers the user has asked for (brain/timers.py). {when}: when and what for; {what}: what for
    "timer_set": (
        "[confident] 记下啦：{when}，本喵准时叫你。",
        "[happy] 没问题，{when}，包在本喵身上喵~",
        "[happy] 好哒，{when}，本喵盯着表呢。",
    ),
    "timer_ring": (
        "[excited] 叮叮叮！时间到，该{what}啦！",
        "[excited] 主人，到点啦，该{what}咯，快去快去。",
        "[happy] 本喵准时来报到：该{what}啦喵！",
    ),
    "timer_ring_plain": (
        "[excited] 叮叮叮！时间到啦，本喵一秒都没耽误。",
        "[excited] 主人，你定的时间到咯喵！",
    ),
    "timer_ok": (
        "[happy] 好，那本喵收工啦。",
        "[confident] 收到，任务完成喵。",
    ),
    "timer_ask_when": (
        "[curious] 什么时候提醒你呀？比如跟本喵说「20分钟后提醒我」。",
        "[curious] 还差个时间喵，说「下午3点提醒我」这样就行。",
    ),
    "timer_past": (
        "[helpless] 这个时间已经过去啦，本喵又没有时光机，换一个嘛。",
        "[curious] 那会儿已经过了喵，要不要换个晚一点的？",
    ),
    "timer_odd": (
        "[guilty] 本喵只会记一次的和每天的，别的花样还没学会喵。",
        "[helpless] 这个太复杂啦，说「每天早上8点提醒我」本喵就懂。",
    ),
    "timer_none": (
        "[curious] 现在一个定时提醒都没有喵。",
        "[happy] 空空的，想定的话说「20分钟后叫我」就行。",
    ),
    "timer_gone": (
        "[happy] 好，已经取消啦：{when}。",
        "[confident] 划掉了喵：{when}。",
    ),
    "timer_full": (
        "[helpless] 本喵的小本子写满啦，先取消几个再定嘛。",
    ),
    # Claude Code, Codex and Antigravity. {who}: which of them; {span}: how long it has worked
    "agent_done": (
        "[excited] 主人，{who}干完活啦，忙了{span}，快去验收！",
        "[happy] 叮，{who}收工了喵，这次花了{span}。",
        "[confident] {who}忙完了，{span}，本喵全程监工，去看看吧。",
    ),
    "agent_ask": (
        "[curious] 主人，{who}停下来问你话呢，快去回一下喵。",
        "[idea] {who}在等你拿主意，别让它干等着呀。",
    ),
    # Focus sessions. {n}: minutes; {span}: how long it really was
    "focus_start": (
        "[confident] 专注{n}分钟，开始！本喵坐旁边陪你，保证不吵喵。",
        "[happy] 收到，{n}分钟，本喵也打开小电脑一起干活。",
        "[excited] 计时{n}分钟！主人冲鸭，本喵先把嘴巴拉上拉链。",
        "[confident] 好，接下来{n}分钟谁也别想拐走你，本喵盯着门口。",
    ),
    "focus_drift": (
        "[smirk] 咦，说好的专注呢？本喵可都看见了喵。",
        "[curious] 主人，你是不是迷路了？正事在另一个窗口哦。",
        "[helpless] 视频和游戏又不会长腿跑掉，专注完再看嘛。",
        "[smirk] 本喵数到三，数到三就当没看见。一……二……",
        "[curious] 就看一眼的一眼，好像有点长了喵？",
    ),
    "focus_back": (
        "[happy] 好样的，本喵继续闭嘴陪你。",
        "[confident] 这才对嘛，走，接着干。",
        "[love] 乖，结束了本喵陪你一起看。",
    ),
    "focus_fine": (
        "[guilty] 原来是正事呀，那本喵不打岔了喵。",
        "[happy] 懂了，这个也算专注，继续继续。",
        "[confident] 好，本喵记下了，这次不再念叨它。",
    ),
    "focus_done": (
        "[excited] {n}分钟到！主人好厉害，去喝口水走两步吧。",
        "[happy] 叮！{n}分钟完成，奖励你休息{rest}分钟，快起来动动。",
        "[confident] 收工！不愧是本喵盯出来的人，歇{rest}分钟喵。",
        "[touched] {n}分钟都坚持下来了，辛苦啦，看看窗外歇一会儿。",
    ),
    "focus_rest": (
        "[happy] 去吧去吧，{rest}分钟以后本喵来叫你。",
        "[love] 好好歇着，本喵也去打个滚喵~",
        "[sleepy] 那本喵先趴{rest}分钟，你也别看屏幕啦。",
    ),
    "focus_break_over": (
        "[happy] 休息结束，主人还要再来一轮吗？",
        "[curious] {rest}分钟到啦，继续，还是今天先到这儿？",
        "[confident] 本喵充满电了，你呢？要不要再战一轮？",
    ),
    "focus_enough": (
        "[happy] 好，今天就到这儿，做得很棒了喵。",
        "[love] 那就收工，剩下的时间是你自己的啦。",
        "[confident] 见好就收，本喵很欣赏。",
    ),
    "focus_break_off": (
        "[happy] 好，休息到这儿，想再来一轮就叫本喵。",
        "[confident] 收到，不休息了，本喵也跟着爬起来。",
    ),
    "focus_stop": (
        "[happy] 好，先停。这次专注了{span}，也很不错喵。",
        "[confident] {span}，本喵记下了，下次再接着来。",
        "[love] 停就停嘛，{span}也是实打实的，辛苦啦。",
    ),
    "focus_stop_early": (
        "[helpless] 这就停啦？好吧，想开始的时候再叫本喵。",
        "[happy] 好，不计时了，本喵的嘴巴可以打开咯。",
        "[smirk] 热身结束？没事，正式的那轮再叫本喵喵。",
    ),
    # The week. {span}: the difference to the week before, or how long
    "week_notice": (
        "[excited] 主人，上周的小总结出炉啦，要不要看看你的时间都去哪儿了？",
        "[curious] 新的一周！本喵把你上周的时间整理好了，看一眼嘛？",
        "[happy] 叮，上周总结送到，本喵熬夜算的，看看？",
    ),
    "week_no": (
        "[happy] 好哦，想看的时候右键本喵，在「专注模式」里。",
        "[confident] 行，本喵先替你收着，右键「专注模式」随时能看。",
    ),
    "week_little": (
        "[curious] 这周还没多少记录，本喵再多看几天就有话说了喵。",
        "[happy] 才刚开始记，过几天再来翻，保证更热闹。",
    ),
    "week_more_work": (
        "[touched] 比上一周多干了{span}的活，辛苦啦，周末记得对自己好点。",
        "[confident] 多忙了{span}，本喵都看在眼里，给你记一功。",
    ),
    "week_less_work": (
        "[happy] 少干了{span}的活，偷懒也是一种本事，本喵很懂。",
        "[smirk] 工作少了{span}，是效率变高了，还是……本喵不说。",
    ),
    "week_more_game": (
        "[smirk] 多玩了{span}游戏，战绩有没有跟着涨呀？",
        "[excited] 游戏多了{span}，玩得开心最重要，下次带上本喵。",
    ),
    "week_less_game": (
        "[curious] 少玩了{span}游戏，那个手柄是不是落灰了喵？",
        "[confident] 游戏少了{span}，这么自律，本喵刮目相看。",
    ),
    "week_more_video": (
        "[smirk] 多看了{span}视频，本喵合理怀疑你又在“就看一集”。",
        "[happy] 视频多了{span}，有好看的记得喊本喵一起。",
    ),
    "week_less_video": (
        "[curious] 视频少看了{span}，是没有好番了，还是真的忙？",
        "[confident] 少刷了{span}视频，省下来的时间可都是你的。",
    ),
    "week_late": (
        "[sleepy] 有{span}是在深夜，本喵陪得都打哈欠了，早点睡嘛。",
        "[sad] 深夜待了{span}，本喵心疼你的黑眼圈喵。",
    ),
    "week_focus": (
        "[excited] 最长一口气专注了{span}，本喵都不敢出声，厉害！",
        "[touched] 连着{span}没分心，这种时候的你最帅了喵。",
    ),
    "week_most_work": (
        "[happy] 时间大多花在正事上，本喵很满意，奖励一次摸头。",
        "[confident] 认真的一周，本喵盖章认证喵。",
    ),
    "week_most_video": (
        "[smirk] 视频是这周的大赢家，本喵的爆米花都吃完了。",
        "[happy] 看了不少好东西吧？挑一个最好看的讲给本喵听。",
    ),
    "week_most_game": (
        "[excited] 这周是游戏周！本喵在旁边喊加油喊得嗓子都哑了。",
        "[smirk] 游戏占了大头，说吧，是不是又“最后一把”了好几次？",
    ),
    "week_most_general": (
        "[curious] 东看看西看看的一周，本喵都快跟不上你的窗口了。",
        "[happy] 这周过得挺杂的，日子就是要这样才有意思喵。",
    ),
}
FIRST_TIME = "（不想听的话，设置中心「陪伴」里可以关掉。）"


class Picker:
    """Random lines, none again until at least half of its list has been said."""

    def __init__(self, lines: Dict[str, Tuple[str, ...]] = LINES, rng=random):
        self.lines, self.rng = lines, rng
        self._said: Dict[str, deque] = {}

    def pick(self, key: str, without: Iterable[str] = (), **values) -> str:
        """without: placeholders whose value is not worth saying now."""
        pool = [t for t in self.lines[key] if not any("{%s}" % w in t for w in without)]
        said = self._said.setdefault(key, deque(maxlen=max(1, len(self.lines[key]) // 2)))
        text = self.rng.choice([t for t in pool if t not in said] or pool)
        said.append(text)
        return text.format(**values)
