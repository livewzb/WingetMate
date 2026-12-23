"""UI layout audit: icons exist, buttons/combos/labels are not clipped, table columns align.

Runs offscreen against a throw-away data dir (seeded rules + fake rows), so it never
touches the user's real data. Run: python tests/test_ui_layout.py
"""
import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
DATA = tempfile.mkdtemp(prefix="wm_ui_layout_")
os.environ["WINGETMATE_DATA_DIR"] = DATA
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", os.path.join(DATA, "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", os.path.join(DATA, "便携版"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QLabel, QPushButton, QWidget,
)


def pump(ms=80):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def check_icons():
    from wingetmate.ui import theme
    ui_dir = ROOT / "wingetmate" / "ui"
    names = set()
    pats = [
        r'icon_name\s*=\s*["\']([a-z0-9\-]+)["\']',
        r'svg_(?:icon|pixmap)\(\s*["\']([a-z0-9\-]+)["\']',
        r'EmptyState\(\s*["\']([a-z0-9\-]+)["\']',
    ]
    for f in ui_dir.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        for pat in pats:
            names.update(re.findall(pat, text))
    missing = sorted(n for n in names if n not in theme._ICON_PATHS)
    print("icons referenced:", len(names), "missing:", missing)
    assert not missing, f"missing icon paths: {missing}"


def make_app():
    app = QApplication.instance() or QApplication(sys.argv[:1])
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    except Exception:
        pass
    from wingetmate.ui import theme
    from wingetmate.ui.widgets import apply_fonts
    apply_fonts(app)
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor(theme.BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(theme.INPUT))
    pal.setColor(QPalette.ColorRole.Text, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(theme.CARD_2))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(theme.ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.MUTED))
    app.setPalette(pal)
    app.setStyleSheet(theme.build_qss())
    return app


def seed_state():
    from wingetmate.core.models import RuleStatus, WingetUpgrade
    from wingetmate.core.catalog import CatalogEntry
    from wingetmate.ui.state import AppState
    st = AppState()
    st.settings.set("autoCheck", False)  # keep the startup timer from running a real check mid-test
    ids = [r.id for r in st.rules.rules if r.id in ("7zip", "everything", "huorong", "directxrepair")]
    assert len(ids) >= 3, ids
    st.upgrades = [
        WingetUpgrade(id="Contoso.VeryLongPackageIdentifier.ThatKeepsGoing", name="Contoso 超长名称的测试软件",
                      installed="1.2.3.4", available="2.0.0.123456789"),
        WingetUpgrade(id="Example.App", name="Example App", installed="0.9.7+2026122018",
                      available="1.10.0"),
    ]
    st.rule_statuses = {
        "7zip": RuleStatus(rule_id="7zip", state="update", latest="99.0.1", installed="24.09"),
        "everything": RuleStatus(rule_id="everything", state="current", latest="1.5.0.1424b",
                                 installed="1.5.0.1424b"),
        "huorong": RuleStatus(rule_id="huorong", state="update", latest="6.0.13.5", installed="6.0.13.3"),
    }
    st.catalog_add([
        CatalogEntry(key="", name="7-Zip（很长很长的软件名称用于检查省略号是否生效）", kind="rule", ref="7zip",
                     plan="keep", note=""),
        CatalogEntry(key="", name="Everything", kind="rule", ref="everything", plan="keep",
                     note="官网下载页；顺带记录一段很长的备注检查是否会被截断或撑高行"),
        CatalogEntry(key="", name="Example App", kind="winget", ref="Example.App", plan="install",
                     note=""),
        CatalogEntry(key="", name="手动记录的工具", kind="manual", ref="note-tool", plan="watch",
                     note=""),
    ])
    st.changed.emit("updates")
    st.changed.emit("winget")
    return st


def visible(widget):
    return widget.isVisible() and widget.width() > 0 and widget.height() > 0


