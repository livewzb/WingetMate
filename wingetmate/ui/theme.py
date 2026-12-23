"""Visual design tokens, global QSS, SVG icon helper."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from wingetmate.core.paths import asset_path

# ----------------------------------------------------------------- palette
BG = "#0D1015"
SIDEBAR = "#0A0D12"
CARD = "#141920"
CARD_2 = "#1A212B"
CARD_HOVER = "#1D2531"
INPUT = "#0F141B"
BORDER = "#222B38"
BORDER_SOFT = "#1A222D"
TEXT = "#E9EEF6"
TEXT_2 = "#B3BDCC"
MUTED = "#7F8A9C"
ACCENT = "#4D8DFF"
ACCENT_HOVER = "#66A0FF"
ACCENT_DOWN = "#3C79E8"
ACCENT_SOFT = "rgba(77, 141, 255, 0.14)"
GREEN = "#3ECF8E"
GREEN_SOFT = "rgba(62, 207, 142, 0.13)"
AMBER = "#F0B24A"
AMBER_SOFT = "rgba(240, 178, 74, 0.13)"
RED = "#FF6B78"
RED_SOFT = "rgba(255, 107, 120, 0.13)"
PURPLE = "#A78BFA"
PURPLE_SOFT = "rgba(167, 139, 250, 0.14)"
CYAN = "#3FC7D9"
CYAN_SOFT = "rgba(63, 199, 217, 0.13)"

FONT_STACK = ["Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei"]

# ----------------------------------------------------------------- icons
_ICON_PATHS = {
    "update": '<path d="M21 12a9 9 0 1 1-2.64-6.36"/><path d="M21 3v6h-6"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 20v-4h-4"/>',
    "eye-off": '<path d="M3 3l18 18"/><path d="M10.6 10.6a2 2 0 0 0 2.8 2.8"/><path d="M9.9 5.2A9.6 9.6 0 0 1 12 5c5 0 9 4.2 10 7a12.4 12.4 0 0 1-2.6 3.9"/><path d="M6.5 6.9C4.2 8.4 2.7 10.6 2 12c1 2.8 5 7 10 7 1.3 0 2.5-.3 3.6-.7"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.6-3.6"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18z"/>',
    "history": '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
    "settings": '<path d="M4 6h10"/><path d="M18 6h2"/><circle cx="16" cy="6" r="2"/><path d="M4 12h2"/><path d="M10 12h10"/><circle cx="8" cy="12" r="2"/><path d="M4 18h10"/><path d="M18 18h2"/><circle cx="16" cy="18" r="2"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "edit": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z"/>',
    "trash": '<path d="M4 7h16"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/><path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12"/><path d="M10 11v5"/><path d="M14 11v5"/>',
    "external": '<path d="M14 4h6v6"/><path d="M20 4l-9 9"/><path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5"/>',
    "check": '<path d="M20 6L9 17l-5-5"/>',
    "x": '<path d="M6 6l12 12"/><path d="M18 6L6 18"/>',
    "download": '<path d="M12 4v11"/><path d="M7 11l5 5 5-5"/><path d="M4 20h16"/>',
    "play": '<path d="M7 5l12 7-12 7z"/>',
    "alert": '<path d="M12 4l9 16H3z"/><path d="M12 10v4"/><path d="M12 17.5v.01"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9c-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8v.01"/>',
    "upload": '<path d="M12 16V5"/><path d="M7 10l5-5 5 5"/><path d="M4 19h16"/>',
    "chevron-down": '<path d="M6 9l6 6 6-6"/>',
    "chevron-right": '<path d="M9 6l6 6-6 6"/>',
    "arrow-right": '<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>',
    "zap": '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.2 1.2"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.2-1.2"/>',
    "package": '<path d="M21 8l-9-5-9 5v8l9 5 9-5z"/><path d="M3 8l9 5 9-5"/><path d="M12 13v8"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/><path d="M3 17.5l9 5 9-5"/>',
    "power": '<path d="M12 3v9"/><path d="M6.3 6.8a8 8 0 1 0 11.4 0"/>',
    "save": '<path d="M5 4h11l3 3v13H5z"/><path d="M8 4v5h7V4"/><path d="M8 20v-7h8v7"/>',
    "flask": '<path d="M9 3h6"/><path d="M10 3v6l-5.5 9.5A2 2 0 0 0 6.2 21h11.6a2 2 0 0 0 1.7-2.5L14 9V3"/><path d="M7.5 15h9"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
    "inbox": '<path d="M3 13l3-8h12l3 8"/><path d="M3 13v5a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-5"/><path d="M3 13h5l1.5 3h5L16 13h5"/>',
}


@lru_cache(maxsize=256)
def svg_pixmap(name: str, color: str, size: int = 18, stroke: float = 1.9) -> QPixmap:
    body = _ICON_PATHS.get(name, _ICON_PATHS["info"])
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
        f'stroke-linejoin="round">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    scale = 2
    pm = QPixmap(QSize(size * scale, size * scale))
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    renderer.render(painter)
    painter.end()
    pm.setDevicePixelRatio(scale)
    return pm


def svg_icon(name: str, color: str, size: int = 18, stroke: float = 1.9) -> QIcon:
    return QIcon(svg_pixmap(name, color, size, stroke))


def icon_label(name: str, color: str, size: int = 18, stroke: float = 1.9):
    from PySide6.QtWidgets import QLabel

    lbl = QLabel()
    lbl.setFixedSize(size, size)
    lbl.setPixmap(svg_pixmap(name, color, size, stroke))
    lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    return lbl


# ----------------------------------------------------------------- stylesheet
def build_qss() -> str:
    chevron = asset_path("wingetmate", "resources", "chevron-down.svg").as_posix()
    return f"""
