"""UI-agnostic application state, task orchestration and signals (QtCore only)."""
from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from PySide6.QtCore import QObject, QThread, Signal

from wingetmate.core import registry
from wingetmate.core import catalog as catalog_mod
from wingetmate.core.catalog import CatalogEntry, CatalogStore
from wingetmate.core.history import History
from wingetmate.core.models import CatalogItem, OpResult, Rule, RuleStatus, WingetUpgrade
from wingetmate.core.paths import cache_file
from wingetmate.core.rules import RuleEngine, RuleStore, validate_rule
from wingetmate.core.settings import Settings
from wingetmate.core.versions import is_newer
from wingetmate.core.winget import WingetClient


class TaskThread(QThread):
    progressed = Signal(str)
    ok = Signal(object)
    err = Signal(str)

    def __init__(self, fn) -> None:
        super().__init__()
        self.fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            result = self.fn(self.progressed.emit)
            self.ok.emit(result)
        except Exception as e:  # noqa: BLE001
            self.err.emit(str(e))


class AppState(QObject):
    changed = Signal(str)          # topics: winget | rules | updates | history | settings | rowstate | mycatalog
    toast = Signal(str, str)       # message, tone (info/success/warn/error)
    task_started = Signal(str)     # label
    task_finished = Signal()
    progress = Signal(str)
    tray_notify = Signal(str, str)  # title, message

    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings()
        self.rules = RuleStore()
        self.history = History()
        self.catalog_store = CatalogStore()
        self.winget = WingetClient()
        self.winget_version = ""
        try:
            self.winget_version = self.winget.version()
        except Exception:
            self.winget_version = ""

        self.upgrades: list[WingetUpgrade] = []
        self.rule_statuses: dict[str, RuleStatus] = {}
        self.last_check_at: float = float(self.settings.get("lastCheckAt", 0) or 0)
        self.checked_winget_at: float = 0.0
        self.row_state: dict[str, dict] = {}
        self.catalog: list[CatalogItem] = []
        self.catalog_query: str = ""
        self.catalog_error: str = ""
        self.catalog_loading: bool = False

        self.busy: bool = False
        self.task_label: str = ""
        self.last_error: str = ""
        self._worker: TaskThread | None = None
        self._done_cb = None
        self._error_cb = None

        self._load_cache()
        self._prune_rule_statuses()

    # ------------------------------------------------------------------ cache
    def _load_cache(self) -> None:
        try:
            if not cache_file().exists():
                return
            data = json.loads(cache_file().read_text(encoding="utf-8"))
            self.upgrades = [WingetUpgrade.from_dict(x) for x in data.get("upgrades", []) if isinstance(x, dict)]
            self.upgrades = self._apply_hidden(self.upgrades)
            rs = data.get("ruleStatuses", {})
            if isinstance(rs, dict):
                for rid, val in rs.items():
                    if isinstance(val, dict):
                        st = RuleStatus.from_dict(val)
                        st.rule_id = rid
                        if st.state == "checking":
                            st.state = "unknown"
                        self.rule_statuses[rid] = st
            self.checked_winget_at = float(data.get("checkedWingetAt", 0) or 0)
            self.last_check_at = max(self.last_check_at, float(data.get("lastCheckAt", 0) or 0))
        except Exception:
            pass

    def _save_cache(self) -> None:
        try:
            data = {
                "upgrades": [u.to_dict() for u in self.upgrades],
                "ruleStatuses": {rid: st.to_dict() for rid, st in self.rule_statuses.items()},
                "checkedWingetAt": self.checked_winget_at,
                "lastCheckAt": self.last_check_at,
            }
            tmp = cache_file().with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(cache_file())
        except Exception:
            pass

    def _prune_rule_statuses(self) -> None:
        valid = {r.id for r in self.rules.rules}
        for rid in list(self.rule_statuses):
            if rid not in valid:
                del self.rule_statuses[rid]

    # ------------------------------------------------------------------ tasks
    def run_task(self, label: str, fn, on_done=None, on_error=None) -> bool:
        if self.busy:
            self.toast.emit("有任务正在运行，请稍候再试", "warn")
            return False
        self.busy = True
        self.task_label = label
        self.last_error = ""
        self._done_cb, self._error_cb = on_done, on_error
        self.task_started.emit(label)
        worker = TaskThread(fn)
        self._worker = worker
        worker.progressed.connect(self._on_progress)
        worker.ok.connect(self._on_ok)
        worker.err.connect(self._on_err)
        worker.start()
        return True

    def _on_progress(self, msg: str) -> None:
        line = (msg or "").strip()
        if line:
            self.progress.emit(line[:220])

    def _on_ok(self, result) -> None:
        cb = self._done_cb
        self._finish_task()
        if cb:
            try:
                cb(result)
            except Exception as e:  # noqa: BLE001
                self.toast.emit(f"界面更新出错：{e}", "error")

    def _on_err(self, msg: str) -> None:
        cb = self._error_cb
        self.last_error = msg
        self._finish_task()
        self.toast.emit("操作失败：" + msg, "error")
        if cb:
            cb(msg)

    def _finish_task(self) -> None:
        self.busy = False
        self.task_label = ""
        self._done_cb = None
        self._error_cb = None
        self._worker = None
        self.task_finished.emit()

    # ------------------------------------------------------------------ helpers
    def hidden_winget(self) -> tuple[set[str], dict[str, str]]:
        ids = {str(i).strip().lower() for i in (self.settings.get("hiddenWingetIds", []) or [])
               if str(i).strip()}
        names = dict(self.settings.get("hiddenWingetNames", {}) or {})
        return ids, names

    def _apply_hidden(self, upgrades: list[WingetUpgrade]) -> list[WingetUpgrade]:
        ids, _names = self.hidden_winget()
        return catalog_mod.filter_hidden(upgrades, ids)

    def hide_winget(self, upg: WingetUpgrade) -> None:
        """Put a winget package on the ignore list: it disappears from the updates page
        and is never auto-updated; the official-site rule (if any) takes over instead."""
        ids, names = self.hidden_winget()
        key = upg.id.strip().lower()
        if key not in ids:
            ids.add(key)
            names[key] = upg.name or upg.id
            self.settings.set("hiddenWingetIds", sorted(ids))
            self.settings.set("hiddenWingetNames", names)
        self.upgrades = [u for u in self.upgrades if u.id.lower() != key]
        self._save_cache()
        self.changed.emit("updates")
        self.changed.emit("winget")

    def unhide_winget(self, pid: str) -> None:
        ids, names = self.hidden_winget()
        key = str(pid).strip().lower()
        if key in ids:
            ids.discard(key)
            names.pop(key, None)
            self.settings.set("hiddenWingetIds", sorted(ids))
            self.settings.set("hiddenWingetNames", names)
        self.changed.emit("updates")
        self.changed.emit("winget")

    def set_row(self, key: str, state: str, message: str = "") -> None:
        self.row_state[key] = {"state": state, "message": message}
        self.changed.emit("rowstate")

    def add_history(self, kind: str, title: str, detail: str = "", ok: bool = True, output: str = "") -> None:
        self.history.add(kind, title, detail, ok, output)
        self.changed.emit("history")

    def set_setting(self, key: str, value) -> None:
        self.settings.set(key, value)
        self.changed.emit("settings")

    def rule_status(self, rule: Rule) -> RuleStatus:
        st = self.rule_statuses.get(rule.id)
        if st is None:
            st = RuleStatus(rule_id=rule.id, state="checking" if self.busy else "unknown")
        return st

    def rule_updates(self) -> list[tuple[Rule, RuleStatus]]:
        out: list[tuple[Rule, RuleStatus]] = []
        for r in self.rules.rules:
            st = self.rule_statuses.get(r.id)
            if r.enabled and st and st.state == "update":
                out.append((r, st))
        return out

    def update_counts(self) -> tuple[int, int]:
        return len(self.upgrades), len(self.rule_updates())

    def clear_row_state(self) -> None:
        self.row_state = {}
        self.changed.emit("rowstate")

    def notify(self, title: str, message: str) -> None:
        self.tray_notify.emit(title, message)

    # ------------------------------------------------------------------ checks
    def refresh_winget_sync(self, progress=None) -> list[WingetUpgrade]:
        if progress:
            progress("正在查询 winget 可更新的已装软件…")
        ups = self.winget.list_upgrades()
        self.upgrades = self._apply_hidden(ups)
        self.checked_winget_at = time.time()
        self._save_cache()
        self.changed.emit("winget")
        self.changed.emit("updates")
        return ups

    def check_rules_sync(self, rule_ids: list[str] | None = None, progress=None) -> dict[str, RuleStatus]:
        targets = [r for r in self.rules.rules if r.enabled and (rule_ids is None or r.id in rule_ids)]
        if rule_ids is not None:
            targets = [r for r in self.rules.rules if r.id in rule_ids]
        if not targets:
            return {}
        if progress:
            progress(f"正在检查 {len(targets)} 条官网规则…")
        apps = registry.list_installed(refresh=True)
        for r in targets:
            prev = self.rule_statuses.get(r.id)
            self.rule_statuses[r.id] = RuleStatus(rule_id=r.id, state="checking",
                                                   latest=prev.latest if prev else "",
                                                   installed=prev.installed if prev else "",
                                                   checked_at=time.time())
        self.changed.emit("rules")
        self.changed.emit("updates")

        def work(rule: Rule):
            return rule.id, RuleEngine.check(rule, apps=apps, progress=None)

        with ThreadPoolExecutor(max_workers=min(4, max(1, len(targets)))) as ex:
            future_map = {ex.submit(work, r): r for r in targets}
            for fut in as_completed(future_map):
                try:
                    rid, st = fut.result()
                except Exception as e:  # noqa: BLE001
                    rule = future_map[fut]
                    rid, st = rule.id, RuleStatus(rule_id=rule.id, state="error", error=str(e), checked_at=time.time())
                self.rule_statuses[rid] = st
                if progress:
                    rule = self.rules.get(rid)
                    name = rule.name if rule else rid
                    labels = {"update": f"可更新至 {st.latest}", "current": "已是最新", "not_installed": "未安装",
                              "installed_unknown": "已安装（版本未知）", "error": f"失败：{st.error}"}
                    progress(f"官网规则「{name}」：{labels.get(st.state, st.state)}")
                self.changed.emit("rules")
                self.changed.emit("updates")
        self._save_cache()
        return {r.id: self.rule_statuses[r.id] for r in targets if r.id in self.rule_statuses}

    def check_all(self, progress=None) -> dict:
        """Refresh winget upgrades and all enabled rules. Runs in a worker thread."""
        started = time.time()
        result = {"winget_error": "", "winget_count": len(self.upgrades), "rule_error": ""}
        try:
            ups = self.refresh_winget_sync(progress)
            result["winget_count"] = len(ups)
        except Exception as e:  # noqa: BLE001
            result["winget_error"] = str(e)
            if progress:
                progress(f"winget 检查失败：{e}")
        try:
            self.check_rules_sync(None, progress)
        except Exception as e:  # noqa: BLE001
            result["rule_error"] = str(e)
            if progress:
                progress(f"官网规则检查失败：{e}")
        self.last_check_at = time.time()
        self.settings.set("lastCheckAt", self.last_check_at)
        self._save_cache()
        self.changed.emit("updates")
        self.changed.emit("settings")
        result["elapsed"] = round(time.time() - started, 1)
        result["total"] = len(self.upgrades) + len(self.rule_updates())
        self.add_history(
            "check", "检查更新",
            f"发现 {len(self.upgrades)} 个 winget 更新、{len(self.rule_updates())} 条官网规则更新"
            + (f"；winget 错误：{result['winget_error']}" if result["winget_error"] else "")
            + (f"；规则错误：{result['rule_error']}" if result["rule_error"] else ""),
            ok=not (result["winget_error"] or result["rule_error"]),
        )
        return result

    def check_single_rule(self, rule: Rule, progress=None) -> RuleStatus:
        """Check one rule (used by the rule editor's test button)."""
        apps = registry.list_installed(refresh=True)
        return RuleEngine.check(rule, apps=apps, progress=progress)

    # ------------------------------------------------------------------ operations
    def _update_keys(self, keys: list[str], progress=None) -> list[dict]:
        results: list[dict] = []
        total = len(keys)
        for idx, key in enumerate(keys, 1):
            kind, _, ident = key.partition(":")
            prefix = f"[{idx}/{total}] "
            if kind == "winget":
                item = next((u for u in self.upgrades if u.id.lower() == ident.lower()), None)
                name = item.name if item else ident
                self.set_row(key, "running", "正在更新…")
                if progress:
                    progress(prefix + f"正在更新「{name}」…")
                try:
                    res: OpResult = self.winget.upgrade(
                        item.id if item else ident, source=item.source if item else None,
                        silent=bool(self.settings.get("silentWinget", True)),
                        progress=(lambda m, p=prefix: progress(p + m)) if progress else None,
                    )
                except Exception as e:  # noqa: BLE001
                    res = OpResult(ok=False, message=str(e))
                state = "done" if res.ok and not res.skipped else ("skipped" if res.ok else "failed")
                self.set_row(key, state, res.message)
                self.add_history("winget-upgrade", f"更新 {name}", res.message, res.ok, res.output)
                if progress:
                    progress(prefix + f"「{name}」{res.message}")
                results.append({"key": key, "name": name, "ok": res.ok, "skipped": res.skipped, "message": res.message})
            elif kind == "rule":
                rule = self.rules.get(ident)
                name = rule.name if rule else ident
                self.set_row(key, "running", "正在处理…")
                if progress:
                    progress(prefix + f"正在处理官网规则「{name}」…")
                prev = self.rule_statuses.get(ident)
                if rule is None:
                    res = OpResult(ok=False, message="规则不存在")
                elif prev and prev.state == "current":
                    res = OpResult(ok=True, skipped=True, message="已是最新版本，无需更新")
                else:
                    res = RuleEngine.apply(
                        rule, progress=(lambda m, p=prefix: progress(p + m)) if progress else None,
                        auto=False,
                    )
                is_external = bool(rule is not None and (rule.installer_type or "").lower() == "external")
                if res.ok:
                    now = time.time()
                    if not res.skipped:
                        if is_external:
                            # 外部启动器：刚才只是打开了启动器（或官网），更新要在启动器里完成。
                            # 不能假装已更新——重新检测真实已装版本，用户在启动器里更完再检查才会变“已是最新”。
                            try:
                                self.rule_statuses[ident] = RuleEngine.check(
                                    rule, apps=registry.list_installed(refresh=True))
                            except Exception:
                                pass
                        else:
                            prev_st = prev or RuleStatus(rule_id=ident)
                            latest_v = res.latest or prev_st.latest
                            installed_v = res.installed or res.latest or prev_st.installed
                            self.rule_statuses[ident] = RuleStatus(
                                rule_id=ident, state="current",
                                latest=latest_v, installed=installed_v,
                                installed_name=prev_st.installed_name,
                                download_url=prev_st.download_url,
                                installed_source=prev_st.installed_source or ("portable" if (rule and rule.installer_type == "portable") else "registry"),
                                note=res.message, file_name=prev_st.file_name, file_size=prev_st.file_size,
                                platform=prev_st.platform, checked_at=now,
                            )
                    if is_external and not res.skipped:
                        state = "opened"
                    else:
                        state = "skipped" if res.skipped else "done"
                else:
                    state = "failed"
                self.set_row(key, state, res.message)
                kind_name = "rule-install" if (prev and prev.state == "not_installed") else "rule-update"
                self.add_history(kind_name, f"官网规则 · {name}", res.message, res.ok, res.output)
                if progress:
                    progress(prefix + f"「{name}」{res.message}")
                self._save_cache()
                self.changed.emit("rules")
                self.changed.emit("updates")
                results.append({"key": key, "name": name, "ok": res.ok, "skipped": res.skipped, "message": res.message})
        return results

    def update_items(self, keys: list[str], progress=None) -> dict:
        """Batch update/install selected items (winget upgrades and site rules)."""
        keys = [k for k in keys]
        results = self._update_keys(keys, progress)
        # refresh winget state quietly so the list reflects what changed
        if any(k.startswith("winget:") for k in keys):
            try:
                if progress:
                    progress("正在刷新 winget 更新列表…")
                self.upgrades = self._apply_hidden(self.winget.list_upgrades())
                self.checked_winget_at = time.time()
                self._save_cache()
                self.changed.emit("winget")
            except Exception as e:  # noqa: BLE001
                if progress:
                    progress(f"刷新 winget 列表失败：{e}")
        self.changed.emit("updates")
        return {"results": results}

    def auto_update_sync(self, progress=None) -> dict:
        """Apply auto-update settings after a scheduled check (runs in worker thread)."""
        keys: list[str] = []
        if self.settings.get("autoUpdateWinget", False):
            keys += [f"winget:{u.id}" for u in self.upgrades]
        if self.settings.get("autoUpdateRules", False):
            for r, _st in self.rule_updates():
                if r.auto_update and (r.installer_type or "").lower() != "external":
                    keys.append(f"rule:{r.id}")
        if not keys:
            return {"results": [], "keys": []}
        if progress:
            progress(f"自动更新已开启，开始处理 {len(keys)} 项…")
        results = self._update_keys(keys, progress)
        if any(k.startswith("winget:") for k in keys):
            try:
                self.upgrades = self._apply_hidden(self.winget.list_upgrades())
                self.checked_winget_at = time.time()
                self._save_cache()
                self.changed.emit("winget")
            except Exception:
                pass
        self.changed.emit("updates")
        ok_count = sum(1 for r in results if r["ok"] and not r["skipped"])
        fail_count = sum(1 for r in results if not r["ok"])
        summary = f"自动更新完成：成功 {ok_count} 项，失败 {fail_count} 项"
        self.add_history("auto-update", "自动更新", summary, ok=fail_count == 0)
        if progress:
            progress(summary)
        return {"results": results, "keys": keys, "summary": summary}

    def install_catalog(self, items: list[CatalogItem], progress=None) -> dict:
        """Batch-install packages chosen from winget search results."""
        results: list[dict] = []
        total = len(items)
        for idx, item in enumerate(items, 1):
            key = "catalog:" + item.id.lower()
            prefix = f"[{idx}/{total}] "
            self.set_row(key, "running", "正在安装…")
            if progress:
                progress(prefix + f"正在安装「{item.name}」（{item.id}）…")
            try:
                res = self.winget.install(
                    item.id, source=item.source, silent=bool(self.settings.get("silentWinget", True)),
                    progress=(lambda m, p=prefix: progress(p + m)) if progress else None,
                )
            except Exception as e:  # noqa: BLE001
                res = OpResult(ok=False, message=str(e))
            state = "done" if res.ok and not res.skipped else ("skipped" if res.ok else "failed")
            self.set_row(key, state, res.message)
            self.add_history("winget-install", f"安装 {item.name}", res.message + f"（{item.id}）", res.ok, res.output)
            if progress:
                progress(prefix + f"「{item.name}」{res.message}")
            results.append({"key": key, "name": item.name, "ok": res.ok, "skipped": res.skipped, "message": res.message})
        try:
            if progress:
                progress("正在刷新 winget 更新列表…")
            self.upgrades = self._apply_hidden(self.winget.list_upgrades())
            self.checked_winget_at = time.time()
            self._save_cache()
            self.changed.emit("winget")
        except Exception as e:  # noqa: BLE001
            if progress:
                progress(f"刷新 winget 列表失败：{e}")
        self.changed.emit("updates")
        return {"results": results}

    # ------------------------------------------------------------------ my catalog
    def catalog_add(self, entries: list[CatalogEntry]) -> int:
        added = self.catalog_store.add(entries)
        self.changed.emit("mycatalog")
        return added

    def catalog_remove(self, key: str) -> None:
        self.catalog_store.remove(key)
        self.changed.emit("mycatalog")

    def catalog_set(self, key: str, plan: str | None = None, note: str | None = None) -> None:
        self.catalog_store.update(key, plan=plan, note=note)
        self.changed.emit("mycatalog")

    def catalog_views(self) -> list[dict]:
        """Merge catalog entries with live rule statuses / winget upgrades / installed apps."""
        rules_by_id = {r.id: r for r in self.rules.rules}
        try:
            apps = registry.list_installed(refresh=True)
        except Exception:
            apps = []
        return catalog_mod.build_views(
            self.catalog_store.all(), rules_by_id, self.rule_statuses,
            self.upgrades, apps,
        )

    # ------------------------------------------------------------------ rules CRUD
    def save_rule(self, rule: Rule) -> None:
        if not rule.id:
            rule.id = self.rules.new_id(rule.name)
        self.rules.upsert(rule)
        prev = self.rule_statuses.get(rule.id)
        self.rule_statuses[rule.id] = RuleStatus(rule_id=rule.id, state="unknown",
                                                   latest=prev.latest if prev else "",
                                                   installed=prev.installed if prev else "",
                                                   installed_name=prev.installed_name if prev else "")
        self._save_cache()
        self.changed.emit("rules")
        self.changed.emit("updates")

    def delete_rule(self, rule_id: str) -> None:
        self.rules.remove(rule_id)
        self.rule_statuses.pop(rule_id, None)
        for k in list(self.row_state):
            if k == f"rule:{rule_id}":
                self.row_state.pop(k, None)
        self._save_cache()
        self.changed.emit("rules")
        self.changed.emit("updates")

    def reload_rules(self) -> None:
        self.rules.load()
        self._prune_rule_statuses()
        self._save_cache()
        self.changed.emit("rules")
        self.changed.emit("updates")

    # ------------------------------------------------------------------ catalog
    def search_catalog_sync(self, query: str) -> list[CatalogItem]:
        self.catalog_query = query
        items = self.winget.search(query)
        self.catalog = items
        self.catalog_error = ""
        # drop stale row states for results that disappeared? keep installed markers
        self.changed.emit("catalog")
        return items

    # ------------------------------------------------------------------ scheduled helper
    def should_auto_check(self) -> bool:
        if not self.settings.get("autoCheck", True):
            return False
        interval = float(self.settings.get("checkIntervalHours", 6) or 6) * 3600.0
        return (time.time() - self.last_check_at) >= interval

    def next_check_ts(self) -> float:
        interval = float(self.settings.get("checkIntervalHours", 6) or 6) * 3600.0
        if not self.last_check_at:
            return 0.0
        return self.last_check_at + interval
