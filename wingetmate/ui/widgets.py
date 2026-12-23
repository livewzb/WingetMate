"""Reusable custom widgets: checkbox, switch, nav item, stat card, toast, empty state."""
from __future__ import annotations

from PySide6.QtCore import (
    Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget,
)

from wingetmate.ui import theme


def repolish(w: QWidget) -> None:
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def set_tone(label: QLabel, tone: str) -> None:
    if label.property("tone") != tone:
        label.setProperty("tone", tone)
        repolish(label)


def make_chip(text: str, tone: str = "muted") -> QLabel:
    lbl = QLabel(text)
    lbl.setProperty("tone", tone)
    lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
    lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return lbl


def make_button(text: str = "", variant: str | None = None, icon_name: str | None = None,
                icon_color: str | None = None, size: str | None = None,
                tooltip: str | None = None) -> QPushButton:
    btn = QPushButton(text)
    if variant:
        btn.setProperty("variant", variant)
    if size:
        btn.setProperty("size", size)
    if icon_name:
        if icon_color is None:
            icon_color = "#FFFFFF" if variant == "primary" else theme.TEXT_2
        icon_size = 15 if size == "sm" else 16
        icon = QIcon()
        icon.addPixmap(theme.svg_pixmap(icon_name, icon_color, icon_size), QIcon.Mode.Normal)
        icon.addPixmap(theme.svg_pixmap(icon_name, "#6B7789" if variant == "primary" else "#4E596B",
                                        icon_size), QIcon.Mode.Disabled)
        btn.setIcon(icon)
        btn.setIconSize(QSize(icon_size, icon_size))
    if tooltip:
        btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    return btn


def make_label(text: str = "", object_name: str | None = None, tone: str | None = None,
               wrap: bool = False, color: str | None = None, size: int | None = None,
               weight: int | None = None) -> QLabel:
    lbl = QLabel(text)
    if object_name:
        lbl.setObjectName(object_name)
    if tone:
        lbl.setProperty("tone", tone)
    if wrap:
        lbl.setWordWrap(True)
    styles = []
    if color:
        styles.append(f"color: {color};")
    if size:
        styles.append(f"font-size: {size}px;")
    if weight:
        styles.append(f"font-weight: {weight};")
    if styles:
        lbl.setStyleSheet(" ".join(styles))
    return lbl


