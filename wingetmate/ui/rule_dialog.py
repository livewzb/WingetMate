"""Rule editor dialog with live rule testing and installed-software picker."""
from __future__ import annotations

import copy
import re

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget,
)

from wingetmate.core import registry
from wingetmate.core.models import Rule
from wingetmate.core.netdisk import platform_label
from wingetmate.core.rules import rule_netdisk_platform, validate_rule
from wingetmate.ui import theme
from wingetmate.ui.widgets import (
    DialogHeader, LabeledCheck, WrapLabel, hline, make_button, make_chip, set_tone,
)

_PLACEHOLDER_HINT = (
    "填写规则后点击左下角「测试规则」：会抓取页面或读取网盘分享，解析版本与下载地址，并读取本机已装版本；"
    "只做检查，不会安装任何东西（未填版本号正则的网盘规则首次检查会先下载文件读取版本号）。"
)

_STATUS_STYLE = {
    "update": ("可更新", "amber"),
    "current": ("已是最新", "green"),
    "not_installed": ("未安装 · 可安装", "blue"),
    "installed_unknown": ("已装 · 版本未知", "amber"),
    "error": ("检查失败", "red"),
}


class TestThread(QThread):
    progressed = Signal(str)
    ok = Signal(object)
    err = Signal(str)

    def __init__(self, state, rule: Rule) -> None:
        super().__init__()
        self.state = state
        self.rule = rule

    def run(self) -> None:  # noqa: D401
        try:
            st = self.state.check_single_rule(self.rule, progress=self.progressed.emit)
            self.ok.emit(st)
        except Exception as e:  # noqa: BLE001
            self.err.emit(str(e))


class InstalledPicker(QDialog):
    def __init__(self, apps, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.apps = apps
        self.chosen = None
        self.setWindowTitle("选择已安装的软件")
        self.setModal(True)
        self.resize(560, 620)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)
        root.addWidget(DialogHeader(
            "从已安装软件中选择",
            "会自动填入“显示名正则”和“发布者”，用于读取本机已装版本。列表来自注册表“应用和功能”。"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索软件名或发布者…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._populate)
        root.addWidget(self.search)
        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self._accept())
        root.addWidget(self.list, 1)
        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = make_button("取消", "ghost")
        cancel.clicked.connect(self.reject)
        ok = make_button("使用所选", "primary")
        ok.clicked.connect(self._accept)
        btns.addWidget(cancel)
        btns.addWidget(ok)
        root.addLayout(btns)
        self._populate("")

    def _populate(self, text: str = "") -> None:
        self.list.clear()
        q = (text or "").strip().lower()
        for app in self.apps:
            if q and q not in app.name.lower() and q not in (app.publisher or "").lower():
                continue
            item = QListWidgetItem(f"{app.name}\n{app.version or '版本未知'} · {app.publisher or '未知发布者'}")
            item.setData(Qt.ItemDataRole.UserRole, app)
            item.setToolTip(app.name)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _accept(self) -> None:
        item = self.list.currentItem()
        if item is None:
            return
        self.chosen = item.data(Qt.ItemDataRole.UserRole)
        self.accept()


