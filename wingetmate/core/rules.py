"""Official-website rules: storage, version checking, download and silent update."""
from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
import uuid
import webbrowser
from pathlib import Path
from typing import Callable

from wingetmate.core import archive, net, netdisk, registry
from wingetmate.core.models import InstalledApp, OpResult, Rule, RuleStatus
from wingetmate.core.paths import expand_path_vars, rule_cache_dir, rule_download_dir, rules_file
from wingetmate.core.security import run_installer, sha256_file, verify_authenticode
from wingetmate.core.seed import DEFAULT_RULES
from wingetmate.core.versions import compare_versions

Progress = Callable[[str], None] | None
_PORTABLE_MARKER = ".wingetmate-portable.json"


class RuleError(Exception):
    pass


# --------------------------------------------------------------------- storage

class RuleStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.rules: list[Rule] = []
        self.load()

    def load(self) -> None:
        path = rules_file()
        rules: list[Rule] = []
        if path.exists():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                items = raw.get("rules", []) if isinstance(raw, dict) else raw
                if isinstance(items, list):
                    rules = [Rule.from_dict(x) for x in items if isinstance(x, dict)]
            except Exception:
                rules = []
        if not rules and not path.exists():
            rules = [Rule.from_dict(x) for x in DEFAULT_RULES]
            self.rules = rules
            self.save()
            return
        self.rules = rules

    def save(self) -> None:
        with self._lock:
            data = [r.to_dict() for r in self.rules]
            tmp = rules_file().with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(rules_file())

    def get(self, rule_id: str) -> Rule | None:
        for r in self.rules:
            if r.id == rule_id:
                return r
        return None

    def upsert(self, rule: Rule) -> None:
        with self._lock:
            if not rule.id:
                rule.id = self.new_id(rule.name)
            for i, r in enumerate(self.rules):
                if r.id == rule.id:
                    self.rules[i] = rule
                    break
            else:
                self.rules.append(rule)
            self.save()

    def remove(self, rule_id: str) -> None:
        with self._lock:
            self.rules = [r for r in self.rules if r.id != rule_id]
            self.save()
            shutil.rmtree(rule_cache_dir(rule_id), ignore_errors=True)

    def move(self, rule_id: str, delta: int) -> None:
        with self._lock:
            idx = next((i for i, r in enumerate(self.rules) if r.id == rule_id), -1)
            if idx < 0:
                return
            j = max(0, min(len(self.rules) - 1, idx + delta))
            if j != idx:
                self.rules[idx], self.rules[j] = self.rules[j], self.rules[idx]
                self.save()

    def new_id(self, name: str) -> str:
        existing = {r.id.lower() for r in self.rules}
        base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
        if not base or not re.search(r"[a-z]", base):
            base = "rule-" + uuid.uuid4().hex[:6]
        base = base[:32].strip("-") or "rule"
        cand, n = base, 2
        while cand.lower() in existing:
            cand = f"{base}-{n}"
            n += 1
        return cand

    def import_json(self, text: str) -> int:
        raw = json.loads(text)
        items = raw.get("rules", []) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise ValueError("规则文件格式不正确：需要 JSON 数组或包含 rules 数组的对象")
        added = 0
        existing = {r.id.lower() for r in self.rules}
        for x in items:
            if not isinstance(x, dict):
                continue
            rule = Rule.from_dict(x)
            if not rule.name:
                continue
            if not rule.id or rule.id.lower() in existing:
                rule.id = self.new_id(rule.name)
            existing.add(rule.id.lower())
            self.rules.append(rule)
            added += 1
        if added:
            self.save()
        return added

    def export_json(self) -> str:
        return json.dumps([r.to_dict() for r in self.rules], ensure_ascii=False, indent=2)


# --------------------------------------------------------------------- helpers

def _pick(match: re.Match) -> str:
    if match.re.groups:
        for i in range(1, match.re.groups + 1):
            g = match.group(i)
            if g is not None:
                return g
    return match.group(0)


def _compile(pattern: str, label: str) -> re.Pattern:
    try:
        return re.compile(pattern, re.I | re.S)
    except re.error as e:
        raise RuleError(f"{label}不是合法的正则表达式：{e}") from e


_NETDISK_VALUES = ("lanzou", "pan123", "ilanzou")


def rule_netdisk_platform(rule: Rule) -> str:
    """Return the netdisk platform for a rule ('' when it is a normal web rule)."""
    explicit = (rule.netdisk or "").strip().lower()
    if explicit in _NETDISK_VALUES:
        return explicit
    return netdisk.platform_of(rule.monitor_url)


