"""Settings page: scheduling, auto update, startup, task scheduler, data."""
from __future__ import annotations

import os

from PySide6.QtCore import QRegularExpression, Qt, QTimer
from PySide6.QtGui import QPixmap, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from wingetmate.core import integrations
from wingetmate.core.paths import (
    APP_VERSION, asset_path, data_dir, downloads_dir, installers_root, portable_root, rules_file,
)
from wingetmate.ui import theme
from wingetmate.ui.common import PageHeader, ScrollColumn
from wingetmate.ui.netdisk_dialog import Pan123LoginDialog
from wingetmate.ui.widgets import EmptyState, Switch, WrapLabel, make_button, make_chip, hline, set_tone


class SettingsPage(QWidget):
    def __init__(self, state, mw, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self.mw = mw

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 18)
        root.setSpacing(14)
        self.header = PageHeader("设置", "定时检查、自动更新、下载位置、网盘账号、开机启动、系统计划任务与数据目录")
        root.addWidget(self.header)

        scroll = ScrollColumn(margins=(0, 0, 10, 4), spacing=14)
        root.addWidget(scroll, 1)
        col = scroll.vbox

        # ---------------------------------------------------------- card: schedule
        card, v = self._card("定时检查与自动更新")
        self.sw_auto = Switch(bool(state.settings.get("autoCheck", True)))
        self.sw_auto.toggled.connect(self._on_auto_toggle)
        self.cb_interval = QComboBox()
        for h in (1, 3, 6, 12, 24):
            self.cb_interval.addItem(f"每 {h} 小时", h)
        cur = float(state.settings.get("checkIntervalHours", 6) or 6)
        idx = self.cb_interval.findData(int(cur)) if cur == int(cur) else -1
        self.cb_interval.setCurrentIndex(idx if idx >= 0 else 2)
        self.cb_interval.setFixedWidth(132)
        self.cb_interval.currentIndexChanged.connect(self._on_interval_changed)
        ctrl = QWidget()
        ctrl.setStyleSheet("background: transparent;")
        ch = QHBoxLayout(ctrl)
        ch.setContentsMargins(0, 0, 0, 0)
        ch.setSpacing(10)
        ch.addWidget(self.cb_interval)
        ch.addWidget(self.sw_auto)
        self.cb_interval.setEnabled(bool(state.settings.get("autoCheck", True)))
        self._add_row(v, "定时检查更新",
                      "应用运行期间（包括最小化到托盘）每隔一段时间自动检查 winget 与全部启用的官网规则。",
                      ctrl, last=False)

        self.sw_auto_winget = Switch(bool(state.settings.get("autoUpdateWinget", False)))
        self.sw_auto_winget.toggled.connect(self._on_auto_winget)
        self._add_row(v, "发现更新后自动安装 winget 更新",
                      "定时检查完成后，自动升级所有 winget 可更新项（包括不是本工具安装、但被 winget 识别到的软件）。手动点击「立即检查」不会触发自动安装。",
                      self.sw_auto_winget)

        self.sw_auto_rules = Switch(bool(state.settings.get("autoUpdateRules", False)))
        self.sw_auto_rules.toggled.connect(self._on_auto_rules)
        self._add_row(v, "发现更新后自动更新官网规则",
                      "只更新本机已安装、状态为“可更新”且勾选了“纳入定时自动更新”的规则；不会自动安装尚未安装的软件。",
                      self.sw_auto_rules)

        self.sw_startup = Switch(integrations.is_startup_enabled())
        self.sw_startup.toggled.connect(self._on_startup)
        self._add_row(v, "开机自动启动",
                      "登录 Windows 后自动启动本程序并最小化到系统托盘，让定时检查持续生效（写入当前用户的启动项）。",
                      self.sw_startup)

        # scheduled task row
        task_ctrl = QWidget()
        task_ctrl.setStyleSheet("background: transparent;")
        tc = QVBoxLayout(task_ctrl)
        tc.setContentsMargins(0, 0, 0, 0)
        tc.setSpacing(6)
        tr = QHBoxLayout()
        tr.setSpacing(6)
        self.time_edit = QLineEdit(str(state.settings.get("scheduledTaskTime", "09:00") or "09:00"))
        self.time_edit.setFixedWidth(68)
        self.time_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_edit.setMaxLength(5)
        self.time_edit.setValidator(QRegularExpressionValidator(QRegularExpression(r"^([01]\d|2[0-3]):[0-5]\d$")))
        self.time_edit.setToolTip("每天运行的时刻，24 小时制 HH:MM")
        tr.addWidget(self.time_edit)
        self.btn_task_save = make_button("保存并启用", "secondary", size="sm")
        self.btn_task_save.clicked.connect(self._save_task)
        tr.addWidget(self.btn_task_save)
        self.btn_task_del = make_button("移除", "ghost", size="sm")
        self.btn_task_del.clicked.connect(self._remove_task)
        tr.addWidget(self.btn_task_del)
        tc.addLayout(tr)
        self.task_status_lbl = QLabel("")
        self.task_status_lbl.setWordWrap(True)
        self.task_status_lbl.setStyleSheet(f"font-size: 12px; color: {theme.MUTED};")
        tc.addWidget(self.task_status_lbl)
        self._add_row(v, "Windows 计划任务（关闭应用也能检查）",
                      "每天固定时间在后台运行一次检查与自动更新，沿用上面的自动更新开关；应用窗口不需要保持打开。",
                      task_ctrl, last=False)

        self.sw_tray = Switch(bool(state.settings.get("minimizeToTray", True)))
        self.sw_tray.toggled.connect(lambda x: self.state.set_setting("minimizeToTray", bool(x)))
        self._add_row(v, "关闭时最小化到托盘",
                      "点击窗口关闭按钮时隐藏到系统托盘继续定时检查；需要彻底退出时请用托盘菜单的「退出」。",
                      self.sw_tray, last=True)
        col.addWidget(card)

        # ---------------------------------------------------------- card: winget
        card2, v2 = self._card("winget 与安装行为")
        winget_ok = bool(state.winget_version)
        status_chip = make_chip(f"正常 · {state.winget_version}" if winget_ok else "未找到 winget", "green" if winget_ok else "red")
        self._add_row(v2, "winget 引擎",
                      f"升级与安装由 winget 完成；已装软件由 winget 自动关联识别，不要求是它安装的。路径：{state.winget.exe}",
                      status_chip)

        self.sw_silent = Switch(bool(state.settings.get("silentWinget", True)))
        self.sw_silent.toggled.connect(self._on_silent)
        self._add_row(v2, "静默安装 / 更新",
                      "调用 winget 时附带 --silent，绝大多数安装包会无窗口自动完成；个别程序可能仍会显示安装界面。",
                      self.sw_silent, last=True)
        col.addWidget(card2)

        # ---------------------------------------------------------- card: download locations
        card_dl, vdl = self._card("下载与保存位置")

        def _dir_control(edit: QLineEdit, on_browse, on_open) -> QWidget:
            w = QWidget()
            w.setStyleSheet("background: transparent;")
            wv = QVBoxLayout(w)
            wv.setContentsMargins(0, 0, 0, 0)
            wv.setSpacing(6)
            wv.addWidget(edit)
            wh = QHBoxLayout()
            wh.setContentsMargins(0, 0, 0, 0)
            wh.setSpacing(6)
            b_browse = make_button("浏览…", "secondary", size="sm")
            b_browse.clicked.connect(on_browse)
            wh.addWidget(b_browse)
            b_open = make_button("打开", "ghost", size="sm", icon_name="folder")
            b_open.clicked.connect(on_open)
            wh.addWidget(b_open)
            wh.addStretch(1)
            wv.addLayout(wh)
            return w

        self.installer_dir_edit = QLineEdit(str(state.settings.get("installerDir", "") or ""))
        self.installer_dir_edit.setFixedWidth(320)
        self.installer_dir_edit.setPlaceholderText("留空 = 下载文件夹\\安装包")
        self.installer_dir_edit.setClearButtonEnabled(True)
        self.installer_dir_edit.setToolTip("规则检查 / 安装时下载的安装包保存到这里（每条规则一个子文件夹）；留空使用默认目录")
        self.installer_dir_edit.editingFinished.connect(self._on_installer_dir)
        self._add_row(vdl, "安装包保存目录",
                      f"官网规则检查 / 安装 / 更新时下载的安装包（exe、msi、zip、7z 等）放在这里，每条规则一个子文件夹。"
                      f"留空使用默认目录：{downloads_dir() / '安装包'}（下载文件夹下的「安装包」）",
                      _dir_control(self.installer_dir_edit, self._browse_installer_dir, self._open_installer_dir),
                      last=False)

        self.portable_dir_edit = QLineEdit(str(state.settings.get("portableDir", "") or ""))
        self.portable_dir_edit.setFixedWidth(320)
        self.portable_dir_edit.setPlaceholderText("留空 = 下载文件夹\\便携版")
        self.portable_dir_edit.setClearButtonEnabled(True)
        self.portable_dir_edit.setToolTip("绿色版（portable）软件解压 / 放置的根目录；规则里的 {portableDir} 就指这里")
        self.portable_dir_edit.editingFinished.connect(self._on_portable_dir)
        self._add_row(vdl, "便携版根目录",
                      f"绿色版（portable）规则解压 / 放置到这个目录下的软件同名子文件夹；规则里写 {{portableDir}}\\软件名 即可。"
                      f"留空使用默认目录：{downloads_dir() / '便携版'}（下载文件夹下的「便携版」）。改目录不会自动搬动已装好的便携版软件。",
                      _dir_control(self.portable_dir_edit, self._browse_portable_dir, self._open_portable_dir),
                      last=True)
        col.addWidget(card_dl)

        # ---------------------------------------------------------- card: netdisk accounts
        card_nd, vnd = self._card("网盘账号")
        nd_ctrl = QWidget()
        nd_ctrl.setStyleSheet("background: transparent;")
        nl = QVBoxLayout(nd_ctrl)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(6)
        ntop = QHBoxLayout()
        ntop.setSpacing(8)
        self.pan_status_chip = make_chip("未登录", "muted")
        ntop.addWidget(self.pan_status_chip)
        self.pan_account_lbl = QLabel("")
        self.pan_account_lbl.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px;")
        ntop.addWidget(self.pan_account_lbl)
        ntop.addStretch(1)
        self.btn_pan_login = make_button("登录…", "secondary", size="sm")
        self.btn_pan_login.clicked.connect(self._pan_login)
        ntop.addWidget(self.btn_pan_login)
        self.btn_pan_token = make_button("粘贴 Token", "ghost", size="sm")
        self.btn_pan_token.clicked.connect(self._pan_paste_token)
        ntop.addWidget(self.btn_pan_token)
        self.btn_pan_logout = make_button("退出登录", "ghost", size="sm")
        self.btn_pan_logout.clicked.connect(self._pan_logout)
        ntop.addWidget(self.btn_pan_logout)
        nl.addLayout(ntop)
        nd_hint = WrapLabel("用于下载 123 云盘分享里的文件（例如内置的 GRLPackage 规则需要登录后才能取直链）。密码不会保存，Token 只存在本机设置里；蓝奏云分享不需要登录。")
        nd_hint.setStyleSheet(f"font-size: 12px; color: {theme.MUTED}; background: transparent;")
        nl.addWidget(nd_hint)
        self._add_row(vnd, "123 云盘", "登录 123 云盘账号，或直接粘贴浏览器 / 云析 YunX 里的 authorToken，用来换取分享文件的临时下载直链。",
                      nd_ctrl, last=True)
        col.addWidget(card_nd)

        # ---------------------------------------------------------- card: data
        card3, v3 = self._card("数据与规则")
        btn_data = make_button("打开数据目录", "secondary", icon_name="folder", size="sm")
        btn_data.clicked.connect(lambda: os.startfile(str(data_dir())))
        self._add_row(v3, "数据目录",
                      f"规则、设置、缓存与日志都保存在本机：{data_dir()}",
                      btn_data)
        self.rule_count_lbl = QLabel("")
        self.rule_count_lbl.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 12px;")
        btn_reload = make_button("重新载入规则文件", "secondary", icon_name="refresh", size="sm")
        btn_reload.clicked.connect(self._reload_rules)
        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        wl = QHBoxLayout(wrap)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.setSpacing(10)
        wl.addWidget(self.rule_count_lbl)
        wl.addWidget(btn_reload)
        self._add_row(v3, "官网规则文件",
                      f"直接编辑 {rules_file()} 后点右侧按钮即可重新载入；也可以在「官网规则」页导入 / 导出 JSON。",
                      wrap, last=True)
        col.addWidget(card3)

        # ---------------------------------------------------------- card: about
        card4, v4 = self._card("关于")
        about = QWidget()
        about.setStyleSheet("background: transparent;")
        al = QHBoxLayout(about)
        al.setContentsMargins(18, 8, 18, 12)
        al.setSpacing(14)
        logo = QLabel()
        logo.setFixedSize(46, 46)
        logo.setPixmap(QPixmap(str(asset_path("wingetmate", "resources", "icon_64.png"))))
        logo.setScaledContents(True)
        al.addWidget(logo)
        txt = QVBoxLayout()
        txt.setSpacing(3)
        name = QLabel(f"WingetMate {APP_VERSION}")
        name.setStyleSheet("font-size: 14px; font-weight: 600; color: #F3F6FB;")
        txt.addWidget(name)
        desc = QLabel("winget 负责批量安装与升级；官网规则用正则跟踪任意官网，识别任何方式安装的软件并静默更新。全部数据保存在本机，不经过任何云端。")
        desc.setWordWrap(True)
        desc.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        txt.addWidget(desc)
        al.addLayout(txt, 1)
        al.addWidget(make_chip("本地运行 · 无云端", "green"), 0, Qt.AlignmentFlag.AlignTop)
        v4.addWidget(about)
        col.addWidget(card4)

        col.addStretch(1)
        self._refresh_rule_count()
        self._refresh_task_status()
        self._refresh_pan123()
        state.changed.connect(self._on_changed)

    # ------------------------------------------------------------------ builders
    @staticmethod
    def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setContentsMargins(0, 0, 0, 6)
        v.setSpacing(0)
        lbl = QLabel(title)
        lbl.setObjectName("sectionTitle")
        lbl.setContentsMargins(18, 14, 18, 2)
        v.addWidget(lbl)
        return card, v

    @staticmethod
    def _separator(parent: QVBoxLayout) -> None:
        wrap = QWidget()
        wrap.setStyleSheet("background: transparent;")
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(18, 0, 18, 0)
        lay.addWidget(hline())
        parent.addWidget(wrap)

    def _add_row(self, parent: QVBoxLayout, title: str, desc: str, control: QWidget, last: bool = False) -> None:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(18, 10, 18, 12)
        h.setSpacing(18)
        left = QVBoxLayout()
        left.setSpacing(3)
        t = QLabel(title)
        t.setStyleSheet("font-size: 13px; font-weight: 600; color: #EDF2F8; background: transparent;")
        left.addWidget(t)
        d = WrapLabel(desc)
        d.setMinimumWidth(360)
        d.setStyleSheet(f"font-size: 12px; color: {theme.MUTED}; background: transparent;")
        left.addWidget(d)
        h.addLayout(left, 1)
        h.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        parent.addWidget(row)
        if not last:
            self._separator(parent)

    # ------------------------------------------------------------------ handlers
    def _on_auto_toggle(self, value: bool) -> None:
        self.state.set_setting("autoCheck", bool(value))
        self.cb_interval.setEnabled(bool(value))

    def _on_interval_changed(self, _idx: int) -> None:
        h = self.cb_interval.currentData()
        if h:
            self.state.set_setting("checkIntervalHours", int(h))

    def _on_auto_winget(self, value: bool) -> None:
        self.state.set_setting("autoUpdateWinget", bool(value))
        if value:
            self.mw.show_toast("已开启：下次定时检查完成后自动安装 winget 更新", "info")

    def _on_auto_rules(self, value: bool) -> None:
        self.state.set_setting("autoUpdateRules", bool(value))
        if value:
            self.mw.show_toast("已开启：下次定时检查完成后自动更新已安装的官网规则", "info")

    def _on_startup(self, value: bool) -> None:
        ok, msg = integrations.set_startup(bool(value))
        if ok:
            self.state.set_setting("startWithWindows", bool(value))
            self.mw.show_toast(msg, "success")
        else:
            self.sw_startup.setChecked(not value, emit=False)
            self.mw.show_toast(msg, "error")

    def _on_silent(self, value: bool) -> None:
        self.state.set_setting("silentWinget", bool(value))

    # ---------------------------------------------------------- download locations
    def _on_installer_dir(self) -> None:
        raw = self.installer_dir_edit.text().strip()
        if raw == str(self.state.settings.get("installerDir", "") or "").strip():
            return
        self.state.set_setting("installerDir", raw)
        self.mw.show_toast(f"安装包保存目录：{installers_root()}", "success")

    def _on_portable_dir(self) -> None:
        raw = self.portable_dir_edit.text().strip()
        if raw == str(self.state.settings.get("portableDir", "") or "").strip():
            return
        self.state.set_setting("portableDir", raw)
        self.mw.show_toast(f"便携版根目录：{portable_root()}", "success")

    def _pick_dir(self, title: str, current, edit: QLineEdit, on_apply) -> None:
        start = str(current)
        if not os.path.isdir(start):
            start = str(downloads_dir())
            os.makedirs(start, exist_ok=True)
        chosen = QFileDialog.getExistingDirectory(self, title, start)
        if chosen:
            edit.setText(os.path.normpath(chosen))
            on_apply()

    def _browse_installer_dir(self) -> None:
        self._pick_dir("选择安装包保存目录", installers_root(), self.installer_dir_edit, self._on_installer_dir)

    def _browse_portable_dir(self) -> None:
        self._pick_dir("选择便携版根目录", portable_root(), self.portable_dir_edit, self._on_portable_dir)

    @staticmethod
    def _open_dir(p) -> None:
        try:
            p.mkdir(parents=True, exist_ok=True)
            os.startfile(str(p))
        except OSError:
            pass

    def _open_installer_dir(self) -> None:
        self._open_dir(installers_root())

    def _open_portable_dir(self) -> None:
        self._open_dir(portable_root())

    def _reload_rules(self) -> None:
        self.state.reload_rules()
        self._refresh_rule_count()
        self.mw.show_toast("已从磁盘重新载入规则文件", "success")
        self.mw.start_check(manual=True)

    # ------------------------------------------------------------------ netdisk account
    def _refresh_pan123(self) -> None:
        token = str(self.state.settings.get("pan123Token", "") or "").strip()
        account = str(self.state.settings.get("pan123Account", "") or "").strip()
        if token:
            self.pan_status_chip.setText("已登录")
            set_tone(self.pan_status_chip, "green")
            self.pan_account_lbl.setText(f"账号：{account}" if account else f"Token：…{token[-6:]}")
            self.btn_pan_login.setText("更换账号…")
        else:
            self.pan_status_chip.setText("未登录")
            set_tone(self.pan_status_chip, "muted")
            self.pan_account_lbl.setText("")
            self.btn_pan_login.setText("登录…")
        self.btn_pan_logout.setEnabled(bool(token))

    def _pan_login(self) -> None:
        dlg = Pan123LoginDialog(self, account=str(self.state.settings.get("pan123Account", "") or ""))
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.token:
            self.state.set_setting("pan123Token", dlg.token)
            self.state.set_setting("pan123Account", dlg.account)
            self._refresh_pan123()
            self.mw.show_toast("已登录 123 云盘，Token 已保存在本机", "success")

    def _pan_paste_token(self) -> None:
        text, ok = QInputDialog.getText(self, "粘贴 123 云盘 Token", "authorToken：", QLineEdit.EchoMode.Password)
        if not ok:
            return
        token = (text or "").strip()
        if not token:
            return
        if len(token) < 20:
            self.mw.show_toast("这个 Token 看起来太短了，请检查是否复制完整", "warn")
            return
        self.state.set_setting("pan123Token", token)
        self.state.set_setting("pan123Account", "")
        self._refresh_pan123()
        self.mw.show_toast("已保存 123 云盘 Token", "success")

    def _pan_logout(self) -> None:
        self.state.set_setting("pan123Token", "")
        self.state.set_setting("pan123Account", "")
        self._refresh_pan123()
        self.mw.show_toast("已退出 123 云盘登录", "info")

    def _refresh_rule_count(self) -> None:
        rules = self.state.rules.rules
        active = sum(1 for r in rules if r.enabled)
        self.rule_count_lbl.setText(f"当前 {len(rules)} 条规则（{active} 条启用）")

    def _refresh_task_status(self) -> None:
        enabled = bool(self.state.settings.get("scheduledTaskEnabled", False))
        if not enabled:
            self.task_status_lbl.setText("○ 未启用（只依赖应用内定时检查）")
            self.task_status_lbl.setStyleSheet(f"font-size: 12px; color: {theme.MUTED};")
            return
        exists = integrations.task_exists()
        if exists:
            t = str(self.state.settings.get("scheduledTaskTime", "09:00") or "09:00")
            self.task_status_lbl.setText(f"● 已启用 · 每天 {t} 运行（任务名：{integrations.TASK_NAME}）")
            self.task_status_lbl.setStyleSheet(f"font-size: 12px; color: {theme.GREEN};")
        else:
            self.task_status_lbl.setText("○ 未检测到计划任务（可能已被系统移除），可重新点击“保存并启用”")
            self.task_status_lbl.setStyleSheet(f"font-size: 12px; color: {theme.AMBER};")

    def _save_task(self) -> None:
        t = self.time_edit.text().strip()
        if not integrations._valid_time(t):  # noqa: SLF001
            self.mw.show_toast("时间格式应为 HH:MM，例如 09:00", "warn")
            return
        ok, msg = integrations.create_daily_task(t)
        if ok:
            self.state.set_setting("scheduledTaskTime", t)
            self.state.set_setting("scheduledTaskEnabled", True)
            self.mw.show_toast(msg, "success")
        else:
            self.mw.show_toast(f"创建计划任务失败：{msg}", "error")
        self._refresh_task_status()

    def _remove_task(self) -> None:
        ok, msg = integrations.delete_task()
        if ok:
            self.state.set_setting("scheduledTaskEnabled", False)
            self.mw.show_toast(msg, "success")
        else:
            self.mw.show_toast(f"移除计划任务失败：{msg}", "error")
        self._refresh_task_status()

    def _on_changed(self, topic: str) -> None:
        if topic == "rules":
            self._refresh_rule_count()
        elif topic == "settings":
            self._refresh_pan123()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._refresh_task_status)
