"""Application paths and constants."""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

APP_NAME = "WingetMate"
from wingetmate import __version__ as APP_VERSION  # single source of truth (wingetmate/__init__.py)
APP_TAGLINE = "winget 批量安装 · 官网规则更新"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Root used to resolve bundled assets in both dev and frozen modes."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def asset_path(*parts: str) -> Path:
    return bundle_root().joinpath(*parts)


def executable_path() -> str:
    """Command used to relaunch this app (for startup / scheduled task)."""
    if is_frozen():
        return f'"{Path(sys.executable).resolve()}"'
    py = Path(sys.executable).resolve()
    pythonw = py.with_name("pythonw.exe")
    script = bundle_root() / "run.py"
    return f'"{pythonw if pythonw.exists() else py}" "{script}"'


def data_dir() -> Path:
    env = os.environ.get("WINGETMATE_DATA_DIR")
    if env:
        p = Path(env)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        p = Path(base) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = data_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def rule_cache_dir(rule_id: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in rule_id) or "rule"
    p = cache_dir() / "rules" / safe
    p.mkdir(parents=True, exist_ok=True)
    return p


# --------------------------------------------------------------- download locations
# Two user-facing folders keep "installers" and "green apps" apart, both under the
# user's Downloads folder by default (1.9.3+):
#   installers_root()  -> <Downloads>\安装包     downloaded installers / archives (per-rule subfolder)
#   portable_root()    -> <Downloads>\便携版     unpacked portable (green) apps (per-rule subfolder)
# Both can be changed in Settings; rule installDir / detectFile may use the
# {portableDir} placeholder, which resolves to portable_root() at run time.

PORTABLE_TOKEN = "{portableDir}"
_DOWNLOADS_FOLDER_ID = "{374DE290-123F-4565-9164-39C4925E467B}"


def downloads_dir() -> Path:
    """User's Downloads folder (honours shell-folder redirection; falls back to ~/Downloads)."""
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            val, _typ = winreg.QueryValueEx(key, _DOWNLOADS_FOLDER_ID)
        if isinstance(val, str) and val.strip():
            p = Path(os.path.expandvars(val.strip()))
            if p.is_absolute():
                return p
    except Exception:
        pass
    return Path.home() / "Downloads"


def _raw_setting(key: str) -> str:
    """Read a string setting straight from settings.json (avoids a paths<->settings import loop)."""
    try:
        f = settings_file()
        if f.is_file():
            data = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                v = data.get(key)
                if isinstance(v, str):
                    return v.strip()
    except Exception:
        pass
    return ""


def _expand_base(raw: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(raw.strip().strip('"'))))


def installers_root() -> Path:
    """Folder for installers/archives downloaded by rules (default: <Downloads>\\安装包)."""
    env = os.environ.get("WINGETMATE_INSTALLER_DIR")
    if env:
        return _expand_base(env)
    raw = _raw_setting("installerDir")
    return _expand_base(raw) if raw else downloads_dir() / "安装包"


def portable_root() -> Path:
    """Root folder for portable (green) apps (default: <Downloads>\\便携版)."""
    env = os.environ.get("WINGETMATE_PORTABLE_DIR")
    if env:
        return _expand_base(env)
    raw = _raw_setting("portableDir")
    return _expand_base(raw) if raw else downloads_dir() / "便携版"


def expand_path_vars(raw: str) -> str:
    """Expand {portableDir}, %VAR% and ~ in a rule path (installDir / detectFile)."""
    s = (raw or "").strip().strip('"')
    if s and "{" in s and PORTABLE_TOKEN.lower() in s.lower():
        s = re.sub(re.escape(PORTABLE_TOKEN), lambda _m: str(portable_root()), s, flags=re.I)
    return os.path.expandvars(os.path.expanduser(s))


def rule_download_dir(rule_id: str) -> Path:
    """Where download installers for a rule are saved: <installers_root>\\<rule_id>."""
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in rule_id) or "rule"
    p = installers_root() / safe
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def rules_file() -> Path:
    return data_dir() / "rules.json"


def settings_file() -> Path:
    return data_dir() / "settings.json"


def cache_file() -> Path:
    return data_dir() / "cache.json"


def history_file() -> Path:
    return data_dir() / "history.json"


def catalog_file() -> Path:
    return data_dir() / "catalog.json"
