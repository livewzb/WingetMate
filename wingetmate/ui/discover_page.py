"""Discover page: search winget and batch-install selected packages."""
from __future__ import annotations

from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget,
)

from wingetmate.ui import theme
from wingetmate.ui.common import PageHeader, ScrollColumn, clear_layout
from wingetmate.ui.widgets import (
    Check, ElidedLabel, EmptyState, hline, make_button, make_chip, repolish,
)

COL_ID = 214
COL_VERSION = 96
COL_STATUS = 120

_QUICK = [("微信", "微信"), ("7-Zip", "7-Zip"), ("VLC", "VLC"), ("Chrome", "Google Chrome"),
          ("VS Code", "Visual Studio Code"), ("Everything", "Everything"),
          ("PowerToys", "PowerToys"), ("QQ", "QQ")]

_CATALOG_STATE = {
    None: ("可安装", "blue"),
    "idle": ("可安装", "blue"),
    "queued": ("排队中", "muted"),
    "running": ("安装中", "amber"),
    "done": ("已安装", "green"),
    "skipped": ("已安装", "green"),
    "failed": ("安装失败", "red"),
}


class CatalogRow(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, item, checked: bool, row_state: dict | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = "catalog:" + item.id.lower()
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(58)
        self.setProperty("selected", bool(checked))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(12)

        self.check = Check(checked)
        self.check.toggled.connect(lambda v: self.toggled.emit(self.key, v))
        lay.addWidget(self.check)

        name_lbl = ElidedLabel(item.name)
        name_lbl.setObjectName("rowTitle")
        lay.addWidget(name_lbl, 1)

        id_lbl = ElidedLabel(item.id)
        id_lbl.setFixedWidth(COL_ID)
        id_lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        id_lbl.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px; background: transparent;")
        lay.addWidget(id_lbl)

        ver_lbl = ElidedLabel(item.version or "—")
        ver_lbl.setFixedWidth(COL_VERSION)
        ver_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; background: transparent;")
        lay.addWidget(ver_lbl)

        cell = QWidget()
        cell.setFixedWidth(COL_STATUS)
        cell.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(0, 0, 0, 0)
        key = (row_state or {}).get("state")
        text, tone = _CATALOG_STATE.get(key, _CATALOG_STATE[None])
        self.chip = make_chip(text, tone)
        cl.addWidget(self.chip)
        cl.addStretch(1)
        lay.addWidget(cell)
        msg = (row_state or {}).get("message") or ""
        if msg:
            self.chip.setToolTip(msg)
            cell.setToolTip(msg)

    def set_checked(self, checked: bool) -> None:
        self.check.setChecked(checked, emit=False)
        self.set_selected(checked)

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) != bool(selected):
            self.setProperty("selected", bool(selected))
            repolish(self)


