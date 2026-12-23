"""Main window: sidebar navigation, pages, task bar, tray icon, scheduling."""
from __future__ import annotations

import ctypes

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QProgressBar,
    QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from wingetmate.core.paths import asset_path
from wingetmate.ui import theme
from wingetmate.ui.common import fmt_interval, fmt_ts
from wingetmate.ui.discover_page import DiscoverPage
from wingetmate.ui.logs_page import LogsPage
from wingetmate.ui.my_catalog_page import CatalogPage
from wingetmate.ui.rules_page import RulesPage
from wingetmate.ui.settings_page import SettingsPage
from wingetmate.ui.state import AppState
from wingetmate.ui.theme import BG
from wingetmate.ui.updates_page import UpdatesPage
from wingetmate.ui.widgets import ElidedLabel, NavItem, Toast


class MainWindow(QMainWindow):
    def __init__(self, state: AppState, start_minimized: bool = False, enable_tray: bool = True) -> None:
        super().__init__()
        self.state = state
        self._quitting = False
        self._tray_hint_shown = False
        self.setWindowTitle("WingetMate · winget 批量安装与官网规则更新")
        self.setWindowIcon(QIcon(str(asset_path("wingetmate", "resources", "app.ico"))))
        self.setMinimumSize(1140, 720)
        self.resize(1270, 840)

        geom = state.settings.get("windowGeometry", "")
        if geom:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geom.encode("ascii")))
            except Exception:
                pass

        self._build_ui()
        self._build_tray(enable_tray)
        self._connect_state()
        self._update_chrome()

        # restore last page
        try:
            page = int(state.settings.get("activePage", 0) or 0)
        except Exception:
            page = 0
        self.set_page(page if 0 <= page < self.stack.count() else 0)

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(30_000)
        self._auto_timer.timeout.connect(self._auto_tick)
        self._auto_timer.start()
        QTimer.singleShot(900, self._startup_tick)

        if start_minimized and self.tray is not None:
            self.hide()

    # ------------------------------------------------------------------ build
    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---------------- sidebar
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(226)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 14, 14)
        side.setSpacing(4)

        brand = QHBoxLayout()
        brand.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(38, 38)
        pm = QPixmap(str(asset_path("wingetmate", "resources", "icon_128.png")))
        if not pm.isNull():
            logo.setPixmap(pm.scaled(QSize(38, 38), Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))
        brand.addWidget(logo)
        bcol = QVBoxLayout()
        bcol.setSpacing(0)
        bname = QLabel("WingetMate")
        bname.setObjectName("brandName")
        bsub = QLabel("winget + 官网规则")
        bsub.setObjectName("brandSub")
        bcol.addWidget(bname)
        bcol.addWidget(bsub)
        brand.addLayout(bcol, 1)
        side.addLayout(brand)
        side.addSpacing(22)

        self.nav_items: list[NavItem] = []
        nav_defs = [
            ("update", "软件更新"),
            ("search", "发现软件"),
            ("globe", "官网规则"),
            ("layers", "软件目录"),
            ("history", "运行日志"),
        ]
        for icon_name, text in nav_defs:
            item = NavItem(icon_name, text)
            item.clicked.connect(lambda idx=len(self.nav_items): self.set_page(idx))
            side.addWidget(item)
            self.nav_items.append(item)
        side.addStretch(1)

        mini = QFrame()
        mini.setStyleSheet(
            "QFrame#autoMini { background: #111720; border: 1px solid #1B2431; border-radius: 10px; }"
        )
        mini.setObjectName("autoMini")
        ml = QHBoxLayout(mini)
        ml.setContentsMargins(10, 9, 10, 9)
        ml.setSpacing(8)
        ic = QLabel()
        ic.setFixedSize(18, 18)
        ic.setPixmap(theme.svg_pixmap("clock", theme.ACCENT, 16))
        ic.setStyleSheet("background: transparent; border: none;")
        ml.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        mcol = QVBoxLayout()
        mcol.setSpacing(1)
        mt = QLabel("定时检查")
        mt.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; background: transparent; border: none;")
        self.auto_mini_val = QLabel("")
        self.auto_mini_val.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px; font-weight: 500; background: transparent; border: none;")
        mcol.addWidget(mt)
        mcol.addWidget(self.auto_mini_val)
        ml.addLayout(mcol, 1)
        side.addWidget(mini)
        side.addSpacing(6)

        settings_item = NavItem("settings", "设置")
        settings_item.clicked.connect(lambda: self.set_page(len(self.pages) - 1))
        side.addWidget(settings_item)
        self.nav_items.append(settings_item)
        root.addWidget(sidebar)

        # ---------------- main area
        main = QWidget()
        mlay = QVBoxLayout(main)
        mlay.setContentsMargins(0, 0, 0, 0)
        mlay.setSpacing(0)
        self.stack = QStackedWidget()
        self.pages = [
            UpdatesPage(self.state, self),
            DiscoverPage(self.state, self),
            RulesPage(self.state, self),
            CatalogPage(self.state, self),
            LogsPage(self.state, self),
            SettingsPage(self.state, self),
        ]
        for p in self.pages:
            self.stack.addWidget(p)
        mlay.addWidget(self.stack, 1)

        self.task_bar = QFrame()
        self.task_bar.setObjectName("taskBar")
        self.task_bar.setStyleSheet(
            "QFrame#taskBar { background: #0B0F15; border-top: 1px solid #1B2430; }"
        )
        self.task_bar.setFixedHeight(38)
        tl = QHBoxLayout(self.task_bar)
        tl.setContentsMargins(28, 0, 28, 0)
        tl.setSpacing(12)
        self.task_pbar = QProgressBar()
        self.task_pbar.setRange(0, 0)
        self.task_pbar.setTextVisible(False)
        self.task_pbar.setFixedSize(96, 4)
        self.task_lbl = ElidedLabel("")
        self.task_lbl.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px; background: transparent;")
        tl.addWidget(self.task_pbar)
        tl.addWidget(self.task_lbl, 1)
        self.task_bar.hide()
        mlay.addWidget(self.task_bar)
        root.addWidget(main, 1)

        self.toast = Toast(central)

    def _build_tray(self, enable: bool) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not enable or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self.windowIcon(), self)
        tray.setToolTip("WingetMate")
        menu = QMenu()
        act_open = QAction("打开主界面", self)
        act_open.triggered.connect(self._show_normal)
        act_check = QAction("立即检查更新", self)
        act_check.triggered.connect(lambda: self.start_check(manual=True))
        act_quit = QAction("退出 WingetMate", self)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_open)
        menu.addAction(act_check)
        menu.addSeparator()
        menu.addAction(act_quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self.tray = tray

    def _connect_state(self) -> None:
        st = self.state
        st.task_started.connect(self._on_task_started)
        st.progress.connect(self._on_progress)
        st.task_finished.connect(self._on_task_finished)
        st.toast.connect(self.show_toast)
        st.tray_notify.connect(self._tray_notify)
        st.changed.connect(self._on_changed)

    # ------------------------------------------------------------------ chrome
    def set_page(self, index: int) -> None:
        index = max(0, min(len(self.pages) - 1, index))
        self.stack.setCurrentIndex(index)
        for i, item in enumerate(self.nav_items):
            item.set_active(i == index)
        try:
            self.state.set_setting("activePage", index)
        except Exception:
            pass

    def _on_changed(self, topic: str) -> None:
        if topic in ("winget", "rules", "updates", "settings", "check"):
            self._update_chrome()

    def _update_chrome(self) -> None:
        w_n, r_n = self.state.update_counts()
        total = w_n + r_n
        self.nav_items[0].set_badge(total)
        if self.tray is not None:
            self.tray.setToolTip(f"WingetMate · {total} 个可用更新" if total else "WingetMate · 已是最新")
        auto_on = bool(self.state.settings.get("autoCheck", True))
        if auto_on:
            any_auto = bool(self.state.settings.get("autoUpdateWinget") or self.state.settings.get("autoUpdateRules"))
            self.auto_mini_val.setText(f"{fmt_interval(self.state.settings.get('checkIntervalHours', 6))}"
                                       + (" · 自动更新" if any_auto else " · 仅检查"))
        else:
            self.auto_mini_val.setText("已关闭")

    def show_toast(self, message: str, tone: str = "info") -> None:
        self.toast.show_message(message, tone)

    def _tray_notify(self, title: str, message: str) -> None:
        if self.tray is not None and self.tray.isVisible():
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 6000)

    # ------------------------------------------------------------------ tasks
    def _on_task_started(self, label: str) -> None:
        self.task_lbl.setText(f"{label}…")
        self.task_bar.show()

    def _on_progress(self, msg: str) -> None:
        self.task_lbl.setText(msg)

    def _on_task_finished(self) -> None:
        self.task_bar.hide()

    def start_check(self, manual: bool = True) -> None:
        if self.state.busy:
            self.show_toast("有任务正在运行，请稍候再试", "warn")
            return
        label = "检查更新" if manual else "定时检查更新"

        def job(progress):
            return self.state.check_all(progress)

        def done(res):
            ups = len(self.state.upgrades)
            rules_n = len(self.state.rule_updates())
            total = ups + rules_n
            auto_requested = (not manual) and bool(
                self.state.settings.get("autoUpdateWinget") or self.state.settings.get("autoUpdateRules")
            )
            if auto_requested:
                self.start_auto_update()
                return
            errors = (res or {}).get("winget_error") or (res or {}).get("rule_error")
            if total:
                msg = f"检查完成：发现 {ups} 个 winget 更新、{rules_n} 条官网规则更新"
            elif errors:
                msg = "检查完成，但部分来源失败，详情见运行日志"
            else:
                msg = "检查完成：所有软件都是最新版"
            self.show_toast(msg, "warn" if errors else "success")
            if not self.isVisible() or self.isMinimized():
                self._tray_notify("WingetMate 检查完成", msg)

        self.state.run_task(label, job, on_done=done)

    def start_auto_update(self) -> None:
        def job(progress):
            return self.state.auto_update_sync(progress)

        def done(res):
            res = res or {}
            if not res.get("keys"):
                msg = "定时检查完成：没有需要自动更新的项目"
                self.show_toast(msg, "success")
                self._tray_notify("WingetMate", msg)
                return
            results = res.get("results", [])
            ok_n = sum(1 for r in results if r["ok"] and not r["skipped"])
            skip_n = sum(1 for r in results if r["ok"] and r["skipped"])
            fail_n = sum(1 for r in results if not r["ok"])
            msg = f"自动更新完成：成功 {ok_n} 项" + (f"，跳过 {skip_n} 项" if skip_n else "") + (f"，失败 {fail_n} 项" if fail_n else "")
            self.show_toast(msg, "success" if fail_n == 0 else "warn")
            self._tray_notify("WingetMate 自动更新", msg)

        self.state.run_task("自动更新", job, on_done=done)

    def start_update(self, keys: list[str], on_done=None) -> None:
        if not keys:
            return

        def job(progress):
            return self.state.update_items(keys, progress)

        def done(res):
            results = (res or {}).get("results", [])
            ok_n = sum(1 for r in results if r["ok"] and not r["skipped"])
            skip_n = sum(1 for r in results if r["ok"] and r["skipped"])
            fail_n = sum(1 for r in results if not r["ok"])
            msg = f"更新完成：成功 {ok_n} 项" + (f"，跳过 {skip_n} 项" if skip_n else "") + (f"，失败 {fail_n} 项" if fail_n else "")
            self.show_toast(msg, "success" if fail_n == 0 else "warn")
            if not self.isVisible() or self.isMinimized():
                self._tray_notify("WingetMate 更新", msg)
            if on_done:
                on_done(res)

        if not self.state.run_task("批量更新", job, on_done=done):
            if on_done:
                on_done({"results": []})

    def start_install(self, items, on_done=None) -> None:
        if not items:
            return

        def job(progress):
            return self.state.install_catalog(items, progress)

        def done(res):
            results = (res or {}).get("results", [])
            ok_n = sum(1 for r in results if r["ok"] and not r["skipped"])
            skip_n = sum(1 for r in results if r["ok"] and r["skipped"])
            fail_n = sum(1 for r in results if not r["ok"])
            msg = f"安装完成：成功 {ok_n} 项" + (f"，跳过 {skip_n} 项" if skip_n else "") + (f"，失败 {fail_n} 项" if fail_n else "")
            self.show_toast(msg, "success" if fail_n == 0 else "warn")
            if on_done:
                on_done(res)

        if not self.state.run_task("批量安装", job, on_done=done):
            if on_done:
                on_done({"results": []})

    # ------------------------------------------------------------------ scheduler
    def _startup_tick(self) -> None:
        if self.state.should_auto_check() and not self.state.busy:
            self.start_check(manual=False)

    def _auto_tick(self) -> None:
        if self.state.busy:
            return
        if not self.state.settings.get("autoCheck", True):
            return
        if self.state.should_auto_check():
            self.start_check(manual=False)

    # ------------------------------------------------------------------ tray/window
    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_normal()

    def _show_normal(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _save_geometry(self) -> None:
        try:
            data = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self.state.settings.set("windowGeometry", data)
        except Exception:
            pass

    def quit_app(self) -> None:
        self._quitting = True
        self._save_geometry()
        if self.tray is not None:
            self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._save_geometry()
        if not self._quitting and self.state.settings.get("minimizeToTray", True) and self.tray is not None:
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self._tray_notify("WingetMate 仍在后台运行", "定时检查会继续；右键托盘图标可以退出。")
            return
        if self.tray is not None:
            self.tray.hide()
        event.accept()
        QApplication.quit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._apply_native_frame()

    def _apply_native_frame(self) -> None:
        if getattr(self, "_frame_applied", False):
            return
        self._frame_applied = True
        try:
            hwnd = int(self.winId())
            dwm = ctypes.windll.dwmapi
            on = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))
            # caption color / text color on Windows 11 (COLORREF = 0x00BBGGRR)
            caption = ctypes.c_int(0x0015100D)
            text = ctypes.c_int(0x00F6EEE9)
            dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
            dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text), ctypes.sizeof(text))
        except Exception:
            pass
