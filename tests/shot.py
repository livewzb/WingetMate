"""Dev-only screenshot harness. Renders every page to screenshots/."""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("WINGETMATE_DATA_DIR", str(ROOT / ".devdata_ui"))
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", os.path.join(os.environ["WINGETMATE_DATA_DIR"], "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", os.path.join(os.environ["WINGETMATE_DATA_DIR"], "便携版"))
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QTimer, QEventLoop, Qt
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication

from wingetmate.core.paths import asset_path, APP_VERSION


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName("WingetMate")
    app.setWindowIcon(QIcon(str(asset_path("wingetmate", "resources", "app.ico"))))
    try:
        app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    except Exception:
        pass
    from wingetmate.ui import theme
    from wingetmate.ui.widgets import apply_fonts
    apply_fonts(app)
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(theme.BG))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Base, QColor(theme.INPUT))
    pal.setColor(QPalette.ColorRole.Text, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(theme.CARD_2))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(theme.ACCENT))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor("#1E2633"))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(theme.TEXT))
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor(theme.MUTED))
    app.setPalette(pal)
    app.setStyleSheet(theme.build_qss())

    from wingetmate.ui.state import AppState
    from wingetmate.ui.main_window import MainWindow

    state = AppState()
    if "--check" in sys.argv:
        print("preparing data (check_all)…", flush=True)
        state.check_all(progress=lambda m: print("  ", m, flush=True))
    print("rules:", [(r.id, r.name) for r in state.rules.rules], flush=True)
    for rid, st in state.rule_statuses.items():
        print("  status", rid, st.state, st.latest, st.installed, st.error, flush=True)

    win = MainWindow(state, enable_tray=False)
    win.resize(1270, 840)
    win.show()

    def pump(ms=200):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def wait_until(cond, timeout=60):
        t0 = time.time()
        while not cond() and time.time() - t0 < timeout:
            pump(100)
        return cond()

    pump(500)
    outdir = ROOT / "screenshots"
    outdir.mkdir(exist_ok=True)
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    pages = [("updates", 0), ("discover", 1), ("rules", 2), ("catalog", 3), ("logs", 4), ("settings", 5)]

    def want(name):
        return not only or name in only

    for name, idx in pages:
        if not want(name):
            continue
        win.set_page(idx)
        pump(250)
        win.grab().save(str(outdir / f"{name}.png"))
        print("saved", name, flush=True)

    if want("discover_results"):
        win.set_page(1)
        disc = win.pages[1]
        disc.search_edit.setText("微信")
        disc._do_search()
        wait_until(lambda: not state.busy, 60)
        pump(300)
        win.grab().save(str(outdir / "discover_results.png"))
        print("saved discover_results", flush=True)

    if want("catalog"):
        from wingetmate.core.catalog import CatalogEntry
        import time as _t
        win.set_page(3)
        pump(250)
        win.grab().save(str(outdir / "catalog.png"))
        print("saved catalog", flush=True)
        if "--test" in sys.argv:
            from wingetmate.ui.catalog_dialogs import CatalogAddDialog
            dlg = CatalogAddDialog(state, win)
            dlg.show()
            pump(300)
            dlg.grab().save(str(outdir / "catalog_add.png"))
            print("saved catalog_add", flush=True)
            dlg.reject()

    if want("rule_dialog"):
        from wingetmate.ui.rule_dialog import RuleDialog
        rule = state.rules.get("7zip") or state.rules.rules[0]
        dlg = RuleDialog(state, rule, win)
        dlg.show()
        pump(350)
        dlg.grab().save(str(outdir / "rule_dialog.png"))
        print("saved rule_dialog", flush=True)
        if "--test" in sys.argv:
            dlg._test()
            wait_until(lambda: not dlg._testing, 40)
            pump(250)
            dlg.grab().save(str(outdir / "rule_dialog_tested_top.png"))
            from PySide6.QtWidgets import QScrollArea
            for sa in dlg.findChildren(QScrollArea):
                sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())
            pump(300)
            dlg.grab().save(str(outdir / "rule_dialog_tested.png"))
            print("saved rule_dialog_tested", flush=True)
        dlg.reject()

    if want("rule_dialog_netdisk"):
        from wingetmate.ui.rule_dialog import RuleDialog
        rule = state.rules.get("directxrepair")
        if rule is not None:
            dlg = RuleDialog(state, rule, win)
            dlg.show()
            pump(350)
            dlg.grab().save(str(outdir / "rule_dialog_netdisk.png"))
            print("saved rule_dialog_netdisk", flush=True)
            from PySide6.QtWidgets import QScrollArea
            if "--test" in sys.argv:
                dlg._test()
                wait_until(lambda: not dlg._testing, 90)
                pump(300)
                print("  netdisk test:", dlg.result_summary.text(), "|", dlg.result_body.text().replace("\n", " / "), flush=True)
                for sa in dlg.findChildren(QScrollArea):
                    sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())
                pump(300)
                dlg.grab().save(str(outdir / "rule_dialog_netdisk_tested.png"))
                print("saved rule_dialog_netdisk_tested", flush=True)
            for sa in dlg.findChildren(QScrollArea):
                sa.verticalScrollBar().setValue(560)
            pump(300)
            dlg.grab().save(str(outdir / "rule_dialog_netdisk_portable.png"))
            print("saved rule_dialog_netdisk_portable", flush=True)
            dlg.reject()

    if want("rule_dialog_external"):
        from wingetmate.ui.rule_dialog import RuleDialog
        rule = state.rules.get("zzz")
        if rule is not None:
            from PySide6.QtWidgets import QScrollArea
            dlg = RuleDialog(state, rule, win)
            dlg.show()
            pump(350)
            for sa in dlg.findChildren(QScrollArea):
                sa.verticalScrollBar().setValue(360)
            pump(300)
            dlg.grab().save(str(outdir / "rule_dialog_external.png"))
            print("saved rule_dialog_external", flush=True)
            if "--test" in sys.argv:
                dlg._test()
                wait_until(lambda: not dlg._testing, 40)
                pump(250)
                for sa in dlg.findChildren(QScrollArea):
                    sa.verticalScrollBar().setValue(sa.verticalScrollBar().maximum())
                pump(300)
                dlg.grab().save(str(outdir / "rule_dialog_external_tested.png"))
                print("  external test:", dlg.result_summary.text(), "|", dlg.result_body.text().replace("\n", " / "), flush=True)
                print("saved rule_dialog_external_tested", flush=True)
            dlg.reject()

    if want("settings_netdisk"):
        from PySide6.QtWidgets import QScrollArea
        win.set_page(5)
        pump(400)
        sa = win.pages[5].findChild(QScrollArea)
        if sa is not None:
            sa.verticalScrollBar().setValue(520)
            pump(300)
            win.grab().save(str(outdir / "settings_netdisk.png"))
            print("saved settings_netdisk", flush=True)

    if want("rules_bottom"):
        win.set_page(2)
        pump(500)
        page = win.pages[2]
        page.scroll.verticalScrollBar().setValue(page.scroll.verticalScrollBar().maximum())
        pump(300)
        win.grab().save(str(outdir / "rules_bottom.png"))
        print("saved rules_bottom", flush=True)

    if want("updates_bottom"):
        win.set_page(0)
        pump(600)
        page = win.pages[0]
        bar = page.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())
        pump(300)
        bar.setValue(bar.maximum())
        pump(250)
        win.grab().save(str(outdir / "updates_bottom.png"))
        print("saved updates_bottom", flush=True)

    if want("updates_busy"):
        win.set_page(0)
        page = win.pages[0]
        def slow_job(progress):
            progress("正在更新「Bandizip」…")
            time.sleep(1.1)
            progress("正在更新「微信」：正在下载安装包…")
            time.sleep(1.1)
            return None
        state.run_task("批量更新（界面演示）", slow_job)
        pump(350)
        win.grab().save(str(outdir / "updates_busy.png"))
        wait_until(lambda: not state.busy, 15)
        pump(200)
        print("saved updates_busy", flush=True)

    if want("updates_selected"):
        win.set_page(0)
        page = win.pages[0]
        items = page._items[:2]
        for it in items:
            page._rows[it["key"]].check.setChecked(True, emit=True)
        pump(250)
        win.grab().save(str(outdir / "updates_selected.png"))
        print("saved updates_selected", flush=True)

    # close without triggering quit-to-tray logic surprises
    win._quitting = True
    win.close()
    pump(100)


if __name__ == "__main__":
    main()
