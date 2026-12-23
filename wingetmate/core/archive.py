"""Archive helpers: zip via the standard library, 7z via the bundled 7zr.exe, rar via bsdtar."""
from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Callable

from wingetmate.core.paths import asset_path

_SEVENZ_MAGIC = b"7z\xbc\xaf\x27\x1c"
_RAR_MAGIC = b"Rar!\x1a\x07"


class ArchiveError(Exception):
    pass


def archive_kind(path: str | Path) -> str:
    """Return 'zip' | '7z' | 'rar' | '' for a local file."""
    p = Path(path)
    if not p.is_file():
        return ""
    try:
        with open(p, "rb") as fh:
            head = fh.read(8)
    except OSError:
        return ""
    if head.startswith(_SEVENZ_MAGIC):
        return "7z"
    if head.startswith(_RAR_MAGIC):
        return "rar"
    try:
        if zipfile.is_zipfile(p):
            return "zip"
    except OSError:
        pass
    return ""


def seven_zip_exe() -> str:
    """Locate a 7z extractor: bundled 7zr.exe first, then PATH / common install paths."""
    bundled = asset_path("wingetmate", "resources", "bin", "7zr.exe")
    if bundled.is_file():
        return str(bundled)
    for name in ("7zr.exe", "7z.exe", "7za.exe"):
        found = shutil.which(name)
        if found:
            return found
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            for rel in (("7-Zip", "7z.exe"), ("7-Zip", "7zr.exe")):
                cand = Path(base).joinpath(*rel)
                if cand.is_file():
                    return str(cand)
    return ""


def _full_seven_zip_exe() -> str:
    """Only the full 7-Zip build (7z.exe + 7z.dll) can unpack RAR; 7zr/7za cannot."""
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            cand = Path(base) / "7-Zip" / "7z.exe"
            if cand.is_file():
                return str(cand)
    found = shutil.which("7z.exe")
    return found or ""


def rar_extractor() -> list[str]:
    """Command prefix for unpacking RAR: Windows' own bsdtar (tar.exe) first, then full 7-Zip."""
    sysroot = os.environ.get("SystemRoot") or os.environ.get("WINDIR") or r"C:\Windows"
    bsdtar = Path(sysroot) / "System32" / "tar.exe"
    if bsdtar.is_file():
        return [str(bsdtar)]
    seven = _full_seven_zip_exe()
    if seven:
        return [seven]
    return []


def _decode_console(raw: bytes) -> str:
    for cs in ("utf-8", "gbk", "mbcs"):
        try:
            return raw.decode(cs)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def _run_tool(cmd: list[str], label: str, timeout: int = 1800) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=flags)
    except subprocess.TimeoutExpired as e:
        raise ArchiveError(f"解压 {label} 超时") from e
    except OSError as e:
        raise ArchiveError(f"无法启动 {label} 解压组件：{e}") from e
    if proc.returncode != 0:
        out = _decode_console((proc.stdout or b"") + (proc.stderr or b"")).strip()
        tail = " / ".join(line.strip() for line in out.splitlines()[-2:] if line.strip())
        raise ArchiveError(f"解压 {label} 失败（退出码 {proc.returncode}）" + (f"：{tail[:200]}" if tail else ""))


def extract_archive(archive: str | Path, dest_dir: str | Path,
                    progress: Callable[[str], None] | None = None) -> None:
    """Extract a zip / 7z / rar archive into dest_dir (existing content is kept/overwritten)."""
    archive = Path(archive)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    kind = archive_kind(archive)
    if kind == "zip":
        try:
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(dest_dir)
        except (OSError, zipfile.BadZipFile, RuntimeError) as e:
            # RuntimeError: encrypted entries without a password
            raise ArchiveError(f"解压 zip 失败：{e}") from e
        return
    if kind == "7z":
        exe = seven_zip_exe()
        if not exe:
            raise ArchiveError("缺少 7z 解压组件（7zr.exe），无法解压该压缩包")
        if progress:
            progress(f"正在用 7-Zip 解压 {archive.name}…")
        _run_tool([exe, "x", "-y", "-bd", f"-o{dest_dir}", str(archive)], "7z")
        return
    if kind == "rar":
        tool = rar_extractor()
        if not tool:
            raise ArchiveError("缺少 RAR 解压组件（系统自带的 tar.exe 或已安装的 7-Zip），无法解压该压缩包")
        if progress:
            progress(f"正在解压 RAR 压缩包 {archive.name}…")
        if Path(tool[0]).name.lower() == "tar.exe":
            _run_tool(tool + ["-xf", str(archive), "-C", str(dest_dir)], "rar")
        else:
            _run_tool(tool + ["x", "-y", "-bd", f"-o{dest_dir}", str(archive)], "rar")
        return
    raise ArchiveError("不支持的压缩包格式（仅支持 zip、7z 与 rar）")
