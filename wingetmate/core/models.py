"""Plain data models shared by the engine and the UI."""
from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict, fields, MISSING
from typing import Any


@dataclass
class Rule:
    id: str = ""
    name: str = ""
    homepage: str = ""
    page_url: str = ""
    version_regex: str = ""
    download_regex: str = ""
    download_url: str = ""
    installer_type: str = "exe"
    silent_args: str = ""
    detect_name_regex: str = ""
    detect_publisher: str = ""
    detect_file: str = ""
    netdisk: str = ""
    netdisk_pwd: str = ""
    netdisk_file: str = ""
    install_dir: str = ""
    launcher_path: str = ""
    elevate: bool = True
    require_signature: bool = True
    auto_update: bool = True
    enabled: bool = True
    notes: str = ""

    _JSON_MAP = {
        "id": "id", "name": "name", "homepage": "homepage", "page_url": "pageUrl",
        "version_regex": "versionRegex", "download_regex": "downloadRegex",
        "download_url": "downloadUrl", "installer_type": "installerType",
        "silent_args": "silentArgs", "detect_name_regex": "detectNameRegex",
        "detect_publisher": "detectPublisher", "detect_file": "detectFile",
        "netdisk": "netdisk", "netdisk_pwd": "netdiskPwd", "netdisk_file": "netdiskFile",
        "install_dir": "installDir", "launcher_path": "launcherPath",
        "elevate": "elevate", "require_signature": "requireSignature",
        "auto_update": "autoUpdate", "enabled": "enabled", "notes": "notes",
    }

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for attr, key in self._JSON_MAP.items():
            out[key] = getattr(self, attr)
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Rule":
        rule = cls()
        lower = {str(k).lower(): v for k, v in data.items()}
        for attr, key in cls._JSON_MAP.items():
            v = data.get(key, data.get(attr, lower.get(key.lower())))
            if v is None:
                continue
            default = getattr(rule, attr)
            if isinstance(default, bool):
                if isinstance(v, str):
                    v = v.strip().lower() in ("1", "true", "yes", "on")
                else:
                    v = bool(v)
            else:
                v = str(v).strip()
            setattr(rule, attr, v)
        rule.installer_type = (rule.installer_type or "exe").lower()
        if rule.installer_type not in ("exe", "msi", "portable", "external"):
            rule.installer_type = "exe"
        rule.netdisk = (rule.netdisk or "").strip().lower()
        if rule.netdisk in ("auto", "自动", "自动识别"):
            rule.netdisk = ""
        return rule

    @property
    def monitor_url(self) -> str:
        return (self.page_url or self.homepage or "").strip()


@dataclass
class RuleStatus:
    rule_id: str
    state: str = "unknown"          # unknown | checking | update | current | not_installed | error
    latest: str = ""
    installed: str = ""
    installed_name: str = ""
    download_url: str = ""
    installed_source: str = ""      # registry | file | ""
    error: str = ""
    note: str = ""
    file_name: str = ""
    file_size: int = 0
    platform: str = ""
    checked_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RuleStatus":
        kwargs: dict[str, Any] = {}
        for f in fields(cls):
            if f.name in data:
                kwargs[f.name] = data[f.name]
            elif f.default is not MISSING:
                kwargs[f.name] = f.default
        return cls(**kwargs)


@dataclass
class WingetUpgrade:
    id: str
    name: str
    installed: str = ""
    available: str = ""
    source: str = "winget"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "WingetUpgrade":
        return cls(**{k: data.get(k, "") for k in ("id", "name", "installed", "available", "source")})


@dataclass
class CatalogItem:
    id: str
    name: str
    version: str = ""
    match: str = ""
    source: str = "winget"


@dataclass
class InstalledApp:
    name: str
    version: str
    publisher: str = ""
    location: str = ""
    uninstall: str = ""
    key: str = ""
    hive: str = ""
    arch: str = ""


@dataclass
class OpResult:
    ok: bool
    rc: int = 0
    message: str = ""
    output: str = ""
    skipped: bool = False
    latest: str = ""
    installed: str = ""
