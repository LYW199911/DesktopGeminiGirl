"""Looks things up on the web for the user's questions (brain/web_search.py), between the controller and the AI."""
from __future__ import annotations

import threading
import time

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices

from brain import desktop_want, relationship, web_search
from brain.emotions import split_emotion
from brain.intent import strip_intent
from brain.quick_reply import strip_replies
from brain.user_profile import SECRET_ITEM

BUTTON = "看来源："


class WebAnswers(QObject):
    ready = pyqtSignal(object, str, int)        # web_search.Found or None, the page, which question

    more = pyqtSignal(object, str, int)         # the same, after she has already answered

    SOURCE_SECONDS = 1800.0
    ASK_SECONDS = 180.0
    NEWS_CHECK_MS = 5 * 60000
    WAIT_SECONDS = 60

    def __init__(self, owner):
        super().__init__(owner if isinstance(owner, QObject) else None)
        self.owner = owner
        self._before = ("", 0.0)                # the user's last words, and when
        self._source = ("", "", 0.0)            # what the button says, the page, since when
        self._asked = ("", "", 0.0)             # her question back, what the user had asked, since when
        self._question = ""
        self.ready.connect(self._show)
        self.more.connect(self._add)
        self._news_timer = QTimer(self)
        self._news_timer.timeout.connect(self._learn_news)
        self._news_timer.start(self.NEWS_CHECK_MS)

    def opens(self, text: str) -> bool:
        """The button under an answer was clicked."""
        label, url, since = self._source
        if not label or text != label or time.time() - since > self.SOURCE_SECONDS or not web_search.site(url):
            return False
        self.owner.logger.info(f"打开来源网页：{web_search.site(url)}")
        QDesktopServices.openUrl(QUrl(url))
        self.owner.pet.bubble.hide_bubble()
        return True

    def takes(self, text: str, info: dict, seq: int, unanswered: str = "") -> bool:
        """Whether this is hers to look up; then she is on it. unanswered: what the user said just before, to be answered as well."""
        (before, since), self._before = self._before, (text, time.time())
        before = before if time.time() - since <= web_search.REMEMBER_SECONDS else ""
        joke = web_search.joke_meant(text, before)      # 「这叫流行梗懂不懂」
        # Only words that lean on the last ones take those along
        before = joke or unanswered or (before if web_search.leans_on_last(text) else "")
        her, asked, asked_at = self._asked
        self._asked = ("", "", 0.0)
        answers = bool(her) and self.owner._last_line[0] == her and time.time() - asked_at <= self.ASK_SECONDS \
            and len(text) <= 20 and not web_search.told_to(text) and not web_search.never_mind(text)
        if answers:
            before = asked                      # 「东京」, to 「哪个城市？」
        told = answers or web_search.told_to(text)
        if not told and not joke and not web_search.needs_web(text):
            return False
        engine = self.owner.engine
        if not self.owner.config_mgr.get("web_search_enabled", True):
            return told and self._say("[helpless] 联网搜索关着呢，想让本喵上网查，去设置的「AI 模型」里打开它喵~")
        if not engine.can_search():
            return told and self._say("[helpless] 本喵现在用的这个模型不会上网搜喵…在设置的「AI 模型」里换成 Antigravity 就可以了。")
        if SECRET_ITEM.search(text):
            return told and self._say("[guilty] 这句里好像有密码、号码之类的东西，本喵可不敢拿去网上搜喵。")
        if SECRET_ITEM.search(before):
            before = ""
            if joke and not told:
                return False
        if not answers and not joke and web_search.about_seen(text):
            return False                        # she looks at the screen first, see goes_on
        if web_search.only_the_order(text) and not before:
            return self._say("[curious] 要搜什么呀？把想问的整句告诉本喵喵~")
        self._wait(f"{before}，{text}" if before else text, seq)
        threading.Thread(target=self._look_up, args=(text, before, info, seq), name="web-search", daemon=True).start()
        return True

    def goes_on(self, text: str, answer: str, info: dict, seq: int):
        """Off the main thread, after her answer: looks up what she was not sure of, for a second line."""
        what = web_search.wanted(answer) if self.owner.engine.may_search() else ""
        if not what:
            return
        said = desktop_want.strip_tags(strip_replies(strip_intent(split_emotion(answer)[1])))
        found, url = self._find(text, "", info, what, said, seq)
        if found is not None and found.text and found.searched:
            self.more.emit(found, url, seq)

    def _add(self, found, url: str, seq: int):
        if seq == self.owner._analyze_seq and not self.owner._is_analyzing:     # otherwise the talk has gone on
            self._show(found, url, seq)

    def _wait(self, question: str, seq: int):
        if seq != self.owner._analyze_seq:
            return
        self._question = question
        self.owner._analyze_watchdog.start((self.WAIT_SECONDS + 20) * 1000)
        self.owner.pet.show_critique("好，本喵上网翻翻，等我十几秒喵~", duration_ms=self.WAIT_SECONDS * 1000)

    def _say(self, line: str) -> bool:
        self.owner._is_analyzing = False
        self.owner.critique_ready.emit(relationship.say(line, self.owner.config_mgr.get))
        return True

    def _look_up(self, text: str, before: str, info: dict, seq: int):
        self.ready.emit(*self._find(text, before, info, seq=seq), seq)

    def _find(self, text: str, before: str, info: dict, what: str = "", said: str = "", seq: int = 0):
        found, url = None, ""
        try:
            found = self.owner.engine.look_up(text, before, info, timeout=self.WAIT_SECONDS, what=what, said=said,
                                              wanted=lambda: seq == self.owner._analyze_seq)
            url = web_search.sources(found.links)
        except Exception as e:
            self.owner.logger.error(f"联网搜索出错: {e}")
        return found, url

    def _learn_news(self):
        """Once a day, while nothing else goes on: what is new lately."""
        o = self.owner
        if o._is_analyzing or o._is_sleeping or o._game_hwnd or not o.engine.may_search() or not o.engine.fresh.due():
            return
        threading.Thread(target=self._learn, name="web-news", daemon=True).start()

    def _learn(self):
        try:
            n = self.owner.engine.learn_news()
            self.owner.logger.info(f"今天的新鲜事：学到 {n} 条。" if n >= 3 else "今天的新鲜事没查到，过几小时再试。")
        except Exception as e:
            self.owner.logger.error(f"查新鲜事出错: {e}")

    def _show(self, found, url: str, seq: int):
        o = self.owner
        if seq != o._analyze_seq:
            return                              # the user has said something else since
        o._is_analyzing = False
        if found is None or not found.text:
            o._on_critique_ready("[helpless] 欸，没搜成喵，网那头半天没回我，过会儿再问一次好不好~")
            return
        text = relationship.say(found.text, o.config_mgr.get)
        if url:
            label = f"{BUTTON}{web_search.site(url)}"
            self._source = (label, url, time.time())
            o._on_critique_ready(text, buttons=[label])
        elif found.asks:
            o._on_critique_ready(text)
            self._asked = (o._last_line[0], self._question, time.time())
        else:
            o._on_critique_ready(text, more="（没拿到能打开的来源，要紧的事再核对一下）" if found.searched
                                 else "（这次没有真的去搜，是凭印象说的，别全信）")
