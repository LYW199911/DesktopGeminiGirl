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
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QGroupBox, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QTreeWidget,
                             QTreeWidgetItem, QVBoxLayout, QWidget)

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

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        content = QWidget()
        lay = QVBoxLayout(content)
        lay.setSpacing(14)

        # -------- recording
        box = QGroupBox("记录设置")
        g = QGridLayout(box)
        self.chk_enabled = QCheckBox("记录我看了什么、玩了多久（只保存在本机）")
        self.chk_enabled.toggled.connect(self._on_enabled)
        g.addWidget(self.chk_enabled, 0, 0, 1, 2)
        self.lbl_state = QLabel()
        self.lbl_state.setWordWrap(True)
        self.lbl_state.setStyleSheet(HINT)
        g.addWidget(self.lbl_state, 1, 0, 1, 2)
        g.addWidget(QLabel("明细保留:"), 2, 0)
        self.combo_keep = QComboBox()
        for text, days in RETENTION:
            self.combo_keep.addItem(text, days)
        self.combo_keep.currentIndexChanged.connect(self._on_keep)
        g.addWidget(self.combo_keep, 2, 1)
        g.addWidget(QLabel("不记录包含这些词的窗口:"), 3, 0)
        self.input_block = QLineEdit()
        self.input_block.setPlaceholderText("用逗号分隔，例如: 微信, 工作报告, 某个网站")
        self.input_block.editingFinished.connect(self._on_block)
        g.addWidget(self.input_block, 3, 1)
        lay.addWidget(box)

        # -------- tags
        box = QGroupBox("我的标签")
        v = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("时间范围:"))
        self.combo_period = QComboBox()
        for text, key in PERIODS:
            self.combo_period.addItem(text, key)
        self.combo_period.setCurrentIndex(1)
        self.combo_period.currentIndexChanged.connect(self.refresh)
        row.addWidget(self.combo_period)
        row.addStretch()
        self.lbl_total = QLabel()
        row.addWidget(self.lbl_total)
        v.addLayout(row)
        self.chips = QWidget()
        self.chips_lay = QHBoxLayout(self.chips)
        self.chips_lay.setContentsMargins(0, 4, 0, 4)
        self.chips_lay.setSpacing(6)
        v.addWidget(self.chips)
        lbl = QLabel("标签由本地统计得出，不使用 AI。以后会加入由 AI 整理的兴趣标签。")
        lbl.setStyleSheet(HINT)
        v.addWidget(lbl)
        lay.addWidget(box)

        # -------- rankings
        box = QGroupBox("看过的内容")
        v = QVBoxLayout(box)
        self.tree = QTreeWidget()
        self.tree.setColumnCount(4)
        self.tree.setHeaderLabels(["内容", "来源", "时长", "次数"])
        self.tree.setMinimumHeight(300)
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 110)
        self.tree.setColumnWidth(2, 100)
        self.tree.itemSelectionChanged.connect(self._on_select)
        v.addWidget(self.tree)
        row = QHBoxLayout()
        self.btn_delete = QPushButton("删除这条")
        self.btn_delete.setObjectName("SecondaryBtn")
        self.btn_delete.clicked.connect(self._delete_selected)
        self.btn_never = QPushButton("删除并以后不记录")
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
        lay.addWidget(box)

        # -------- day chart
        box = QGroupBox("一天里什么时候最活跃")
        v = QVBoxLayout(box)
        self.chart = HourChart()
        v.addWidget(self.chart)
        lbl = QLabel("紫色是 23 点到 5 点。")
        lbl.setStyleSheet(HINT)
        v.addWidget(lbl)
        lay.addWidget(box)

        # -------- data
        row = QHBoxLayout()
        for text, fn, secondary in (("刷新", self.refresh, True), ("导出…", self._export, True),
                                    ("打开数据文件夹", self._open_folder, True), ("清空全部记录", self._clear, True)):
            b = QPushButton(text)
            if secondary:
                b.setObjectName("SecondaryBtn")
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        lay.addStretch()

        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.load()

    # ------------------------------------------------------------------ settings
    def load(self):
        self._loading = True
        self.chk_enabled.setChecked(bool(self.config_mgr.get("activity_log_enabled", False)))
        days = int(self.config_mgr.get("activity_retention_days", 90) or 0)
        idx = next((i for i, (_t, d) in enumerate(RETENTION) if d == days), 1)
        self.combo_keep.setCurrentIndex(idx)
        self.input_block.setText("，".join(self.log.blocklist()))
        self._loading = False
        self._update_state()

    def _save(self, **kw):
        self.config_mgr.save(kw)
        self._update_state()

    def _update_state(self):
        if not self.config_mgr.get("enable_persistent_memory", True):
            text = "「核心与感知」里的长期记忆关着，所以现在不会记录。"
        elif self.config_mgr.get("activity_log_enabled", False):
            text = f"正在记录。数据文件：{self.log.path}"
        else:
            text = "没有在记录。下面显示的是以前记下的内容（如果有）。"
        self.lbl_state.setText(text)

    def _on_enabled(self, on: bool):
        if self._loading:
            return
        if on:
            ret = QMessageBox.question(self, "打开「我的标签」", CONSENT,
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
            self.lbl_total.setText(f"读取失败：{e}")
            return
        self.lbl_total.setText(f"共 {format_duration(st['total'])}" if st["total"] else "")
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
            hint = QLabel("记满 1 小时后会出现标签。" if self.config_mgr.get("activity_log_enabled", False)
                          else "打开上面的记录开关，用一段时间后这里会出现你的标签。")
            hint.setStyleSheet(HINT)
            self.chips_lay.addWidget(hint)
        self.chips_lay.addStretch()

        self.tree.clear()
        for scene in SCENES:
            items = st["top"].get(scene) or []
            if not items:
                continue
            head = QTreeWidgetItem([f"{SCENE_TITLES[scene]}（{len(items)}）", "", format_duration(st["by_scene"][scene]), ""])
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
            self.tree.addTopLevelItem(QTreeWidgetItem(["还没有记录", "", "", ""]))
        apps = "、".join(f"{a['name']} {format_duration(a['secs'])}" for a in st["apps"][:8])
        self.lbl_apps.setText(f"常用软件：{apps}" if apps else "")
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
            QMessageBox.warning(self, "删除失败", str(e))
            return
        if block:
            words = self.log.blocklist()
            if content not in words:
                words.append(content)
                self._save(activity_blocklist=words)
                self._loading = True
                self.input_block.setText("，".join(words))
                self._loading = False
        self.refresh()

    def _export(self):
        path, _f = QFileDialog.getSaveFileName(self, "导出我的标签", os.path.expanduser("~/我的标签.md"),
                                               "Markdown (*.md);;JSON (*.json)")
        if not path:
            return
        try:
            self.log.export(path, self.combo_period.currentData() or "all")
            QMessageBox.information(self, "已导出", f"已保存到：\n{path}")
        except Exception as e:
            QMessageBox.warning(self, "导出失败", str(e))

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
            QMessageBox.warning(self, "打不开", str(e))

    def _clear(self):
        ret = QMessageBox.question(self, "清空全部记录", "确定要删除所有记下的内容吗？删除后无法恢复。\n（记录开关保持不变）",
                                   QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                   QMessageBox.StandardButton.No)
        if ret == QMessageBox.StandardButton.Yes:
            try:
                self.log.clear()
            except Exception as e:
                QMessageBox.warning(self, "清空失败", str(e))
            self.refresh()

    def showEvent(self, e):
        super().showEvent(e)
        self.load()
        self.refresh()