def check_page(win, idx, name, width, errors):
    win.set_page(idx)
    pump(160)
    page = win.pages[idx]
    # 1) buttons with text must not be narrower than their size hint and stay on screen
    for btn in page.findChildren(QPushButton):
        if not visible(btn) or not btn.text().strip():
            continue
        hint = btn.sizeHint().width()
        if btn.width() + 1 < hint:
            errors.append(f"[{width}] {name}: 按钮「{btn.text()}」宽 {btn.width()} < 需要 {hint}")
        pos = btn.mapTo(win, QPoint(0, 0))
        if pos.x() + btn.width() > win.width() + 1 or pos.x() < -1:
            errors.append(f"[{width}] {name}: 按钮「{btn.text()}」超出窗口 x={pos.x()} w={btn.width()} win={win.width()}")
    # 2) combo boxes must show their current text fully
    for combo in page.findChildren(QComboBox):
        if not visible(combo):
            continue
        # text width + stylesheet paddings (10 left + 30 right) + margin
        need = combo.fontMetrics().horizontalAdvance(combo.currentText()) + 46
        if combo.width() + 1 < need:
            errors.append(f"[{width}] {name}: 下拉框「{combo.currentText()}」宽 {combo.width()} < 需要 {need}")
    # 3) plain fixed-width labels should not clip their text
    for lbl in page.findChildren(QLabel):
        if not visible(lbl) or not lbl.text().strip() or lbl.wordWrap:
            continue
        if lbl.property("tone") is not None:
            continue
        if type(lbl).__name__ == "ElidedLabel":
            continue
        if lbl.minimumWidth() == lbl.maximumWidth() and lbl.maximumWidth() > 0:
            adv = lbl.fontMetrics().horizontalAdvance(lbl.text())
            if adv > lbl.width() + 1:
                errors.append(f"[{width}] {name}: 文本「{lbl.text()}」宽 {adv} > 标签宽 {lbl.width()}")
    # 4) header columns vs first row cells
    pages = {0: check_updates_align, 2: check_rules_align, 3: check_catalog_align}
    fn = pages.get(idx)
    if fn:
        fn(win, page, width, errors)
    # 5) page header must keep a readable title and buttons intact
    if hasattr(page, "header") and hasattr(page, "header_wrap"):
        title_w = page.header.title_lbl.width()
        if title_w < 180:
            errors.append(f"[{width}] {name}: 页头标题被按钮挤压到 {title_w}px")
        if width >= 1270:
            line = page.header.subtitle_lbl.fontMetrics().lineSpacing()
            if page.header.subtitle_lbl.height() > line * 2 + 4:
                errors.append(f"[{width}] {name}: 页头副标题占用 {page.header.subtitle_lbl.height()}px（应为 1 行）")


def _head_x(win, page, text):
    for lbl in page.header_wrap.findChildren(QLabel):
        if lbl.objectName() == "colHead" and lbl.text() == text:
            return lbl.mapTo(win, QPoint(0, 0)).x()
    return None


def _row_widgets(page):
    scroll = page.scroll
    rows = [scroll.vbox.itemAt(i).widget() for i in range(scroll.vbox.count())]
    rows = [r for r in rows if r is not None and hasattr(r, "layout") and r.objectName() == "row"]
    return rows[0] if rows else None


def _check_cols(win, page, width, label, pairs, errors):
    row = _row_widgets(page)
    if row is None:
        return
    for text, idx in pairs:
        hx = _head_x(win, page, text)
        item = row.layout().itemAt(idx)
        rw = item.widget() if item is not None else None
        if hx is None or rw is None:
            continue
        rx = rw.mapTo(win, QPoint(0, 0)).x()
        if abs(hx - rx) > 2:
            errors.append(f"[{width}] {label}: 列头「{text}」x={hx} 与行单元格 x={rx} 错位 {rx - hx}px")


def check_updates_align(win, page, width, errors):
    _check_cols(win, page, width, "软件更新", [("已装版本", 2), ("可更新", 3), ("状态", 4)], errors)


def check_rules_align(win, page, width, errors):
    _check_cols(win, page, width, "官网规则", [("官网最新", 2), ("已装版本", 3), ("状态", 4)], errors)


def check_catalog_align(win, page, width, errors):
    _check_cols(win, page, width, "软件目录",
                [("已装版本", 2), ("最新版本", 3), ("状态", 4), ("计划", 5), ("操作", 6)], errors)


