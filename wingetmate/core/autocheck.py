"""Headless auto-check entry point (used by the Windows scheduled task)."""
from __future__ import annotations

import time

from wingetmate.core.paths import logs_dir


def run_auto_check(auto_install: bool = False, quiet: bool = False) -> int:
    lines: list[str] = []
    logfile = logs_dir() / "auto.log"

    def log(msg: str) -> None:
        line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
        lines.append(line)
        if not quiet:
            try:
                print(line, flush=True)
            except Exception:
                pass

    def flush() -> None:
        try:
            with open(logfile, "a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        except Exception:
            pass

    try:
        log("开始后台检查")
        from wingetmate.ui.state import AppState

        state = AppState()
        progress = (lambda m: None) if quiet else log
        state.check_all(progress=progress)
        ups = len(state.upgrades)
        rules_n = len(state.rule_updates())
        log(f"发现 {ups} 个 winget 更新、{rules_n} 条官网规则更新")
        if auto_install:
            auto = state.auto_update_sync(progress=progress)
            if auto.get("keys"):
                log(auto.get("summary", "自动更新结束"))
            else:
                log("自动更新未开启或没有可自动处理的项目")
        log("后台检查结束")
        flush()
        return 0
    except Exception as e:  # noqa: BLE001
        log(f"后台检查异常：{e}")
        flush()
        return 1
