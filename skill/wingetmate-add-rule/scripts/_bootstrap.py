"""Shared helper: locate the WingetMate source tree and put it on sys.path."""
from __future__ import annotations

import os
import sys
from pathlib import Path

DEFAULT_CANDIDATES = [Path(__file__).resolve().parents[3]]  # repo root when the skill sits in <repo>/skill/wingetmate-add-rule/scripts/


def _has_wingetmate(p: Path) -> bool:
    try:
        return (p / "wingetmate" / "core" / "rules.py").is_file()
    except OSError:
        return False


def find_project(explicit: str | None = None) -> Path:
    cands: list[Path] = []
    if explicit:
        cands.append(Path(explicit))
    env = os.environ.get("WINGETMATE_PROJECT")
    if env:
        cands.append(Path(env))
    cands.append(Path.cwd())
    cands.extend(DEFAULT_CANDIDATES)
    home = Path.home()
    seen: set[str] = set()
    for c in cands:
        try:
            c = c.resolve()
        except OSError:
            continue
        if str(c) in seen:
            continue
        seen.add(str(c))
        if _has_wingetmate(c):
            return c
    raise SystemExit(
        "找不到 WingetMate 源码目录（需要包含 wingetmate/core/rules.py）。\n"
        "请用 --project <目录> 指定，或设置环境变量 WINGETMATE_PROJECT。"
    )


def setup(explicit: str | None = None) -> Path:
    root = find_project(explicit)
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root
