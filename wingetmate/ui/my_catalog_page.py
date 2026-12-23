"""My software catalog: one screen merging official-site rules and winget packages."""
from __future__ import annotations

import json
import time

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMenu, QStackedLayout,
    QVBoxLayout, QWidget,
)

from wingetmate.core.catalog import KIND_LABELS, PLAN_LABELS
from wingetmate.ui import theme
from wingetmate.ui.common import PageHeader, ScrollColumn, clear_layout, fmt_ts
from wingetmate.ui.catalog_dialogs import CatalogAddDialog, HiddenWingetDialog
from wingetmate.ui.widgets import (
    Check, ElidedLabel, EmptyState, StatCard, hline, make_button, make_chip,
)

COL_INSTALLED = 116
COL_LATEST = 104
COL_STATUS = 128
COL_PLAN = 124
COL_ACT = 56
COL_REMOVE = 32

_KIND_TONE = {"rule": "purple", "winget": "blue", "manual": "muted"}


class CatalogRow(QFrame):
    action_clicked = Signal(str)  # entry key
    checked_toggled = Signal(str, bool)  # entry key, checked

    def __init__(self, view: dict, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        entry = view["entry"]
        self.key = entry.key
        note = (entry.note or "").strip()
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(82 if note else 66)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(12)

        self.check = Check(False)
        self.check.setToolTip("勾选后可用底栏的「执行所选」批量安装 / 更新")
        lay.addWidget(self.check)

        col = QVBoxLayout()
        col.setSpacing(3)
        name_lbl = ElidedLabel(entry.name)
        name_lbl.setObjectName("rowTitle")
        col.addWidget(name_lbl)
        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)
        sub_row.addWidget(make_chip(KIND_LABELS.get(entry.kind, entry.kind), _KIND_TONE.get(entry.kind, "muted")))
        if view.get("hint"):
            chip = make_chip(view["hint"], "amber")
            chip.setToolTip(view.get("hint_tooltip") or view["hint"])
            sub_row.addWidget(chip)
        sub = view.get("sub") or ""
        if sub:
            sub_lbl = ElidedLabel(sub)
            sub_lbl.setObjectName("rowSub")
            sub_row.addWidget(sub_lbl, 1)
        else:
            sub_row.addStretch(1)
        col.addLayout(sub_row)
        if note:
            note_lbl = ElidedLabel("备注：" + note)
            note_lbl.setObjectName("rowSub")
            col.addWidget(note_lbl)
        lay.addLayout(col, 1)

        inst = ElidedLabel(view.get("installed") or "—")
        inst.setFixedWidth(COL_INSTALLED)
        inst.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; background: transparent;")
        lay.addWidget(inst)

        latest = ElidedLabel(view.get("latest") or "")
        latest.setFixedWidth(COL_LATEST)
        latest.setStyleSheet("color: #8CB4FF; font-size: 13px; font-weight: 600; background: transparent;")
        lay.addWidget(latest)

        cell = QWidget()
        cell.setFixedWidth(COL_STATUS)
        cell.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.addWidget(make_chip(view.get("status_text") or "—", view.get("status_tone") or "muted"))
        cl.addStretch(1)
        lay.addWidget(cell)

        self.plan_combo = QComboBox()
        for key, label in PLAN_LABELS.items():
            self.plan_combo.addItem(label, key)
        self.plan_combo.setCurrentIndex(max(0, list(PLAN_LABELS).index(entry.plan)))
        self.plan_combo.setFixedWidth(COL_PLAN)
        self.plan_combo.setMinimumHeight(32)
        self.plan_combo.setToolTip("规划这个软件：保持更新 / 待安装 / 仅记录 / 忽略")
        lay.addWidget(self.plan_combo)

        act_wrap = QWidget()
        act_wrap.setFixedWidth(COL_ACT)
        act_wrap.setStyleSheet("background: transparent;")
        aw = QHBoxLayout(act_wrap)
        aw.setContentsMargins(0, 0, 0, 0)
        self.act_btn = make_button({"install": "安装", "update": "更新"}.get(view.get("action") or "", ""),
                                   "secondary", size="sm")
        self.act_btn.setFixedWidth(COL_ACT)
        if view.get("action"):
            verb = "安装" if view["action"] == "install" else "更新"
            self.act_btn.setToolTip(f"直接{verb}「{entry.name}」（执行过程和结果与「软件更新」页一致）")
        else:
            self.act_btn.setVisible(False)
        aw.addWidget(self.act_btn)
        lay.addWidget(act_wrap)

        self.act_btn.clicked.connect(lambda _=False: self.action_clicked.emit(self.key))

        self.remove_btn = make_button("", "ghost", icon_name="trash", size="icon")
        self.remove_btn.setFixedSize(COL_REMOVE, 30)
        self.remove_btn.setToolTip("从目录移除")
        lay.addWidget(self.remove_btn)