def _in_scroll(widget, stop) -> bool:
    """True when widget lives inside a scroll area (below the fold is fine)."""
    from PySide6.QtWidgets import QScrollArea
    p = widget.parentWidget()
    while p is not None and p is not stop:
        if isinstance(p, QScrollArea):
            return True
        p = p.parentWidget()
    return False


def check_dialogs(win, state, errors):
    from wingetmate.ui.rule_dialog import RuleDialog
    from wingetmate.ui.catalog_dialogs import CatalogAddDialog, HiddenWingetDialog
    from wingetmate.ui.netdisk_dialog import Pan123LoginDialog

    def scan_dialog(dlg: QDialog, label: str):
        for btn in dlg.findChildren(QPushButton):
            if not visible(btn) or not btn.text().strip():
                continue
            if btn.width() + 1 < btn.sizeHint().width():
                errors.append(f"[dialog] {label}: 按钮「{btn.text()}」宽 {btn.width()} < 需要 {btn.sizeHint().width()}")
            pos = btn.mapTo(dlg, QPoint(0, 0))
            in_scroll = _in_scroll(btn, dlg)
            if pos.x() < -1 or pos.x() + btn.width() > dlg.width() + 1:
                errors.append(f"[dialog] {label}: 按钮「{btn.text()}」横向超出对话框 x={pos.x()} w={btn.width()}")
            if not in_scroll and pos.y() + btn.height() > dlg.height() + 1:
                errors.append(f"[dialog] {label}: 按钮「{btn.text()}」纵向超出对话框")
        for combo in dlg.findChildren(QComboBox):
            if not visible(combo):
                continue
            need = combo.fontMetrics().horizontalAdvance(combo.currentText()) + 46
            if combo.width() + 1 < need:
                errors.append(f"[dialog] {label}: 下拉框「{combo.currentText()}」宽 {combo.width()} < 需要 {need}")
        if dlg.findChild(QLabel, "dialogTitle") is None and not getattr(dlg, "_allow_no_title", False):
            errors.append(f"[dialog] {label}: 缺少统一的标题头")

    rule = state.rules.get("directxrepair") or state.rules.rules[0]
    dlg = RuleDialog(state, rule, win)
    dlg.show()
    pump(160)
    scan_dialog(dlg, "RuleDialog")
    if dlg.notes_edit.cursorPosition() != 0:
        errors.append(f"[dialog] RuleDialog: 备注输入框初始光标在 {dlg.notes_edit.cursorPosition()}（应为 0，否则开头被卷走）")
    dlg.reject()

    dlg2 = CatalogAddDialog(state, win)
    dlg2.show()
    pump(160)
    scan_dialog(dlg2, "CatalogAddDialog")
    dlg2.reject()

    dlg3 = HiddenWingetDialog(state, win)
    dlg3.show()
    pump(120)
    scan_dialog(dlg3, "HiddenWingetDialog")
    dlg3.reject()

    dlg4 = Pan123LoginDialog(win)
    dlg4.show()
    pump(120)
    scan_dialog(dlg4, "Pan123LoginDialog")
    dlg4.reject()


def main():
    check_icons()
    app = make_app()
    state = seed_state()
    from wingetmate.ui.main_window import MainWindow
    win = MainWindow(state, enable_tray=False)
    win.resize(1270, 840)
    win.show()
    pump(250)

    errors = []
    names = ["软件更新", "发现软件", "官网规则", "软件目录", "运行日志", "设置"]
    for w, h in ((1270, 840), (1140, 720)):
        win.resize(w, h)
        pump(220)
        for idx, name in enumerate(names):
            check_page(win, idx, name, w, errors)
    win.resize(1270, 840)
    pump(160)
    check_dialogs(win, state, errors)

    win._quitting = True
    win.close()
    pump(80)
    if errors:
        print(f"FAILED: {len(errors)} issue(s)")
        for e in errors:
            print("  -", e)
        raise SystemExit(1)
    print("OK: icons, buttons, combos, labels, table columns and dialogs all pass")


if __name__ == "__main__":
    main()
