"""Dialogs for the software catalog: add entries and manage hidden winget packages."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QStackedWidget, QVBoxLayout, QWidget,
)

from wingetmate.core.catalog import KIND_LABELS, PLAN_LABELS, CatalogEntry
from wingetmate.core.models import CatalogItem
from wingetmate.ui import theme
from wingetmate.ui.widgets import DialogHeader, ElidedLabel, make_button, make_chip


def _make_plan_combo(parent: QWidget | None = None) -> QComboBox:
    combo = QComboBox(parent)
    for key, label in PLAN_LABELS.items():
        combo.addItem(label, key)
    combo.setCurrentIndex(0)
    return combo


class _SearchThread(QThread):
    ok = Signal(list)
    err = Signal(str)

    def __init__(self, state, query: str) -> None:
        super().__init__()
        self.state = state
        self.query = query

    def run(self) -> None:  # noqa: D401
        try:
            items = self.state.winget.search(self.query)
            self.ok.emit(items)
        except Exception as e:  # noqa: BLE001
            self.err.emit(str(e))


class CatalogAddDialog(QDialog):
    """Pick entries from official rules / winget search / installed apps."""

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.chosen: list[CatalogEntry] = []
        self.setWindowTitle("添加到软件目录")
        self.resize(680, 600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        lay.addWidget(DialogHeader(
            "添加到软件目录",
            "从官网规则、winget 搜索或本机已装软件里挑选，支持多选；加入后可在目录里规划更新渠道。"))

        top = QHBoxLayout()
        top.setSpacing(8)
        self.src_combo = QComboBox()
        for key, label in (("rule", "官网规则"), ("winget", "winget 搜索"), ("apps", "本机已装软件")):
            self.src_combo.addItem(label, key)
        self.src_combo.setMinimumHeight(34)
        src_lbl = QLabel("来源")
        src_lbl.setObjectName("fieldLabel")
        top.addWidget(src_lbl)
        top.addWidget(self.src_combo, 1)
        lay.addLayout(top)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        # --- rules tab
        self.rules_list = QListWidget()
        self.rules_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.rules_list.setAlternatingRowColors(False)
        for r in self.state.rules.rules:
            st = self.state.rule_statuses.get(r.id)
            if st is None or st.state in ("unknown", "checking"):
                tail = "未检查"
            elif st.state == "update":
                tail = f"可更新 {st.installed} → {st.latest}"
            elif st.state == "current":
                tail = f"已是最新 {st.installed}"
            elif st.state == "not_installed":
                tail = "未安装"
            elif st.state == "error":
                tail = "检查失败"
            else:
                tail = "未检查"
            it = QListWidgetItem(f"{r.name}    ·    {tail}")
            it.setData(Qt.ItemDataRole.UserRole, r.id)
            self.rules_list.addItem(it)
        self.stack.addWidget(self.rules_list)

        # --- winget search tab
        w = QWidget()
        wl = QVBoxLayout(w)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(8)
        srow = QHBoxLayout()
        srow.setSpacing(8)
        self.winget_edit = QLineEdit()
        self.winget_edit.setPlaceholderText("输入名称搜索 winget 源，例如：Everything、微信")
        self.winget_edit.returnPressed.connect(self._do_search)
        srow.addWidget(self.winget_edit, 1)
        self.winget_btn = make_button("搜索", "secondary", icon_name="search")
        self.winget_btn.clicked.connect(self._do_search)
        srow.addWidget(self.winget_btn)
        wl.addLayout(srow)
        self.winget_hint = ElidedLabel("先搜索，再从结果里多选要加入目录的包。")
        self.winget_hint.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        wl.addWidget(self.winget_hint)
        self.winget_list = QListWidget()
        self.winget_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        wl.addWidget(self.winget_list, 1)
        self.stack.addWidget(w)

        # --- installed apps tab
        a = QWidget()
        al = QVBoxLayout(a)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(8)
        self.apps_edit = QLineEdit()
        self.apps_edit.setPlaceholderText("输入关键字过滤本机已装软件")
        self.apps_edit.setClearButtonEnabled(True)
        self.apps_edit.textChanged.connect(self._filter_apps)
        al.addWidget(self.apps_edit)
        self.apps_list = QListWidget()
        self.apps_list.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        al.addWidget(self.apps_list, 1)
        self._apps = []
        try:
            from wingetmate.core import registry
            self._apps = registry.list_installed(refresh=True)
        except Exception:
            self._apps = []
        self._fill_apps("")
        self.stack.addWidget(a)

        self.src_combo.currentIndexChanged.connect(self._on_source)

        # --- bottom: plan + note + confirm
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        plan_lbl = QLabel("计划")
        plan_lbl.setObjectName("fieldLabel")
        bottom.addWidget(plan_lbl)
        self.plan_combo = _make_plan_combo()
        self.plan_combo.setMinimumWidth(124)
        self.plan_combo.setMinimumHeight(34)
        bottom.addWidget(self.plan_combo)
        self.note_edit = QLineEdit()
        self.note_edit.setPlaceholderText("备注（可选），例如：装机必装 / 仅办公机")
        bottom.addWidget(self.note_edit, 1)
        self.add_btn = make_button("加入并继续", "primary", icon_name="plus")
        self.add_btn.setToolTip("保存当前所选并清空选择，可以连续添加多个软件；加完点「完成」")
        self.add_btn.clicked.connect(self._accept)
        bottom.addWidget(self.add_btn)
        self.done_btn = make_button("完成", "secondary")
        self.done_btn.clicked.connect(self.accept)
        bottom.addWidget(self.done_btn)
        lay.addLayout(bottom)
        self._status = ElidedLabel("")
        self._status.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        lay.addWidget(self._status)
        self.added_total = 0

    # ------------------------------------------------------------------ sources
    def _on_source(self, _idx: int) -> None:
        self.stack.setCurrentIndex(self.src_combo.currentIndex())

    def _fill_apps(self, keyword: str) -> None:
        self.apps_list.clear()
        kw = (keyword or "").strip().lower()
        for a in self._apps:
            if kw and kw not in (a.name + " " + a.publisher).lower():
                continue
            it = QListWidgetItem(f"{a.name}    ·    {a.version or '未知版本'}    ·    {a.publisher or '未知发布者'}")
            it.setData(Qt.ItemDataRole.UserRole, a)
            self.apps_list.addItem(it)

    def _filter_apps(self, text: str) -> None:
        self._fill_apps(text)

    def _do_search(self) -> None:
        q = self.winget_edit.text().strip()
        if not q:
            self.winget_hint.setText("请输入要搜索的软件名称")
            return
        self.winget_btn.setEnabled(False)
        self.winget_btn.setText("搜索中…")
        self.winget_hint.setText(f"正在搜索「{q}」…")
        self._thread = _SearchThread(self.state, q)
        self._thread.ok.connect(self._search_done)
        self._thread.err.connect(self._search_err)
        self._thread.start()

    def _search_done(self, items: list[CatalogItem]) -> None:
        self.winget_btn.setEnabled(True)
        self.winget_btn.setText("搜索")
        self.winget_list.clear()
        for it in items:
            li = QListWidgetItem(f"{it.name}    ·    {it.id}    ·    {it.version}")
            li.setData(Qt.ItemDataRole.UserRole, it)
            self.winget_list.addItem(li)
        self.winget_hint.setText(f"找到 {len(items)} 个结果，多选后点「加入目录」。")

    def _search_err(self, msg: str) -> None:
        self.winget_btn.setEnabled(True)
        self.winget_btn.setText("搜索")
        self.winget_hint.setText(f"搜索失败：{msg}")

    # ------------------------------------------------------------------ accept
    def _collect_entries(self) -> list[CatalogEntry]:
        plan = self.plan_combo.currentData()
        note = self.note_edit.text().strip()
        entries: list[CatalogEntry] = []
        src = self.src_combo.currentData()
        if src == "rule":
            for it in self.rules_list.selectedItems():
                rid = it.data(Qt.ItemDataRole.UserRole)
                rule = self.state.rules.get(rid)
                if rule is None:
                    continue
                entries.append(CatalogEntry(key="", name=rule.name, kind="rule", ref=rule.id,
                                            plan=plan, note=note, added_at=time.time()))
        elif src == "winget":
            for it in self.winget_list.selectedItems():
                item: CatalogItem = it.data(Qt.ItemDataRole.UserRole)
                entries.append(CatalogEntry(key="", name=item.name, kind="winget", ref=item.id,
                                            plan=plan, note=note, added_at=time.time()))
        else:
            for it in self.apps_list.selectedItems():
                app = it.data(Qt.ItemDataRole.UserRole)
                note2 = note or (f"发布者：{app.publisher}" if app.publisher else "")
                entries.append(CatalogEntry(key="", name=app.name, kind="manual", ref=app.name,
                                            plan=plan, note=note2, added_at=time.time()))
        return entries

    def _accept(self) -> None:
        entries = self._collect_entries()
        if not entries:
            self._status.setText("请先在列表里选中至少一项。")
            return
        try:
            added = self.state.catalog_add(entries)
        except Exception as e:  # noqa: BLE001
            self._status.setText(f"保存失败：{e}")
            return
        self.added_total += added
        picked = len(entries)
        if added:
            msg = f"已加入 {added} 个软件（本次选择 {picked} 个）"
        else:
            msg = f"本次选择 {picked} 个都已经在目录里了"
        # clear the current selection so the user can keep adding more batches
        self.rules_list.clearSelection()
        self.winget_list.clearSelection()
        self.apps_list.clearSelection()
        self._status.setText(msg + "。可以换来源继续挑选，加完点「完成」。")


class HiddenWingetDialog(QDialog):
    """Review / restore winget packages put on the ignore list."""

    def __init__(self, state, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.setWindowTitle("已隐藏的 winget 更新")
        self.resize(580, 460)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 18, 22, 16)
        lay.setSpacing(10)
        lay.addWidget(DialogHeader(
            "已隐藏的 winget 更新",
            "隐藏后，「软件更新」页不再显示这些 winget 更新，自动更新也会跳过它们（通常用于改用官网规则管理同一款软件）。"))
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self.empty_lbl = ElidedLabel("")
        self.empty_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        lay.addWidget(self.empty_lbl)
        row = QHBoxLayout()
        row.addStretch(1)
        close = make_button("关闭", "secondary")
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self.restore_btn = make_button("恢复所选", "primary")
        self.restore_btn.clicked.connect(self._restore)
        row.addWidget(self.restore_btn)
        lay.addLayout(row)
        self._fill()

    def _fill(self) -> None:
        ids, names = self.state.hidden_winget()
        self.list.clear()
        for pid in sorted(ids):
            it = QListWidgetItem(f"{names.get(pid, pid)}    ·    {pid}")
            it.setData(Qt.ItemDataRole.UserRole, pid)
            self.list.addItem(it)
        self.restore_btn.setEnabled(bool(ids))
        self.empty_lbl.setText("当前没有隐藏的 winget 更新。" if not ids else
                               f"共 {len(ids)} 项被隐藏。选中后点「恢复所选」即可重新显示。")

    def _restore(self) -> None:
        for it in self.list.selectedItems():
            self.state.unhide_winget(it.data(Qt.ItemDataRole.UserRole))
        self._fill()
