"""Software updates page: winget upgrades + website-rule updates in one list."""
from __future__ import annotations

import urllib.parse

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QSizePolicy, QStackedLayout, QVBoxLayout, QWidget,
)

from wingetmate.core.rules import rule_netdisk_platform
from wingetmate.ui import theme
from wingetmate.ui.catalog_dialogs import HiddenWingetDialog
from wingetmate.ui.common import PageHeader, ScrollColumn, clear_layout, fmt_interval, fmt_ts
from wingetmate.ui.widgets import (
    Check, ElidedLabel, EmptyState, StatCard, hline, make_button, make_chip, repolish, set_tone,
)

COL_INSTALLED = 118
COL_AVAILABLE = 118
COL_STATUS = 128

_STATE_STYLE = {
    None: ("可更新", "amber"),
    "idle": ("可更新", "amber"),
    "queued": ("排队中", "muted"),
    "running": ("更新中", "amber"),
    "done": ("已更新", "green"),
    "opened": ("已打开启动器", "blue"),
    "skipped": ("已是最新", "muted"),
    "failed": ("更新失败", "red"),
}


class UpdateRow(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, item: dict, checked: bool, row_state: dict | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = item["key"]
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(64)
        self.setProperty("selected", bool(checked))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(12)

        self.check = Check(checked)
        self.check.toggled.connect(lambda v: self.toggled.emit(self.key, v))
        lay.addWidget(self.check)

        col = QVBoxLayout()
        col.setSpacing(3)
        name_lbl = ElidedLabel(item["name"])
        name_lbl.setObjectName("rowTitle")
        col.addWidget(name_lbl)
        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)
        if item["kind"] == "rule":
            sub_row.addWidget(make_chip("官网规则", "purple"))
            if item.get("netdisk"):
                chip_nd = make_chip("网盘", "cyan")
                chip_nd.setToolTip("这条规则从网盘分享读取文件，下载时会自动换取临时直链")
                sub_row.addWidget(chip_nd)
            if item.get("portable"):
                chip_p = make_chip("绿色版", "green")
                chip_p.setToolTip("下载后解压到指定目录并创建快捷方式，不需要安装程序")
                sub_row.addWidget(chip_p)
            if item.get("manual"):
                chip = make_chip("需点向导", "amber")
                chip.setToolTip("该安装程序不支持静默参数：更新时会弹出安装向导，需要你手动点击完成安装")
                sub_row.addWidget(chip)
            if item.get("external"):
                chip = make_chip("外部启动器", "blue")
                chip.setToolTip("这条规则只跟踪版本：更新时会打开厂商启动器（或官网），请在启动器里完成更新")
                sub_row.addWidget(chip)
        else:
            sub_row.addWidget(make_chip(item.get("source") or "winget", "blue"))
        sub = item.get("sub") or ""
        if sub:
            sub_lbl = ElidedLabel(sub)
            sub_lbl.setObjectName("rowSub")
            sub_row.addWidget(sub_lbl, 1)
        else:
            sub_row.addStretch(1)
        col.addLayout(sub_row)
        lay.addLayout(col, 1)

        inst = ElidedLabel(item.get("installed") or "未知")
        inst.setFixedWidth(COL_INSTALLED)
        inst.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; background: transparent;")
        lay.addWidget(inst)

        avail = ElidedLabel(item.get("available") or "")
        avail.setFixedWidth(COL_AVAILABLE)
        avail.setStyleSheet("color: #8CB4FF; font-size: 13px; font-weight: 600; background: transparent;")
        lay.addWidget(avail)

        st_cell = QWidget()
        st_cell.setFixedWidth(COL_STATUS)
        st_cell.setStyleSheet("background: transparent;")
        st_lay = QHBoxLayout(st_cell)
        st_lay.setContentsMargins(0, 0, 0, 0)
        st_lay.setSpacing(0)
        state_key = (row_state or {}).get("state")
        text, tone = _STATE_STYLE.get(state_key, _STATE_STYLE[None])
        self.status_chip = make_chip(text, tone)
        st_lay.addWidget(self.status_chip)
        st_lay.addStretch(1)
        lay.addWidget(st_cell)
        msg = (row_state or {}).get("message") or ""
        if msg:
            self.status_chip.setToolTip(msg)
            st_cell.setToolTip(msg)

    def set_checked(self, checked: bool) -> None:
        self.check.setChecked(checked, emit=False)
        self.set_selected(checked)

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) != bool(selected):
            self.setProperty("selected", bool(selected))
            repolish(self)


