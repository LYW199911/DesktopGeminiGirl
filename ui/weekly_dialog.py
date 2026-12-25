"""每周总结: the week in numbers (brain/weekly.py) in a window that looks like the settings."""
from __future__ import annotations

import threading
import time
from typing import List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QMessageBox, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from brain import relationship, weekly
from brain.activity_log import ActivityLog, format_duration
from brain.emotions import split_emotion
from .settings_kit import MUTED, STYLE, Card, Combo, TitleBar, button, hint_label, page
from .tags_tab import CONSENT

NOW, BEFORE, REST = QColor("#ff4e88"), QColor("#7d6bd6"), QColor("#332b4f")     # this week, the one before, the baseline
INK, INK2 = QColor("#ece8f6"), QColor(MUTED)
TOP_APPS = 5


def _font(w: QWidget, px: int, bold: bool = False) -> QFont:
    f = QFont(w.font())
    f.setPixelSize(px)
    f.setBold(bold)
    return f


class Bars(QWidget):
    """Lines of (name, value, value before or None), with a bar for each value."""
    NAME_W, VALUE_W, THICK = 110, 210, 8

    def __init__(self):
        super().__init__()
        self.rows: List[Tuple[str, float, Optional[float]]] = []
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def show_rows(self, rows):
        self.rows = list(rows)
        self.setFixedHeight(max(1, len(self.rows)) * self._row_h())
        self.update()

    def _row_h(self) -> int:
        return 40 if any(b is not None for _, _, b in self.rows) else 30

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        most = max([v for _, v, _ in self.rows] + [b or 0.0 for *_, b in self.rows] + [1.0])
        room, h = self.width() - self.NAME_W - self.VALUE_W, self._row_h()
        for i, (name, value, before) in enumerate(self.rows):
            y = i * h
            p.setFont(_font(self, 13))
            p.setPen(INK)
            name = p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, self.NAME_W - 10)
            p.drawText(QRectF(0, y, self.NAME_W, h), Qt.AlignmentFlag.AlignVCenter, name)
            bars = [(value, NOW)] + ([(before, BEFORE)] if before is not None else [])
            top = y + (h - len(bars) * self.THICK - (len(bars) - 1) * 2) / 2
            p.setPen(Qt.PenStyle.NoPen)
            for k, (v, color) in enumerate(bars):
                r = QRectF(self.NAME_W, top + k * (self.THICK + 2), max(2.0, room * v / most), self.THICK)
                p.setBrush(color if v else REST)
                p.drawRoundedRect(r, min(4.0, r.width() / 2), 4)
                if v and r.width() > 8:
                    p.drawRect(QRectF(r.x(), r.y(), 4, r.height()))         # flat at the baseline
            x = self.NAME_W + room + 14
            p.setPen(INK)
            text = format_duration(value) if value else "没有"
            p.drawText(QRectF(x, y, self.VALUE_W - 14, h if before is None else h / 2 + 2), Qt.AlignmentFlag.AlignVCenter, text)
            if before is not None:
                p.setFont(_font(self, 11))
                p.setPen(INK2)
                p.drawText(QRectF(x, y + h / 2, self.VALUE_W - 14, h / 2 - 2), Qt.AlignmentFlag.AlignVCenter,
                           f"比之前{weekly.difference(value, before)}")
        p.end()

    def mouseMoveEvent(self, e):
        i = int(e.position().y() // self._row_h())
        if 0 <= i < len(self.rows):
            name, value, before = self.rows[i]
            QToolTip.showText(e.globalPosition().toPoint(), f"{name}：{format_duration(value)}"
                              + (f"\n之前：{format_duration(before)}" if before is not None else ""), self)


class Days(QWidget):
    """Seven columns: how long each day was."""

    def __init__(self):
        super().__init__()
        self.values, self.today = [0.0] * 7, -1
        self.setFixedHeight(150)
        self.setMouseTracking(True)

    def show_days(self, values, today: int):
        """today: the index of today, 7 when the week is over; later days stay empty."""
        self.values, self.today = list(values), today
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        base, top, w = self.height() - 24, 22, self.width() / 7
        most = max(self.values + [1.0])
        p.setPen(QColor("#332b4f"))
        p.drawLine(QPointF(0, base + 0.5), QPointF(self.width(), base + 0.5))
        for i, v in enumerate(self.values):
            x, tall = i * w, (base - top) * v / most
            if v:
                r = QRectF(x + w / 2 - 12, base - max(3.0, tall), 24, max(3.0, tall))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(NOW)
                p.drawRoundedRect(r, 4, 4)
                p.drawRect(QRectF(r.x(), base - min(4.0, r.height()), 24, min(4.0, r.height())))
                p.setPen(INK)
                p.setFont(_font(self, 12))
                p.drawText(QRectF(x, r.y() - 18, w, 16), Qt.AlignmentFlag.AlignCenter,
                           f"{v / 3600:.1f} 小时" if v >= 360 else f"{max(1, int(v // 60))} 分钟")
            p.setPen(INK if i == self.today else INK2)
            p.setFont(_font(self, 12, i == self.today))
            p.drawText(QRectF(x, base + 5, w, 18), Qt.AlignmentFlag.AlignCenter, "今天" if i == self.today else f"周{weekly.DAYS[i]}")
        p.end()

    def mouseMoveEvent(self, e):
        i = min(6, max(0, int(e.position().x() // (self.width() / 7))))
        QToolTip.showText(e.globalPosition().toPoint(), f"周{weekly.DAYS[i]}：" +
                          (format_duration(self.values[i]) if self.values[i] else "还没到" if i > self.today else "没有记录"), self)


class Tile(QWidget):
    def __init__(self, name: str):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.name, self.value, self.more = hint_label(name), QLabel(), hint_label()
        self.value.setStyleSheet("font-size: 20px; font-weight: bold; color: #ffffff;")
        for w in (self.name, self.value, self.more):
            lay.addWidget(w)

    def tell(self, value: str, more: str = ""):
        self.value.setText(value)
        self.more.setText(more)


def _legend(names) -> QWidget:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    w.labels = []
    for color, name in names:
        dot = QLabel()
        dot.setFixedSize(10, 10)
        dot.setStyleSheet(f"background-color: {color.name()}; border-radius: 3px;")
        lay.addWidget(dot)
        w.labels.append(hint_label(name))
        w.labels[-1].setWordWrap(False)
        lay.addWidget(w.labels[-1])
        lay.addSpacing(10)
    lay.addStretch()
    return w


class WeeklyDialog(QDialog):
    recording_changed = pyqtSignal()
    settings_wanted = pyqtSignal()
    _remarked = pyqtSignal(int, str)            # which week was shown when asked, her words

    def __init__(self, config_mgr, engine=None, log: ActivityLog = None, parent=None, clock=time.time):
        super().__init__(parent)
        self.config_mgr, self.engine, self.clock = config_mgr, engine, clock
        self.log = log or ActivityLog.instance()
        self._asked = 0                         # goes up with every other week shown: late answers are dropped
        self.setWindowTitle("每周总结")
        self.setStyleSheet(STYLE)
        self.resize(720, 760)
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        outside, lay = page("每周总结")
        whole.addWidget(outside)

        # -------- nothing is being recorded
        self.card_off = Card("关于记录")
        self.lbl_off = QLabel()
        self.lbl_off.setWordWrap(True)
        self.btn_on = button("打开记录…", self._switch_on, main=True)
        col = QVBoxLayout()
        col.setSpacing(12)
        col.addWidget(self.lbl_off)
        row = QHBoxLayout()
        row.addWidget(self.btn_on)
        row.addStretch()
        col.addLayout(row)
        self.card_off.wide(col)
        lay.addWidget(self.card_off)

        # -------- the numbers
        self.numbers = QWidget()
        n = QVBoxLayout(self.numbers)
        n.setContentsMargins(0, 0, 0, 0)
        n.setSpacing(20)
        lay.addWidget(self.numbers)
        row = QHBoxLayout()
        self.lbl_dates = QLabel()
        self.combo = Combo(("本周", 0), ("上周", 1))
        self.combo.setFixedWidth(110)
        self.combo.currentIndexChanged.connect(self.refresh)
        row.addWidget(self.lbl_dates)
        row.addStretch()
        row.addWidget(self.combo)
        n.addLayout(row)

        c = Card("一眼看完")
        self.tiles = Tile("总共"), Tile("最长一次专注"), Tile("最忙的一天")
        row = QHBoxLayout()
        row.setSpacing(18)
        for t in self.tiles:
            row.addWidget(t, 1, Qt.AlignmentFlag.AlignTop)
        c.wide(row)
        n.addWidget(c)

        c = Card("她的点评")
        self.lbl_remark = QLabel()
        self.lbl_remark.setWordWrap(True)
        self.lbl_remark.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.btn_ask = button("让她用 AI 说说", self._ask)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addWidget(self.btn_ask)
        row.addWidget(hint_label("只把几个总时长发给你选的 AI，不发窗口标题和软件名。"), 1)
        col = QVBoxLayout()
        col.setSpacing(12)
        col.addWidget(self.lbl_remark)
        col.addLayout(row)
        c.wide(col)
        n.addWidget(c)

        c = Card("时间花在哪")
        self.kinds, self.legend = Bars(), _legend(((NOW, "本周"), (BEFORE, "上周同一时间")))
        self.lbl_compare = hint_label()
        col = QVBoxLayout()
        col.setSpacing(6)
        for w in (self.legend, self.kinds, self.lbl_compare):
            col.addWidget(w)
        c.wide(col)
        n.addWidget(c)

        c = Card("每天")
        self.days = Days()
        c.wide(self.days)
        n.addWidget(c)

        self.card_apps = Card("最常用的软件")
        self.apps = Bars()
        self.card_apps.wide(self.apps)
        n.addWidget(self.card_apps)

        lay.addStretch()
        self._remarked.connect(self._on_remark)
        TitleBar(self)
        self.refresh()

    # ------------------------------------------------------------------ showing
    def open_week(self, weeks_ago: int = 0):
        self.combo.setCurrentIndex(weeks_ago)
        self.refresh()
        self.show()
        self.raise_()
        self.activateWindow()

    def refresh(self, *_):
        self._asked += 1
        now, ago = self.clock(), self.combo.currentData()
        try:
            week, before = weekly.read(self.log, now, ago)
        except Exception as e:                  # (an exception escaping a Qt slot would abort the whole app)
            week, before = weekly.Week(weekly.monday_of(now, ago), now), weekly.Week(weekly.monday_of(now, ago + 1), now)
            print(f"[Weekly] reading failed: {e}", flush=True)
        self.week, self.before = week, before
        on, some = self.log.enabled(), week.total > 0 or before.total > 0
        self.card_off.setVisible(not on or not some)
        self.numbers.setVisible(some)
        self._show_off(on, some)
        self.lbl_dates.setText(week.title())
        self._show_tiles(week, before, ago)
        same = weekly.comparable(before)
        self.kinds.show_rows((weekly.KINDS[k], v, before.kinds[k] if same else None) for k, v in week.kinds.items())
        self.legend.setVisible(same)
        self.legend.labels[0].setText("上周" if ago else "本周")
        self.legend.labels[1].setText("再前一周" if ago else "上周同一时间")
        self.lbl_compare.setText("" if same else f"{'再前一周' if ago else '上周'}没有记全，先不比较。")
        self.lbl_compare.setVisible(not same)
        self.days.show_days(week.days, 7 if ago else time.localtime(now).tm_wday)
        self.card_apps.setVisible(bool(week.apps))
        self.apps.show_rows((name, v, None) for name, v in week.apps[:TOP_APPS])
        self._say(weekly.remark(week, before))
        self.btn_ask.setEnabled(self.engine is not None and week.total >= weekly.ENOUGH)
        self.btn_ask.setText("让她用 AI 说说")

    def _show_tiles(self, week, before, ago):
        total, focus, day = self.tiles
        total.tell(format_duration(week.total) if week.total else "还没有",
                   f"比{'再前一周' if ago else '上周同一时间'}{weekly.difference(week.total, before.total)}" if weekly.comparable(before) else "")
        when = time.localtime(week.focus_at)
        focus.tell(format_duration(week.focus) if week.focus >= 60 else "还没有",
                   f"周{weekly.DAYS[when.tm_wday]} {when.tm_hour}:{when.tm_min:02d} 开始" if week.focus >= 60 else "写代码、写文档这类时间")
        most = max(range(7), key=week.days.__getitem__)
        day.tell(f"周{weekly.DAYS[most]}" if week.days[most] else "还没有", format_duration(week.days[most]) if week.days[most] else "")

    def _show_off(self, on: bool, some: bool):
        self.btn_on.setVisible(not on)
        if on:
            self.lbl_off.setText("已经在记录了，不过这两周还没有内容。用一段时间再来看吧。")
            return
        memory = bool(self.config_mgr.get("enable_persistent_memory", True))
        self.btn_on.setText("打开记录…" if memory else "打开设置中心")
        self.lbl_off.setText(
            ("下面是以前记下的。" if some else "") +
            ("总结要靠「我的标签」的记录：你用了什么软件、用了多久。现在没有开，所以没有新的数字可以给你看。\n"
             "记录只存在这台电脑上，不截图，也不发给 AI，随时可以关掉和清空。" if memory else
             "「说话与互动」里的「记住聊过的事」关着，所以什么都不会记，也就没有总结。想要的话，先在设置里把它打开。"))

    def _switch_on(self):
        if not self.config_mgr.get("enable_persistent_memory", True):
            self.settings_wanted.emit()
            return
        yes = QMessageBox.StandardButton.Yes
        if QMessageBox.question(self, "打开记录", CONSENT, yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == yes:
            self.config_mgr.save({"activity_log_enabled": True})
            self.recording_changed.emit()
            self.refresh()

    # ------------------------------------------------------------------ her words
    def _say(self, line: str):
        self.lbl_remark.setText(split_emotion(relationship.say(line, self.config_mgr.get))[1])

    def _ask(self):
        self.btn_ask.setEnabled(False)
        self.btn_ask.setText("她在想…")
        task = weekly.PROMPT.format(facts=weekly.facts(self.week, self.before, running=not self.combo.currentData()))
        asked = self._asked

        def worker():
            try:
                text = self.engine.remark_on(task)
            except Exception as e:
                print(f"[Weekly] asking failed: {e}", flush=True)
                text = ""
            try:
                self._remarked.emit(asked, text)
            except RuntimeError:
                pass                            # the window is gone
        threading.Thread(target=worker, daemon=True).start()

    def _on_remark(self, asked: int, text: str):
        if asked != self._asked:
            return
        self.btn_ask.setEnabled(True)
        self.btn_ask.setText("再说一次")
        if text:
            self._say(text)
        else:
            self.lbl_remark.setText("没连上 AI，检查一下设置里的「AI 模型」，或者等会儿再试。")