class CatalogPage(QWidget):
    def __init__(self, state, mw, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.mw = mw
        self._views: list[dict] = []
        self._checked: set[str] = set()

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)

        self.header = PageHeader(
            "软件目录",
            "把官网规则与 winget 放进同一张清单，逐个规划安装与更新渠道",
        )
        self.hidden_btn = make_button("已隐藏 0", "secondary", icon_name="eye-off",
                                      tooltip="查看 / 恢复被隐藏的 winget 更新")
        self.hidden_btn.clicked.connect(self._manage_hidden)
        self.export_btn = make_button("导出", "secondary", icon_name="download",
                                      tooltip="导出软件目录为 Markdown 或 JSON")
        self.export_btn.clicked.connect(self._open_export_menu)
        self.refresh_btn = make_button("刷新状态", "secondary", icon_name="refresh")
        self.refresh_btn.setToolTip("重新检查官网规则、winget 更新列表和本机已装版本，完成后目录自动刷新")
        self.refresh_btn.clicked.connect(self._refresh)
        self.add_btn = make_button("添加软件", "primary", icon_name="plus")
        self.add_btn.clicked.connect(self._add)
        for b in (self.hidden_btn, self.export_btn, self.refresh_btn, self.add_btn):
            self.header.add_action(b)
        root.addWidget(self.header)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.card_total = StatCard("目录条目", "package", "blue")
        self.card_install = StatCard("待安装", "download", "amber")
        self.card_update = StatCard("目录内可更新", "update", "purple")
        for c in (self.card_total, self.card_install, self.card_update):
            stats.addWidget(c, 1)
        root.addLayout(stats)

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
        self.check_all.setToolTip("全选 / 取消全选（用于底栏「执行所选」批量执行）")
        self.check_all.toggled.connect(self._toggle_all)
        self.check_all.setEnabled(False)
        hr.addWidget(self.check_all)
        lbl = QLabel("软件")
        lbl.setObjectName("colHead")
        hr.addWidget(lbl, 1)
        for text, width in (("已装版本", COL_INSTALLED), ("最新版本", COL_LATEST),
                            ("状态", COL_STATUS), ("计划", COL_PLAN), ("操作", COL_ACT)):
            l2 = QLabel(text)
            l2.setObjectName("colHead")
            l2.setFixedWidth(width)
            hr.addWidget(l2)
        spacer = QLabel("")
        spacer.setFixedWidth(COL_REMOVE)
        hr.addWidget(spacer)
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
        self.empty_state = EmptyState(
            "package", "目录还是空的",
            "点「添加软件」从官网规则 / winget 搜索 / 本机已装里挑选；也可以在「软件更新」页右键任意一行加入目录。")
        # a SEPARATE button instance here: reusing the header button would reparent
        # it out of the header (Qt widgets have exactly one parent) and the header
        # would silently lose its「添加软件」button forever
        self.empty_add_btn = make_button("添加软件", "primary", icon_name="plus")
        self.empty_add_btn.clicked.connect(self._add)
        self.empty_state.add_button(self.empty_add_btn)
        el.addWidget(self.empty_state)
        self.stack.addWidget(self.empty_wrap)
        card_lay.addLayout(self.stack, 1)
        root.addWidget(card, 1)

        bar = QFrame()
        bar.setObjectName("actionBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 9, 10, 9)
        bl.setSpacing(10)
        self.sel_lbl = QLabel("勾选软件以批量执行；winget 未安装的会安装，其余走对应渠道更新")
        self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
        bl.addWidget(self.sel_lbl, 1)
        self.run_btn = make_button("执行所选", "primary", icon_name="play")
        self.run_btn.setEnabled(False)
        self.run_btn.setToolTip("批量执行勾选的软件：winget 未安装的用 winget 安装，其余走对应渠道更新")
        self.run_btn.clicked.connect(self._run_selected)
        bl.addWidget(self.run_btn)
        root.addWidget(bar)

        self._rebuild()
        state.changed.connect(self._on_changed)
        state.task_started.connect(lambda _l: self._update_run_btn())
        state.task_finished.connect(self._update_run_btn)

    # ------------------------------------------------------------------ events
    def _on_changed(self, topic: str) -> None:
        if topic in ("mycatalog", "updates", "rules", "winget"):
            self._rebuild()

    # ------------------------------------------------------------------ actions
    def _add(self) -> None:
        dlg = CatalogAddDialog(self.state, self)
        dlg.exec()
        if dlg.added_total:
            self.mw.show_toast(f"本次共把 {dlg.added_total} 个软件加入目录", "success")

    def _refresh(self) -> None:
        self.mw.start_check(manual=True)
        self.mw.show_toast("正在重新检查，完成后目录会自动刷新", "info")

    def _manage_hidden(self) -> None:
        dlg = HiddenWingetDialog(self.state, self)
        dlg.exec()

    def _set_plan(self, key: str, plan_key: str) -> None:
        self.state.catalog_set(key, plan=plan_key)

    def _remove(self, key: str) -> None:
        self.state.catalog_remove(key)
        self.mw.show_toast("已从目录移除", "info")

    def _open_export_menu(self) -> None:
        if not self._views:
            self.mw.show_toast("目录还是空的，先添加几个软件", "warn")
            return
        menu = QMenu(self)
        act_md = QAction(theme.svg_icon("download", theme.TEXT_2, 15), "导出为 Markdown…", menu)
        act_json = QAction(theme.svg_icon("download", theme.TEXT_2, 15), "导出为 JSON…", menu)
        menu.addAction(act_md)
        menu.addAction(act_json)
        chosen = menu.exec(self.export_btn.mapToGlobal(QPoint(0, self.export_btn.height() + 4)))
        if chosen is act_md:
            self._export("md")
        elif chosen is act_json:
            self._export("json")

    def _export(self, fmt: str) -> None:
        views = self._views
        if not views:
            self.mw.show_toast("目录还是空的，先添加几个软件", "warn")
            return
        if fmt == "md":
            path, _ = QFileDialog.getSaveFileName(self, "导出软件目录", "我的软件目录.md",
                                                  "Markdown (*.md)")
            if not path:
                return
            lines = ["# 我的软件目录", "",
                     f"> 导出自 WingetMate · {len(views)} 个条目 · {fmt_ts(self.state.last_check_at, '尚未检查更新')}", "",
                     "| 软件 | 来源 | 计划 | 已装版本 | 最新版本 | 状态 | 备注 |",
                     "|---|---|---|---|---|---|---|"]
            for v in views:
                e = v["entry"]
                lines.append("| {name} | {kind} | {plan} | {inst} | {latest} | {status} | {note} |".format(
                    name=e.name.replace("|", "\\|"), kind=KIND_LABELS.get(e.kind, e.kind),
                    plan=PLAN_LABELS.get(e.plan, e.plan), inst=v.get("installed") or "—",
                    latest=v.get("latest") or "—", status=v.get("status_text") or "—",
                    note=(e.note or "").replace("|", "\\|")))
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
                self.mw.show_toast(f"已导出 Markdown：{path}", "success")
            except OSError as e:
                self.mw.show_toast(f"导出失败：{e}", "error")
        else:
            path, _ = QFileDialog.getSaveFileName(self, "导出软件目录", "我的软件目录.json",
                                                  "JSON (*.json)")
            if not path:
                return
            data = {"version": 1, "exportedAt": __import__("time").time(),
                    "entries": [v["entry"].to_dict() for v in views]}
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                self.mw.show_toast(f"已导出 JSON：{path}", "success")
            except OSError as e:
                self.mw.show_toast(f"导出失败：{e}", "error")

    # ------------------------------------------------------------------ render
    def _rebuild(self) -> None:
        st = self.state
        self._views = st.catalog_views()
        views = self._views
        n_total = len(views)
        n_install = sum(1 for v in views if v["entry"].plan == "install")
        n_update = sum(1 for v in views if "可更新" in (v.get("status_text") or ""))
        self.card_total.set(str(n_total), "个软件在你的目录里" if n_total else "还没有条目")
        self.card_install.set(str(n_install), "个标记为待安装" if n_install else "没有待安装")
        self.card_update.set(str(n_update), "个可更新" if n_update else "目录内没有可更新项")
        hidden_ids, _names = st.hidden_winget()
        self.hidden_btn.setText(f"已隐藏 {len(hidden_ids)}")

        valid = {v["entry"].key for v in views}
        self._checked &= valid
        has_items = bool(views)
        self.header_wrap.setVisible(has_items)
        if has_items:
            self.stack.setCurrentWidget(self.list_wrap)
            clear_layout(self.scroll.vbox)
            for v in views:
                row = CatalogRow(v)
                key = v["entry"].key
                row.check.setChecked(key in self._checked)
                row.check.toggled.connect(lambda on, k=key: self._on_row_checked(k, on))
                row.plan_combo.currentIndexChanged.connect(
                    lambda idx, k=key, combo=row.plan_combo:
                        QTimer.singleShot(0, lambda: self._set_plan(k, combo.itemData(idx))))
                row.remove_btn.clicked.connect(lambda _=False, k=key: self._remove(k))
                row.action_clicked.connect(self._act)
                self.scroll.vbox.addWidget(row)
            self.scroll.vbox.addStretch(1)
        else:
            self.stack.setCurrentWidget(self.empty_wrap)
        self.scroll._sync_header()  # noqa: SLF001
        self._update_run_btn()

    # ------------------------------------------------------------------ batch
    def _on_row_checked(self, key: str, on: bool) -> None:
        if on:
            self._checked.add(key)
        else:
            self._checked.discard(key)
        self._update_run_btn()

    def _toggle_all(self, on: bool) -> None:
        if on:
            self._checked = {v["entry"].key for v in self._views}
        else:
            self._checked.clear()
        for row in self._iter_rows():
            row.check.setChecked(row.key in self._checked, emit=False)
        self._update_run_btn()

    def _iter_rows(self):
        for i in range(self.scroll.vbox.count()):
            w = self.scroll.vbox.itemAt(i).widget()
            if isinstance(w, CatalogRow):
                yield w

    def _runnable_views(self) -> list[dict]:
        return [v for v in self._views
                if v["entry"].key in self._checked and v.get("action")]

    def _update_run_btn(self) -> None:
        keys = {v["entry"].key for v in self._views}
        checked_n = len(self._checked & keys)
        n = len(self._runnable_views())
        busy = bool(getattr(self.state, "busy", False))
        self.check_all.setEnabled(bool(keys) and not busy)
        self.check_all.setChecked(bool(keys) and checked_n == len(keys), emit=False)
        self.run_btn.setText(f"执行所选（{n}）" if n else "执行所选")
        self.run_btn.setEnabled(n > 0 and not busy)
        self.refresh_btn.setEnabled(not busy)
        self.add_btn.setEnabled(not busy)
        if checked_n:
            extra = f" · {n} 项可执行" if n else " · 当前没有可执行的操作"
            self.sel_lbl.setText(f"已选 {checked_n} 项{extra}")
            self.sel_lbl.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px;")
        elif keys:
            self.sel_lbl.setText("勾选软件以批量执行；winget 未安装的会安装，其余走对应渠道更新")
            self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")

    def _run_selected(self) -> None:
        runnable = self._runnable_views()
        if not runnable:
            self.mw.show_toast("先勾选要安装 / 更新的软件（行首复选框）", "warn")
            return
        install_items = []
        update_keys = []
        skipped = 0
        for v in runnable:
            e = v["entry"]
            if e.kind == "rule":
                update_keys.append(f"rule:{e.ref}")
            elif e.kind == "winget" and v.get("action") == "update":
                update_keys.append(f"winget:{e.ref}")
            elif e.kind == "winget" and v.get("action") == "install":
                from wingetmate.core.models import CatalogItem
                install_items.append(CatalogItem(id=e.ref, name=e.name,
                                                 version=v.get("latest") or "", source="winget"))
            else:
                skipped += 1
        total = len(install_items) + len(update_keys)
        if skipped:
            self.mw.show_toast(f"{skipped} 个勾选项当前没有可执行的操作，已跳过", "info")
        if not total:
            return
        names = "、".join(v["entry"].name for v in runnable[:3]) + ("等" if total > 3 else "")

        def run_updates(_res=None) -> None:
            if update_keys:
                self.mw.start_update(update_keys)

        if install_items:
            self.mw.show_toast(f"开始批量安装 {total} 项（{names}），完成后自动继续更新任务", "info")
            self.mw.start_install(install_items, on_done=run_updates)
        else:
            self.mw.show_toast(f"开始批量更新 {total} 项（{names}）", "info")
            self.mw.start_update(update_keys)

    def _act(self, key: str) -> None:
        """Run the install/update action for a catalog row through the shared channels."""
        v = next((x for x in self._views if x["entry"].key == key), None)
        if v is None:
            return
        entry = v["entry"]
        act = v.get("action")
        if entry.kind == "rule":
            self.mw.start_update([f"rule:{entry.ref}"])
            verb = "更新" if act == "update" else "安装"
        elif entry.kind == "winget":
            if act == "update":
                self.mw.start_update([f"winget:{entry.ref}"])
                verb = "更新"
            else:
                from wingetmate.core.models import CatalogItem
                self.mw.start_install([CatalogItem(id=entry.ref, name=entry.name,
                                                   version=v.get("latest") or "", source="winget")])
                verb = "安装"
        else:
            return
        self.mw.show_toast(f"已开始{verb}「{entry.name}」，进度和结果可在「软件更新」页看到", "info")
