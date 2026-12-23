"""Thin, robust wrapper around the winget CLI."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from wingetmate.core.models import CatalogItem, OpResult, WingetUpgrade

CREATE_NO_WINDOW = 0x08000000
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_WS_RE = re.compile(r"\s{2,}")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+\-]{1,}$")
_ID_TOKEN_RE = re.compile(r"^(?=.*[A-Za-z].*[A-Za-z])[A-Za-z0-9][A-Za-z0-9._+\-]*\.[A-Za-z0-9._+\-]+$")
_SRC_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.\-]*$")
_BAD_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

BASE_FLAGS = ["--accept-source-agreements", "--disable-interactivity"]


class WingetError(Exception):
    pass


def clean_text(text: str) -> str:
    text = ANSI_RE.sub("", text or "")
    text = text.replace("\x08", "").replace("\r", "\n")
    text = _BAD_CHARS.sub("", text)
    return text


def _tail_line(text: str) -> str:
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in clean_text(text).splitlines()]
    lines = [ln for ln in lines if ln and not set(ln) <= set("-—=_ ")]
    for ln in reversed(lines):
        if len(ln) > 3:
            return ln[:180]
    return "未知错误"


def _pick(match: re.Match) -> str:
    if match.re.groups:
        for i in range(1, match.re.groups + 1):
            g = match.group(i)
            if g is not None:
                return g
    return match.group(0)


def _parse_search(output: str) -> list[CatalogItem]:
    items: list[CatalogItem] = []
    seen: set[str] = set()
    for raw in clean_text(output).splitlines():
        s = raw.strip()
        if not s or s.startswith("-"):
            continue
        tokens = s.split()
        # 单条结果时 winget 不打印“源”列，只有 名称 ID 版本 三列
        if len(tokens) < 3:
            continue
        pid_idx = -1
        for i in range(1, len(tokens) - 1):
            tok = tokens[i]
            if _ID_TOKEN_RE.match(tok) and not tok.endswith(":"):
                pid_idx = i
                break
        if pid_idx < 0:
            continue
        name = " ".join(tokens[:pid_idx]).strip()
        pid = tokens[pid_idx]
        version = tokens[pid_idx + 1].strip()
        match = " ".join(tokens[pid_idx + 2:]).strip()
        if not name or not re.search(r"\d", version):
            continue
        key = pid.lower()
        if key in seen:
            continue
        seen.add(key)
        items.append(CatalogItem(id=pid, name=name, version=version, match=match, source="winget"))
    return items


def _parse_upgrades(output: str) -> list[WingetUpgrade]:
    items: list[WingetUpgrade] = []
    seen: set[str] = set()
    for raw in clean_text(output).splitlines():
        s = raw.strip()
        if not s or s.startswith("-"):
            continue
        tokens = s.split()
        if len(tokens) < 5:
            continue
        source = tokens[-1].strip()
        available = tokens[-2].strip()
        installed = tokens[-3].strip()
        pid = tokens[-4].strip()
        name = " ".join(tokens[:-4]).strip()
        if not _ID_TOKEN_RE.match(pid) or "." not in pid:
            continue
        if not _SRC_RE.match(source):
            continue
        if not re.search(r"\d", available):
            continue
        key = f"{pid.lower()}|{source.lower()}"
        if key in seen:
            continue
        seen.add(key)
        items.append(WingetUpgrade(id=pid, name=name or pid, installed=installed,
                                   available=available, source=source))
    return items


class WingetClient:
    def __init__(self) -> None:
        self.exe = self._find_exe()

    @staticmethod
    def _find_exe() -> str:
        found = shutil.which("winget")
        if found:
            return found
        local = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            Path(local) / "Microsoft" / "WindowsApps" / "winget.exe",
            Path(r"C:\Windows\System32\winget.exe"),
        ]
        for c in candidates:
            if c.exists():
                return str(c)
        return "winget"

    def _cmd(self, *args: str) -> list[str]:
        return [self.exe, *args]

    def available(self) -> bool:
        try:
            return bool(self.version())
        except Exception:
            return False

    def version(self) -> str:
        rc, out = self._run(["--version"], timeout=20)
        return out.strip().splitlines()[0] if rc == 0 and out.strip() else ""

    def _run(self, args: list[str], timeout: int = 120) -> tuple[int, str]:
        try:
            proc = subprocess.run(
                self._cmd(*args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=timeout, creationflags=CREATE_NO_WINDOW,
            )
        except FileNotFoundError as e:
            raise WingetError("未找到 winget，请确认已安装“应用安装程序（App Installer）”") from e
        except subprocess.TimeoutExpired as e:
            raise WingetError(f"winget 执行超时（{timeout} 秒）") from e
        raw = proc.stdout or b""
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            text = raw.decode("gbk", "replace")
        return int(proc.returncode), clean_text(text)

    def search(self, query: str, source: str = "winget", timeout: int = 90) -> list[CatalogItem]:
        query = (query or "").strip()
        if not query:
            return []
        rc, out = self._run(
            ["search", "--query", query, "--source", source, *BASE_FLAGS], timeout=timeout
        )
        if rc != 0:
            raise WingetError(f"winget 搜索失败：{_tail_line(out)}")
        return _parse_search(out)

    def list_upgrades(self, include_unknown: bool = True, timeout: int = 240) -> list[WingetUpgrade]:
        args = ["upgrade"]
        if include_unknown:
            args.append("--include-unknown")
        args += BASE_FLAGS
        rc, out = self._run(args, timeout=timeout)
        if rc != 0:
            raise WingetError(f"winget 获取更新列表失败：{_tail_line(out)}")
        return _parse_upgrades(out)

    def _stream(self, args: list[str], progress: Callable[[str], None] | None,
                timeout: int) -> tuple[int, str]:
        try:
            proc = subprocess.Popen(
                self._cmd(*args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, creationflags=CREATE_NO_WINDOW,
            )
        except FileNotFoundError as e:
            raise WingetError("未找到 winget，请确认已安装“应用安装程序（App Installer）") from e
        lines: list[str] = []
        lock = threading.Lock()

        def reader():
            assert proc.stdout is not None
            try:
                for raw in iter(proc.stdout.readline, b""):
                    try:
                        chunk = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        chunk = raw.decode("gbk", "replace")
                    for part in re.split(r"[\r\n]+", ANSI_RE.sub("", chunk)):
                        part = part.replace("\x08", "").strip()
                        if not part or set(part) <= set("-—=_\\|/ "):
                            continue
                        with lock:
                            lines.append(part)
                        if progress:
                            try:
                                progress(part[:200])
                            except Exception:
                                pass
            except Exception:
                pass

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
            rc = -9
            with lock:
                lines.append(f"操作超时（{timeout // 60} 分钟），已终止 winget")
        t.join(timeout=3)
        with lock:
            return int(rc), "\n".join(lines)

    @staticmethod
    def _interpret(rc: int, out: str, verb: str) -> OpResult:
        low = clean_text(out).lower()
        if rc == 0:
            return OpResult(ok=True, rc=rc, message="完成", output=out)
        skipped_markers = (
            "no applicable update found", "no applicable installer", "already installed",
            "is the latest version", "已是最新版本", "没有可用的更新", "已安装的程序包是最新的",
            "找不到可用的升级", "找不到适用的更新", "升级不可用",
        )
        # 0x8A15002B = APPINSTALLER_CLI_ERROR_UPDATE_NOT_APPLICABLE
        if rc in (-1978335189, 0x8A15002B) or any(k in low for k in skipped_markers):
            return OpResult(ok=True, rc=rc, skipped=True, message="已是最新版本", output=out)
        return OpResult(ok=False, rc=rc, message=f"winget 返回错误（{rc}）：{_tail_line(out)}", output=out)

    def install(self, item_id: str, source: str | None = None, silent: bool = True,
                progress: Callable[[str], None] | None = None, timeout: int = 1800) -> OpResult:
        args = ["install", "--id", item_id, "--exact"]
        if source:
            args += ["--source", source]
        if silent:
            args.append("--silent")
        args += ["--accept-package-agreements", *BASE_FLAGS]
        rc, out = self._stream(args, progress, timeout)
        return self._interpret(rc, out, "install")

    def upgrade(self, item_id: str, source: str | None = None, silent: bool = True,
                progress: Callable[[str], None] | None = None, timeout: int = 1800) -> OpResult:
        args = ["upgrade", "--id", item_id, "--exact"]
        if source:
            args += ["--source", source]
        if silent:
            args.append("--silent")
        args += ["--accept-package-agreements", *BASE_FLAGS]
        rc, out = self._stream(args, progress, timeout)
        return self._interpret(rc, out, "upgrade")
