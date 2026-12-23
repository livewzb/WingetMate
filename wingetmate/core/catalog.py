"""My-catalog: the user's own software directory merging site rules and winget packages.

The catalog is a curated list of software the user cares about. Each entry points at a
source (an official-site rule, a winget package id, or a manual note) and carries a plan
(keep updated / to install / watch only / ignored) plus a free-form note. Views merge the
entries with live rule statuses, winget upgrades and installed apps so everything can be
planned on one screen.
"""
from __future__ import annotations

import json
import re
import threading
import time
from dataclasses import dataclass, field, asdict
from typing import Any

from wingetmate.core.paths import catalog_file

PLAN_LABELS = {
    "keep": "保持更新",
    "install": "待安装",
    "watch": "仅记录",
    "ignore": "忽略",
}
KIND_LABELS = {"rule": "官网规则", "winget": "winget", "manual": "手动"}
_NORM_RE = re.compile(r"[\s\W_]+", re.UNICODE)


def norm_name(name: str) -> str:
    """Loose name identity used for same-name hints between rule and winget rows."""
    return _NORM_RE.sub("", (name or "").strip().lower())


@dataclass
class CatalogEntry:
    key: str                 # "rule:<id>" | "winget:<lower id>" | "manual:<slug>"
    name: str
    kind: str = "manual"     # rule | winget | manual
    ref: str = ""            # rule id / winget package id / ""
    plan: str = "keep"       # keep | install | watch | ignore
    note: str = ""
    added_at: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CatalogEntry":
        e = cls(
            key=str(data.get("key") or ""),
            name=str(data.get("name") or ""),
            kind=str(data.get("kind") or "manual"),
            ref=str(data.get("ref") or ""),
            plan=str(data.get("plan") or "keep"),
            note=str(data.get("note") or ""),
            added_at=float(data.get("added_at") or 0.0),
        )
        if e.plan not in PLAN_LABELS:
            e.plan = "keep"
        if e.kind not in KIND_LABELS:
            e.kind = "manual"
        ex = data.get("extra")
        if isinstance(ex, dict):
            e.extra = ex
        if not e.key:
            e.key = make_key(e.kind, e.ref or e.name)
        if not e.added_at:
            e.added_at = time.time()
        return e


def make_key(kind: str, ref: str) -> str:
    kind = {"rule": "rule", "winget": "winget"}.get(kind, "manual")
    slug = (ref or "").strip().lower()
    if kind == "manual":
        slug = norm_name(ref)[:64] or "item"
    return f"{kind}:{slug}"


def filter_hidden(upgrades: list, hidden_ids: set[str]) -> list:
    """Drop winget upgrades whose id is on the user's ignore list."""
    ids = {str(i).strip().lower() for i in (hidden_ids or set()) if str(i).strip()}
    if not ids:
        return list(upgrades)
    return [u for u in upgrades if u.id.lower() not in ids]


def rule_view(entry: CatalogEntry, rule, status) -> dict[str, Any]:
    st = status
    installed = (st.installed if st else "") or ""
    latest = (st.latest if st else "") or ""
    state = st.state if st else "unknown"
    if state == "update":
        text, tone = "可更新", "amber"
    elif state == "current":
        text, tone = "已是最新", "green"
    elif state == "not_installed":
        text, tone = "未安装", "blue"
    elif state == "installed_unknown":
        text, tone = "已装 · 版本未知", "amber"
    elif state == "error":
        text, tone = "检查失败", "red"
    else:
        text, tone = "未检查", "muted"
    if rule is not None and not rule.enabled:
        text, tone = "规则已停用", "muted"
    # direct action from the catalog row: install when missing, update when outdated
    if rule is not None and rule.enabled:
        action = "update" if state == "update" else ("install" if state == "not_installed" else None)
    else:
        action = None
    return {
        "entry": entry, "installed": installed, "latest": latest,
        "status_text": text, "status_tone": tone, "action": action,
        "sub": (rule.monitor_url if rule is not None else "") or "",
    }


def winget_view(entry: CatalogEntry, upgrades: list, apps: list) -> dict[str, Any]:
    upg = next((u for u in upgrades if u.id.lower() == (entry.ref or "").lower()), None)
    app = next((a for a in apps if norm_name(a.name) == norm_name(entry.name)), None)
    installed = upg.installed if upg else (app.version if app else "")
    latest = upg.available if upg else ""
    if upg:
        text, tone = "可更新", "amber"
    elif installed:
        text, tone = "已是最新", "green"
    else:
        text, tone = "未安装", "blue"
    # upg in the upgrade list -> winget upgrade; absent and not installed -> winget install
    action = "update" if upg else ("install" if not installed else None)
    return {
        "entry": entry, "installed": installed or "", "latest": latest,
        "status_text": text, "status_tone": tone, "action": action,
        "sub": entry.ref,
    }


