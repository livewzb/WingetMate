"""Shared page helpers: header, scroll column, time formatting."""
from __future__ import annotations

import time

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)


def fmt_ts(ts: float, empty: str = "尚未检查") -> str:
    if not ts:
        return empty
    now = time.localtime()
    t = time.localtime(ts)
    if (now.tm_year, now.tm_yday) == (t.tm_year, t.tm_yday):
        return "今天 " + time.strftime("%H:%M", t)
    if time.strftime("%Y%m%d", now) == time.strftime("%Y%m%d", time.localtime(ts + 86400)):
        return "昨天 " + time.strftime("%H:%M", t)
    if now.tm_year == t.tm_year:
        return time.strftime("%m-%d %H:%M", t)
    return time.strftime("%Y-%m-%d %H:%M", t)


def fmt_interval(hours: float) -> str:
    hours = float(hours or 6)
    if hours < 1:
        return f"每 {int(hours * 60)} 分钟"
    if hours == int(hours):
        return f"每 {int(hours)} 小时"
    return f"每 {hours:g} 小时"


class PageHeader(QWidget):
    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        col = QVBoxLayout()
        col.setSpacing(4)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("pageTitle")
        self.subtitle_lbl = QLabel(subtitle)
        self.subtitle_lbl.setObjectName("pageSubtitle")
        self.subtitle_lbl.setWordWrap(True)
        col.addWidget(self.title_lbl)
        col.addWidget(self.subtitle_lbl)
        lay.addLayout(col, 1)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(8)
        lay.addLayout(self.actions)

    def add_action(self, widget: QWidget) -> None:
        self.actions.addWidget(widget, 0, Qt.AlignmentFlag.AlignVCenter)

    def set_subtitle(self, text: str) -> None:
        self.subtitle_lbl.setText(text)


class ScrollColumn(QScrollArea):
    """Transparent vertical scroll area with an inner VBox."""

    def __init__(self, parent: QWidget | None = None, margins: tuple[int, int, int, int] = (0, 0, 0, 0),
                 spacing: int = 12) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.viewport().setAutoFillBackground(False)
        self.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.content = QWidget()
        self.content.setObjectName("scrollContent")
        self.content.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.vbox = QVBoxLayout(self.content)
        self.vbox.setContentsMargins(*margins)
        self.vbox.setSpacing(spacing)
        self.setWidget(self.content)
        self.content.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self._header_layout = None
        self._header_margins: tuple[int, int, int, int] | None = None
        self.verticalScrollBar().rangeChanged.connect(self._sync_header)
        self.viewport().installEventFilter(self)

    # -- header alignment ------------------------------------------------
    def attach_header(self, layout, margins: tuple[int, int, int, int] = (20, 12, 20, 10)) -> None:
        """Keep a table header's columns aligned with the rows inside this scroll area.

        The vertical scrollbar shrinks the viewport, shifting every right-anchored
        column of the rows to the left. Adding the scrollbar gutter to the header's
        right margin keeps header labels and row cells on the same x coordinates.
        """
        self._header_layout = layout
        self._header_margins = tuple(margins)
        self._sync_header()

    def _sync_header(self, *_args) -> None:
        layout = self._header_layout
        if layout is None or self._header_margins is None:
            return
        left, top, right, bottom = self._header_margins
        extra = max(0, self.width() - self.viewport().width())
        layout.setContentsMargins(left, top, right + extra, bottom)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_header()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if obj is self.viewport() and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._sync_header()
        return super().eventFilter(obj, event)


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        else:
            sub = item.layout()
            if sub is not None:
                clear_layout(sub)
