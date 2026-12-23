"""Operation history persistence (logs page)."""
from __future__ import annotations

import json
import threading
import time
from typing import Any

from wingetmate.core.paths import history_file

MAX_ENTRIES = 300


class History:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.entries: list[dict[str, Any]] = []
        self.load()

    def load(self) -> None:
        try:
            if history_file().exists():
                raw = json.loads(history_file().read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    self.entries = [e for e in raw if isinstance(e, dict)][:MAX_ENTRIES]
        except Exception:
            self.entries = []

    def save(self) -> None:
        with self._lock:
            try:
                history_file().write_text(
                    json.dumps(self.entries[:MAX_ENTRIES], ensure_ascii=False, indent=1),
                    encoding="utf-8",
                )
            except Exception:
                pass

    def add(self, kind: str, title: str, detail: str = "", ok: bool = True,
            output: str = "", ts: float | None = None) -> dict[str, Any]:
        now = ts if ts is not None else time.time()
        entry = {
            "ts": now,
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
            "kind": kind,
            "title": title,
            "detail": detail,
            "ok": bool(ok),
            "output": (output or "")[:6000],
        }
        with self._lock:
            self.entries.insert(0, entry)
            del self.entries[MAX_ENTRIES:]
            self.save()
        return entry

    def clear(self) -> None:
        with self._lock:
            self.entries = []
            self.save()