class DiscoverPage(QWidget):
    def __init__(self, state, mw, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.mw = mw
        self.selected: set[str] = set()
        self._rows: dict[str, CatalogRow] = {}
        self._searching = False
        self._search_error = ""
        self._shown_query = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)

        self.header = PageHeader("发现软件", "在 winget 源中搜索软件，勾选后一次批量安装；已装软件之后会在「软件更新」里统一检测升级")
        root.addWidget(self.header)

        search_card = QFrame()
        search_card.setObjectName("card")
        sl = QVBoxLayout(search_card)
        sl.setContentsMargins(14, 12, 14, 12)
        sl.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索 winget 软件，例如：微信、7-Zip、VLC、Visual Studio Code")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(38)
        self.search_edit.addAction(theme.svg_icon("search", theme.MUTED, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search_edit.returnPressed.connect(self._do_search)
        row.addWidget(self.search_edit, 1)
        self.search_btn = make_button("搜索", "primary", icon_name="search")
        self.search_btn.setMinimumHeight(38)
        self.search_btn.clicked.connect(self._do_search)
        row.addWidget(self.search_btn)
        sl.addLayout(row)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        lbl = QLabel("热门：")
        lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        chips.addWidget(lbl)
        for label, term in _QUICK:
            b = make_button(label)
            b.setProperty("chip", True)
            b.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            b.setToolTip(f"搜索「{term}」")
            b.clicked.connect(lambda _=False, t=term: self._quick_search(t))
            chips.addWidget(b)
        chips.addStretch(1)
        sl.addLayout(chips)
        root.addWidget(search_card)

        card = QFrame()
        card.setObjectName("card")
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(0, 0, 0, 0)
        card_lay.setSpacing(0)

        self.header_wrap = QWidget()
        hw = QVBoxLayout(self.header_wrap)
        hw.setContentsMargins(0, 0, 0, 0)
        hw.setSpacing(0)
        head_row = QWidget()
        hr = QHBoxLayout(head_row)
        hr.setContentsMargins(20, 12, 20, 10)
        hr.setSpacing(12)
        self.check_all = Check(False)
        self.check_all.toggled.connect(self._toggle_all)
        hr.addWidget(self.check_all)
        l0 = QLabel("软件")
        l0.setObjectName("colHead")
        hr.addWidget(l0, 1)
        for text, width in (("软件 ID", COL_ID), ("版本", COL_VERSION), ("状态", COL_STATUS)):
            l = QLabel(text)
            l.setObjectName("colHead")
            l.setFixedWidth(width)
            hr.addWidget(l)
        hw.addWidget(head_row)
        hw.addWidget(hline())
        card_lay.addWidget(self.header_wrap)

        self.stack = QStackedLayout()
        self.stack.setContentsMargins(0, 0, 0, 0)
        self.list_wrap = QWidget()
        lw = QVBoxLayout(self.list_wrap)
        lw.setContentsMargins(0, 0, 0, 0)
        self.scroll = ScrollColumn(margins=(8, 6, 8, 8), spacing=2)
        self.scroll.attach_header(hr, (20, 12, 20, 10))
        lw.addWidget(self.scroll)
        self.stack.addWidget(self.list_wrap)

        self.empty_wrap = QWidget()
        el = QVBoxLayout(self.empty_wrap)
        el.setContentsMargins(0, 0, 0, 0)
        self.empty_state = EmptyState("search", "搜索并批量安装 winget 软件",
                                      "输入软件名开始搜索；勾选多个结果后可以一次批量安装。下载、哈希校验和静默安装都交给 winget。")
        el.addWidget(self.empty_state)
        self.stack.addWidget(self.empty_wrap)
        card_lay.addLayout(self.stack, 1)
        root.addWidget(card, 1)

        bar = QFrame()
        bar.setObjectName("actionBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 9, 10, 9)
        bl.setSpacing(10)
        self.sel_lbl = QLabel("勾选要安装的软件")
        self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
        bl.addWidget(self.sel_lbl)
        bl.addStretch(1)
        self.install_btn = make_button("安装所选", "primary", icon_name="download")
        self.install_btn.clicked.connect(self._install_selected)
        bl.addWidget(self.install_btn)
        root.addWidget(bar)

        state.changed.connect(self._on_changed)
        state.task_started.connect(lambda _l: self._update_actions())
        state.task_finished.connect(self._update_actions)
        self._rebuild()

    # ------------------------------------------------------------------ events
    def _on_changed(self, topic: str) -> None:
        if topic in ("catalog", "rowstate", "updates"):
            self._rebuild()

    def _quick_search(self, term: str) -> None:
        self.search_edit.setText(term)
        self._do_search()

    def _do_search(self) -> None:
        q = self.search_edit.text().strip()
        if not q:
            self.mw.show_toast("请输入要搜索的软件名称", "warn")
            return
        if self.state.busy:
            self.mw.show_toast("有任务正在运行，请稍候再试", "warn")
            return
        self._searching = True
        self._search_error = ""
        self._shown_query = q
        self._rebuild()

        def job(progress):
            progress(f"正在 winget 源中搜索「{q}」…")
            self.state.search_catalog_sync(q)
            return True

        ok = self.state.run_task("搜索软件", job, on_done=self._search_done, on_error=self._search_fail)
        if not ok:
            self._searching = False
            self._search_error = self.state.last_error or "无法开始搜索"
            self._rebuild()

    def _search_done(self, _res) -> None:
        self._searching = False
        self._rebuild()

    def _search_fail(self, msg: str) -> None:
        self._searching = False
        self._search_error = msg
        self._rebuild()

    def _toggle_all(self, checked: bool) -> None:
        self.selected = {self._key(it) for it in self.state.catalog} if checked else set()
        for key, row in self._rows.items():
            row.set_checked(key in self.selected)
        self._update_actions()

    def _toggle_row(self, key: str, checked: bool) -> None:
        if checked:
            self.selected.add(key)
        else:
            self.selected.discard(key)
        row = self._rows.get(key)
        if row:
            row.set_selected(checked)
        self._update_actions()

    @staticmethod
    def _key(item) -> str:
        return "catalog:" + item.id.lower()

    def _install_selected(self) -> None:
        items = [it for it in self.state.catalog if self._key(it) in self.selected]
        if items:
            self.mw.start_install(items, on_done=self._after_install)

    def _after_install(self, res: dict) -> None:
        results = (res or {}).get("results", [])
        for r in results:
            if r.get("ok"):
                self.selected.discard(r.get("key", ""))
        self._rebuild()

    def _update_actions(self) -> None:
        valid = {self._key(it) for it in self.state.catalog}
        self.selected &= valid
        n = len(self.selected)
        busy = self.state.busy
        self.search_btn.setEnabled(not busy and not self._searching)
        self.search_btn.setText("搜索中…" if self._searching else "搜索")
        self.install_btn.setEnabled(bool(n) and not busy)
        self.install_btn.setText(f"安装所选（{n}）" if n else "安装所选")
        if n:
            self.sel_lbl.setText(f"已选 {n} 个软件 · 将由 winget 依次静默安装")
            self.sel_lbl.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px;")
        else:
            self.sel_lbl.setText("勾选要安装的软件，支持一次选择多个")
            self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
        self.check_all.setEnabled(bool(self.state.catalog))
        self.check_all.setChecked(bool(self.state.catalog) and n == len(self.state.catalog), emit=False)

    def _rebuild(self) -> None:
        items = self.state.catalog
        self.selected &= {self._key(it) for it in items}
        show_list = bool(items) and not (self._searching and self._search_error)
        self.header_wrap.setVisible(show_list)
        if show_list:
            self.stack.setCurrentWidget(self.list_wrap)
            clear_layout(self.scroll.vbox)
            self._rows = {}
            for it in items:
                key = self._key(it)
                row = CatalogRow(it, key in self.selected, self.state.row_state.get(key))
                row.toggled.connect(self._toggle_row)
                self.scroll.vbox.addWidget(row)
                self._rows[key] = row
            self.scroll.vbox.addStretch(1)
        else:
            self.stack.setCurrentWidget(self.empty_wrap)
            self._rows = {}
            if self._searching:
                self.empty_state.icon_lbl.setPixmap(theme.svg_pixmap("update", theme.ACCENT, 28))
                self.empty_state.set_text("正在搜索 winget 源…", f"正在查找「{self._shown_query}」，通常只需要几秒钟。")
            elif self._search_error:
                self.empty_state.icon_lbl.setPixmap(theme.svg_pixmap("alert", theme.RED, 28))
                self.empty_state.set_text("搜索失败", self._search_error)
            elif self._shown_query:
                self.empty_state.icon_lbl.setPixmap(theme.svg_pixmap("inbox", theme.AMBER, 28))
                self.empty_state.set_text(f"没有找到「{self._shown_query}」",
                                          "换个关键词试试；也可以去「官网规则」为它写一条规则，直接跟踪官网更新。")
            else:
                self.empty_state.icon_lbl.setPixmap(theme.svg_pixmap("search", theme.ACCENT, 28))
                self.empty_state.set_text("搜索并批量安装 winget 软件",
                                          "输入软件名开始搜索；勾选多个结果后可以一次批量安装。下载、哈希校验和静默安装都交给 winget。")
        self._update_actions()