class RuleDialog(QDialog):
    def __init__(self, state, rule: Rule | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state = state
        self._original = copy.deepcopy(rule) if rule is not None else None
        self.result_rule: Rule | None = None
        self._testing = False
        self._worker: TestThread | None = None
        self.setWindowTitle("编辑官网规则" if rule is not None else "新建官网规则")
        self.setModal(True)
        self.resize(850, 840)
        self.setMinimumSize(760, 620)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        head = QWidget()
        hl = QVBoxLayout(head)
        hl.setContentsMargins(26, 20, 26, 10)
        hl.setSpacing(4)
        t = QLabel("编辑官网规则" if rule is not None else "新建官网规则")
        t.setObjectName("dialogTitle")
        hl.addWidget(t)
        sub = WrapLabel("告诉 WingetMate 去哪里看最新版本、在哪里下载安装包，以及如何在「应用和功能」里认出已装版本。")
        sub.setObjectName("hint")
        hl.addWidget(sub)
        root.addWidget(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        content = QWidget()
        content.setObjectName("scrollContent")
        content.setStyleSheet("background: transparent;")
        cv = QVBoxLayout(content)
        cv.setContentsMargins(26, 4, 26, 18)
        cv.setSpacing(14)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # ---------------------------------------------------------- basic card
        card1, c1 = self._card("基本信息")
        g1 = QGridLayout()
        g1.setHorizontalSpacing(12)
        g1.setVerticalSpacing(10)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例如：7-Zip")
        self.home_edit = QLineEdit()
        self.home_edit.setPlaceholderText("例如：https://www.7-zip.org/")
        self.page_edit = QLineEdit()
        self.page_edit.setPlaceholderText("留空则用上面的官网地址；也可以填蓝奏云 / 123 云盘的分享链接")
        g1.addWidget(self._field("软件名称 *", self.name_edit), 0, 0)
        g1.addWidget(self._field("官网地址 *", self.home_edit), 0, 1)
        g1.addWidget(self._field("监控页面 URL", self.page_edit,
                                 "程序会抓取这个页面的源码来做正则匹配（有些官网首页是动态加载的，换成静态下载页更稳）；如果填的是蓝奏云 / 123 云盘分享链接，则改为读取分享里的文件列表（见下方“网盘分享”）。"), 1, 0, 1, 2)
        g1.setColumnStretch(0, 1)
        g1.setColumnStretch(1, 1)
        c1.addLayout(g1)
        cv.addWidget(card1)

        # ---------------------------------------------------------- netdisk card
        card_nd, cnd = self._card("网盘分享（可选）")
        gnd = QGridLayout()
        gnd.setHorizontalSpacing(12)
        gnd.setVerticalSpacing(10)
        self.netdisk_combo = QComboBox()
        self.netdisk_combo.addItem("自动识别（按分享链接）", "")
        self.netdisk_combo.addItem("蓝奏云（lanzou*.com 等）", "lanzou")
        self.netdisk_combo.addItem("123 云盘（123pan / share.123pan.cn）", "pan123")
        self.netdisk_pwd_edit = QLineEdit()
        self.netdisk_pwd_edit.setPlaceholderText("没有就留空")
        self.netdisk_pwd_edit.setFixedWidth(150)
        self.netdisk_file_edit = self._mono(QLineEdit())
        self.netdisk_file_edit.setPlaceholderText(r"例如：GRLPackage_[\d.]+_mefcl\.exe$")
        gnd.addWidget(self._field("网盘类型", self.netdisk_combo), 0, 0)
        gnd.addWidget(self._field("提取码", self.netdisk_pwd_edit), 0, 1)
        gnd.addWidget(self._field("网盘文件名正则", self.netdisk_file_edit,
                                  "用正则从分享的文件列表里挑出要安装的那个文件；留空时，分享里只有一个可安装文件才会自动选中。"), 0, 2)
        gnd.setColumnStretch(0, 1)
        gnd.setColumnStretch(1, 0)
        gnd.setColumnStretch(2, 2)
        cnd.addLayout(gnd)
        cnd.addWidget(self._hint(
            "当监控页面是蓝奏云 / 123 云盘分享链接时生效：不抓网页，而是读取分享里的文件，按“网盘文件名正则”选中目标（版本号正则匹配的是文件名）。"
            "蓝奏云无需登录；123 云盘下载前需要先在「设置 → 网盘账号」里登录（或用 Token）。填的是普通官网时本卡片会被忽略。"
        ))
        cv.addWidget(card_nd)

        # ---------------------------------------------------------- version/download card
        card2, c2 = self._card("版本与下载")
        self.version_re_edit = self._mono(QLineEdit())
        self.version_re_edit.setPlaceholderText(r"例如：Download 7-Zip\s+([\d.]+)")
        c2.addWidget(self._field("版本号正则", self.version_re_edit,
                                 r"对页面源码做正则匹配，取第一个捕获组作为最新版本号；网盘规则则匹配分享里的文件名。留空则改为下载安装包（或网盘文件）读取文件版本（较慢，但不必写版本正则）。"))
        g2 = QGridLayout()
        g2.setHorizontalSpacing(12)
        g2.setVerticalSpacing(10)
        self.dl_re_edit = self._mono(QLineEdit())
        self.dl_re_edit.setPlaceholderText(r'href="(/Everything-[\d.]+\.x64-Setup\.exe)"（网盘规则不用填）')
        self.dl_url_edit = self._mono(QLineEdit())
        self.dl_url_edit.setPlaceholderText("例如：https://example.com/setup-{version}.exe")
        g2.addWidget(self._field("下载链接正则（从页面提取）", self.dl_re_edit), 0, 0)
        g2.addWidget(self._field("固定下载地址（可含 {version}）", self.dl_url_edit), 0, 1)
        g2.setColumnStretch(0, 1)
        g2.setColumnStretch(1, 1)
        c2.addLayout(g2)
        c2.addWidget(self._hint("“下载链接正则”和“固定下载地址”填一个即可：前者从页面源码里抓安装包直链（支持相对地址），后者适合链接固定的官网；同时填写时优先用固定地址。外部启动器管理（external）不需要这两项：它只按版本号正则跟踪版本，更新时打开厂商启动器（或官网），不会自动下载。"))
        row3 = QHBoxLayout()
        row3.setSpacing(12)
        self.type_combo = QComboBox()
        self.type_combo.addItem("exe（普通安装程序）", "exe")
        self.type_combo.addItem("msi（Windows 安装包）", "msi")
        self.type_combo.addItem("portable（绿色压缩包，解压到目录）", "portable")
        self.type_combo.addItem("external（外部启动器，只跟踪版本）", "external")
        self.type_combo.setMinimumWidth(240)
        self.type_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.silent_edit = self._mono(QLineEdit())
        self.silent_edit.setPlaceholderText("/S    （留空 = 弹出安装向导，不参与自动更新；MSI 默认 /qn /norestart）")
        row3.addWidget(self._field("安装包类型", self.type_combo))
        row3.addWidget(self._field("静默安装参数", self.silent_edit), 1)
        c2.addLayout(row3)
        self.install_dir_wrap = QWidget()
        self.install_dir_wrap.setStyleSheet("background: transparent;")
        idl = QVBoxLayout(self.install_dir_wrap)
        idl.setContentsMargins(0, 0, 0, 0)
        idl.setSpacing(5)
        self.install_dir_edit = self._mono(QLineEdit())
        self.install_dir_edit.setPlaceholderText(r"{portableDir}\DirectXRepair")
        idl.addWidget(self._field("解压目录（仅绿色压缩包）", self.install_dir_edit,
                                  r"zip / 7z 压缩包或单个绿色 exe 会解压 / 放置到这里：自动挑选主程序、校验数字签名，完成后在结果里给出主程序路径；如果目录已存在且不是 WingetMate 解压的，会拒绝覆盖。建议写 {portableDir}\软件名——{portableDir} 默认是下载文件夹下的「便携版」，可在设置页修改。"))
        c2.addWidget(self.install_dir_wrap)
        self.launcher_wrap = QWidget()
        self.launcher_wrap.setStyleSheet("background: transparent;")
        lwl = QVBoxLayout(self.launcher_wrap)
        lwl.setContentsMargins(0, 0, 0, 0)
        lwl.setSpacing(5)
        self.launcher_edit = self._mono(QLineEdit())
        self.launcher_edit.setPlaceholderText(r"%ProgramFiles%\miHoYo Launcher\launcher.exe")
        lwl.addWidget(self._field("启动器路径（仅外部启动器）", self.launcher_edit,
                                  "更新/安装时：这个 exe 存在就直接打开它，由厂商启动器自己下载和更新（例如米哈游启动器会更新绝区零）；找不到就改用浏览器打开官网。留空则总是打开官网。支持 %ProgramFiles% 等环境变量。"))
        c2.addWidget(self.launcher_wrap)
        self.type_combo.currentIndexChanged.connect(self._on_type_changed)
        opts = QHBoxLayout()
        opts.setSpacing(16)
        self.elevate_chk = LabeledCheck(True, "管理员权限安装", "通过 UAC 以管理员身份运行安装程序")
        self.elevate_chk.setToolTip("安装到 Program Files 的程序通常需要管理员权限；仅当前用户安装的小工具可关闭。")
        self.sign_chk = LabeledCheck(True, "校验数字签名", "安装前验证 Authenticode 签名")
        self.sign_chk.setToolTip("官方安装包一般都有数字签名；若厂商确实不签名（例如 7-Zip），需要关闭后才能安装。")
        self.auto_chk = LabeledCheck(True, "纳入定时自动更新", "开启自动更新规则时处理这一项")
        for w in (self.elevate_chk, self.sign_chk, self.auto_chk):
            opts.addWidget(w, 1)
        c2.addLayout(opts)
        cv.addWidget(card2)

        # ---------------------------------------------------------- detection card
        card3, c3 = self._card("已装版本检测")
        det_row = QHBoxLayout()
        det_row.setSpacing(10)
        self.detect_name_edit = self._mono(QLineEdit())
        self.detect_name_edit.setPlaceholderText(r"例如：^7-Zip\b（在注册表“应用和功能”的显示名上匹配）")
        det_row.addWidget(self._field("已装显示名正则", self.detect_name_edit), 1)
        self.pick_btn = make_button("从已装软件选择…", "secondary", icon_name="package", size="sm")
        self.pick_btn.setToolTip("读取注册表里已安装的软件，自动填入显示名正则和发布者")
        self.pick_btn.clicked.connect(self._pick_installed)
        btn_col = QVBoxLayout()
        btn_col.addStretch(1)
        btn_col.addWidget(self.pick_btn)
        btn_col.addSpacing(2)
        det_row.addLayout(btn_col)
        c3.addLayout(det_row)
        g3 = QGridLayout()
        g3.setHorizontalSpacing(12)
        g3.setVerticalSpacing(10)
        self.detect_pub_edit = QLineEdit()
        self.detect_pub_edit.setPlaceholderText("可选，例如：Igor Pavlov（包含匹配，不区分大小写）")
        self.detect_file_edit = self._mono(QLineEdit())
        self.detect_file_edit.setPlaceholderText(r"可选，例如：%ProgramFiles%\7-Zip\7zFM.exe")
        g3.addWidget(self._field("发布者包含（可选）", self.detect_pub_edit), 0, 0)
        g3.addWidget(self._field("文件版本兜底路径（可选）", self.detect_file_edit,
                                 "注册表里匹配不到时，读取这个 exe 的文件版本；支持 %ProgramFiles% 等环境变量。"), 0, 1)
        g3.setColumnStretch(0, 1)
        g3.setColumnStretch(1, 1)
        c3.addLayout(g3)
        c3.addWidget(self._hint("已装版本来自注册表卸载项（HKLM / HKCU，32/64 位）。只要显示名正则命中就会读取 DisplayVersion，因此手动安装、别的工具安装的软件也能被识别并更新。普通安装包至少填“显示名正则”或“文件版本路径”之一；绿色压缩包（portable）可以都留空，安装/更新后按解压目录里的标记文件判断已装版本。"))
        cv.addWidget(card3)

        # ---------------------------------------------------------- notes card
        card4, c4 = self._card("备注")
        self.notes_edit = QLineEdit()
        self.notes_edit.setPlaceholderText("可选：记录规则来源、页面改版注意事项等")
        c4.addWidget(self.notes_edit)
        cv.addWidget(card4)

        # ---------------------------------------------------------- result panel
        panel = QFrame()
        panel.setObjectName("resultPanel")
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(8)
        ph = QHBoxLayout()
        ph.setSpacing(8)
        self.result_chip = make_chip("未测试", "muted")
        ph.addWidget(self.result_chip, 0, Qt.AlignmentFlag.AlignTop)
        self.result_summary = WrapLabel(_PLACEHOLDER_HINT)
        self.result_summary.setStyleSheet(f"color: {theme.TEXT_2}; font-size: 13px; background: transparent;")
        ph.addWidget(self.result_summary, 1)
        pl.addLayout(ph)
        self.result_body = WrapLabel("")
        self.result_body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_body.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px; background: transparent;")
        self.result_body.hide()
        pl.addWidget(self.result_body)
        cv.addWidget(panel)
        cv.addStretch(1)

        # ---------------------------------------------------------- footer
        foot = QWidget()
        fv = QVBoxLayout(foot)
        fv.setContentsMargins(0, 0, 0, 0)
        fv.setSpacing(0)
        fv.addWidget(hline(theme.BORDER))
        fr = QHBoxLayout()
        fr.setContentsMargins(26, 12, 26, 14)
        fr.setSpacing(10)
        self.test_btn = make_button("测试规则", "secondary", icon_name="flask")
        self.test_btn.clicked.connect(self._test)
        fr.addWidget(self.test_btn)
        self.footer_error = QLabel("")
        self.footer_error.setWordWrap(True)
        self.footer_error.setStyleSheet(f"color: {theme.RED}; font-size: 12px;")
        fr.addWidget(self.footer_error, 1)
        cancel = make_button("取消", "ghost")
        cancel.clicked.connect(self.reject)
        self.save_btn = make_button("保存规则", "primary", icon_name="save")
        self.save_btn.clicked.connect(self._save)
        fr.addWidget(cancel)
        fr.addWidget(self.save_btn)
        fv.addLayout(fr)
        root.addWidget(foot)

        self._load(rule or Rule())

    def _on_type_changed(self, *_args) -> None:
        itype = self.type_combo.currentData() or "exe"
        portable = itype == "portable"
        external = itype == "external"
        if hasattr(self, "install_dir_wrap"):
            self.install_dir_wrap.setVisible(portable)
        if hasattr(self, "launcher_wrap"):
            self.launcher_wrap.setVisible(external)
        if hasattr(self, "silent_edit"):
            self.silent_edit.setEnabled(not (portable or external))
        for name in ("dl_re_edit", "dl_url_edit"):
            if hasattr(self, name):
                getattr(self, name).setEnabled(not external)
        if hasattr(self, "auto_chk"):
            if external:
                self.auto_chk.setChecked(False)
            self.auto_chk.setEnabled(not external)
            self.auto_chk.setToolTip(
                "外部启动器管理的规则只跟踪版本，更新时打开启动器，不参与定时自动更新" if external
                else "开启自动更新规则时处理这一项")

    # ------------------------------------------------------------------ builders
    @staticmethod
    def _mono(edit: QLineEdit) -> QLineEdit:
        f = QFont("Cascadia Mono")
        f.setStyleHint(QFont.StyleHint.Monospace)
        f.setPixelSize(12)
        edit.setFont(f)
        return edit

    @staticmethod
    def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("formCard")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 14, 18, 16)
        lay.setSpacing(10)
        lbl = QLabel(title)
        lbl.setObjectName("sectionTitle")
        lay.addWidget(lbl)
        return card, lay

    @staticmethod
    def _field(label: str, widget: QWidget, hint: str | None = None) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: transparent;")
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(5)
        lbl = QLabel(label)
        lbl.setObjectName("fieldLabel")
        v.addWidget(lbl)
        v.addWidget(widget)
        if hint:
            h = WrapLabel(hint)
            h.setObjectName("hint")
            v.addWidget(h)
        v.addStretch(1)
        return w

    @staticmethod
    def _hint(text: str) -> "WrapLabel":
        h = WrapLabel(text)
        h.setObjectName("hint")
        return h

    # ------------------------------------------------------------------ data
    def _load(self, rule: Rule) -> None:
        self.name_edit.setText(rule.name)
        self.home_edit.setText(rule.homepage)
        self.page_edit.setText(rule.page_url)
        self.version_re_edit.setText(rule.version_regex)
        self.dl_re_edit.setText(rule.download_regex)
        self.dl_url_edit.setText(rule.download_url)
        idx = self.type_combo.findData(rule.installer_type or "exe")
        self.type_combo.setCurrentIndex(max(0, idx))
        self.silent_edit.setText(rule.silent_args)
        self.detect_name_edit.setText(rule.detect_name_regex)
        self.detect_pub_edit.setText(rule.detect_publisher)
        self.detect_file_edit.setText(rule.detect_file)
        idx = self.netdisk_combo.findData((rule.netdisk or "").lower())
        self.netdisk_combo.setCurrentIndex(max(0, idx))
        self.netdisk_pwd_edit.setText(rule.netdisk_pwd)
        self.netdisk_file_edit.setText(rule.netdisk_file)
        self.install_dir_edit.setText(rule.install_dir)
        self.launcher_edit.setText(rule.launcher_path)
        self.notes_edit.setText(rule.notes)
        self.elevate_chk.setChecked(rule.elevate)
        self.sign_chk.setChecked(rule.require_signature)
        self.auto_chk.setChecked(rule.auto_update)
        for edit in (self.version_re_edit, self.dl_re_edit, self.dl_url_edit, self.silent_edit,
                     self.detect_name_edit, self.detect_file_edit, self.home_edit, self.page_edit,
                     self.netdisk_file_edit, self.netdisk_pwd_edit, self.install_dir_edit,
                     self.launcher_edit, self.notes_edit, self.detect_pub_edit, self.name_edit):
            edit.setCursorPosition(0)
        self._on_type_changed()

    def _collect(self) -> Rule:
        rule = copy.deepcopy(self._original) if self._original is not None else Rule()
        rule.name = self.name_edit.text().strip()
        rule.homepage = self.home_edit.text().strip()
        rule.page_url = self.page_edit.text().strip()
        rule.version_regex = self.version_re_edit.text().strip()
        rule.download_regex = self.dl_re_edit.text().strip()
        rule.download_url = self.dl_url_edit.text().strip()
        rule.installer_type = self.type_combo.currentData() or "exe"
        rule.silent_args = self.silent_edit.text().strip()
        rule.detect_name_regex = self.detect_name_edit.text().strip()
        rule.detect_publisher = self.detect_pub_edit.text().strip()
        rule.detect_file = self.detect_file_edit.text().strip()
        rule.netdisk = str(self.netdisk_combo.currentData() or "")
        rule.netdisk_pwd = self.netdisk_pwd_edit.text().strip()
        rule.netdisk_file = self.netdisk_file_edit.text().strip()
        rule.install_dir = self.install_dir_edit.text().strip()
        rule.launcher_path = self.launcher_edit.text().strip()
        rule.notes = self.notes_edit.text().strip()
        rule.elevate = self.elevate_chk.isChecked()
        rule.require_signature = self.sign_chk.isChecked()
        rule.auto_update = self.auto_chk.isChecked()
        if self._original is None:
            rule.id = ""
            rule.enabled = True
        return rule

    # ------------------------------------------------------------------ actions
    def _show_error(self, text: str) -> None:
        self.footer_error.setText(text)

    def _set_result(self, tone: str, chip_text: str, summary: str, body: str = "") -> None:
        set_tone(self.result_chip, tone)
        self.result_chip.setText(chip_text)
        self.result_summary.setText(summary)
        if body:
            self.result_body.setText(body)
            self.result_body.show()
        else:
            self.result_body.hide()

    def _test(self) -> None:
        if self._testing:
            return
        self.footer_error.setText("")
        rule = self._collect()
        errs = validate_rule(rule)
        if errs:
            self._show_error("请先修正：" + "；".join(errs))
            self._set_result("red", "无法测试", "；".join(errs))
            return
        self._testing = True
        self.test_btn.setEnabled(False)
        self.test_btn.setText("测试中…")
        self.save_btn.setEnabled(False)
        self._set_result("amber", "测试中", "正在抓取页面、解析版本与下载地址，并读取本机已装版本…")
        worker = TestThread(self.state, rule)
        worker.progressed.connect(self._on_test_progress)
        worker.ok.connect(self._on_test_ok)
        worker.err.connect(self._on_test_err)
        self._worker = worker
        worker.start()

    def _on_test_progress(self, msg: str) -> None:
        if self._testing:
            self.result_summary.setText(msg)

    def _end_test(self) -> None:
        self._testing = False
        self._worker = None
        self.test_btn.setEnabled(True)
        self.test_btn.setText("测试规则")
        self.save_btn.setEnabled(True)

    def _on_test_ok(self, st) -> None:
        self._end_test()
        chip_text, tone = _STATUS_STYLE.get(st.state, ("未知", "muted"))
        if st.state == "error":
            self._set_result("red", "检查失败", st.error or "规则检查失败")
            return
        parts = [f"官网最新 {st.latest}"]
        if st.installed:
            parts.append(f"本机已装 {st.installed}")
        elif st.state == "not_installed":
            parts.append("本机未安装")
        self._set_result(tone, chip_text, " · ".join(parts), "")
        lines = [f"最新版本：{st.latest}"]
        if st.file_name:
            size_txt = f"{st.file_size / 1048576:.1f} MB" if st.file_size else "大小未知"
            plat = platform_label(st.platform) if st.platform else "网盘分享"
            lines.append(f"网盘文件：{st.file_name}（{size_txt}，{plat}）")
            lines.append(f"分享链接：{st.download_url}")
        else:
            lines.append(f"下载地址：{st.download_url}")
        if (self.type_combo.currentData() or "") == "external":
            lp = self.launcher_edit.text().strip()
            lines[-1] = (f"更新方式：打开启动器 {lp}（找不到则用浏览器打开官网）" if lp
                         else "更新方式：用浏览器打开官网")
        src_label = {"registry": "注册表", "file": "文件版本", "portable": "绿色版标记"}.get(st.installed_source, "文件版本")
        lines.append(
            f"本机已装：{st.installed or '未检测到'}"
            + (f"（{st.installed_name}，来自{src_label}）" if st.installed_name else "")
        )
        if st.note:
            lines.append(f"说明：{st.note}")
        self.result_body.setText("\n".join(lines))
        self.result_body.show()

    def _on_test_err(self, msg: str) -> None:
        self._end_test()
        self._set_result("red", "检查失败", msg)

    def _pick_installed(self) -> None:
        apps = registry.list_installed(refresh=True)
        dlg = InstalledPicker(apps, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.chosen is not None:
            app = dlg.chosen
            if not self.name_edit.text().strip():
                clean = re.sub(r"\s+v?\d[\d.]+\S*.*$", "", app.name).strip()
                self.name_edit.setText(clean or app.name)
            self.detect_name_edit.setText("^" + re.escape(app.name.strip()) + "$")
            self.detect_pub_edit.setText((app.publisher or "").strip())
            self.footer_error.setText("")

    def _save(self) -> None:
        if self._testing:
            return
        rule = self._collect()
        errs = validate_rule(rule)
        if errs:
            self._show_error("请先修正：" + "；".join(errs))
            return
        self.result_rule = rule
        self.accept()

    def reject(self) -> None:  # noqa: D401
        if self._testing:
            self.footer_error.setText("正在测试规则，请等测试完成后再关闭")
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._testing:
            event.ignore()
            self.footer_error.setText("正在测试规则，请等测试完成后再关闭")
            return
        super().closeEvent(event)
