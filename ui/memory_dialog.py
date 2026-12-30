"""Settings → "她记得的事": everything in brain/long_memory.py, to look through, add to or delete."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
                             QPushButton, QTabBar, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from brain.long_memory import MAX_LEN, LongMemory
from brain.relationship import about
from lang import room, tr

EVERYTHING_CONSENT = (
    "打开后，哈Gemi 会尽量把看到、听到的都记下来，慢慢形成你的用户画像：\n\n"
    "· 她看到的：游戏里用的队伍和进度、看过的视频、关注的 UP 主、在追的内容等。下次再看到，她能发现哪里变了。\n"
    "· 你告诉她的：称呼、生日、工作、作息这类个人信息也会记。\n"
    "· 账号密码、验证码、银行卡号、证件号码不会记；聊天软件、邮箱、网银、无痕窗口里的内容不会从屏幕上记。\n\n"
    "【保存在哪里】\n"
    "只保存在你这台电脑上，是没有加密的普通文件。本软件没有服务器，不会把它上传给作者或任何云端。"
    "你可以随时查看、删除，或者关掉。\n\n"
    "【免责声明】\n"
    "她说话靠的是你自己选择的 AI 服务（Gemini、Antigravity、自定义接口等）。每次说话时，屏幕截图、你说的话"
    "和相关的几条记忆会作为请求发给该服务；开了云端语音的话，要朗读或识别的内容也会发给语音服务。"
    "这些第三方怎样保存和使用数据（包括是否用于训练），由它们自己的条款决定，本软件无法控制，也不对此承担责任。"
    "不希望第三方看到的内容，请不要告诉她，也不要在开着自动感知时显示在屏幕上。")
# kind: (tab, first column, last column, hint, input placeholder or "", what the empty list says)
PAGES = {
    "user": ("你告诉她的", "记得的事", "哪天说的",
             "你跟她说话时，她会挑值得记的事记下来：喜好、计划、约定、日子。直接跟她说“忘掉这件事”也行。",
             "手动加一条，例如: 主人喜欢喝冰美式", "还没有，跟她聊聊你的喜好或计划吧"),
    "self": ("她的性格", "她慢慢养成的样子", "哪天学的",
             "你说过希望她怎么说话、是什么性格，或者喜欢、嫌弃她哪句话，她会记在这里，并慢慢修正自己。\n"
             "用默认人设（任何一个性格预设）时生效；填了「人设」里的「完全自己写」就完全按你写的来，清空后这里的又会生效。",
             "手动加一条，例如: 多撒娇，少说教", "还没有，直接告诉她你希望她怎么说话吧"),
    "seen": ("她看到的", "看到的事", "哪天看到",
             "她看你的屏幕说话时顺手记下的：队伍、进度、看过的视频、关注的 UP 主。变过的会留着以前的几次（鼠标停在上面可以看）。\n"
             "她只在开口评论的那一刻看屏幕，所以不会每件事都记到，也可能认错。",
             "", "还没有。需要在设置里打开「让她记事」，并同意它的说明"),
}


class MemoryDialog(QDialog):
    def __init__(self, parent=None, memory: LongMemory = None):
        super().__init__(parent)
        self.memory = memory or LongMemory.instance()
        self.setWindowTitle(tr("她记得的事"))
        self.resize(640, 460)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        for kind, page in PAGES.items():
            self.tabs.setTabData(self.tabs.addTab(tr(page[0])), kind)
        lay.addWidget(self.tabs)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: #a49cb8; font-size: 11px;")
        lay.addWidget(self.hint)

        self.list = QTreeWidget()
        self.list.setRootIsDecorated(False)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.header().setStretchLastSection(False)
        self.list.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.list.setColumnWidth(1, 105)
        self.list.setColumnWidth(2, 105)
        self.list.itemSelectionChanged.connect(self._on_select)
        lay.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setMaxLength(room(MAX_LEN))
        self.input.returnPressed.connect(self._add)
        row.addWidget(self.input, 1)
        self.btn_add = QPushButton(tr("添加"))
        self.btn_add.clicked.connect(self._add)
        row.addWidget(self.btn_add)
        lay.addLayout(row)

        row = QHBoxLayout()
        self.btn_delete = QPushButton(tr("删除选中"))
        self.btn_delete.clicked.connect(self._delete)
        self.btn_clear = QPushButton(tr("忘掉这一页"))
        self.btn_clear.clicked.connect(self._clear)
        self.btn_clear_all = QPushButton(tr("全部忘掉…"))
        self.btn_clear_all.setToolTip(tr("连最近的聊天和点评一起忘掉，回到初次见面。"))
        self.btn_clear_all.clicked.connect(self._clear_all)
        self.lbl_state = QLabel()
        close = QPushButton(tr("关闭"))
        close.clicked.connect(self.accept)
        for b in (self.btn_add, self.btn_delete, self.btn_clear, self.btn_clear_all, close):
            b.setObjectName("SecondaryBtn")
            b.setAutoDefault(False)
        row.addWidget(self.btn_delete)
        row.addWidget(self.btn_clear)
        row.addWidget(self.btn_clear_all)
        row.addWidget(self.lbl_state, 1, Qt.AlignmentFlag.AlignCenter)
        row.addWidget(close)
        lay.addLayout(row)
        self.tabs.currentChanged.connect(self.refresh)
        self.refresh()

    def kind(self) -> str:
        return self.tabs.tabData(self.tabs.currentIndex())

    def refresh(self, *_):
        _, head, when, hint, placeholder, empty = map(tr, PAGES[self.kind()])
        keeps = (tr("密码、验证码、卡号和证件号码不会存。") if self.memory.everything()
                 else tr("姓名、证件、卡号、密码、住址、收入、健康这类内容不会存。"))
        self.hint.setText(tr("{hint}\n文件只存在你的电脑上；她说话时会把相关的几条发给你选的 AI。{keeps}", hint=hint, keeps=keeps))
        self.list.setHeaderLabels([head, tr("日期"), when])
        self.list.setColumnHidden(1, self.kind() != "user")
        self.input.setVisible(bool(placeholder))
        self.btn_add.setVisible(bool(placeholder))
        self.input.setPlaceholderText(about(placeholder))
        self.list.clear()
        notes = self.memory.all(self.kind())
        for n in notes:
            text = f"{n['topic']} · {n['item']}：{n['text']}" if self.kind() == "seen" else about(n["text"])
            day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))
            item = QTreeWidgetItem([text, n.get("due", ""), day(n["created"])])
            item.setData(0, Qt.ItemDataRole.UserRole, n["id"])
            item.setToolTip(0, "\n".join([text] + [f"{day(w['at'])}：{w['text']}" for w in n.get("was", [])]))
            self.list.addTopLevelItem(item)
        self.lbl_state.setText(tr("共 {n} 条", n=len(notes)) if notes else empty)
        self.btn_clear.setEnabled(bool(notes))
        self._on_select()

    def _on_select(self):
        self.btn_delete.setEnabled(bool(self.list.selectedItems()))

    def _add(self):
        text = self.input.text().strip()
        if not text:
            return
        if self.memory.add(text, kind=self.kind()):
            self.input.clear()
            self.refresh()
        else:
            self.lbl_state.setText(tr("没有存：太短、已经记得，或者像是隐私内容"))

    def _delete(self):
        for item in self.list.selectedItems():
            self.memory.remove(item.data(0, Qt.ItemDataRole.UserRole))
        self.refresh()

    def _clear(self):
        yes = QMessageBox.StandardButton.Yes
        if QMessageBox.question(self, tr("忘掉这一页"), tr("让她忘掉「{page}」里的所有事吗？不能恢复。", page=tr(PAGES[self.kind()][0])),
                                yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == yes:
            self.memory.clear(self.kind())
            self.refresh()

    def _clear_all(self):
        yes = QMessageBox.StandardButton.Yes
        if QMessageBox.question(self, tr("全部忘掉"), tr("让她忘掉所有事吗？包括最近的聊天和点评、你告诉她的、她看到的，还有她养成的性格。不能恢复。"),
                                yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) == yes:
            from brain.context_memory import ContextMemoryManager
            ContextMemoryManager().clear()
            self.memory.clear()
            self.refresh()
