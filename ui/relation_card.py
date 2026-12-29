"""人设 → 你们的关系: what she is to the user and what she calls them (brain/relationship.py)."""
from __future__ import annotations

from PyQt6.QtWidgets import QLineEdit, QTextEdit

from brain import relationship
from lang import room, tr
from .settings_kit import Card, Combo


class RelationCard(Card):
    def __init__(self):
        super().__init__("你们的关系")
        self.combo_kind = Combo(*((k.title, key) for key, k in relationship.KINDS.items()))
        self.combo_kind.currentIndexChanged.connect(self._fit)
        self.row("她是你的", self.combo_kind)
        self.txt_custom = QTextEdit()
        self.txt_custom.setFixedHeight(76)
        self.txt_custom.setPlaceholderText(tr("例如：你是跟我合租的学妹，有点怕生，熟了以后话很多。"))
        self.row_custom = self.wide(self.txt_custom)
        self.input_address = QLineEdit()
        self.input_address.setMaxLength(room(relationship.MAX_ADDRESS))
        self.row("她怎么叫你", self.input_address, hint="提醒、聊天和日志里都这样叫。用了下面的「完全自己写」时，只有这个称呼还有效。")
        self._fit()

    def _fit(self, *_):
        kind = self.combo_kind.currentData()
        self.row_custom.setVisible(kind == "custom")
        self.input_address.setPlaceholderText(tr("留空就叫「{address}」", address=tr(relationship.KINDS[kind].address)))

    def load(self, cfg):
        self.combo_kind.setCurrentIndex(max(0, self.combo_kind.findData(cfg.get("relationship", "master"))))
        self.txt_custom.setPlainText(str(cfg.get("relationship_custom", "") or ""))
        self.input_address.setText(str(cfg.get("user_address", "") or ""))
        self._fit()

    def values(self) -> dict:
        return {"relationship": self.combo_kind.currentData(),
                "relationship_custom": self.txt_custom.toPlainText().strip()[:relationship.MAX_CUSTOM],
                "user_address": relationship.clean_address(self.input_address.text())}
