"""Authenticode verification and silent installer execution helpers."""
from __future__ import annotations

import ctypes
import hashlib
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000
SEE_MASK_NOCLOSEPROCESS = 0x00000040
SEE_MASK_NOASYNC = 0x00000100
WAIT_TIMEOUT = 0x00000102
INFINITE = 0xFFFFFFFF


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _WINTRUST_FILE_INFO(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pcwszFilePath", wintypes.LPCWSTR),
        ("hFile", wintypes.HANDLE),
        ("pgKnownSubject", ctypes.c_void_p),
    ]


class _WINTRUST_DATA(ctypes.Structure):
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pPolicyCallbackData", ctypes.c_void_p),
        ("pSIPClientData", ctypes.c_void_p),
        ("dwUIChoice", wintypes.DWORD),
        ("fdwRevocationChecks", wintypes.DWORD),
        ("dwUnionChoice", wintypes.DWORD),
        ("pFile", ctypes.POINTER(_WINTRUST_FILE_INFO)),
        ("dwStateAction", wintypes.DWORD),
        ("hWVTStateData", wintypes.HANDLE),
        ("pwszURLReference", wintypes.LPCWSTR),
        ("dwProvFlags", wintypes.DWORD),
        ("dwUIContext", wintypes.DWORD),
        ("pSignatureSettings", ctypes.c_void_p),
    ]


def verify_authenticode(path: str | os.PathLike) -> tuple[bool, str]:
    """Return (valid, detail) using WinVerifyTrust (offline revocation checks)."""
    try:
        p = str(Path(path).resolve())
        if not os.path.isfile(p):
            return False, "文件不存在"
        wintrust = ctypes.WinDLL("wintrust", use_last_error=True)
        action = _GUID(0x00AAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE))
        file_info = _WINTRUST_FILE_INFO()
        file_info.cbStruct = ctypes.sizeof(_WINTRUST_FILE_INFO)
        file_info.pcwszFilePath = p
        data = _WINTRUST_DATA()
        data.cbStruct = ctypes.sizeof(_WINTRUST_DATA)
        data.dwUIChoice = 2            # WTD_UI_NONE
        data.fdwRevocationChecks = 0   # WTD_REVOKE_NONE
        data.dwUnionChoice = 1         # WTD_CHOICE_FILE
        data.pFile = ctypes.pointer(file_info)
        data.dwStateAction = 0         # WTD_STATEACTION_IGNORE
        data.dwProvFlags = 0x00001000  # WTD_CACHE_ONLY_URL_RETRIEVAL
        wintrust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(_WINTRUST_DATA)]
        wintrust.WinVerifyTrust.restype = ctypes.c_long
        res = wintrust.WinVerifyTrust(None, ctypes.byref(action), ctypes.byref(data))
        if res == 0:
            return True, "数字签名有效"
        code = res & 0xFFFFFFFF
        reasons = {
            0x800B0100: "没有数字签名",
            0x800B0109: "证书链不受信任",
            0x800B0101: "证书已过期",
            0x800B0004: "签名格式不受支持",
            0x80096010: "签名摘要不匹配",
            0x80092003: "文件被修改或签名无效",
        }
        return False, reasons.get(code, f"签名校验未通过（0x{code:08X}）")
    except Exception as e:  # noqa: BLE001
        return False, f"签名校验失败：{e}"


def sha256_file(path: str | os.PathLike) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class _SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("fMask", wintypes.ULONG),
        ("hwnd", wintypes.HWND),
        ("lpVerb", wintypes.LPCWSTR),
        ("lpFile", wintypes.LPCWSTR),
        ("lpParameters", wintypes.LPCWSTR),
        ("lpDirectory", wintypes.LPCWSTR),
        ("nShow", ctypes.c_int),
        ("hInstApp", wintypes.HINSTANCE),
        ("lpIDList", ctypes.c_void_p),
        ("lpClass", wintypes.LPCWSTR),
        ("hkeyClass", wintypes.HKEY),
        ("dwHotKey", wintypes.DWORD),
        ("hIconOrMonitor", wintypes.HANDLE),
        ("hProcess", wintypes.HANDLE),
    ]


def _run_elevated(file: str, params: str, workdir: str, timeout: int) -> tuple[int, str]:
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    sei = _SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(_SHELLEXECUTEINFOW)
    sei.fMask = SEE_MASK_NOCLOSEPROCESS | SEE_MASK_NOASYNC
    sei.lpVerb = "runas"
    sei.lpFile = file
    sei.lpParameters = params or None
    sei.lpDirectory = workdir or None
    sei.nShow = 1
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    ok = shell32.ShellExecuteExW(ctypes.byref(sei))
    if not ok:
        err = ctypes.get_last_error()
        if err == 1223:
            return -1, "已取消管理员授权（UAC）"
        return -1, f"无法以管理员身份启动安装程序（错误 {err}）"
    if not sei.hProcess:
        return 0, "已启动安装程序"
    try:
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        wait = kernel32.WaitForSingleObject(sei.hProcess, timeout * 1000)
        if wait == WAIT_TIMEOUT:
            return -2, "安装程序仍在运行（等待超时）"
        code = wintypes.DWORD(0)
        kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(code))
        return int(code.value), ""
    finally:
        try:
            kernel32.CloseHandle(sei.hProcess)
        except Exception:
            pass


def run_installer(path: str | os.PathLike, args: str, elevate: bool, timeout: int = 1800,
                  cwd: str | None = None) -> tuple[int, str]:
    """Run an installer and wait. Returns (exit_code, output_or_error)."""
    pp = Path(path)
    if pp.exists():
        path = str(pp.resolve())
        workdir = cwd or str(pp.parent)
    else:
        path = str(path)
        workdir = cwd or os.environ.get("TEMP") or str(Path.home())
    if elevate:
        return _run_elevated(path, args, workdir, timeout)
    cmdline = f'"{path}" {args}'.strip()
    try:
        proc = subprocess.Popen(
            cmdline, cwd=workdir, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW,
        )
    except OSError as e:
        return -1, f"无法启动安装程序：{e}"
    try:
        out, _ = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate()
        return -2, "安装程序运行超时，已结束进程\n" + out.decode("utf-8", "replace")[-1000:]
    text = out.decode("utf-8", "replace") if out else ""
    return int(proc.returncode), text
