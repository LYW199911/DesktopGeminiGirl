"""Settings tab "我的标签": the local activity log (brain/activity_log.py) as tags, rankings and a day chart.

Its switches are saved as soon as they change (not with the settings' Save button), so the main
settings save never writes stale values over them.
"""
from __future__ import annotations

import os
import subprocess
import sys

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QSizePolicy, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

from lang import joined, original, tr
from .settings_kit import Card, Combo, Switch, page
from brain.activity_log import SCENE_TITLES, SCENES, ActivityLog, format_duration

PERIODS = (("今天", "today"), ("本周", "week"), ("本月", "month"), ("全部", "all"))
RETENTION = (("30 天", 30), ("90 天", 90), ("180 天", 180), ("永久保留", 0))
CONSENT = ("打开后，哈Gemi 会记下你前台窗口的软件和标题、停留了多久，整理成「我的标签」。\n\n"
           "· 只保存在你的电脑上，不会上传，也不会发给 AI。\n"
           "· 不截图，不记录键盘输入。\n"
           "· 无痕窗口、密码和网银页面、邮箱、证件、成人网站会自动跳过；你也可以自己加屏蔽词。\n"
           "· 停留不到 30 秒的不记，离开电脑 5 分钟后暂停（看视频除外）。\n"
           "· 随时可以关掉、删除单条或全部清空。\n\n要打开吗？")
CHIP = ("QLabel { background-color: #3a2d5c; color: #f3eaff; border: 1px solid #6c56a8; border-radius: 11px;"
        " padding: 3px 10px; font-size: 12px; }")
HINT = "color: #a49cb8; font-size: 11px;"


