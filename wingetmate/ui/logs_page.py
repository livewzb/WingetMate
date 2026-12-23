"""History / logs page."""
from __future__ import annotations

import os
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QStackedLayout,
    QVBoxLayout, QWidget,
)

from wingetmate.core.paths import logs_dir
from wingetmate.ui import theme
from wingetmate.ui.common import PageHeader, ScrollColumn, clear_layout
from wingetmate.ui.widgets import (
    DialogHeader, ElidedLabel, EmptyState, make_button, make_chip, repolish,
)

_KIND_LABEL = {
    "check": "检查",
    "winget-install": "winget 安装",
    "winget-upgrade": "winget 更新",
    "rule-update": "官网规则",
    "rule-install": "官网规则",
    "auto-update": "自动更新",
}
_OP_KINDS = {"winget-install", "winget-upgrade", "rule-update", "rule-install", "auto-update"}


class OutputDialog(QDialog):
    def __init__(self, title: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(720, 520)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        lay.addWidget(DialogHeader(title, "只读任务输出，可复制全部内容排查问题。"))
        self.edit = QPlainTextEdit()
        self.edit.setReadOnly(True)
        self.edit.setPlainText(text or "（没有输出）")
        self.edit.setStyleSheet("font-family: 'Cascadia Mono', Consolas, monospace; font-size: 12px;")
        lay.addWidget(self.edit, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.copy_btn = make_button("复制全部", "secondary", icon_name="copy")
        self.copy_btn.clicked.connect(self._copy)
        close = make_button("关闭", "primary")
        close.clicked.connect(self.accept)
        row.addWidget(self.copy_btn)
        row.addWidget(close)
        lay.addLayout(row)

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.edit.toPlainText())
        self.copy_btn.setText("已复制")


class LogRow(QFrame):
    output_requested = Signal(dict)

    def __init__(self, entry: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.entry = entry
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(12)

        ok = bool(entry.get("ok", True))
        bubble = QLabel()
        bubble.setFixedSize(32, 32)
        bubble.setAlignment(Qt.AlignmentFlag.AlignCenter)
        color = theme.GREEN if ok else theme.RED
        soft = theme.GREEN_SOFT if ok else theme.RED_SOFT
        bubble.setStyleSheet(f"background: {soft}; border-radius: 16px; border: none;")
        bubble.setPixmap(theme.svg_pixmap("check" if ok else "x", color, 16))
        lay.addWidget(bubble, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        title = ElidedLabel(entry.get("title", ""))
        title.setStyleSheet("font-size: 13px; font-weight: 500; color: #EDF2F8; background: transparent;")
        top.addWidget(title, 1)
        kind = entry.get("kind", "")
        top.addWidget(make_chip(_KIND_LABEL.get(kind, kind or "记录"), "blue" if ok else "red"))
        col.addLayout(top)
        detail = entry.get("detail", "")
        if detail:
            d = QLabel(detail)
            d.setWordWrap(True)
            d.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px; background: transparent;")
            col.addWidget(d)
        if entry.get("output"):
            link = make_button("查看输出", "link", size="sm")
            link.clicked.connect(lambda: self.output_requested.emit(self.entry))
            lr = QHBoxLayout()
            lr.setContentsMargins(0, 2, 0, 0)
            lr.addWidget(link, 0, Qt.AlignmentFlag.AlignLeft)
            lr.addStretch(1)
            col.addLayout(lr)
        lay.addLayout(col, 1)

        ts = float(entry.get("ts", 0) or 0)
        t_lbl = QLabel(entry.get("time", "") if not ts else time.strftime("%m-%d %H:%M:%S", time.localtime(ts)))
        t_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; background: transparent;")
        t_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        t_lbl.setFixedWidth(104)
        lay.addWidget(t_lbl)


class LogsPage(QWidget):
    def __init__(self, state, mw, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.mw = mw
        self.filter = "all"
        self._filter_btns: dict[str, object] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)

        self.header = PageHeader("运行日志", "记录每次检查、安装、更新与自动任务的结果，最多保留最近 300 条")
        btn_dir = make_button("打开日志目录", "secondary", icon_name="folder")
        btn_dir.clicked.connect(self._open_log_dir)
        btn_clear = make_button("清空日志", "secondary", icon_name="trash")
        btn_clear.clicked.connect(self._clear)
        self.header.add_action(btn_dir)
        self.header.add_action(btn_clear)
        root.addWidget(self.header)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        for key, label in (("all", "全部"), ("ops", "安装与更新"), ("check", "检查与自动"), ("failed", "仅失败")):
            b = make_button(label)
            b.setProperty("filter", True)
            b.setProperty("active", key == self.filter)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self._filter_btns[key] = b
            filters.addWidget(b)
        filters.addStretch(1)
        root.addLayout(filters)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.stack = QStackedLayout()
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.list_wrap = QWidget()
        lw = QVBoxLayout(self.list_wrap)
        lw.setContentsMargins(0, 0, 0, 0)
        self.scroll = ScrollColumn(margins=(8, 8, 8, 8), spacing=2)
        lw.addWidget(self.scroll)
        self.stack.addWidget(self.list_wrap)
        self.empty_wrap = QWidget()
        el = QVBoxLayout(self.empty_wrap)
        el.setContentsMargins(0, 0, 0, 0)
        self.empty_state = EmptyState("history", "还没有运行记录",
                                      "检查更新、安装软件或更新官网规则后，结果都会记录在这里，方便回看每次操作。")
        el.addWidget(self.empty_state)
        self.stack.addWidget(self.empty_wrap)
        cl.addLayout(self.stack, 1)
        root.addWidget(card, 1)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(50)
        self._refresh_timer.timeout.connect(self._rebuild)
        state.changed.connect(self._on_changed)
        state.task_finished.connect(lambda: self._refresh_timer.start())
        self._rebuild()

    def _on_changed(self, topic: str) -> None:
        if topic == "history":
            self._refresh_timer.start()

    def _set_filter(self, key: str) -> None:
        self.filter = key
        for k, b in self._filter_btns.items():
            b.setProperty("active", k == key)
            repolish(b)
        self._rebuild()

    def _filtered(self) -> list[dict]:
        entries = self.state.history.entries
        if self.filter == "failed":
            return [e for e in entries if not e.get("ok", True)]
        if self.filter == "ops":
            return [e for e in entries if e.get("kind") in _OP_KINDS]
        if self.filter == "check":
            return [e for e in entries if e.get("kind") in ("check", "auto-update")]
        return entries

    def _rebuild(self) -> None:
        entries = self.state.history.entries
        counts = {
            "all": len(entries),
            "ops": sum(1 for e in entries if e.get("kind") in _OP_KINDS),
            "check": sum(1 for e in entries if e.get("kind") in ("check", "auto-update")),
            "failed": sum(1 for e in entries if not e.get("ok", True)),
        }
        labels = {"all": "全部", "ops": "安装与更新", "check": "检查与自动", "failed": "仅失败"}
        for k, b in self._filter_btns.items():
            b.setText(f"{labels[k]} {counts[k]}" if counts[k] else labels[k])
        rows = self._filtered()
        if rows:
            self.stack.setCurrentWidget(self.list_wrap)
            clear_layout(self.scroll.vbox)
            for e in rows:
                row = LogRow(e)
                row.output_requested.connect(self._show_output)
                self.scroll.vbox.addWidget(row)
            self.scroll.vbox.addStretch(1)
        else:
            self.stack.setCurrentWidget(self.empty_wrap)
            if entries:
                self.empty_state.set_text("这个分类下还没有记录", "切换到「全部」查看其它运行记录。")
            else:
                self.empty_state.set_text("还没有运行记录",
                                          "检查更新、安装软件或更新官网规则后，结果都会记录在这里，方便回看每次操作。")

    def _show_output(self, entry: dict) -> None:
        dlg = OutputDialog(entry.get("title", "输出"), entry.get("output", ""), self)
        dlg.exec()

    def _open_log_dir(self) -> None:
        os.startfile(str(logs_dir()))

    def _clear(self) -> None:
        if not self.state.history.entries:
            return
        box = QMessageBox(self)
        box.setWindowTitle("清空日志")
        box.setText("确定清空全部运行日志吗？")
        box.setInformativeText("此操作不可撤销，不影响已安装的软件和规则。")
        b_yes = box.addButton("清空", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_yes:
            self.state.history.clear()
            self.state.changed.emit("history")
            self.mw.show_toast("日志已清空", "info")
