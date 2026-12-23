"""Windows integrations: run-at-logon entry and Task Scheduler daily task."""
from __future__ import annotations

import subprocess
import winreg

from wingetmate.core.paths import executable_path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "WingetMate"
TASK_NAME = "WingetMate Auto Update"
CREATE_NO_WINDOW = 0x08000000


# ------------------------------------------------------------------ startup
def is_startup_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as k:
            val, _ = winreg.QueryValueEx(k, RUN_VALUE)
            return bool(val)
    except OSError:
        return False


def set_startup(enabled: bool) -> tuple[bool, str]:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if enabled:
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, f"{executable_path()} --minimized")
            else:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return True, "已开启开机启动" if enabled else "已关闭开机启动"
    except OSError as e:
        return False, f"写入开机启动项失败：{e}"


# ------------------------------------------------------------------ scheduled task
def _run(cmd: list[str], timeout: int = 30) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout, creationflags=CREATE_NO_WINDOW)
        raw = p.stdout or b""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("gbk", "replace")
        return int(p.returncode), text.strip()
    except FileNotFoundError:
        return -1, "找不到 schtasks.exe"
    except subprocess.TimeoutExpired:
        return -1, "schtasks 执行超时"
    except Exception as e:  # noqa: BLE001
        return -1, str(e)


def task_command() -> str:
    return f"{executable_path()} --auto-check --auto-install"


def task_exists() -> bool:
    rc, _ = _run(["schtasks", "/Query", "/TN", TASK_NAME])
    return rc == 0


def task_query() -> str:
    rc, out = _run(["schtasks", "/Query", "/TN", TASK_NAME, "/FO", "LIST", "/V"])
    if rc != 0:
        return ""
    for line in out.splitlines():
        low = line.lower()
        if "next run time" in low or "下次运行时间" in line:
            return line.strip()
    return ""


def create_daily_task(hhmm: str) -> tuple[bool, str]:
    if not _valid_time(hhmm):
        return False, "时间格式应为 HH:MM（例如 09:00）"
    # update in place if it already exists, otherwise create
    rc, out = _run(["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", hhmm,
                    "/TN", TASK_NAME, "/TR", task_command()])
    if rc == 0:
        return True, f"已设置每日 {hhmm} 的计划任务"
    return False, (out.splitlines()[-1] if out else f"schtasks 返回 {rc}")[:180]


def delete_task() -> tuple[bool, str]:
    rc, out = _run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"])
    if rc == 0:
        return True, "已移除计划任务"
    low = out.lower()
    if "cannot find" in low or "不存在" in out or "找不到" in out:
        return True, "计划任务本来就不存在"
    return False, (out.splitlines()[-1] if out else f"schtasks 返回 {rc}")[:180]


def _valid_time(text: str) -> bool:
    try:
        h, m = text.strip().split(":")
        return 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except Exception:
        return False