def validate_rule(rule: Rule) -> list[str]:
    errors: list[str] = []
    if not (rule.name or "").strip():
        errors.append("请填写软件名称")
    home = (rule.homepage or "").strip()
    mon = rule.monitor_url
    if not (home or mon):
        errors.append("请填写官网地址（或监控页面 / 网盘分享链接）")
    elif not re.match(r"^https?://", mon, re.I):
        errors.append("监控页面 URL 需要以 http:// 或 https:// 开头")
    plat = rule_netdisk_platform(rule)
    itype = (rule.installer_type or "exe").lower()
    if plat == "ilanzou":
        errors.append("蓝奏云优享版（ilanzou）需要登录，暂不支持；请改用蓝奏云普通分享或 123 云盘")
    elif plat:
        if plat not in netdisk.supported_platforms():
            errors.append("不支持的网盘平台")
        elif netdisk.platform_of(mon) not in netdisk.supported_platforms():
            errors.append("监控页面 URL 不是受支持的网盘分享链接（目前支持蓝奏云、123 云盘）")
        pwd = (rule.netdisk_pwd or "").strip()
        if re.search(r"\s", pwd):
            errors.append("提取码不能包含空格")
    else:
        if itype != "external" and not (rule.download_url or "").strip() and not (rule.download_regex or "").strip():
            errors.append("请填写“下载链接正则”或“固定下载地址”之一")
    if (not (rule.detect_name_regex or "").strip() and not (rule.detect_file or "").strip()
            and not ((rule.installer_type or "exe").lower() == "portable" and (rule.install_dir or "").strip())):
        errors.append("请填写“已装显示名正则”或“文件版本检测路径”之一（绿色压缩包规则可留空，按解压目录里的标记文件检测）")
    if (rule.version_regex or "").strip():
        try:
            re.compile(rule.version_regex, re.I | re.S)
        except re.error as e:
            errors.append(f"版本号正则不合法：{e}")
    if (rule.download_regex or "").strip():
        try:
            re.compile(rule.download_regex, re.I | re.S)
        except re.error as e:
            errors.append(f"下载链接正则不合法：{e}")
    if (rule.detect_name_regex or "").strip():
        try:
            re.compile(rule.detect_name_regex, re.I)
        except re.error as e:
            errors.append(f"显示名正则不合法：{e}")
    if (rule.netdisk_file or "").strip():
        try:
            re.compile(rule.netdisk_file, re.I)
        except re.error as e:
            errors.append(f"网盘文件名正则不合法：{e}")
    if not plat and "{version}" in (rule.download_url or "") and not (rule.version_regex or "").strip():
        errors.append("固定下载地址里用了 {version}，就必须填写“版本号正则”")
    if itype not in ("exe", "msi", "portable", "external"):
        errors.append("安装包类型只能是 exe、msi、portable（绿色压缩包）或 external（外部启动器管理）")
    if itype == "portable" and not (rule.install_dir or "").strip():
        errors.append("“绿色压缩包”类型必须填写“解压目录”")
    if itype == "external":
        if plat:
            errors.append("“外部启动器管理”类型只跟踪版本，不使用网盘分享")
        if not (rule.version_regex or "").strip():
            errors.append("“外部启动器管理”类型必须填写“版本号正则”（它只跟踪版本，不下载安装包）")
        if rule.auto_update:
            errors.append("“外部启动器管理”类型不参与自动更新，请关闭“纳入定时自动更新”")
    return errors


def _installer_filename(rule: Rule, url: str) -> str:
    """Local file name for a downloaded installer; add the right extension when the URL has none."""
    itype = (rule.installer_type or "exe").lower()
    ext = "." + itype
    name = net.filename_from_url(url, f"{rule.id or 'setup'}{ext}")
    if itype == "portable":
        # green packages can be zip / 7z / rar (or a bare exe); keep the real suffix so the
        # cached file looks sane, fall back to a neutral extension when the URL has none
        if not name.lower().endswith((".exe", ".msi", ".zip", ".7z", ".rar")):
            name = f"{rule.id or 'setup'}.archive"
        return name
    if not name.lower().endswith((".exe", ".msi")):
        name = f"{rule.id or 'setup'}{ext}"
    return name


def _sanitize_filename(name: str, fallback: str) -> str:
    name = os.path.basename((name or "").strip().replace("\\", "/"))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .")
    return name[:180] or fallback


def _netdisk_filename(rule: Rule, file_name: str) -> str:
    ext = "." + (rule.installer_type or "exe").lower() if (rule.installer_type or "exe") in ("exe", "msi") else ""
    name = _sanitize_filename(file_name, f"{rule.id or 'setup'}{ext}")
    if (rule.installer_type or "exe") in ("exe", "msi") and not name.lower().endswith((".exe", ".msi", ".zip", ".7z", ".rar")):
        name = f"{rule.id or 'setup'}{ext}"
    return name


def _pick_exe(root: Path, portable: bool = False) -> Path | None:
    """Find the main executable inside an extracted archive.

    portable=True prefers the shallowest exe (green apps ship their launcher at the top),
    otherwise the largest exe is used (installers inside zip archives, e.g. Huawei MemoSpace).
    """
    exes = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() == ".exe"]
    if not exes:
        return None
    if portable:
        return min(exes, key=lambda p: (len(p.relative_to(root).parts), -p.stat().st_size))
    return max(exes, key=lambda p: p.stat().st_size)


