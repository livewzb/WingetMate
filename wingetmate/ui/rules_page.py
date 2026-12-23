"""Official-website rules page: list, add, test, batch check/update."""
from __future__ import annotations

import json
import urllib.parse
import webbrowser

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QMessageBox, QStackedLayout,
    QVBoxLayout, QWidget,
)

from wingetmate.core.netdisk import platform_label
from wingetmate.core.rules import rule_netdisk_platform
from wingetmate.ui import theme
from wingetmate.ui.common import PageHeader, ScrollColumn, clear_layout, fmt_ts
from wingetmate.ui.rule_dialog import RuleDialog
from wingetmate.ui.widgets import (
    Check, ElidedLabel, EmptyState, WrapLabel, hline, make_button, make_chip, repolish,
)

COL_LATEST = 96
COL_INSTALLED = 112
COL_STATUS = 118
COL_ACTIONS = 102

_RULE_STATE = {
    "unknown": ("未检查", "muted"),
    "checking": ("检查中", "amber"),
    "update": ("可更新", "amber"),
    "current": ("已是最新", "green"),
    "not_installed": ("未安装", "muted"),
    "installed_unknown": ("版本未知", "amber"),
    "error": ("检查失败", "red"),
}
_ROW_OVERRIDE = {
    "queued": ("排队中", "muted"),
    "running": ("处理中", "amber"),
    "done": ("已更新", "green"),
    "skipped": ("已是最新", "muted"),
    "failed": ("更新失败", "red"),
}


class RuleRow(QFrame):
    toggled = Signal(str, bool)
    edit = Signal(str)
    delete = Signal(str)
    open_home = Signal(str)

    def __init__(self, rule, st, row_state: dict | None, checked: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rule_id = rule.id
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedHeight(68)
        self.setProperty("selected", bool(checked))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(12)

        self.check = Check(checked)
        self.check.toggled.connect(lambda v: self.toggled.emit(self.rule_id, v))
        lay.addWidget(self.check)

        col = QVBoxLayout()
        col.setSpacing(4)
        name_lbl = ElidedLabel(rule.name)
        name_lbl.setObjectName("rowTitle")
        col.addWidget(name_lbl)
        sub_row = QHBoxLayout()
        sub_row.setSpacing(6)
        if not rule.enabled:
            sub_row.addWidget(make_chip("已停用", "muted"))
        elif rule.auto_update:
            sub_row.addWidget(make_chip("自动更新", "purple"))
        else:
            sub_row.addWidget(make_chip("仅手动", "muted"))
        nd = rule_netdisk_platform(rule)
        if nd:
            chip_nd = make_chip("网盘", "cyan")
            chip_nd.setToolTip(f"从{platform_label(nd)}分享读取文件；下载前会自动换取临时直链")
            sub_row.addWidget(chip_nd)
        if (rule.installer_type or "").lower() == "portable":
            chip_p = make_chip("绿色版", "green")
            chip_p.setToolTip("绿色压缩包：下载后解压到指定目录并创建快捷方式")
            sub_row.addWidget(chip_p)
        if (rule.installer_type or "").lower() == "external":
            chip_e = make_chip("外部启动器", "blue")
            chip_e.setToolTip("只跟踪版本；更新时打开厂商启动器（或官网）完成，不会自动下载安装包")
            sub_row.addWidget(chip_e)
        host = ""
        try:
            host = urllib.parse.urlparse(rule.monitor_url).netloc
        except Exception:
            host = ""
        sub_lbl = ElidedLabel(f"{host}  ·  {rule.notes or ('ID: ' + rule.id)}")
        sub_lbl.setObjectName("rowSub")
        sub_row.addWidget(sub_lbl, 1)
        col.addLayout(sub_row)
        lay.addLayout(col, 1)

        latest = ElidedLabel(st.latest or "—")
        latest.setFixedWidth(COL_LATEST)
        latest.setStyleSheet(
            f"color: {'#8CB4FF' if st.state == 'update' else theme.TEXT_2}; font-size: 13px; "
            f"font-weight: 500; background: transparent;"
        )
        lay.addWidget(latest)

        installed_txt = st.installed or ("未安装" if st.state == "not_installed" else "—")
        installed = ElidedLabel(installed_txt)
        installed.setFixedWidth(COL_INSTALLED)
        installed.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px; background: transparent;")
        lay.addWidget(installed)

        cell = QWidget()
        cell.setFixedWidth(COL_STATUS)
        cell.setStyleSheet("background: transparent;")
        cl = QHBoxLayout(cell)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        text, tone = _RULE_STATE.get(st.state, _RULE_STATE["unknown"])
        tip = st.error or st.note or ""
        if row_state:
            text, tone = _ROW_OVERRIDE.get(row_state.get("state"), (text, tone))
            tip = row_state.get("message") or tip
        self.chip = make_chip(text, tone)
        cl.addWidget(self.chip)
        cl.addStretch(1)
        if tip:
            self.chip.setToolTip(tip)
            cell.setToolTip(tip)
            self.setToolTip(tip)
        lay.addWidget(cell)

        actions = QWidget()
        actions.setFixedWidth(COL_ACTIONS)
        actions.setStyleSheet("background: transparent;")
        al = QHBoxLayout(actions)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(2)
        b_edit = make_button("", "ghost", icon_name="edit", size="icon", tooltip="编辑规则")
        b_edit.setFixedSize(30, 30)
        b_edit.clicked.connect(lambda: self.edit.emit(self.rule_id))
        b_open = make_button("", "ghost", icon_name="external", size="icon", tooltip="打开官网")
        b_open.setFixedSize(30, 30)
        b_open.clicked.connect(lambda: self.open_home.emit(self.rule_id))
        b_del = make_button("", "ghost", icon_name="trash", size="icon", tooltip="删除规则")
        b_del.setFixedSize(30, 30)
        b_del.clicked.connect(lambda: self.delete.emit(self.rule_id))
        al.addWidget(b_edit)
        al.addWidget(b_open)
        al.addWidget(b_del)
        lay.addWidget(actions)

    def set_checked(self, checked: bool) -> None:
        self.check.setChecked(checked, emit=False)
        self.set_selected(checked)

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) != bool(selected):
            self.setProperty("selected", bool(selected))
            repolish(self)


