"""Registry-based installed software detection (works for any installer)."""
from __future__ import annotations

import ctypes
import json
import os
import re
import threading
import time
import winreg
from ctypes import wintypes
from pathlib import Path

from wingetmate.core import paths
from wingetmate.core.models import InstalledApp, Rule
from wingetmate.core.versions import compare_versions

_lock = threading.RLock()
_cache: dict[str, object] = {"ts": 0.0, "apps": []}

_ROOTS = [
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_WOW64_64KEY, "HKLM", "x64"),
    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_WOW64_64KEY, "HKLM", "x86"),
    (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", 0, "HKCU", "x64"),
    (winreg.HKEY_CURRENT_USER, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall", 0, "HKCU", "x86"),
]


def _reg_value(key, name: str):
    try:
        val, _ = winreg.QueryValueEx(key, name)
        return val
    except OSError:
        return None


def _scan_registry() -> list[InstalledApp]:
    apps: list[InstalledApp] = []
    for hive, subpath, view, hive_name, arch in _ROOTS:
        try:
            root = winreg.OpenKey(hive, subpath, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        with root:
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, idx)
                except OSError:
                    break
                idx += 1
                try:
                    with winreg.OpenKey(root, sub, 0, winreg.KEY_READ | view) as k:
                        name = _reg_value(k, "DisplayName")
                        if not name or not str(name).strip():
                            continue
                        syscomp = _reg_value(k, "SystemComponent")
                        if syscomp in (1, "1", True):
                            continue
                        if _reg_value(k, "ParentKeyName"):
                            continue
                        rel = str(_reg_value(k, "ReleaseType") or "").lower()
                        if "update" in rel or "hotfix" in rel:
                            continue
                        version = str(_reg_value(k, "DisplayVersion") or "").strip()
                        publisher = str(_reg_value(k, "Publisher") or "").strip()
                        location = str(_reg_value(k, "InstallLocation") or "").strip()
                        uninstall = str(_reg_value(k, "UninstallString") or "").strip()
                        apps.append(InstalledApp(
                            name=str(name).strip(), version=version, publisher=publisher,
                            location=location, uninstall=uninstall,
                            key=f"{subpath}\\{sub}", hive=hive_name, arch=arch,
                        ))
                except OSError:
                    continue
    apps.sort(key=lambda a: a.name.lower())
    return apps


def list_installed(refresh: bool = False, max_age: float = 45.0) -> list[InstalledApp]:
    with _lock:
        if not refresh and _cache["apps"] and (time.time() - float(_cache["ts"])) < max_age:
            return list(_cache["apps"])  # type: ignore[arg-type]
    apps = _scan_registry()
    with _lock:
        _cache["ts"] = time.time()
        _cache["apps"] = apps
    return list(apps)


# ---------------------------------------------------------------- file version

_ver_dll = None


def _load_version_dll():
    global _ver_dll
    if _ver_dll is None:
        dll = ctypes.WinDLL("version", use_last_error=True)
        dll.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
        dll.GetFileVersionInfoSizeW.restype = wintypes.DWORD
        dll.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p]
        dll.GetFileVersionInfoW.restype = wintypes.BOOL
        dll.VerQueryValueW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.UINT)]
        dll.VerQueryValueW.restype = wintypes.BOOL
        _ver_dll = dll
    return _ver_dll