class HourChart(QWidget):
    """24 bars: how much of the period's activity fell in each hour."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = [0.0] * 24
        self.setMinimumHeight(120)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_values(self, values):
        self.values = list(values)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        base, top = h - 20, 8
        top_v = max(self.values) or 1.0
        bw = w / 24.0
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        p.setFont(f)
        for i, v in enumerate(self.values):
            bh = (base - top) * v / top_v
            night = i >= 23 or i < 5
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#7d6bd6" if night else "#ff4e88") if v else QColor("#2f2747"))
            p.drawRoundedRect(QRectF(i * bw + 2, base - max(2.0, bh), bw - 4, max(2.0, bh)), 3, 3)
            if i % 3 == 0:
                p.setPen(QColor("#a49cb8"))
                p.drawText(QRectF(i * bw - 6, base + 3, bw + 12, 14), Qt.AlignmentFlag.AlignCenter, str(i))
        p.end()


class TagsTab(QWidget):
    def __init__(self, config_mgr, log: ActivityLog = None, parent=None):
        super().__init__(parent)
        self.config_mgr = config_mgr
        self.log = log or ActivityLog.instance()
        self._loading = False

        outside, lay = page("我的标签")

        # -------- recording
        box = Card("记录")
        self.chk_enabled = Switch()
        self.chk_enabled.toggled.connect(self._on_enabled)
        self.lbl_state = box.row("记录我看了什么、玩了多久", self.chk_enabled, hint=" ").hint
        self.combo_keep = Combo()
        for text, days in RETENTION:
            self.combo_keep.addItem(text, days)
        self.combo_keep.currentIndexChanged.connect(self._on_keep)
        box.row("明细保留", self.combo_keep)
        self.input_block = QLineEdit()
        self.input_block.setPlaceholderText(tr("用逗号分开，例如 微信, 工作报告"))
        self.input_block.editingFinished.connect(self._on_block)
        box.row("不记录这些窗口", self.input_block, hint="标题或软件名里有这些词就跳过。")
        lay.addWidget(box)

        # -------- tags
        box = Card("这段时间的我")
        v = QVBoxLayout()
        row = QHBoxLayout()
        self.combo_period = Combo()
        for text, key in PERIODS:
            self.combo_period.addItem(text, key)
        self.combo_period.setCurrentIndex(1)
        self.combo_period.currentIndexChanged.connect(self.refresh)
        self.combo_period.setFixedWidth(100 if original() else 130)
        self.lbl_total = QLabel()
        row.addWidget(self.lbl_total)
        row.addStretch()
        row.addWidget(self.combo_period)
        v.addLayout(row)
        self.chips = QWidget()
        self.chips_lay = QHBoxLayout(self.chips)
        self.chips_lay.setContentsMargins(0, 4, 0, 4)
        self.chips_lay.setSpacing(6)
        v.addWidget(self.chips)
        lbl = QLabel(tr("标签由本地统计得出，不使用 AI。以后会加入由 AI 整理的兴趣标签。"))
        lbl.setStyleSheet(HINT)
        v.addWidget(lbl)
        box.wide(v)
        lay.addWidget(box)

        # -------- rankings
        box = Card("看过的内容")
        v = QVBoxLayout()
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels([tr("内容"), tr("来源"), tr("时长"), tr("次数")])
        self.tree.setMinimumHeight(300)
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 110)
        self.tree.setColumnWidth(2, 100)
        self.tree.itemSelectionChanged.connect(self._on_select)
        v.addWidget(self.tree)
        row = QHBoxLayout()
        self.btn_delete = QPushButton(tr("删除这条"))
        self.btn_delete.setObjectName("SecondaryBtn")
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_never = QPushButton(tr("删除并以后不记录"))
        self.btn_never.setObjectName("SecondaryBtn")
        self.btn_never.clicked.connect(lambda: self._delete_selected(block=True))
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_never)
        row.addStretch()
        v.addLayout(row)
        self.lbl_apps = QLabel()
        self.lbl_apps.setWordWrap(True)
        self.lbl_apps.setStyleSheet(HINT)
        v.addWidget(self.lbl_apps)
        box.wide(v)
        lay.addWidget(box)

        # -------- day chart
        box = Card("一天里什么时候最活跃")
        v = QVBoxLayout()
        self.chart = HourChart()
        v.addWidget(self.chart)
        lbl = QLabel(tr("紫色是 23 点到 5 点。"))
        lbl.setStyleSheet(HINT)
        v.addWidget(lbl)
        box.wide(v)
        lay.addWidget(box)

        # -------- data
        row = QHBoxLayout()
        for text, fn, secondary in ((tr("刷新"), self.refresh, True), (tr("导出…"), self._export, True),
                                    (tr("打开数据文件夹"), self._open_folder, True), (tr("清空全部记录"), self._clear, True)):
            b = QPushButton(text)
            if secondary:
                b.setObjectName("SecondaryBtn")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(outside)
        self.load()

    # ------------------------------------------------------------------ settings
    def load(self):
        self._loading = True
        self.chk_enabled.setChecked(bool(self.config_mgr.get("activity_log_enabled", False)))
        days = int(self.config_mgr.get("activity_retention_days", 90) or 0)
        idx = next((i for i, (_t, d) in enumerate(RETENTION) if d == days), 1)
        self.combo_keep.setCurrentIndex(idx)
        self.input_block.setText(self._listed(self.log.blocklist()))
        self._loading = False
        self._update_state()

    @staticmethod
    def _listed(words) -> str:
        return ("，" if original() else ", ").join(words)

    def _save(self, **kw):
        self.config_mgr.save(kw)
        self._update_state()

    def _update_state(self):
        if not self.config_mgr.get("enable_persistent_memory", True):
            text = tr("「说话与互动」里的「记住聊过的事」关着，所以现在不会记录。")
        elif self.config_mgr.get("activity_log_enabled", False):
            text = tr("正在记录，只保存在这台电脑上。")
        else:
            text = tr("没有在记录。下面显示的是以前记下的内容（如果有）。")
        self.lbl_state.setText(text)

    def _on_enabled(self, on: bool):
        if self._loading:
            return
        if on:
            ret = QMessageBox.question(self, tr("打开「我的标签」"), tr(CONSENT),
                                       QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                       QMessageBox.StandardButton.No)
            if ret != QMessageBox.StandardButton.Yes:
                self._loading = True
                self.chk_enabled.setChecked(False)
                self._loading = False
                return
        else:
            self.log.feed({})
        self._save(activity_log_enabled=bool(on))

    def _on_keep(self):
        if not self._loading:
            self._save(activity_retention_days=int(self.combo_keep.currentData()))

    def _on_block(self):
        if self._loading:
            return
        words = [w.strip() for w in self.input_block.text().replace("，", ",").split(",") if w.strip()]
        if words != self.log.blocklist():
            self._save(activity_blocklist=words)

    # ------------------------------------------------------------------ data
    def refresh(self):
        period = self.combo_period.currentData() or "week"
        try:
            st = self.log.stats(period)
            tags = self.log.local_tags(period)
            hours = self.log.hourly(period)
        except Exception as e:
            self.lbl_total.setText(tr("读取失败：{e}", e=e))
            return
        self.lbl_total.setText(tr("共 {time}", time=format_duration(st["total"])) if st["total"] else "")
        while self.chips_lay.count():
            w = self.chips_lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        if tags:
            for label, why in tags:
                chip = QLabel(label)
                chip.setStyleSheet(CHIP)
                chip.setToolTip(why)
                self.chips_lay.addWidget(chip)
        else:
            hint = QLabel(tr("记满 1 小时后会出现标签。") if self.config_mgr.get("activity_log_enabled", False)
                          else tr("打开上面的记录开关，用一段时间后这里会出现你的标签。"))
            hint.setStyleSheet(HINT)
            self.chips_lay.addWidget(hint)
        self.chips_lay.addStretch()

        self.tree.clear()
        for scene in SCENES:
            items = st["top"].get(scene) or []
            if not items:
                continue
            head = QTreeWidgetItem([f"{tr(SCENE_TITLES[scene])} ({len(items)})", "", format_duration(st["by_scene"][scene]), ""])
            f = head.font(0)
            f.setBold(True)
            head.setFont(0, f)
            self.tree.addTopLevelItem(head)
            for d in items:
                it = QTreeWidgetItem([d["content"], d["source"], format_duration(d["secs"]), str(d["n"])])
                it.setToolTip(0, d["content"])
                it.setData(0, Qt.ItemDataRole.UserRole, (d["scene"], d["source"], d["content"]))
                head.addChild(it)
            head.setExpanded(True)
        if not self.tree.topLevelItemCount():
            self.tree.addTopLevelItem(QTreeWidgetItem([tr("还没有记录"), "", "", ""]))
        apps = joined(f"{a['name']} {format_duration(a['secs'])}" for a in st["apps"][:8])
        self.lbl_apps.setText(tr("常用软件：{apps}", apps=apps) if apps else "")
        self.chart.set_values(hours)
        self._on_select()

    def _selected(self):
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it else None

    def _on_select(self):
        ok = self._selected() is not None
        self.btn_delete.setEnabled(ok)
        self.btn_never.setEnabled(ok)

    def _delete_selected(self, block: bool = False):
        key = self._selected()
        if not key:
            return
        scene, source, content = key
        try:
            self.log.delete_item(scene, source, content)
        except Exception as e:                  # an exception escaping a Qt slot would abort the whole app
            QMessageBox.warning(self, tr("删除失败"), str(e))
            return
        if block:
            words = self.log.blocklist()
            if content not in words:
                words.append(content)
                self._save(activity_blocklist=words)
                self._loading = True
                self.input_block.setText(self._listed(words))
                self._loading = False
        self.refresh()

    def _export(self):
        path, _f = QFileDialog.getSaveFileName(self, tr("导出我的标签"), os.path.join(os.path.expanduser("~"), tr("我的标签.md")),
                                               "Markdown (*.md);;JSON (*.json)")
        if not path:
            return
        try:
            self.log.export(path, self.combo_period.currentData() or "all")
            QMessageBox.information(self, tr("已导出"), tr("已保存到：\n{path}", path=path))
        except Exception as e:
            QMessageBox.warning(self, tr("导出失败"), str(e))

    def _open_folder(self):
        folder = os.path.dirname(os.path.abspath(self.log.path))
        try:
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception as e:
            QMessageBox.warning(self, tr("打不开"), str(e))

    def _clear(self):
        ret = QMessageBox.question(self, tr("清空全部记录"), tr("确定要删除所有记下的内容吗？删除后无法恢复。\n（记录开关保持不变）"),
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                   QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            try:
                self.log.clear()
            except Exception as e:
                QMessageBox.warning(self, tr("清空失败"), str(e))
            self.refresh()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()
        self.refresh()