def manual_view(entry: CatalogEntry) -> dict[str, Any]:
    return {"entry": entry, "installed": "", "latest": "",
            "status_text": PLAN_LABELS.get(entry.plan, entry.plan), "status_tone": "muted",
            "action": None,
            "sub": entry.note or ""}


def _name_related(a: str, b: str) -> bool:
    """Same-name test: equal after normalization, or one is contained in the other
    (so 「捷传」 matches 「捷传（Jevylo Drop）」); needs >= 2 chars to avoid noise."""
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 2 and short in long


def same_name_hints(views: list[dict[str, Any]], rules_by_name: dict[str, str],
                    upgrades: list) -> None:
    """Annotate views whose name collides between an official rule and a winget package."""
    rule_norm = {norm_name(n): n for n in rules_by_name}
    upg_norm = {norm_name(u.name): u.id for u in upgrades}
    for v in views:
        entry = v["entry"]
        key = norm_name(entry.name)
        if not key:
            continue
        if entry.kind == "winget":
            hit = next((label for norm, label in rule_norm.items() if _name_related(key, norm)), None)
            if hit:
                v["hint"] = f"与官网规则「{hit}」同名"
                v["hint_tooltip"] = ("winget 与官网规则都在跟踪这个名字。如果 winget 的版本/渠道不是你要的，"
                                     "可以在「软件更新」页右键隐藏这条 winget 更新，交给官网规则管理。")
        elif entry.kind == "rule":
            hit = next((pid for norm, pid in upg_norm.items() if _name_related(key, norm)), None)
            if hit:
                v["hint"] = f"winget 有同名包（{hit}）"
                v["hint_tooltip"] = ("软件更新页里 winget 和这条官网规则出现的是同一个软件；"
                                     "想只保留其中一个来源，可右键隐藏 winget 条目或停用规则。")


def build_views(entries: list[CatalogEntry], rules_by_id: dict[str, Any],
                statuses: dict[str, Any], upgrades: list, apps: list) -> list[dict[str, Any]]:
    views: list[dict[str, Any]] = []
    for e in entries:
        if e.kind == "rule":
            views.append(rule_view(e, rules_by_id.get(e.ref), statuses.get(e.ref)))
        elif e.kind == "winget":
            views.append(winget_view(e, upgrades, apps))
        else:
            views.append(manual_view(e))
    same_name_hints(views, {r.name: r.name for r in rules_by_id.values()}, upgrades)
    plan_rank = {"install": 0, "keep": 1, "watch": 2, "ignore": 3}
    views.sort(key=lambda v: (plan_rank.get(v["entry"].plan, 9),
                              norm_name(v["entry"].name)))
    return views


class CatalogStore:
    """Persistent list of catalog entries (data_dir/catalog.json)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entries: dict[str, CatalogEntry] = {}
        self.load()

    def load(self) -> None:
        try:
            if catalog_file().exists():
                raw = json.loads(catalog_file().read_text(encoding="utf-8"))
                items = raw.get("entries", raw) if isinstance(raw, dict) else raw
                if isinstance(items, list):
                    for it in items:
                        if isinstance(it, dict):
                            e = CatalogEntry.from_dict(it)
                            if e.key:
                                self._entries[e.key] = e
        except Exception:
            pass

    def save(self) -> None:
        with self._lock:
            try:
                data = {"version": 1, "entries": [e.to_dict() for e in self._entries.values()]}
                tmp = catalog_file().with_suffix(".json.tmp")
                tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                tmp.replace(catalog_file())
            except Exception:
                pass

    def all(self) -> list[CatalogEntry]:
        with self._lock:
            return list(self._entries.values())

    def get(self, key: str) -> CatalogEntry | None:
        with self._lock:
            return self._entries.get(key)

    def add(self, entries: list[CatalogEntry]) -> int:
        """Insert entries, skipping ones already present; returns how many were added."""
        added = 0
        with self._lock:
            for e in entries:
                if not e.key:
                    e.key = make_key(e.kind, e.ref or e.name)
                if e.key in self._entries:
                    continue
                if not e.added_at:
                    e.added_at = time.time()
                if e.plan not in PLAN_LABELS:
                    e.plan = "keep"
                self._entries[e.key] = e
                added += 1
        if added:
            self.save()
        return added

    def remove(self, key: str) -> bool:
        with self._lock:
            existed = self._entries.pop(key, None) is not None
        if existed:
            self.save()
        return existed

    def update(self, key: str, plan: str | None = None, note: str | None = None,
               name: str | None = None) -> bool:
        with self._lock:
            e = self._entries.get(key)
            if e is None:
                return False
            if plan is not None and plan in PLAN_LABELS:
                e.plan = plan
            if note is not None:
                e.note = note
            if name:
                e.name = name
        self.save()
        return True

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
        self.save()
