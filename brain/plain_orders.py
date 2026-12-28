"""Orders that need no AI: open a website, search on one, write down what the user says.

Understood here by their wording, so they are carried out at once and cost nothing. The words to be written are the
user's own message to somebody: they are not sent to the AI, not logged and not remembered.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional
from urllib.parse import quote

from .pet_duo import NAME, _heard


class Site(NamedTuple):
    title: str
    called: str                     # how people, and speech recognition, call it
    home: str
    search: str = ""                # {} is what to look for; "": by Google, on that site


SITES = (
    Site("谷歌", r"谷歌|google|古狗", "https://www.google.com/", "https://www.google.com/search?q={}"),
    Site("百度", r"百度", "https://www.baidu.com/", "https://www.baidu.com/s?wd={}"),
    Site("必应", r"必应|bing", "https://www.bing.com/", "https://www.bing.com/search?q={}"),
    Site("哔哩哔哩", r"哔哩哔哩(?:网站)?|哔哩|bilibili|[b逼必]\s*站", "https://www.bilibili.com/", "https://search.bilibili.com/all?keyword={}"),
    Site("YouTube", r"youtube|油管", "https://www.youtube.com/", "https://www.youtube.com/results?search_query={}"),
    Site("网易云音乐", r"网易云音乐|网易云|网抑云", "https://music.163.com/", "https://music.163.com/#/search/m/?s={}"),
    Site("QQ 音乐", r"qq\s*音乐|扣扣音乐", "https://y.qq.com/", "https://y.qq.com/n/ryqq/search?w={}"),
    Site("知乎", r"知乎", "https://www.zhihu.com/", "https://www.zhihu.com/search?q={}"),
    Site("微博", r"微博", "https://weibo.com/", "https://s.weibo.com/weibo?q={}"),
    Site("小红书", r"小红书", "https://www.xiaohongshu.com/", "https://www.xiaohongshu.com/search_result?keyword={}"),
    Site("抖音", r"抖音", "https://www.douyin.com/", "https://www.douyin.com/search/{}"),
    Site("淘宝", r"淘宝", "https://www.taobao.com/", "https://s.taobao.com/search?q={}"),
    Site("京东", r"京东", "https://www.jd.com/", "https://search.jd.com/Search?keyword={}"),
    Site("GitHub", r"github|git\s*hub", "https://github.com/", "https://github.com/search?q={}"),
    Site("Steam", r"steam\s*商店|steam|蒸汽平台", "https://store.steampowered.com/", "https://store.steampowered.com/search/?term={}"),
    Site("维基百科", r"维基百科|维基", "https://zh.wikipedia.org/", "https://zh.wikipedia.org/w/index.php?search={}"),
    Site("萌娘百科", r"萌娘百科|萌娘|萌百", "https://zh.moegirl.org.cn/", "https://zh.moegirl.org.cn/index.php?search={}"),
    Site("豆瓣", r"豆瓣", "https://www.douban.com/", "https://www.douban.com/search?q={}"),
    Site("贴吧", r"百度贴吧|贴吧", "https://tieba.baidu.com/", "https://tieba.baidu.com/f/search/res?qw={}"),
    Site("亚马逊", r"亚马逊|amazon", "https://www.amazon.co.jp/", "https://www.amazon.co.jp/s?k={}"),
    Site("推特", r"推特|twitter", "https://x.com/", "https://x.com/search?q={}"),
    Site("Gmail", r"gmail|谷歌邮箱", "https://mail.google.com/"),
    Site("ChatGPT", r"chat\s*gpt", "https://chatgpt.com/"),
    Site("Gemini", r"gemini\s*网页版", "https://gemini.google.com/"),
)
# Longer names first: 「百度贴吧」 is not 百度, nor 「谷歌邮箱」 谷歌
_BY_NAME = sorted(((name, s) for s in SITES for name in s.called.split("|")), key=lambda x: -len(x[0]))
_NAME = "|".join(n for n, _ in _BY_NAME)


class WebOrder(NamedTuple):
    title: str
    url: str
    query: str = ""
    plain: bool = False             # just its name, which may as well be a program on the desktop
    called: str = ""


def names() -> tuple:
    """What the pets are called in the settings; ui/helping_hands.py puts that in here."""
    return ()


def without_names(comment: str, at_the_end: bool = False) -> str:
    """The user's words without the name of the pet they are said to: 「小Gemi，打开B站」 → 「打开B站」.
    at_the_end: also from there, where it may as well be what is to be written or looked up."""
    called = [n.strip() for n in names() if n and n.strip()]
    called = "|".join([_heard(n) if len(n) > 1 else re.escape(n.lower()) + r"(?=[，,。、\s])" for n in called] + [_heard("哈Gemi"), _heard(NAME)])
    c = re.sub(rf"^((?:嘿|喂|哎|诶|那个|呃+|嗯+|[，,\s])*)(?:{called})[，,\s]*", r"\1", comment or "", flags=re.I)
    return re.sub(rf"[，,\s]\s*(?:{called})[。.!！~～\s]*$", "", c, flags=re.I) if at_the_end else c


_PLEASE = (r"^\s*(?:(?:嘿|喂|那个|那|呃+|嗯+|麻烦|拜托|请|你|能不能|可不可以|可以|能|直接|现在|我想要?|我要|帮我|帮忙|给我|替我|来)"
           r"[，,\s]*)*")
_FIND = r"(?:搜索一下|搜一下|搜一搜|搜搜看?|搜索|搜个|搜|查一下|查一查|查查|查找|查|找一下|找一找|找找|找个|找|search\s+for|search)"
_ON = r"(?:\s*(?:网站|网页版?|官网|首页|主页))?\s*(?:上面|里面|上边|上|里)?"
_SEARCH = re.compile(_PLEASE + rf"(?:打开|开|在|去|到|上|用|进)?\s*(?P<site>{_NAME}|浏览器){_ON}\s*(?:[，,、。]|然后|再|并且?|来|去|给我|帮我|直接|\s)*"
                     rf"{_FIND}(?P<what>.+)$", re.I)
_SEARCH_2 = re.compile(_PLEASE + rf"{_FIND}\s*(?:一下)?\s*(?P<site>{_NAME}){_ON}\s*(?:的|有没有)\s*(?P<what>.+)$", re.I)
_DU = re.compile(_PLEASE + r"(?P<site>百度|谷歌)一下\s*(?P<what>.+)$", re.I)
_OPEN = r"(?:打开|开一下|开下|开个|点开|访问|进入|浏览)"
_HOME = re.compile(_PLEASE + rf"(?:{_OPEN}|上|去|进)\s*(?:一?个?新的?标签页?[，,\s]*(?:打开|上|去)?)?\s*(?P<site>{_NAME})(?P<web>(?:\s*(?:的|网站|网页版?|官网|首页|主页))*)"
                   r"\s*(?:一下|看看|吧|呗|呀|啊|谢谢|[，,。.!！~～\s])*$", re.I)
_ADDRESS = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+(?:com|cn|net|org|io|tv|ai|dev|jp|me|cc|co|app|gg|edu|gov|xyz|top|info|wiki|moe|fm)"
                      r"(?::\d{2,5})?(?:/[^\s，。、「」\"<>]*)?", re.I)
_TO_ADDRESS = re.compile(_PLEASE + rf"(?:{_OPEN}|上|去|进)", re.I)
_NEW_TAB = re.compile(_PLEASE + r"(?:在?浏览器[里上]?)?\s*(?:打开|开|新建|新开)(?:一下)?\s*(?:一?个)?\s*(?:新的?|空白的?)?\s*(?:空白)?标签页?\s*(?:吧|呗|[，,。.!！~～\s])*$")
_OFFICIAL = re.compile(_PLEASE + rf"{_OPEN}\s*(?P<what>[^，。,？?]{{2,20}}?)\s*的?(?:官网|官方网站|网站|网页)\s*(?:吧|呗|[，,。.!！~～\s])*$", re.I)
_POINTS = re.compile(r"^(?:这|那|它|刚|上面|一?个$|新的?$)")
# 「我在B站搜到…」 「谷歌搜不了」 「搜索引擎」: talk, not an order
_TALK = re.compile(r"^(?:到了?|了|过|不|出来|得|索|引擎|框|栏|记录|结果|的|功能)")


def _clean(what: str) -> str:
    what = re.sub(r"^[\s:：，,]*(?:一下|下|一?个(?=[\u4e00-\u9fffa-z]{2}))?(?:关于)?[\s:：，,]*", "", what or "")
    what = re.sub(r"(?:谢谢|好吗|好不好|可以吗|行吗|吧|呗|[，,。.!！?？~～\s])+$", "", what)
    return what.strip(" 「」『』“”\"'《》")


def _site(said: str) -> Site:
    return next((s for name, s in _BY_NAME if re.fullmatch(name, said, re.I)), SITES[0])      # 「浏览器」: Google


def web_order(comment: str) -> Optional[WebOrder]:
    c = re.sub(r"(?<=[a-z0-9])\s*点\s*(?=(?:com|cn|net|org|io|tv|ai|jp|co)\b)", ".", without_names(comment).strip(), flags=re.I)
    if len(c) > 120:
        return None
    m = _SEARCH.match(c) or _SEARCH_2.match(c) or _DU.match(c)
    if m and not _TALK.match(m["what"].strip()):
        what, site = m["what"], _site(m["site"])
        what = _clean(re.sub(r"吗[?？。\s]*$", "", what) if re.match(r"\W*你?(?:能|可以|可不可以)", c) else what)
        if what:
            url = site.search.format(quote(what, safe="")) if site.search else \
                SITES[0].search.format(quote(f"{site.title} {what}", safe=""))
            return WebOrder(site.title, url, what)
    m = _HOME.match(c)
    if m:
        site = _site(m["site"])
        return WebOrder(site.title, site.home, plain=not m["web"].strip() and "标签" not in c, called=m["site"])
    a = _ADDRESS.search(c)
    if a and _TO_ADDRESS.match(c) and not re.search(r"[@\\]", c):
        url = a.group(0).rstrip(".")
        url = url if re.match(r"https?://", url, re.I) else "https://" + url
        return WebOrder(re.sub(r"^https?://(?:www\.)?|/.*$", "", url, flags=re.I), url)
    if _NEW_TAB.match(c):
        return WebOrder("新标签页", SITES[0].home)
    m = _OFFICIAL.match(c)
    if m and not _POINTS.match(m["what"]):
        what = f"{_clean(m['what'])} 官网"
        return WebOrder("谷歌", SITES[0].search.format(quote(what, safe="")), what)
    return None


# ---------------------------------------------------------------- writing down
class App(NamedTuple):
    title: str
    called: str
    programs: tuple


APPS = (
    App("企业微信", r"企业微信", ("wxwork",)),
    App("微信", r"微信|wechat|weixin", ("weixin", "wechat")),
    App("QQ", r"q\s*q|扣扣|企鹅", ("qq", "tim")),
    App("飞书", r"飞书|lark", ("feishu", "lark")),
    App("钉钉", r"钉钉", ("dingtalk",)),
    App("Discord", r"discord", ("discord",)),
    App("Telegram", r"telegram|电报", ("telegram",)),
    App("LINE", r"line", ("line",)),
    App("记事本", r"记事本|notepad", ("notepad",)),
)
CHATS = {p for a in APPS if a.title != "记事本" for p in a.programs}
_APP = "|".join(a.called for a in APPS)
_BOX = r"(?:聊天|输入|对话|搜索|文本|消息|编辑)?框|搜索栏|光标|这里|这儿|这边|那里"
_WRITE = r"(?:输入|键入|录入|打上|打出|写上|写下|填上|填入|敲上|打字|打一句|打一段|打几个字|打下)"
_MAY = r"(?P<may>(?:\s*(?:嘿|喂|呃+|嗯+|那个|麻烦|拜托|请|你|能不能|可不可以|可以|能|我想要?|我要|帮我|帮忙|给我|替我|直接)[，,\s]*)*)"
_WHERE = rf"(?:(?:在|往|到|给|用)?\s*(?:我的?|这个)?\s*(?P<app>{_APP})?\s*的?\s*(?P<box>{_BOX})?\s*(?:上面|里面|里边|上|里|中)?)"
_TYPE = re.compile(rf"^{_MAY}(?P<where>{_WHERE})[，,\s]*(?P<may2>(?:帮我|给我|替我|请)?)\s*{_WRITE}"
                   r"(?:一下|一句话?|文字|内容|进去|这句话?|这些字?|说|写)*\s*[:：，,\s]*(?P<text>.*)$", re.I | re.S)
_PUT = re.compile(rf"^{_MAY}把\s*(?P<text>.+?)\s*(?:这句话|这几个字|这些字)?\s*(?:输入|打|写|填|敲)(?:到|进|在|入)去?\s*(?P<app>{_APP})?\s*的?\s*(?P<box>{_BOX})?"
                  r"\s*(?:上面|里面|上|里|中)?去?\s*[。.!！]*$", re.I | re.S)
_SEND = re.compile(r"[，,。.\s]*(?:然后|再|并且?|顺便|接着)\s*(?:帮我|给我|直接)?\s*(?:按下?|点)?\s*(?:发送|发出去?|发过去|发给[他她它]们?|回车)(?:吧|一下)?[。.!！\s]*$")
_NOT_TEXT = re.compile(r"^(?:法|框|不了|不进|错了|设备|有问题|了|过|的(?:时候|内容))")
# 「输入…」 alone is an order as well: it goes where the caret is. Unless it is about typing itself.
_BARE = re.compile(r"^\s*(?:(?:输入|键入|录入)|(?:打字|打上|写上|填上)\s*[:：，,\s])", re.I)
_ABOUT_TYPING = re.compile(r"^(?:功能|速度|太|好慢|很慢|有点|老是|总是|怎么|为什么|为啥|是什么|是啥|出错|失败|没反应|不|没|完|到一半|密码)")
MAX_TEXT = 1000


class TypeOrder(NamedTuple):
    text: str
    app: str = ""                   # App.title, "": wherever the user is
    programs: tuple = ()
    search_box: bool = False        # that is where they want it
    send: bool = False              # they would like it sent as well


def type_order(comment: str) -> Optional[TypeOrder]:
    c = without_names(comment).strip()
    m = _PUT.match(c)
    if not m:
        m = _TYPE.match(c)
        if not m or not (re.search(r"帮|请|替我|给我|我想|我要|能|可以|麻烦", m["may"] + m["may2"]) or m["app"] or m["box"]) \
                and not (_BARE.match(c) and not _ABOUT_TYPING.match(m["text"])) or _NOT_TEXT.match(m["text"]):
            return None
    text, sent = _SEND.subn("", m["text"])
    text = re.sub(r"\s*[\r\n]+\s*", " ", text).strip()          # a line break would send it
    text = re.sub(r"[\x00-\x1f\x7f]", "", text)
    if re.fullmatch(r"[「『“\"].*[」』”\"][。.]?", text, re.S):
        text = text.rstrip("。.")[1:-1]
    text = re.sub(r"(?<!。)。$", "", text)[:MAX_TEXT]            # speech recognition ends every line with one
    app = next((a for a in APPS if m["app"] and re.fullmatch(a.called, m["app"], re.I)), None)
    return TypeOrder(text, app.title if app else "", app.programs if app else (), "搜索" in (m["box"] or ""), bool(sent))