class UpdatesPage(QWidget):
    def __init__(self, state, mw, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.mw = mw
        self.selected: set[str] = set()
        self._rows: dict[str, UpdateRow] = {}
        self._items: list[dict] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)

        self.header = PageHeader("软件更新", "检测已装软件的新版本，不论是否由本工具安装")
        self.hidden_btn = make_button("已隐藏 0", "secondary", icon_name="eye-off",
                                      tooltip="查看 / 恢复被隐藏的 winget 更新")
        self.hidden_btn.clicked.connect(self._manage_hidden)
        self.header.add_action(self.hidden_btn)
        self.check_btn = make_button("立即检查", "primary", icon_name="refresh")
        self.check_btn.clicked.connect(lambda: self.mw.start_check(manual=True))
        self.header.add_action(self.check_btn)
        root.addWidget(self.header)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        self.card_winget = StatCard("winget 可更新", "update", "blue")
        self.card_rules = StatCard("官网规则可更新", "globe", "purple")
        self.card_auto = StatCard("自动检查", "clock", "green")
        for c in (self.card_winget, self.card_rules, self.card_auto):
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
        self.check_all.setToolTip("全选 / 取消全选")
        self.check_all.toggled.connect(self._toggle_all)
        hr.addWidget(self.check_all)
        lbl = QLabel("软件")
        lbl.setObjectName("colHead")
        hr.addWidget(lbl, 1)
        for text, width in (("已装版本", COL_INSTALLED), ("可更新", COL_AVAILABLE), ("状态", COL_STATUS)):
            l2 = QLabel(text)
            l2.setObjectName("colHead")
            l2.setFixedWidth(width)
            hr.addWidget(l2)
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
        self.empty_state = EmptyState("check", "所有软件都是最新版", "winget 与官网规则都没有发现可用更新。")
        self.empty_btn = make_button("立即检查", "secondary", icon_name="refresh", size="sm")
        self.empty_btn.clicked.connect(lambda: self.mw.start_check(manual=True))
        self.empty_state.add_button(self.empty_btn)
        el.addWidget(self.empty_state)
        self.stack.addWidget(self.empty_wrap)

        card_lay.addLayout(self.stack, 1)
        root.addWidget(card, 1)

        bar = QFrame()
        bar.setObjectName("actionBar")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(16, 9, 10, 9)
        bl.setSpacing(10)
        self.sel_lbl = QLabel("勾选要更新的软件")
        self.sel_lbl.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 13px;")
        bl.addWidget(self.sel_lbl)
        bl.addStretch(1)
        self.update_btn = make_button("更新所选", "primary", icon_name="update")
        self.update_btn.clicked.connect(self._update_selected)
        bl.addWidget(self.update_btn)
        root.addWidget(bar)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(50)
        self._refresh_timer.timeout.connect(self._rebuild)

        state.changed.connect(self._on_changed)
        state.task_started.connect(lambda _l: self._on_task_state())
        state.task_finished.connect(self._on_task_state)
        self._rebuild()

    # ------------------------------------------------------------------ events
    def _on_changed(self, topic: str) -> None:
        if topic in ("winget", "rules", "updates", "rowstate", "settings"):
            self._refresh_timer.start()

    def _on_task_state(self) -> None:
        self._update_actions()
        self._refresh_timer.start()

    def _manual_check(self) -> None:
        self.mw.start_check(manual=True)

    def _toggle_all(self, checked: bool) -> None:
        self.selected = {it["key"] for it in self._items} if checked else set()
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

    def _update_selected(self) -> None:
        keys = [it["key"] for it in self._items if it["key"] in self.selected]
        if keys:
            self.mw.start_update(keys)

    # ------------------------------------------------------------------ row context menu
    def _show_row_menu(self, row: UpdateRow, global_pos) -> None:
        it = next((x for x in self._items if x["key"] == row.key), None)
        if it is None:
            return
        menu = QMenu(self)
        if it["kind"] == "winget":
            act_hide = QAction(f"隐藏「{it['name']}」的 winget 更新", menu)
            act_hide.setToolTip("加入忽略名单：不再显示这条 winget 更新，也不会被自动更新；"
                                "同款软件改由官网规则管理时常用")
            act_hide.triggered.connect(lambda: self._hide_winget(it))
            menu.addAction(act_hide)
            menu.addSeparator()
        act_cat = QAction("加入软件目录", menu)
        act_cat.setToolTip("把这个软件加进「软件目录」，和官网规则 / winget 一起统一规划")
        act_cat.triggered.connect(lambda: self._add_to_catalog(it))
        menu.addAction(act_cat)
        menu.exec(global_pos)

    def _hide_winget(self, it: dict) -> None:
        upg = it.get("upg")
        if upg is None:
            return
        self.state.hide_winget(upg)
        self.mw.show_toast(f"已隐藏「{it['name']}」的 winget 更新（可在「已隐藏」里恢复）", "success")

    def _add_to_catalog(self, it: dict) -> None:
        import time as _time
        from wingetmate.core.catalog import CatalogEntry
        if it["kind"] == "rule":
            entry = CatalogEntry(key="", name=it["name"], kind="rule", ref=it["id"],
                                 plan="keep", added_at=_time.time())
        elif it["kind"] == "winget":
            entry = CatalogEntry(key="", name=it["name"], kind="winget", ref=it["id"],
                                 plan="keep", added_at=_time.time())
        else:
            return
        added = self.state.catalog_add([entry])
        if added:
            self.mw.show_toast(f"已把「{it['name']}」加入软件目录", "success")
        else:
            self.mw.show_toast("它已经在目录里了", "info")

    def _manage_hidden(self) -> None:
        dlg = HiddenWingetDialog(self.state, self)
        dlg.exec()

    # ------------------------------------------------------------------ render
    def _build_items(self) -> list[dict]:
        items: list[dict] = []
        for u in self.state.upgrades:
            items.append({
                "key": f"winget:{u.id}", "kind": "winget", "name": u.name, "id": u.id,
                "installed": u.installed, "available": u.available, "source": u.source, "sub": u.id,
                "upg": u,
            })
        for rule, st in self.state.rule_updates():
            host = ""
            try:
                host = urllib.parse.urlparse(rule.monitor_url).netloc
            except Exception:
                host = ""
            items.append({
                "key": f"rule:{rule.id}", "kind": "rule", "name": rule.name, "id": rule.id,
                "installed": st.installed, "available": st.latest, "source": "官网规则",
                "sub": host, "note": st.note,
                "manual": rule.installer_type == "exe" and not (rule.silent_args or "").strip(),
                "netdisk": bool(rule_netdisk_platform(rule)),
                "portable": (rule.installer_type or "").lower() == "portable",
                "external": (rule.installer_type or "").lower() == "external",
                "rule": rule,
            })
        return items

    def _update_actions(self) -> None:
        items = self._items
        self.selected &= {it["key"] for it in items}
        n = len(self.selected)
        busy = self.state.busy
        self.check_btn.setEnabled(not busy)
        self.check_btn.setText("检查中…" if busy and "检查" in (self.state.task_label or "") else "立即检查")
        self.empty_btn.setEnabled(not busy)
        self.update_btn.setEnabled(bool(n) and not busy)
        self.update_btn.setText(f"更新所选（{n}）" if n else "更新所选")
        if n:
            self.sel_lbl.setText(f"已选 {n} 项 · 将按顺序逐项更新")
            self.sel_lbl.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px;")
        else:
            self.sel_lbl.setText("勾选要更新的软件，支持 winget 与官网规则混合批量更新")
            self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
        self.check_all.setEnabled(bool(items))
        self.check_all.setChecked(bool(items) and n == len(items), emit=False)

    def _rebuild(self) -> None:
        st = self.state
        self._items = self._build_items()
        self.selected &= {it["key"] for it in self._items}
        winget_n = len(st.upgrades)
        rule_n = len(st.rule_updates())
        hidden_ids, _names = st.hidden_winget()
        self.hidden_btn.setText(f"已隐藏 {len(hidden_ids)}")

        # stats
        self.card_winget.set(str(winget_n), "个已装软件可升级" if winget_n else "暂无可用升级")
        enabled_rules = sum(1 for r in st.rules.rules if r.enabled)
        self.card_rules.set(str(rule_n), "条官网规则发现新版" if enabled_rules else "还没有启用官网规则")
        auto_on = bool(st.settings.get("autoCheck", True))
        any_auto = bool(st.settings.get("autoUpdateWinget") or st.settings.get("autoUpdateRules"))
        if auto_on:
            self.card_auto.set_tone("green", "clock")
            self.card_auto.set("已开启", f"{fmt_interval(st.settings.get('checkIntervalHours', 6))} · "
                                        + ("自动安装更新" if any_auto else "仅检查，不自动安装"), theme.GREEN)
        else:
            self.card_auto.set_tone("amber", "clock")
            self.card_auto.set("已关闭", "仅手动检查", theme.AMBER)
        self.card_auto.setToolTip(f"上次检查：{fmt_ts(st.last_check_at)}")
        self.header.set_subtitle(f"检测已装软件的新版本，不论是否由本工具安装  ·  上次检查：{fmt_ts(st.last_check_at)}")

        has_items = bool(self._items)
        self.header_wrap.setVisible(has_items)
        if has_items:
            self.stack.setCurrentWidget(self.list_wrap)
            clear_layout(self.scroll.vbox)
            self._rows = {}
            for it in self._items:
                row = UpdateRow(it, it["key"] in self.selected, st.row_state.get(it["key"]))
                row.toggled.connect(self._toggle_row)
                row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
                row.customContextMenuRequested.connect(
                    lambda pos, r=row: self._show_row_menu(r, r.mapToGlobal(pos)))
                self.scroll.vbox.addWidget(row)
                self._rows[it["key"]] = row
            self.scroll.vbox.addStretch(1)
        else:
            self.stack.setCurrentWidget(self.empty_wrap)
            self._rows = {}
            last = fmt_ts(st.last_check_at)
            if st.busy and "检查" in (st.task_label or ""):
                self.empty_state.set_text("正在检查更新…", "正在读取 winget 升级列表并检查全部官网规则，稍等片刻。")
                self.empty_btn.setVisible(False)
            elif not st.last_check_at and not st.checked_winget_at:
                self.empty_state.set_text("还没有检查过", "点击「立即检查」，一次性对比 winget 清单与全部官网规则。")
                self.empty_btn.setVisible(True)
            else:
                self.empty_state.set_text("所有软件都是最新版",
                                          f"winget 与官网规则都没有发现可用更新。上次检查：{last}")
                self.empty_btn.setVisible(True)
        self._update_actions()