class Check(QWidget):
    """Custom rounded checkbox so it stays crisp on any background."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = bool(checked)
        self._hover = False
        self._enabled = True
        self.setFixedSize(20, 20)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, value: bool, emit: bool = False) -> None:
        value = bool(value)
        if value != self._checked:
            self._checked = value
            self.update()
            if emit:
                self.toggled.emit(value)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802
        self._enabled = bool(enabled)
        super().setEnabled(enabled)
        self.setCursor(Qt.CursorShape.PointingHandCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if not self._enabled:
            return
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._checked = not self._checked
            self.update()
            self.toggled.emit(self._checked)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(1.25, 1.25, 17.5, 17.5)
        if self._checked:
            fill = QColor(theme.ACCENT if self._enabled else "#33415A")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(rect, 5, 5)
            pen = QPen(QColor("#FFFFFF" if self._enabled else "#8C97AA"), 2.0)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            path = QPainterPath()
            path.moveTo(5.6, 10.2)
            path.lineTo(8.7, 13.2)
            path.lineTo(14.5, 6.9)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        else:
            p.setBrush(QColor("#0F141B" if self._enabled else "#11161D"))
            border = QColor(theme.ACCENT if (self._hover and self._enabled) else ("#3D4A5E" if self._enabled else "#2A3340"))
            p.setPen(QPen(border, 1.5))
            p.drawRoundedRect(rect, 5, 5)
        p.end()


class Switch(QWidget):
    """Animated pill toggle switch."""

    toggled = Signal(bool)

    def __init__(self, checked: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._checked = bool(checked)
        self._offset = 1.0 if checked else 0.0
        self._enabled = True
        self._hover = False
        self.setFixedSize(42, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self._anim = QPropertyAnimation(self, b"offset", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _get_offset(self) -> float:
        return self._offset

    def _set_offset(self, value: float) -> None:
        self._offset = float(value)
        self.update()

    offset = Property(float, _get_offset, _set_offset)

    def isChecked(self) -> bool:
        return self._checked

    def setChecked(self, value: bool, emit: bool = False) -> None:  # noqa: N802
        value = bool(value)
        changed = value != self._checked
        self._checked = value
        self._anim.stop()
        self._anim.setStartValue(self._offset)
        self._anim.setEndValue(1.0 if value else 0.0)
        self._anim.start()
        if changed and emit:
            self.toggled.emit(value)

    def setEnabled(self, enabled: bool) -> None:  # noqa: N802
        self._enabled = bool(enabled)
        super().setEnabled(enabled)
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if not self._enabled:
            return
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.setChecked(not self._checked, emit=True)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        track = QRectF(1, 2, 40, 20)
        if self._checked:
            track_color = QColor(theme.ACCENT if self._enabled else "#33415A")
        else:
            track_color = QColor("#2B3545" if self._enabled else "#1E2632")
            if self._hover and self._enabled:
                track_color = QColor("#37465C")
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(track_color)
        p.drawRoundedRect(track, 10, 10)
        cx = 11.0 + self._offset * 20.0
        p.setBrush(QColor("#FFFFFF" if self._enabled else "#9AA5B5"))
        p.drawEllipse(QPointF(cx, 12), 8.0, 8.0)
        p.end()


class NavItem(QFrame):
    clicked = Signal()

    def __init__(self, icon_name: str, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.icon_name = icon_name
        self._active = False
        self.setObjectName("navItem")
        self.setProperty("active", False)
        self.setFixedHeight(42)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 10, 0)
        lay.setSpacing(10)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(20, 20)
        self.icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.text_lbl = QLabel(text)
        self.text_lbl.setObjectName("navText")
        self.text_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.badge = QLabel("")
        self.badge.setObjectName("navBadge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.badge.hide()
        lay.addWidget(self.icon_lbl)
        lay.addWidget(self.text_lbl)
        lay.addStretch(1)
        lay.addWidget(self.badge)
        self._update_icon()

    def _update_icon(self) -> None:
        color = "#FFFFFF" if self._active else theme.MUTED
        self.icon_lbl.setPixmap(theme.svg_pixmap(self.icon_name, color, 19))

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        self.setProperty("active", active)
        self._update_icon()
        repolish(self)

    def set_badge(self, count: int, tone: str = "accent") -> None:
        if count and count > 0:
            self.badge.setText(str(count) if count < 100 else "99+")
            self.badge.setProperty("tone", tone)
            repolish(self.badge)
            self.badge.show()
        else:
            self.badge.hide()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()


class StatCard(QFrame):
    _TONES = {
        "blue": (theme.ACCENT, theme.ACCENT_SOFT),
        "green": (theme.GREEN, theme.GREEN_SOFT),
        "amber": (theme.AMBER, theme.AMBER_SOFT),
        "purple": (theme.PURPLE, theme.PURPLE_SOFT),
        "cyan": (theme.CYAN, theme.CYAN_SOFT),
    }

    def __init__(self, title: str, icon_name: str, tone: str = "blue",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)
        self.icon_tile = QLabel()
        self.icon_tile.setFixedSize(40, 40)
        self.icon_tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_tile, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(1)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("statTitle")
        self.value_lbl = QLabel("—")
        self.value_lbl.setObjectName("statValue")
        self.sub_lbl = QLabel(" ")
        self.sub_lbl.setObjectName("statSub")
        col.addWidget(self.title_lbl)
        col.addWidget(self.value_lbl)
        col.addWidget(self.sub_lbl)
        lay.addLayout(col, 1)
        self.set_tone(tone, icon_name)

    def set_tone(self, tone: str, icon_name: str | None = None) -> None:
        color, soft = self._TONES.get(tone, self._TONES["blue"])
        self.icon_tile.setStyleSheet(f"background: {soft}; border-radius: 11px; border: none;")
        if icon_name:
            self._icon_name = icon_name
        self.icon_tile.setPixmap(theme.svg_pixmap(getattr(self, "_icon_name", "info"), color, 20))

    def set(self, value: str, sub: str = "", value_color: str | None = None) -> None:
        self.value_lbl.setText(str(value))
        self.sub_lbl.setText(sub or " ")
        self.value_lbl.setStyleSheet(f"color: {value_color};" if value_color else "")


class Toast(QLabel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setVisible(False)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, message: str, tone: str = "info", msec: int = 3200) -> None:
        border = {
            "success": "rgba(62, 207, 142, 0.45)",
            "warn": "rgba(240, 178, 74, 0.45)",
            "error": "rgba(255, 107, 120, 0.5)",
        }.get(tone, "rgba(77, 141, 255, 0.45)")
        self.setStyleSheet(
            f"background: #1A2331; color: {theme.TEXT}; border: 1px solid {border}; "
            f"border-radius: 10px; padding: 10px 16px; font-size: 13px; font-weight: 500;"
        )
        self.setText(message)
        self.adjustSize()
        parent = self.parentWidget()
        if parent:
            self.move(max(16, parent.width() - self.width() - 28), max(16, parent.height() - self.height() - 26))
        self.raise_()
        self.show()
        self._timer.start(msec)


class WrapLabel(QLabel):
    """Word-wrapped label that keeps its minimum height in sync with its actual width.

    Qt's heightForWidth is unreliable for wrapped labels inside scroll areas and
    stacked layouts; updating minimumHeight on resize avoids clipped last lines.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        self.setMinimumHeight(0)

    def _sync_height(self) -> None:
        w = self.width()
        if w > 10:
            h = self.heightForWidth(w)
            if h > 0 and self.minimumHeight() != h:
                self.setMinimumHeight(h)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._sync_height()

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text)
        self._sync_height()
        self.updateGeometry()


