"""123pan login dialog used by the Settings page."""
from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from wingetmate.core import netdisk
from wingetmate.ui import theme
from wingetmate.ui.widgets import DialogHeader, WrapLabel, make_button


class _LoginThread(QThread):
    ok = Signal(str)
    err = Signal(str)

    def __init__(self, account: str, password: str) -> None:
        super().__init__()
        self.account = account
        self.password = password

    def run(self) -> None:  # noqa: D401
        try:
            token = netdisk.login_pan123(self.account, self.password)
            self.ok.emit(token)
        except Exception as e:  # noqa: BLE001
            self.err.emit(str(e))


class Pan123LoginDialog(QDialog):
    def __init__(self, parent: QWidget | None = None, account: str = "") -> None:
        super().__init__(parent)
        self.token = ""
        self.account = ""
        self._busy = False
        self._thread: _LoginThread | None = None
        self.setWindowTitle("登录 123 云盘")
        self.setModal(True)
        self.setFixedWidth(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(10)
        root.addWidget(DialogHeader(
            "登录 123 云盘",
            "账号密码只用于这一次登录、不会被保存；登录成功后只把 Token 存在本机设置里，用来换取 123 云盘分享的临时下载直链。"))

        root.addWidget(self._label("账号（手机号 / 邮箱）"))
        self.account_edit = QLineEdit()
        self.account_edit.setPlaceholderText("例如：13800000000")
        self.account_edit.setText(account)
        root.addWidget(self.account_edit)

        root.addWidget(self._label("密码"))
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.password_edit.setPlaceholderText("123 云盘登录密码")
        self.password_edit.returnPressed.connect(self._login)
        root.addWidget(self.password_edit)

        self.error_lbl = WrapLabel("")
        self.error_lbl.setStyleSheet(f"color: {theme.RED}; font-size: 12px; background: transparent;")
        self.error_lbl.hide()
        root.addWidget(self.error_lbl)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btns.addStretch(1)
        self.cancel_btn = make_button("取消", "ghost")
        self.cancel_btn.clicked.connect(self.reject)
        self.login_btn = make_button("登录", "primary")
        self.login_btn.clicked.connect(self._login)
        btns.addWidget(self.cancel_btn)
        btns.addWidget(self.login_btn)
        root.addLayout(btns)

    @staticmethod
    def _label(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("fieldLabel")
        return lbl

    def _show_error(self, text: str) -> None:
        self.error_lbl.setText(text)
        self.error_lbl.show()

    def _login(self) -> None:
        if self._busy:
            return
        account = self.account_edit.text().strip()
        password = self.password_edit.text()
        if not account or not password:
            self._show_error("请输入 123 云盘账号和密码")
            return
        self._busy = True
        self.error_lbl.hide()
        self.account_edit.setEnabled(False)
        self.password_edit.setEnabled(False)
        self.cancel_btn.setEnabled(False)
        self.login_btn.setEnabled(False)
        self.login_btn.setText("登录中…")
        worker = _LoginThread(account, password)
        worker.ok.connect(self._on_ok)
        worker.err.connect(self._on_err)
        self._thread = worker
        worker.start()

    def _end(self) -> None:
        self._busy = False
        self._thread = None
        self.account_edit.setEnabled(True)
        self.password_edit.setEnabled(True)
        self.cancel_btn.setEnabled(True)
        self.login_btn.setEnabled(True)
        self.login_btn.setText("登录")

    def _on_ok(self, token: str) -> None:
        self.account = self.account_edit.text().strip()
        self._end()
        self.token = token
        self.accept()

    def _on_err(self, msg: str) -> None:
        self._end()
        self._show_error(msg or "登录失败，请检查账号密码或稍后重试")

    def reject(self) -> None:  # noqa: D401
        if self._busy:
            self._show_error("正在登录，请稍候…")
            return
        super().reject()

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._busy:
            event.ignore()
            return
        super().closeEvent(event)
