"""Shows what she would change in the user's code. Nothing is written unless the user presses the first button."""
import html
from typing import Callable, Optional

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout

from brain import code_ideas

YES, OTHER, NO = "yes", "other", "no"

_STYLE = """
QDialog { background-color: #1a162b; border: 2px solid #ff7aa6; }
QLabel { color: #ffffff; font-size: 14px; }
QLabel#small { color: #a9a0c0; font-size: 12px; }
QTextBrowser { background-color: #120f1f; color: #d8d3e6; border: 1px solid #3a3158; border-radius: 8px; }
QPushButton { background-color: #2f2847; color: #ffffff; border: 1px solid #5b4f86; border-radius: 8px; padding: 7px 16px; font-size: 14px; }
QPushButton:hover { background-color: #43396a; }
QPushButton#go { background-color: #ff4e88; border: 1px solid #ff4e88; font-weight: bold; }
"""
_FONT = "font-family:Consolas,Menlo,'Microsoft YaHei UI','PingFang SC',monospace; font-size:13px;"
_ROW = {" ": ("", "#8f87a8"), "-": ("background-color:#4a1f30;", "#ff9db4"), "+": ("background-color:#173d2c;", "#8ff0b8")}


def diff_html(idea: code_ideas.Idea) -> str:
    rows = []
    for tag, number, text in code_ideas.diff(idea):
        back, color = _ROW[tag]
        code = html.escape(text.expandtabs(4)) or " "
        rows.append(f'<tr><td width="1%" style="color:#6b6385;{back}{_FONT}" align="right">&nbsp;{number}&nbsp;</td>'
                    f'<td width="99%" style="{back}"><pre style="margin:0; {_FONT} color:{color};">{"&nbsp;" if tag == " " else tag} {code}</pre></td></tr>')
    return '<table cellspacing="0" cellpadding="1" width="100%">' + "".join(rows) + "</table>"


class CodeIdeaDialog(QDialog):
    """answered(YES | OTHER | NO), once; closing the window is a no."""

    def __init__(self, idea: code_ideas.Idea, answered: Callable[[str], None], near: Optional[QPoint] = None):
        super().__init__(None, Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowCloseButtonHint)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)      # the user may be typing in the editor
        self.setWindowTitle("她想改您的代码")
        self.setStyleSheet(_STYLE)
        self._answered: Optional[Callable[[str], None]] = answered
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        self.line = QLabel(idea.line)
        self.where = QLabel(f"{'正经建议' if idea.serious else '哈基米式改法，不保证变好'}　·　{idea.source.name}，第 {idea.start + 1} 行起")
        self.where.setObjectName("small")
        self.view = QTextBrowser()
        self.view.setOpenLinks(False)
        self.view.setLineWrapMode(QTextBrowser.LineWrapMode.NoWrap)
        self.view.setHtml(diff_html(idea))
        self.note = QLabel("红色是原来的，绿色是她想改成的。您点同意才会写进文件，改之前会先备份，改完也能改回来。"
                           + ("程序只检查过语法，没有运行过。" if code_ideas.checked(idea) else "这种文件程序没法检查语法，请自己看一眼。"))
        self.note.setObjectName("small")
        for label in (self.line, self.where, self.note):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
        for w in (self.line, self.where, self.view, self.note):
            lay.addWidget(w, 1 if w is self.view else 0)
        row = QHBoxLayout()
        row.addStretch()
        self.buttons = {}
        for answer, text in ((NO, "不许改"), (OTHER, "换一个"), (YES, "就按你的改")):
            b = self.buttons[answer] = QPushButton(text)
            b.setAutoDefault(False)                 # Enter must not agree to anything
            b.clicked.connect(lambda _=False, a=answer: self.finish(a))
            row.addWidget(b)
        self.buttons[YES].setObjectName("go")
        lay.addLayout(row)
        screen = (QGuiApplication.screenAt(near) if near else None) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.resize(min(760, g.width() - 40), min(230 + 22 * len(code_ideas.diff(idea)), 620, g.height() - 60))
        self.move(g.center() - self.rect().center())

    def finish(self, answer: str):
        done, self._answered = self._answered, None
        self.hide()
        if done:
            done(answer)
        self.deleteLater()

    def reject(self):                               # Esc
        self.finish(NO)

    def closeEvent(self, event):
        event.accept()
        self.finish(NO)