class EmptyState(QWidget):
    def __init__(self, icon_name: str, title: str, desc: str, tone: str = "blue",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        color, soft = StatCard._TONES.get(tone, StatCard._TONES["blue"])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(8)
        lay.addStretch(1)
        self.icon_lbl = QLabel()
        self.icon_lbl.setFixedSize(64, 64)
        self.icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_lbl.setStyleSheet(f"background: {soft}; border-radius: 32px; border: none;")
        self.icon_lbl.setPixmap(theme.svg_pixmap(icon_name, color, 28))
        lay.addWidget(self.icon_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title_lbl = QLabel(title)
        self.title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_lbl.setStyleSheet("font-size: 15px; font-weight: 600; color: #F1F5FA;")
        lay.addWidget(self.title_lbl)
        self.desc_lbl = WrapLabel(desc)
        self.desc_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.desc_lbl.setFixedWidth(480)
        lay.addWidget(self.desc_lbl, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(6)
        self._btn_row = QHBoxLayout()
        self._btn_row.addStretch(1)
        self._btn_row.addStretch(1)
        lay.addLayout(self._btn_row)
        lay.addStretch(1)
        self.set_text(title, desc)

    def add_button(self, button: QPushButton) -> None:
        self._btn_row.insertWidget(1, button)

    def set_text(self, title: str, desc: str) -> None:
        self.title_lbl.setText(title)
        self.desc_lbl.setStyleSheet(f"font-size: 13px; color: {theme.MUTED};")
        self.desc_lbl.setText(desc)
        self.desc_lbl._sync_height()  # noqa: SLF001
        self.desc_lbl.updateGeometry()


def hline(color: str | None = None) -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f"background: {color or theme.BORDER_SOFT}; border: none;")
    return line


def vline(color: str | None = None) -> QFrame:
    line = QFrame()
    line.setFixedWidth(1)
    line.setStyleSheet(f"background: {color or theme.BORDER_SOFT}; border: none;")
    return line


class LabeledCheck(QWidget):
    """A checkbox with a title (and optional description) where the whole row toggles."""

    toggled = Signal(bool)

    def __init__(self, checked: bool, title: str, desc: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(9)
        self.check = Check(checked)
        self.check.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.check, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        self.title_lbl = QLabel(title)
        self.title_lbl.setStyleSheet(f"font-size: 13px; color: {theme.TEXT}; background: transparent;")
        col.addWidget(self.title_lbl)
        if desc:
            d = QLabel(desc)
            d.setWordWrap(True)
            d.setStyleSheet(f"font-size: 12px; color: {theme.MUTED}; background: transparent;")
            col.addWidget(d)
        lay.addLayout(col, 1)
        self.check.toggled.connect(self.toggled)

    def isChecked(self) -> bool:  # noqa: N802
        return self.check.isChecked()

    def setChecked(self, value: bool, emit: bool = False) -> None:  # noqa: N802
        self.check.setChecked(value, emit=emit)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.check.setChecked(not self.check.isChecked(), emit=True)


class DialogHeader(QWidget):
    """Consistent title + subtitle block for every dialog."""

    def __init__(self, title: str, subtitle: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("dialogTitle")
        lay.addWidget(self.title_lbl)
        self.subtitle_lbl: WrapLabel | None = None
        if subtitle:
            self.subtitle_lbl = WrapLabel(subtitle)
            self.subtitle_lbl.setObjectName("hint")
            lay.addWidget(self.subtitle_lbl)


class ElidedLabel(QLabel):
    """Single-line label that elides instead of forcing the layout wider."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setToolTip(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full_text = text or ""
        self.setToolTip(self._full_text)
        self.updateGeometry()
        self.update()

    def setFixedWidth(self, width: int) -> None:  # noqa: N802
        # Ignored horizontal policy lets layouts collapse the label to 0px and
        # overlap neighbours; fixed cells must keep a Fixed policy instead.
        super().setFixedWidth(width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)

    def text(self) -> str:
        return self._full_text

    def sizeHint(self) -> QSize:  # noqa: N802
        fm = self.fontMetrics()
        mx = self.maximumWidth()
        if self.minimumWidth() == mx and mx < 16000000:
            return QSize(mx, fm.height() + 2)
        return QSize(120, fm.height() + 2)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, self.fontMetrics().height())

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        p.setFont(self.font())
        color = self.palette().color(self.foregroundRole())
        p.setPen(color)
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, rect.width())
        p.drawText(rect, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), text)
        p.end()


def apply_fonts(app) -> None:
    font = QFont()
    font.setFamilies(theme.FONT_STACK)
    font.setPixelSize(13)
    font.setWeight(QFont.Weight.Normal)
    app.setFont(font)