* {{
    outline: none;
}}
QWidget {{
    color: {TEXT};
    font-size: 13px;
}}
QMainWindow, QDialog {{
    background: {BG};
}}
QToolTip {{
    background: #1E2633;
    color: {TEXT};
    border: 1px solid #2E3A4C;
    padding: 6px 8px;
    border-radius: 6px;
}}
QFrame#sidebar {{
    background: {SIDEBAR};
    border-right: 1px solid {BORDER_SOFT};
}}
QFrame#navItem {{
    background: transparent;
    border-radius: 10px;
}}
QFrame#navItem:hover {{
    background: #131922;
}}
QFrame#navItem[active="true"] {{
    background: #19243A;
}}
QLabel#navText {{
    color: {MUTED};
    font-size: 14px;
    background: transparent;
}}
QFrame#navItem:hover QLabel#navText {{
    color: {TEXT_2};
}}
QFrame#navItem[active="true"] QLabel#navText {{
    color: #FFFFFF;
    font-weight: 600;
}}
QLabel#navBadge {{
    background: {ACCENT};
    color: #FFFFFF;
    border-radius: 9px;
    padding: 1px 7px;
    font-size: 11px;
    font-weight: 600;
}}
QLabel#navBadge[tone="muted"] {{
    background: #222B38;
    color: {TEXT_2};
}}
QFrame#card {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QFrame#row {{
    background: transparent;
    border-radius: 10px;
}}
QFrame#row:hover {{
    background: {CARD_HOVER};
}}
QFrame#row[selected="true"] {{
    background: #172030;
}}
QFrame#actionBar {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#banner {{
    background: #151D2B;
    border: 1px solid #22304A;
    border-radius: 12px;
}}
QFrame#formCard {{
    background: {CARD};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QFrame#resultPanel {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 10px;
}}
QLabel#pageTitle {{
    font-size: 24px;
    font-weight: 600;
    color: #F4F7FB;
}}
QLabel#pageSubtitle {{
    font-size: 13px;
    color: {MUTED};
}}
QLabel#dialogTitle {{
    font-size: 18px;
    font-weight: 600;
    color: #F5F8FC;
}}
QLabel#sectionTitle {{
    font-size: 14px;
    font-weight: 600;
    color: {TEXT};
}}
QLabel#rowTitle {{
    font-size: 14px;
    font-weight: 500;
    color: {TEXT};
}}
QLabel#rowSub {{
    font-size: 12px;
    color: {MUTED};
}}
QLabel#colHead {{
    font-size: 11px;
    color: {MUTED};
    font-weight: 500;
}}
QLabel#hint {{
    font-size: 12px;
    color: {MUTED};
}}
QLabel#fieldLabel {{
    font-size: 12px;
    color: {TEXT_2};
    font-weight: 500;
}}
QLabel#brandName {{
    font-size: 18px;
    font-weight: 600;
    color: #F5F8FC;
}}
QLabel#brandSub {{
    font-size: 11px;
    color: {MUTED};
}}
QLabel#statTitle {{
    font-size: 12px;
    color: {MUTED};
}}
QLabel#statValue {{
    font-size: 23px;
    font-weight: 600;
    color: #F5F8FC;
}}
QLabel#statSub {{
    font-size: 11px;
    color: {MUTED};
}}
QLabel[tone] {{
    background: {CARD_2};
    color: {TEXT_2};
    border-radius: 9px;
    padding: 2px 8px;
    font-size: 11px;
    font-weight: 500;
}}
QLabel[tone="blue"] {{ background: {ACCENT_SOFT}; color: #8CB4FF; }}
QLabel[tone="green"] {{ background: {GREEN_SOFT}; color: #6FE0B0; }}
QLabel[tone="amber"] {{ background: {AMBER_SOFT}; color: #F5C36F; }}
QLabel[tone="red"] {{ background: {RED_SOFT}; color: #FF929C; }}
QLabel[tone="purple"] {{ background: {PURPLE_SOFT}; color: #C0ADFF; }}
QLabel[tone="cyan"] {{ background: {CYAN_SOFT}; color: #7ADCE8; }}
QLabel[tone="muted"] {{ background: {CARD_2}; color: {MUTED}; }}
QPushButton {{
    background: {CARD_2};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 8px 14px;
    color: {TEXT};
    font-size: 13px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: #202937;
    border-color: #303C4E;
}}
QPushButton:pressed {{
    background: #151B24;
}}
QPushButton:disabled {{
    color: #596475;
    background: #131922;
    border-color: #1D2531;
}}
QPushButton[variant="primary"] {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: #FFFFFF;
}}
QPushButton[variant="primary"]:hover {{
    background: {ACCENT_HOVER};
    border-color: {ACCENT_HOVER};
}}
QPushButton[variant="primary"]:pressed {{
    background: {ACCENT_DOWN};
}}
QPushButton[variant="primary"]:disabled {{
    background: #22314E;
    border-color: #22314E;
    color: #7C8AA2;
}}
QPushButton[variant="ghost"] {{
    background: transparent;
    border: 1px solid transparent;
    color: {TEXT_2};
}}
QPushButton[variant="ghost"]:hover {{
    background: {CARD_2};
    color: {TEXT};
}}
QPushButton[variant="ghost"]:pressed {{
    background: #131922;
}}
QPushButton[variant="ghost"]:disabled {{
    background: transparent;
    border-color: transparent;
    color: #4E596B;
}}
QPushButton[variant="danger"] {{
    background: {RED_SOFT};
    border: 1px solid rgba(255, 107, 120, 0.28);
    color: #FF929C;
}}
QPushButton[variant="danger"]:hover {{
    background: rgba(255, 107, 120, 0.2);
}}
QPushButton[variant="link"] {{
    background: transparent;
    border: none;
    color: {ACCENT};
    padding: 2px 4px;
    font-weight: 400;
}}
QPushButton[variant="link"]:hover {{
    color: {ACCENT_HOVER};
}}
QPushButton[size="sm"] {{
    padding: 5px 10px;
    font-size: 12px;
    border-radius: 8px;
}}
QPushButton[size="icon"] {{
    padding: 6px;
    border-radius: 8px;
}}
QLineEdit, QPlainTextEdit, QTextEdit {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 8px 10px;
    color: {TEXT};
    selection-background-color: {ACCENT};
    selection-color: #FFFFFF;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border: 1px solid {ACCENT};
}}
QLineEdit:disabled, QPlainTextEdit:disabled {{
    color: {MUTED};
    background: #11161D;
}}
QLineEdit[invalid="true"] {{
    border: 1px solid {RED};
}}
QComboBox {{
    combobox-popup: 0;
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 30px 7px 10px;
    color: {TEXT};
    min-height: 18px;
}}
QComboBox:hover {{
    border-color: #303C4E;
}}
QComboBox:focus {{
    border: 1px solid {ACCENT};
}}
QComboBox:disabled {{
    color: {MUTED};
    background: #11161D;
}}
QComboBox::drop-down {{
    border: none;
    width: 28px;
}}
QComboBox::down-arrow {{
    image: url({chevron});
    width: 14px;
    height: 14px;
}}
QComboBox QAbstractItemView {{
    background: #171E28;
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 5px;
    color: {TEXT};
    selection-background-color: #1E2C44;
    selection-color: #FFFFFF;
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 30px;
    padding: 4px 10px;
    border-radius: 6px;
    color: {TEXT};
}}
QComboBox QAbstractItemView::item:hover {{
    background: #1B2534;
}}
QComboBox QAbstractItemView::item:selected {{
    background: #1E2C44;
    color: #FFFFFF;
}}
QScrollArea {{
    background: transparent;
    border: none;
}}
QScrollArea > QWidget > QWidget {{
    background: transparent;
}}
QWidget#scrollContent {{
    background: transparent;
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: #2A3444;
    min-height: 36px;
    border-radius: 3px;
}}
QScrollBar::handle:vertical:hover {{
    background: #3A475B;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
    margin: 2px;
}}
QScrollBar::handle:horizontal {{
    background: #2A3444;
    min-width: 36px;
    border-radius: 3px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
QPushButton[chip="true"] {{
    background: #161C25;
    border: 1px solid {BORDER};
    border-radius: 13px;
    padding: 4px 12px;
    font-size: 12px;
    font-weight: 400;
    color: {TEXT_2};
}}
QPushButton[chip="true"]:hover {{
    background: #1C2636;
    border-color: #3A4D6B;
    color: {TEXT};
}}
QPushButton[chip="true"]:pressed {{
    background: #131A24;
}}
QPushButton[filter="true"] {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 14px;
    padding: 5px 12px;
    font-size: 12px;
    font-weight: 500;
    color: {MUTED};
}}
QPushButton[filter="true"]:hover {{
    background: {CARD_2};
    color: {TEXT};
}}
QPushButton[filter="true"][active="true"] {{
    background: {ACCENT_SOFT};
    border-color: rgba(77, 141, 255, 0.35);
    color: #8CB4FF;
}}
QPushButton[filter="true"][active="true"]:hover {{
    background: rgba(77, 141, 255, 0.2);
    color: #A9C6FF;
}}
QListWidget {{
    background: {INPUT};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 4px;
    outline: none;
    font-size: 13px;
}}
QListWidget::item {{
    padding: 8px 10px;
    border-radius: 8px;
    color: {TEXT};
}}
QListWidget::item:hover {{
    background: {CARD_2};
}}
QListWidget::item:selected {{
    background: #1E2C44;
    color: #FFFFFF;
}}
QProgressBar {{
    background: #1A2230;
    border: none;
    border-radius: 3px;
    height: 6px;
    text-align: center;
    color: transparent;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 3px;
}}
QMenu {{
    background: #171E28;
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 6px;
}}
QMenu::item {{
    padding: 7px 18px 7px 12px;
    border-radius: 6px;
    color: {TEXT};
}}
QMenu::item:selected {{
    background: #202C40;
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER};
    margin: 5px 6px;
}}
QScrollBar::handle:vertical:pressed {{ background: {ACCENT}; }}
"""
