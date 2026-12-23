"""WingetMate entry point."""
from __future__ import annotations

import argparse
import os
import sys

from wingetmate.core.paths import APP_VERSION, asset_path


def _parse_args(argv):
    parser = argparse.ArgumentParser(prog="WingetMate", description="winget 批量安装 + 官网规则自动更新")
    parser.add_argument("--auto-check", action="store_true", help="后台检查更新后退出（供 Windows 计划任务使用）")
    parser.add_argument("--auto-install", action="store_true", help="与 --auto-check 一起使用：按设置自动安装更新")
    parser.add_argument("--minimized", action="store_true", help="启动后最小化到系统托盘")
    parser.add_argument("--version", action="store_true", help="显示版本号")
    args, _unknown = parser.parse_known_args(argv)
    return args


def main(argv=None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    if args.version:
        try:
            print(APP_VERSION)
        except Exception:
            pass
        return 0
    if args.auto_check:
        from wingetmate.core.autocheck import run_auto_check
        return run_auto_check(auto_install=bool(args.auto_install), quiet=False)

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QIcon, QPalette
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    app.setApplicationName("WingetMate")
    app.setApplicationDisplayName("WingetMate")
    app.setApplicationVersion(APP_VERSION)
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
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(theme.CARD))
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

    from wingetmate.ui.main_window import MainWindow
    from wingetmate.ui.state import AppState

    state = AppState()
    win = MainWindow(state, start_minimized=bool(args.minimized))
    if not args.minimized or win.tray is None:
        win.show()
    return int(app.exec())


if __name__ == "__main__":
    sys.exit(main())