def _version_from_file(path: Path, rule: Rule, progress: Progress = None) -> str:
    """Read a version resource from an installer, or from the main exe inside a zip/7z."""
    kind = archive.archive_kind(path)
    if kind:
        tmp = path.parent / (path.stem + "_inspect")
        try:
            shutil.rmtree(tmp, ignore_errors=True)
            archive.extract_archive(path, tmp, progress=progress)
            exe = _pick_exe(tmp, portable=(rule.installer_type == "portable"))
            return (registry.get_file_version(str(exe)) or "") if exe else ""
        except archive.ArchiveError:
            return ""
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return registry.get_file_version(str(path)) or ""


# --------------------------------------------------------------------- netdisk state

def _netdisk_state_path(rule_id: str) -> Path:
    return rule_cache_dir(rule_id or "_draft") / "netdisk_state.json"


def _load_netdisk_state(rule_id: str) -> dict:
    try:
        p = _netdisk_state_path(rule_id)
        if p.is_file():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {}


def _save_netdisk_state(rule_id: str, data: dict) -> None:
    try:
        p = _netdisk_state_path(rule_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _clear_netdisk_cache_state(rule_id: str) -> None:
    st = _load_netdisk_state(rule_id)
    if st:
        st["cached_file"] = ""
        st["cached_fp"] = ""
        _save_netdisk_state(rule_id, st)


# --------------------------------------------------------------------- resolution

def _resolve(rule: Rule, apps: list[InstalledApp] | None, progress: Progress) -> dict:
    """Fetch the monitor page (or netdisk share), extract latest version + download URL, detect installed."""
    errors = validate_rule(rule)
    if errors:
        raise RuleError("；".join(errors))
    plat = rule_netdisk_platform(rule)
    if plat in netdisk.supported_platforms():
        return _resolve_netdisk(rule, plat, apps, progress)
    monitor = rule.monitor_url
    final_url, html, latest, download_url = "", "", "", ""
    downloaded_path = ""
    is_external = (rule.installer_type or "exe").lower() == "external"

    if (rule.version_regex or "").strip() or not (rule.download_url or "").strip():
        if progress:
            progress(f"正在读取 {rule.name} 的官网页面…" if not is_external
                     else f"正在读取 {rule.name} 的版本信息…")
        final_url, html = net.fetch_text(monitor)
    else:
        final_url = monitor

    if (rule.version_regex or "").strip():
        m = _compile(rule.version_regex.strip(), "版本号正则").search(html)
        if not m:
            raise RuleError("版本号正则没有在页面中匹配到内容。请检查页面是否改版，或调整正则")
        latest = _pick(m).strip()
        if not re.search(r"\d", latest):
            raise RuleError(f"版本号正则匹配到的内容不像版本号：{latest[:40]}")
        latest = re.sub(r"\s+", "", latest)

    # download URL
    if is_external:
        # 外部启动器管理（如米哈游启动器）：只跟踪版本，不解析/不下载安装包；
        # 更新时打开 launcherPath（找不到则打开官网），真正的下载在厂商启动器里完成。
        download_url = (rule.homepage or monitor).strip()
    elif (rule.download_url or "").strip():
        raw_url = rule.download_url.strip().replace("{version}", latest)
        download_url = urllib.parse.urljoin(final_url or monitor, raw_url)
    else:
        m = _compile(rule.download_regex.strip(), "下载链接正则").search(html)
        if not m:
            raise RuleError("下载链接正则没有在页面中匹配到内容。请确认页面里有安装包直链")
        raw_url = html_lib.unescape(_pick(m)).strip().strip("\"'").replace("\\/", "/")
        download_url = urllib.parse.urljoin(final_url or monitor, raw_url)
    if not is_external and not re.match(r"^https?://", download_url, re.I):
        raise RuleError(f"解析出的下载地址无效：{download_url[:120]}")

    # version from installer when no version regex
    if not latest and not is_external:
        if progress:
            progress(f"规则未填版本号正则，改为下载 {rule.name} 安装包读取文件版本…")
        filename = _installer_filename(rule, download_url)
        dest = rule_download_dir(rule.id or "_draft") / filename
        _download(url := download_url, dest, progress, f"「{rule.name}」安装包")
        latest = _version_from_file(dest, rule, progress) or ""
        if not latest:
            raise RuleError("未能从安装包读取版本号。请填写“版本号正则”，或确认下载的是有效的 exe/msi 文件")
        downloaded_path = str(dest)

    installed_version, installed_name, installed_source = registry.detect_installed(rule, apps)
    status = RuleStatus(
        rule_id=rule.id or "", latest=latest, installed=installed_version or "",
        installed_name=installed_name or "", download_url=download_url,
        installed_source=installed_source or "", checked_at=time.time(),
    )
    if not installed_name:
        status.state = "not_installed"
        status.note = "尚未在本机检测到已安装版本"
    elif not installed_version:
        status.state = "installed_unknown"
        status.note = "已检测到已安装，但读不到版本号；请检查“已装显示名正则”或改用文件版本检测"
    elif compare_versions(latest, installed_version) > 0:
        status.state = "update"
        status.note = f"官网最新 {latest}，本机已装 {installed_version}"
    else:
        status.state = "current"
        status.note = (
            f"已装版本比官网页面版本还新（{installed_version} > {latest}）"
            if compare_versions(installed_version, latest) > 0
            else f"已是最新版本 {installed_version}"
        )
    if is_external:
        status.note += "；更新时打开外部启动器（或官网）"
    return {
        "status": status, "latest": latest, "download_url": download_url,
        "downloaded_path": downloaded_path, "final_url": final_url,
    }


def _resolve_netdisk(rule: Rule, plat: str, apps: list[InstalledApp] | None, progress: Progress) -> dict:
    label = netdisk.platform_label(plat)
    try:
        if progress:
            progress(f"正在读取{label}分享里的文件列表…")
        listing = netdisk.list_share(rule.monitor_url, rule.netdisk_pwd, plat)
        file = netdisk.pick_file(listing, rule.netdisk_file)
    except netdisk.NetdiskError as e:
        raise RuleError(str(e)) from e
    fp = netdisk.file_fingerprint(plat, file)
    state = _load_netdisk_state(rule.id or "_draft")
    latest = ""
    downloaded_path = ""
    if (rule.version_regex or "").strip():
        m = _compile(rule.version_regex.strip(), "版本号正则").search(file.name)
        if not m:
            raise RuleError(
                f"版本号正则没有在网盘文件名中匹配到内容（文件名：{file.name}）。"
                "网盘规则的版本号正则匹配的是分享里的文件名"
            )
        latest = _pick(m).strip()
        if not re.search(r"\d", latest):
            raise RuleError(f"版本号正则匹配到的内容不像版本号：{latest[:40]}")
        latest = re.sub(r"\s+", "", latest)
    elif state.get("fingerprint") == fp and state.get("latest"):
        latest = str(state["latest"])
        if progress:
            progress(f"网盘文件未变化，沿用上次读取的版本号 {latest}（不重复下载）")
    else:
        size_txt = f"（约 {file.size / 1048576:.0f} MB）" if file.size else ""
        if progress:
            progress(f"首次检查需要下载网盘文件{size_txt}读取版本号，不会安装…")
        try:
            direct = netdisk.resolve_download(listing.share_url, rule.netdisk_pwd, file, plat)
        except netdisk.NetdiskError as e:
            raise RuleError(str(e)) from e
        filename = _netdisk_filename(rule, file.name)
        dest = rule_download_dir(rule.id or "_draft") / filename
        try:
            _download(direct.url, dest, progress, f"「{file.name}」", headers=direct.headers)
        except net.NetError as e:
            raise RuleError(str(e)) from e
        latest = _version_from_file(dest, rule, progress)
        if not latest:
            raise RuleError(
                "网盘文件里读不到版本号。请填写“版本号正则”，直接从文件名取版本"
                r"（例如 GRLPackage_([\d.]+)_mefcl\.exe）"
            )
        downloaded_path = str(dest)
        state.update({
            "fingerprint": fp, "latest": latest, "file": file.name, "platform": plat,
            "cached_file": dest.name, "cached_fp": fp,
        })
        _save_netdisk_state(rule.id or "_draft", state)

    installed_version, installed_name, installed_source = registry.detect_installed(rule, apps)
    status = RuleStatus(
        rule_id=rule.id or "", latest=latest, installed=installed_version or "",
        installed_name=installed_name or "", download_url=listing.share_url,
        installed_source=installed_source or "", checked_at=time.time(),
        file_name=file.display_path, file_size=file.size, platform=plat,
    )
    if not installed_name:
        status.state = "not_installed"
        status.note = "尚未在本机检测到已安装版本"
    elif not installed_version:
        status.state = "installed_unknown"
        status.note = "已检测到已安装，但读不到版本号；请检查“已装显示名正则”或改用文件版本检测"
    elif compare_versions(latest, installed_version) > 0:
        status.state = "update"
        status.note = f"官网最新 {latest}，本机已装 {installed_version}"
    else:
        status.state = "current"
        status.note = (
            f"已装版本比官网页面版本还新（{installed_version} > {latest}）"
            if compare_versions(installed_version, latest) > 0
            else f"已是最新版本 {installed_version}"
        )
    if plat == "pan123" and not netdisk.pan123_token() and status.state in ("update", "not_installed"):
        status.note += "；下载前需要登录 123 云盘（设置 → 网盘账号）"
    return {
        "status": status, "latest": latest, "download_url": listing.share_url,
        "downloaded_path": downloaded_path, "final_url": listing.share_url,
    }


def _download(url: str, dest: Path, progress: Progress, label: str,
              headers: dict[str, str] | None = None) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    # keep only the newest installer-like file for a rule (preserve json state files)
    try:
        for old in dest.parent.iterdir():
            if (old.is_file() and old.name != dest.name
                    and old.name.lower().endswith((".exe", ".msi", ".zip", ".7z", ".rar", ".archive", ".part"))):
                old.unlink()
    except OSError:
        pass
    net.download_file(url, dest, progress=progress, label=label, headers=headers)


# --------------------------------------------------------------------- portable helpers

def _is_managed_dir(path: Path) -> bool:
    return (path / _PORTABLE_MARKER).is_file()


def _validate_install_dir(install_dir: Path) -> str:
    s = str(install_dir)
    if len(install_dir.parts) <= 1:
        return "解压目录不能是磁盘根目录，请使用专门的子文件夹"
    banned = set()
    for var in ("WINDIR", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData",
                "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PUBLIC"):
        v = os.environ.get(var)
        if v:
            banned.add(os.path.normcase(os.path.normpath(v)))
    for sub in ("Desktop", "Documents", "Downloads"):
        home = os.environ.get("USERPROFILE")
        if home:
            banned.add(os.path.normcase(os.path.normpath(os.path.join(home, sub))))
    if os.path.normcase(os.path.normpath(s)) in banned:
        return "解压目录不能是系统目录或用户主目录本身，请在其下新建一个专用子文件夹"
    if install_dir.exists() and not install_dir.is_dir():
        return f"解压目录路径已存在但不是文件夹：{install_dir}"
    return ""


_DOC_LIKE_SUFFIXES = {".url", ".lnk", ".txt", ".md", ".jpg", ".jpeg", ".png", ".gif", ".bmp",
                      ".ico", ".webp", ".htm", ".html", ".pdf", ".rtf"}


def _portable_content_root(staging: Path, main_exe: Path) -> Path:
    """Pick the folder whose *contents* get installed for a green package.

    Many green archives wrap the app in one top-level folder, often named with the version
    (``windows11轻松设置_1.14(20261205)/``) and sometimes surrounded by ad shortcuts / readme
    files.  Copying that folder as-is would make the installed exe path change with every
    release, so the wrapper folder's contents are installed directly instead.  Only stripped
    when the main exe lives inside it and everything else at the top level is a plain document
    or shortcut; a real ``bin/`` layout (exe in a sub-folder with siblings next to it) is kept.
    """
    rel = main_exe.relative_to(staging)
    if len(rel.parts) < 2:
        return staging
    top = staging / rel.parts[0]
    if not top.is_dir():
        return staging
    for entry in staging.iterdir():
        if entry == top:
            continue
        if not entry.is_file() or entry.suffix.lower() not in _DOC_LIKE_SUFFIXES:
            return staging
    return top


def _apply_portable(rule: Rule, archive_path: Path, latest: str, note, progress: Progress) -> OpResult:
    kind = archive.archive_kind(archive_path)
    if not kind:
        return _apply_portable_single_exe(rule, archive_path, latest, note, progress)
    staging = archive_path.parent / f"{archive_path.stem}_extracted"
    note(f"下载的是 {kind} 压缩包，正在解压…")
    try:
        shutil.rmtree(staging, ignore_errors=True)
        archive.extract_archive(archive_path, staging, progress=progress)
    except archive.ArchiveError as e:
        return OpResult(ok=False, message=str(e))
    main_exe = _pick_exe(staging, portable=True)
    if main_exe is None:
        return OpResult(ok=False, message="压缩包里没有找到 .exe 主程序")
    src_root = _portable_content_root(staging, main_exe)
    rel = main_exe.relative_to(src_root)
    if src_root != staging:
        note(f"压缩包外层文件夹「{src_root.name}」已展开，直接安装其中的文件")
    note(f"压缩包内的主程序：{rel.as_posix()}（{main_exe.stat().st_size / 1048576:.1f} MB）")
    if rule.require_signature:
        ok_sig, sig_detail = verify_authenticode(main_exe)
        if not ok_sig:
            return OpResult(ok=False, message=f"数字签名校验未通过：{sig_detail}。已中止解压")
        note("数字签名校验通过")
    raw_dir = expand_path_vars((rule.install_dir or "").strip().strip('"'))
    if not raw_dir or not os.path.isabs(raw_dir):
        return OpResult(ok=False, message="“解压目录”需要填写完整的绝对路径（可用 {portableDir} 表示便携版根目录，或 %LOCALAPPDATA% 等环境变量）")
    install_dir = Path(os.path.normpath(raw_dir))
    err = _validate_install_dir(install_dir)
    if err:
        return OpResult(ok=False, message=err)
    if install_dir.exists() and any(install_dir.iterdir()):
        if not _is_managed_dir(install_dir):
            return OpResult(ok=False, message=f"解压目录已存在且不是 WingetMate 管理的目录，为了安全已中止：{install_dir}")
        shutil.rmtree(install_dir, ignore_errors=True)
    install_dir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copytree(src_root, install_dir, dirs_exist_ok=True)
    except OSError as e:
        return OpResult(ok=False, message=f"复制文件到解压目录失败：{e}")
    target_exe = install_dir / rel
    try:
        (install_dir / _PORTABLE_MARKER).write_text(json.dumps({
            "ruleId": rule.id or "", "name": rule.name, "version": latest,
            "mainExe": rel.as_posix(), "installedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    shutil.rmtree(staging, ignore_errors=True)
    new_ver = registry.get_file_version(str(target_exe)) or latest
    note(f"已解压到 {install_dir}，主程序：{rel.as_posix()}")
    return OpResult(
        ok=True, message=f"已解压绿色版到 {install_dir}（主程序：{rel.as_posix()}）",
        latest=latest, installed=new_ver,
    )


def _apply_portable_single_exe(rule: Rule, exe_path: Path, latest: str, note, progress: Progress) -> OpResult:
    """portable rule whose download is a single standalone .exe (Tauri/Electron apps).

    No archive involved: verify, then place the exe into install_dir. Previous
    versioned exe files are replaced (their names usually carry the version);
    unrelated files the user kept in the managed directory are left alone.
    """
    try:
        with open(exe_path, "rb") as fh:
            head = fh.read(2)
    except OSError as e:
        return OpResult(ok=False, message=f"读取下载文件失败：{e}")
    if exe_path.suffix.lower() != ".exe" or head != b"MZ":
        return OpResult(ok=False,
                        message="“绿色压缩包”规则需要下载到 zip、7z 或 rar 压缩包，或单个 .exe 绿色程序；当前下载到的文件两者都不是")
    note(f"下载的是单文件绿色程序（{exe_path.stat().st_size / 1048576:.1f} MB），无需解压")
    if rule.require_signature:
        ok_sig, sig_detail = verify_authenticode(exe_path)
        if not ok_sig:
            return OpResult(ok=False, message=f"数字签名校验未通过：{sig_detail}。已中止安装")
        note("数字签名校验通过")
    raw_dir = expand_path_vars((rule.install_dir or "").strip().strip('"'))
    if not raw_dir or not os.path.isabs(raw_dir):
        return OpResult(ok=False, message="“解压目录”需要填写完整的绝对路径（可用 {portableDir} 表示便携版根目录，或 %LOCALAPPDATA% 等环境变量）")
    install_dir = Path(os.path.normpath(raw_dir))
    err = _validate_install_dir(install_dir)
    if err:
        return OpResult(ok=False, message=err)
    if install_dir.exists() and any(install_dir.iterdir()) and not _is_managed_dir(install_dir):
        return OpResult(ok=False, message=f"解压目录已存在且不是 WingetMate 管理的目录，为了安全已中止：{install_dir}")
    install_dir.mkdir(parents=True, exist_ok=True)
    try:
        for old in install_dir.iterdir():
            if old.is_file() and old.name != exe_path.name and old.suffix.lower() == ".exe":
                old.unlink()  # previous versioned exe (e.g. App_0.1.5.exe)
    except OSError:
        pass
    target_exe = install_dir / exe_path.name
    try:
        shutil.copyfile(exe_path, target_exe)
    except OSError as e:
        return OpResult(ok=False, message=f"复制文件到解压目录失败：{e}")
    try:
        (install_dir / _PORTABLE_MARKER).write_text(json.dumps({
            "ruleId": rule.id or "", "name": rule.name, "version": latest,
            "mainExe": exe_path.name, "installedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    new_ver = registry.get_file_version(str(target_exe)) or latest
    note(f"已放置绿色单文件到 {install_dir}，主程序：{exe_path.name}")
    return OpResult(
        ok=True, message=f"已安装绿色单文件到 {install_dir}（主程序：{exe_path.name}）",
        latest=latest, installed=new_ver,
    )


# --------------------------------------------------------------------- engine

# --------------------------------------------------------------------- external launcher rules

def _external_launcher(rule: Rule) -> Path | None:
    """Resolve the configured vendor launcher exe (None when not set or missing)."""
    raw = (rule.launcher_path or "").strip()
    if not raw:
        return None
    try:
        path = Path(os.path.expandvars(raw)).expanduser()
    except (OSError, ValueError):
        return None
    return path if path.is_file() else None


def _launch_external(path: Path) -> None:
    """Open the vendor launcher so the user can update the game inside it."""
    os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606


def _open_external_url(url: str) -> None:
    webbrowser.open(url)


def _apply_external(rule: Rule, st: RuleStatus, latest: str, note: Callable[[str], None],
                    auto: bool = False) -> OpResult:
    """Install/update action for launcher-managed software: open the launcher or the official site."""
    if auto:
        return OpResult(ok=True, skipped=True, message="由外部启动器管理，不参与自动更新",
                        latest=latest, installed=st.installed)
    target = _external_launcher(rule)
    verb = "安装" if st.state == "not_installed" else "更新"
    if target is not None:
        try:
            _launch_external(target)
        except Exception as e:  # noqa: BLE001
            return OpResult(ok=False, message=f"打开启动器失败：{e}", latest=latest, installed=st.installed)
        msg = (f"已打开启动器「{target.name}」：请在启动器里完成「{rule.name}」的{verb}，"
               "完成后回到 WingetMate 点「检查全部」")
        note(msg)
        return OpResult(ok=True, message=msg, latest=latest, installed=st.installed)
    url = (rule.homepage or "").strip()
    if re.match(r"^https?://", url, re.I):
        try:
            _open_external_url(url)
        except Exception as e:  # noqa: BLE001
            return OpResult(ok=False, message=f"打开官网失败：{e}", latest=latest, installed=st.installed)
        msg = (f"没有找到启动器（{rule.launcher_path or '未配置路径'}），已用浏览器打开官网："
               f"请从官网安装「{rule.name}」，完成后回到 WingetMate 点「检查全部」")
        note(msg)
        return OpResult(ok=True, message=msg, latest=latest, installed=st.installed)
    return OpResult(ok=False, message="没有找到启动器，也没有可打开的官网地址", latest=latest, installed=st.installed)


class RuleEngine:
    @staticmethod
    def check(rule: Rule, apps: list[InstalledApp] | None = None, progress: Progress = None) -> RuleStatus:
        try:
            resolved = _resolve(rule, apps, progress)
            return resolved["status"]
        except (RuleError, net.NetError, netdisk.NetdiskError, archive.ArchiveError) as e:
            return RuleStatus(rule_id=rule.id or "", state="error", error=str(e), checked_at=time.time())
        except Exception as e:  # noqa: BLE001
            return RuleStatus(rule_id=rule.id or "", state="error", error=f"检查失败：{e}", checked_at=time.time())

    @staticmethod
    def apply(rule: Rule, progress: Progress = None, auto: bool = False,
              apps: list[InstalledApp] | None = None) -> OpResult:
        steps: list[str] = []

        def note(msg: str) -> None:
            steps.append(msg)
            if progress:
                progress(msg)

        try:
            resolved = _resolve(rule, apps, progress)
        except (RuleError, net.NetError, netdisk.NetdiskError, archive.ArchiveError) as e:
            return OpResult(ok=False, message=str(e))

        st: RuleStatus = resolved["status"]
        latest = resolved["latest"]
        url = resolved["download_url"]
        plat = rule_netdisk_platform(rule)
        is_netdisk = plat in netdisk.supported_platforms()

        if st.state == "current":
            return OpResult(ok=True, skipped=True, message=f"已是最新版本（{st.installed}），无需更新",
                            latest=latest, installed=st.installed)
        if st.state == "installed_unknown":
            return OpResult(ok=False, message="已安装但读不到版本号，无法判断是否需要更新；请先修正检测规则")
        if auto and rule.installer_type == "exe" and not (rule.silent_args or "").strip():
            return OpResult(ok=False, message="规则没有填写静默安装参数，无法自动更新")
        if (rule.installer_type or "").lower() == "external":
            # 外部启动器管理：不下载、不静默安装；打开厂商启动器（或官网）由用户完成更新
            return _apply_external(rule, st, latest, note, auto=auto)

        listing = None
        netdisk_file = None
        if is_netdisk:
            try:
                listing = netdisk.list_share(rule.monitor_url, rule.netdisk_pwd, plat)
                netdisk_file = netdisk.pick_file(listing, rule.netdisk_file)
            except netdisk.NetdiskError as e:
                return OpResult(ok=False, message=str(e))
            filename = _netdisk_filename(rule, netdisk_file.name)
            current_fp = netdisk.file_fingerprint(plat, netdisk_file)
            label_name = netdisk_file.display_path
        else:
            filename = _installer_filename(rule, url)
            current_fp = ""
            label_name = rule.name

        dest = rule_download_dir(rule.id or "_draft") / filename
        downloaded = resolved.get("downloaded_path") or ""
        if downloaded and Path(downloaded).exists():
            dest = Path(downloaded)
        elif is_netdisk:
            state = _load_netdisk_state(rule.id or "_draft")
            cache_hit = (state.get("cached_file") == filename and state.get("cached_fp") == current_fp
                         and dest.is_file())
            if cache_hit:
                note(f"使用已缓存的网盘文件：{dest.name}")
            else:
                try:
                    direct = netdisk.resolve_download(listing.share_url, rule.netdisk_pwd, netdisk_file, plat)
                except netdisk.NetdiskError as e:
                    return OpResult(ok=False, message=str(e))
                size_txt = f"，{netdisk_file.size / 1048576:.1f} MB" if netdisk_file.size else ""
                note(f"正在下载网盘文件「{label_name}」（{netdisk.platform_label(plat)}{size_txt}）…")
                try:
                    _download(direct.url, dest, progress, f"「{netdisk_file.name}」", headers=direct.headers)
                except net.NetError as e:
                    return OpResult(ok=False, message=str(e))
        else:
            note(f"正在下载「{rule.name}」{latest}…")
            try:
                _download(url, dest, progress, f"「{rule.name}」安装包")
            except net.NetError as e:
                return OpResult(ok=False, message=str(e))

        note(f"下载完成：{dest.name}（{dest.stat().st_size / 1048576:.1f} MB）")

        # Portable ("green") rules: extract the archive into the configured directory and stop there.
        if (rule.installer_type or "exe").lower() == "portable":
            res = _apply_portable(rule, dest, latest, note, progress)
            final_out = "\n".join(steps) + ("\n--- 安装程序输出 ---\n" + res.output if res.output else "")
            if res.ok:
                try:
                    if dest.exists():
                        dest.unlink()
                    if is_netdisk:
                        _clear_netdisk_cache_state(rule.id or "_draft")
                except OSError:
                    pass
            res.output = final_out
            return res

        # Some vendors ship the installer inside a zip/7z archive (e.g. Huawei MemoSpace, DirectX Repair):
        # unpack it and run the largest .exe found inside.
        installer_file = dest
        kind = archive.archive_kind(dest)
        if kind:
            note(f"下载的是 {kind} 压缩包，正在解压 {dest.name}…")
            extract_dir = dest.parent / f"{dest.stem}_extracted"
            try:
                shutil.rmtree(extract_dir, ignore_errors=True)
                archive.extract_archive(dest, extract_dir, progress=progress)
            except archive.ArchiveError as e:
                return OpResult(ok=False, message=str(e))
            inner = _pick_exe(extract_dir, portable=False)
            if inner is None:
                return OpResult(ok=False, message="压缩包里没有找到 .exe 安装程序，无法安装")
            installer_file = inner
            note(f"压缩包内的安装程序：{installer_file.name}（{installer_file.stat().st_size / 1048576:.1f} MB）")

        if rule.require_signature:
            ok_sig, sig_detail = verify_authenticode(installer_file)
            if not ok_sig:
                return OpResult(ok=False, message=f"数字签名校验未通过：{sig_detail}。已中止安装")
            note(f"数字签名校验通过（SHA-256 {sha256_file(str(installer_file))[:16]}…）")

        if rule.installer_type == "msi":
            extra = (rule.silent_args or "").strip()
            args = f'/i "{installer_file}" /qn /norestart' + (f" {extra}" if extra else "")
            target = "msiexec.exe"
            elevate = rule.elevate
        else:
            target = str(installer_file)
            args = (rule.silent_args or "").strip()
            elevate = rule.elevate

        action = "安装" if st.state == "not_installed" else "更新"
        if rule.installer_type == "exe" and not args:
            note(f"正在启动安装向导（{'管理员权限' if elevate else '当前用户权限'}），请在窗口中确认并完成{action}…")
        else:
            note(f"正在静默{action}（{'管理员权限' if elevate else '当前用户权限'}）…")
        rc, out = run_installer(target, args, elevate=elevate, timeout=1800)
        final_out = "\n".join(steps) + ("\n--- 安装程序输出 ---\n" + out if out else "")
        if rc not in (0, 3010, 1641):
            msg = out.strip().splitlines()[-1] if out.strip() else ""
            return OpResult(ok=False, rc=rc, message=f"安装程序失败（退出码 {rc}）" + (f"：{msg[:140]}" if msg else ""), output=final_out)

        if is_netdisk:
            try:
                if dest.exists():
                    dest.unlink()
                _clear_netdisk_cache_state(rule.id or "_draft")
            except OSError:
                pass

        time.sleep(1.2)
        new_ver, _, _ = registry.detect_installed(rule, registry.list_installed(refresh=True))
        reboot_note = "，需要重启后生效" if rc == 3010 else ""
        if new_ver and compare_versions(new_ver, latest) >= 0:
            return OpResult(ok=True, rc=rc, message=f"已更新到 {new_ver}{reboot_note}", output=final_out,
                            latest=latest, installed=new_ver)
        if new_ver:
            return OpResult(ok=False, rc=rc, message=f"安装程序已结束，但检测到的版本仍是 {new_ver}（目标 {latest}）",
                            output=final_out, latest=latest, installed=new_ver)
        return OpResult(ok=True, rc=rc, message=f"安装程序已结束{reboot_note}，但暂时没有检测到版本号，请稍后刷新",
                        output=final_out, latest=latest, installed=st.installed)
