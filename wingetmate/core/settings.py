"""Persistent application settings."""
from __future__ import annotations

import json
import threading
from typing import Any

from wingetmate.core.paths import settings_file

DEFAULTS: dict[str, Any] = {
    "autoCheck": True,
    "checkIntervalHours": 6,
    "autoUpdateWinget": False,
    "autoUpdateRules": False,
    "minimizeToTray": True,
    "startWithWindows": False,
    "silentWinget": True,
    "scheduledTaskTime": "09:00",
    "scheduledTaskEnabled": False,
    "lastCheckAt": 0.0,
    "windowGeometry": "",
    "activePage": 0,
    "pan123Token": "",
    "pan123Account": "",
    "pan123Uuid": "",
    "hiddenWingetIds": [],
    "hiddenWingetNames": {},
    # Download locations (1.9.3+): empty = default under the user's Downloads folder
    "installerDir": "",
    "portableDir": "",
}


class Settings:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            if settings_file().exists():
                raw = json.loads(settings_file().read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        if k in DEFAULTS:
                            self._data[k] = v
        except Exception:
            pass

    def save(self) -> None:
        with self._lock:
            try:
                settings_file().write_text(
                    json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except Exception:
                pass

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, DEFAULTS.get(key, default))

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._data[key] = value
        self.save()

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)