class RulesPage(QWidget):
    def __init__(self, state, mw, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.mw = mw
        self.selected: set[str] = set()
        self._rows: dict[str, RuleRow] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)

        self.header = PageHeader(
            "官网规则",
            "跟踪官网页面与网盘分享；静默安装、弹向导或解压绿色版，手动装的旧版本也能识别",
        )
        self.btn_import = make_button("导入", "secondary", icon_name="upload", tooltip="从 JSON 文件导入规则")
        self.btn_import.clicked.connect(self._import)
        self.btn_export = make_button("导出", "secondary", icon_name="download", tooltip="导出全部规则为 JSON")
        self.btn_export.clicked.connect(self._export)
        self.btn_check_all = make_button("检查全部", "secondary", icon_name="refresh")
        self.btn_check_all.clicked.connect(self._check_all)
        self.btn_new = make_button("新建规则", "primary", icon_name="plus")
        self.btn_new.clicked.connect(self._new_rule)
        for b in (self.btn_import, self.btn_export, self.btn_check_all, self.btn_new):
            self.header.add_action(b)
        root.addWidget(self.header)

        banner = QFrame()
        banner.setObjectName("banner")
        bl = QHBoxLayout(banner)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(10)
        ic = QLabel()
        ic.setPixmap(theme.svg_pixmap("shield", "#8CB4FF", 18))
        ic.setFixedSize(18, 18)
        bl.addWidget(ic, 0, Qt.AlignmentFlag.AlignTop)
        tip = WrapLabel(
            "每条规则 = 版本号正则 + 下载链接正则（或固定地址，或网盘分享链接）+ 显示名正则；不依赖 winget，手动安装的软件也能识别。"
            "保存前先点「测试规则」验证，装包前会校验数字签名；蓝奏云分享无需登录，123 云盘需在设置里登录后才能下载。"
        )
        tip.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px; background: transparent;")
        bl.addWidget(tip, 1)
        root.addWidget(banner)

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
        l0 = QLabel("规则")
        l0.setObjectName("colHead")
        hr.addWidget(l0, 1)
        for text, width in (("官网最新", COL_LATEST), ("已装版本", COL_INSTALLED), ("状态", COL_STATUS), ("操作", COL_ACTIONS)):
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
        self.empty_state = EmptyState(
            "globe", "还没有官网规则",
            "给没有进 winget 的软件写一条规则：正则提取版本号、找到安装包直链、识别已安装版本，之后就能和 winget 软件一起检查更新。",
        )
        eb = make_button("新建第一条规则", "primary", icon_name="plus")
        eb.clicked.connect(self._new_rule)
        self.empty_state.add_button(eb)
        el.addWidget(self.empty_state)
        self.stack.addWidget(self.empty_wrap)
        card_lay.addLayout(self.stack, 1)
        root.addWidget(card, 1)

        bar = QFrame()
        bar.setObjectName("actionBar")
        bl2 = QHBoxLayout(bar)
        bl2.setContentsMargins(16, 9, 10, 9)
        bl2.setSpacing(10)
        self.sel_lbl = QLabel("勾选规则以批量检查或安装/更新")
        self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
        bl2.addWidget(self.sel_lbl, 1)
        self.btn_check_sel = make_button("检查所选", "secondary", icon_name="refresh")
        self.btn_check_sel.clicked.connect(self._check_selected)
        self.btn_apply = make_button("安装 / 更新所选", "primary", icon_name="update")
        self.btn_apply.clicked.connect(self._apply_selected)
        bl2.addWidget(self.btn_check_sel)
        bl2.addWidget(self.btn_apply)
        root.addWidget(bar)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.setSingleShot(True)
        self._refresh_timer.setInterval(50)
        self._refresh_timer.timeout.connect(self._rebuild)

        state.changed.connect(self._on_changed)
        state.task_started.connect(lambda _l: self._update_actions())
        state.task_finished.connect(self._on_task_finished)
        self._rebuild()

    # ------------------------------------------------------------------ events
    def _on_changed(self, topic: str) -> None:
        if topic in ("rules", "updates", "rowstate", "settings"):
            self._refresh_timer.start()

    def _on_task_finished(self) -> None:
        self._update_actions()
        self._refresh_timer.start()

    def _toggle_all(self, checked: bool) -> None:
        self.selected = {r.id for r in self.state.rules.rules} if checked else set()
        for rid, row in self._rows.items():
            row.set_checked(rid in self.selected)
        self._update_actions()

    def _toggle_row(self, rid: str, checked: bool) -> None:
        if checked:
            self.selected.add(rid)
        else:
            self.selected.discard(rid)
        row = self._rows.get(rid)
        if row:
            row.set_selected(checked)
        self._update_actions()

    def _update_actions(self) -> None:
        rules = self.state.rules.rules
        valid = {r.id for r in rules}
        self.selected &= valid
        n = len(self.selected)
        busy = self.state.busy
        for b in (self.btn_new, self.btn_import, self.btn_export, self.btn_check_all):
            b.setEnabled(not busy)
        self.btn_check_sel.setEnabled(bool(n) and not busy)
        self.btn_apply.setEnabled(bool(n) and not busy)
        self.btn_apply.setText(f"安装 / 更新所选（{n}）" if n else "安装 / 更新所选")
        self.btn_check_all.setText("检查中…" if busy and "规则" in (self.state.task_label or "") else "检查全部")
        if n:
            self.sel_lbl.setText(f"已选 {n} 条 · 未安装的会安装，旧版本会更新，已是最新的跳过")
            self.sel_lbl.setStyleSheet(f"color: {theme.TEXT}; font-size: 13px;")
        else:
            self.sel_lbl.setText("勾选规则以批量检查或安装 / 更新；单条规则也可用右侧按钮编辑或打开官网")
            self.sel_lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 13px;")
        self.check_all.setEnabled(bool(rules))
        self.check_all.setChecked(bool(rules) and n == len(rules), emit=False)

    def _rebuild(self) -> None:
        rules = self.state.rules.rules
        self.selected &= {r.id for r in rules}
        self.header_wrap.setVisible(bool(rules))
        if rules:
            self.stack.setCurrentWidget(self.list_wrap)
            clear_layout(self.scroll.vbox)
            self._rows = {}
            for rule in rules:
                st = self.state.rule_status(rule)
                row = RuleRow(rule, st, self.state.row_state.get(f"rule:{rule.id}"), rule.id in self.selected)
                row.toggled.connect(self._toggle_row)
                row.edit.connect(self._edit_rule)
                row.delete.connect(self._delete_rule)
                row.open_home.connect(self._open_home)
                self.scroll.vbox.addWidget(row)
                self._rows[rule.id] = row
            self.scroll.vbox.addStretch(1)
        else:
            self.stack.setCurrentWidget(self.empty_wrap)
            self._rows = {}
        self._update_actions()

    # ------------------------------------------------------------------ actions
    def _start_check(self, rule_ids: list[str] | None, label: str) -> None:
        if self.state.busy:
            self.mw.show_toast("有任务正在运行，请稍候再试", "warn")
            return

        def job(progress):
            res = self.state.check_rules_sync(rule_ids, progress)
            upd = sum(1 for s in res.values() if s.state == "update")
            return {"total": len(res), "updates": upd}

        def done(res):
            self.mw.show_toast(f"规则检查完成：{res['total']} 条，其中 {res['updates']} 条有更新", "success")

        self.state.run_task(label, job, on_done=done)

    def _check_all(self) -> None:
        self._start_check(None, "检查官网规则")

    def _check_selected(self) -> None:
        ids = [r.id for r in self.state.rules.rules if r.id in self.selected]
        if ids:
            self._start_check(ids, "检查官网规则")

    def _apply_selected(self) -> None:
        ids = [r.id for r in self.state.rules.rules if r.id in self.selected]
        if not ids:
            return
        keys = [f"rule:{rid}" for rid in ids]
        self.mw.start_update(keys, on_done=self._after_update)

    def _after_update(self, res: dict) -> None:
        for r in (res or {}).get("results", []):
            if r.get("ok"):
                key = r.get("key", "")
                if key.startswith("rule:"):
                    self.selected.discard(key.split(":", 1)[1])
        self._refresh_timer.start()

    def _new_rule(self) -> None:
        dlg = RuleDialog(self.state, None, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_rule is not None:
            rule = dlg.result_rule
            self.state.save_rule(rule)
            self.mw.show_toast(f"已保存规则「{rule.name}」，正在检查官网…", "success")
            self._start_check([rule.id], "检查官网规则")

    def _edit_rule(self, rule_id: str) -> None:
        rule = self.state.rules.get(rule_id)
        if rule is None:
            return
        dlg = RuleDialog(self.state, rule, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_rule is not None:
            new_rule = dlg.result_rule
            new_rule.id = rule.id
            self.state.save_rule(new_rule)
            self.mw.show_toast(f"已更新规则「{new_rule.name}」，正在重新检查…", "success")
            self._start_check([rule.id], "检查官网规则")

    def _delete_rule(self, rule_id: str) -> None:
        rule = self.state.rules.get(rule_id)
        if rule is None:
            return
        box = QMessageBox(self)
        box.setWindowTitle("删除官网规则")
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText(f"确定删除规则「{rule.name}」吗？")
        box.setInformativeText("只会删除监控规则和已下载的安装包缓存，不会卸载已安装的软件。")
        b_del = box.addButton("删除规则", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is b_del:
            self.state.delete_rule(rule_id)
            self.selected.discard(rule_id)
            self.mw.show_toast(f"已删除规则「{rule.name}」", "info")

    def _open_home(self, rule_id: str) -> None:
        rule = self.state.rules.get(rule_id)
        if rule and rule.monitor_url:
            webbrowser.open(rule.monitor_url)

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "导出官网规则", "wingetmate-rules.json", "JSON 文件 (*.json)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self.state.rules.export_json())
            self.mw.show_toast(f"已导出 {len(self.state.rules.rules)} 条规则", "success")
        except Exception as e:  # noqa: BLE001
            self.mw.show_toast(f"导出失败：{e}", "error")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入官网规则", "", "JSON 文件 (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as fh:
                text = fh.read()
            added = self.state.rules.import_json(text)
            self.state.reload_rules()
            self.mw.show_toast(f"已导入 {added} 条规则，正在检查可用的规则…", "success")
            if added:
                self._start_check(None, "检查官网规则")
        except Exception as e:  # noqa: BLE001
            self.mw.show_toast(f"导入失败：{e}", "error")