def get_file_version(path: str) -> str | None:
    """Read ProductVersion / FileVersion from a PE file's version resource."""
    if not path:
        return None
    path = os.path.expandvars(os.path.expanduser(path.strip().strip('"')))
    if not os.path.isfile(path):
        return None
    try:
        dll = _load_version_dll()
        handle = wintypes.DWORD(0)
        size = dll.GetFileVersionInfoSizeW(path, ctypes.byref(handle))
        if not size:
            return None
        buf = ctypes.create_string_buffer(size)
        if not dll.GetFileVersionInfoW(path, 0, size, buf):
            return None
        lang = "040904b0"
        ptr = ctypes.c_void_p()
        length = wintypes.UINT(0)
        if dll.VerQueryValueW(buf, r"\VarFileInfo\Translation", ctypes.byref(ptr), ctypes.byref(length)):
            if ptr.value and length.value >= 4:
                raw = ctypes.string_at(ptr.value, 4)
                lcid = int.from_bytes(raw[0:2], "little")
                cp = int.from_bytes(raw[2:4], "little")
                lang = f"{lcid:04x}{cp:04x}"
        for key in ("ProductVersion", "FileVersion"):
            for table in (lang, "040904b0", "040904e4"):
                sub = f"\\StringFileInfo\\{table}\\{key}"
                ptr = ctypes.c_void_p()
                length = wintypes.UINT(0)
                if dll.VerQueryValueW(buf, sub, ctypes.byref(ptr), ctypes.byref(length)) and ptr.value and length.value:
                    text = ctypes.wstring_at(ptr.value).strip("\x00").strip()
                    if text:
                        m = re.search(r"\d+(?:\.\d+)+", text)
                        return m.group(0) if m else text
        fixed = ctypes.c_void_p()
        length = wintypes.UINT(0)
        if dll.VerQueryValueW(buf, "\\", ctypes.byref(fixed), ctypes.byref(length)) and fixed.value and length.value >= 16:
            vals = ctypes.cast(fixed, ctypes.POINTER(wintypes.DWORD))
            return f"{vals[3]}.{vals[2]}.{vals[1]}.{vals[0]}"
    except Exception:
        return None
    return None


# ---------------------------------------------------------------- rule detection

_PORTABLE_MARKER = ".wingetmate-portable.json"


def _portable_marker(rule: Rule) -> dict | None:
    """Installed version recorded by WingetMate for a green (portable) package.

    Green apps have no uninstall entry and may ship a versioned exe name (e.g.
    HEU_KMS_Activator_v65.0.1.exe), so the marker written into the extract directory on every
    install/update is the only stable place to read the installed version from.
    """
    if (rule.installer_type or "").lower() != "portable" or not (rule.install_dir or "").strip():
        return None
    raw_dir = paths.expand_path_vars(rule.install_dir.strip().strip('"'))
    folder = Path(os.path.normpath(raw_dir))
    marker = folder / _PORTABLE_MARKER
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    version = str(data.get("version") or "").strip()
    main = str(data.get("mainExe") or "").strip()
    if not version or not re.search(r"\d", version):
        return None
    if main and not (folder / main).is_file():
        return None
    return {"version": version, "name": str(data.get("name") or rule.name or "").strip()}


def detect_installed(rule: Rule, apps: list[InstalledApp] | None = None):
    """Return (version|None, display_name, source) for a rule.

    version is "" when the software is found but has no readable version.
    """
    if apps is None:
        apps = list_installed(refresh=True)
    name_re = None
    if (rule.detect_name_regex or "").strip():
        try:
            name_re = re.compile(rule.detect_name_regex.strip(), re.I)
        except re.error:
            name_re = None
    best: InstalledApp | None = None
    if name_re is not None:
        pub = (rule.detect_publisher or "").strip().lower()
        for app in apps:
            if not name_re.search(app.name):
                continue
            if pub and pub not in (app.publisher or "").lower():
                continue
            if best is None or compare_versions(app.version, best.version) > 0:
                best = app
    file_version, file_name = "", ""
    if (rule.detect_file or "").strip():
        path = paths.expand_path_vars(rule.detect_file.strip().strip('"'))
        file_version = get_file_version(path) or ""
        file_name = os.path.basename(path)
    if best is not None:
        if best.version:
            return (best.version or ""), best.name, "registry"
        # Name matched but the registry entry has no DisplayVersion (e.g. WeGame):
        # fall back to the version resource of the main executable.
        if file_version:
            return file_version, best.name, "file"
        return "", best.name, "registry"
    if file_version:
        return file_version, file_name, "file"
    marker = _portable_marker(rule)
    if marker:
        return marker["version"], marker["name"], "portable"
    return None, "", ""
