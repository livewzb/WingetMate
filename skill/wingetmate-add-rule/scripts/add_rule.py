#!/usr/bin/env python
"""Validate, live-test, optionally download-check and save a WingetMate website rule from JSON.

Examples:
  python add_rule.py --rule rule.json                       # validate + live check (read-only)
  python add_rule.py --rule rule.json --download-check      # also download the installer, verify signature, keep it in cache
  python add_rule.py --rule rule.json --download-check --save   # write into rules.json + refresh cache.json
  python add_rule.py --rule rule.json --print-seed          # print a block ready to paste into seed.py

The rule JSON uses the same camelCase fields as WingetMate's own import/export:
  id, name, homepage, pageUrl, versionRegex, downloadRegex, downloadUrl, installerType,
  silentArgs, detectNameRegex, detectPublisher, detectFile, netdisk, netdiskPwd,
  netdiskFile, installDir, launcherPath, elevate, requireSignature, autoUpdate, enabled, notes

Netdisk shares (1.4.0+): put the Lanzou / 123pan share link in pageUrl, set installerType
to "portable" + installDir for green archives, and fill netdiskFile (regex picking the file
inside the share). 123pan downloads need a token saved in WingetMate settings.

Launcher-managed software (1.9.0+): set installerType to "external", fill versionRegex (the
rule only tracks the version; no downloadUrl/downloadRegex needed) and launcherPath (e.g.
"%ProgramFiles%\\miHoYo Launcher\\launcher.exe"). Updating opens the launcher, falling back
to the homepage in a browser; autoUpdate must be false.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from _bootstrap import setup

SEED_KEYS = [
    "id", "name", "homepage", "pageUrl", "versionRegex", "downloadRegex", "downloadUrl",
    "installerType", "silentArgs", "detectNameRegex", "detectPublisher", "detectFile",
    "netdisk", "netdiskPwd", "netdiskFile", "installDir", "launcherPath",
    "elevate", "requireSignature", "autoUpdate", "enabled", "notes",
]


def _py_str(s: str) -> str:
    if "\\" in s and "\n" not in s and "\r" not in s:
        if "'" not in s and not s.endswith("\\"):
            return "r'" + s + "'"
        if '"' not in s and not s.endswith("\\"):
            return 'r"' + s + '"'
    return json.dumps(s, ensure_ascii=False)


def _py_literal(d: dict) -> str:
    lines = []
    for k in SEED_KEYS:
        v = d.get(k)
        if isinstance(v, bool):
            lit = "True" if v else "False"
        elif isinstance(v, str):
            lit = _py_str(v)
        else:
            lit = repr(v)
        lines.append(f'        "{k}": {lit},')
    return "    {\n" + "\n".join(lines) + "\n    },"


def _app_running() -> bool:
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WingetMate.exe", "/NH"],
                             capture_output=True, timeout=15).stdout
        return b"WingetMate.exe" in out
    except Exception:  # noqa: BLE001
        return False


def _load_rule(path: str, select: str | None) -> dict:
    raw = Path(path).read_text(encoding="utf-8-sig")
    data = json.loads(raw)
    if isinstance(data, dict) and isinstance(data.get("rules"), list):
        data = data["rules"]
    if isinstance(data, list):
        items = [x for x in data if isinstance(x, dict)]
        if not items:
            raise SystemExit("规则文件里没有规则对象")
        if select:
            for x in items:
                if str(x.get("id", "")).lower() == select.lower() or str(x.get("name", "")) == select:
                    return x
            raise SystemExit(f"文件里没有 id/name 为 {select!r} 的规则")
        return items[0]
    if not isinstance(data, dict):
        raise SystemExit("规则文件格式不对：需要 JSON 对象 / 数组 / {\"rules\":[...]}")
    return data


def main() -> int:
    ap = argparse.ArgumentParser(description="校验 / 实测 / 保存 WingetMate 官网规则")
    ap.add_argument("--rule", required=True, help="规则 JSON 文件路径")
    ap.add_argument("--select", help="文件里有多条规则时，按 id 或 name 选一条")
    ap.add_argument("--project", help="WingetMate 源码目录（默认自动查找）")
    ap.add_argument("--download-check", action="store_true",
                    help="把安装包下载到该规则的缓存目录，校验数字签名并读取文件版本（不会运行安装包）")
    ap.add_argument("--save", action="store_true",
                    help="写入当前数据目录的 rules.json，并把检查结果写入 cache.json")
    ap.add_argument("--force", action="store_true", help="即使检测到 WingetMate.exe 正在运行也强行写入")
    ap.add_argument("--print-seed", action="store_true", help="打印可粘贴进 wingetmate/core/seed.py 的 Python 字典块")
    args = ap.parse_args()

    setup(args.project)
    from wingetmate.core import archive, net, netdisk, paths, registry, security
    from wingetmate.core.models import Rule
    from wingetmate.core.rules import (RuleEngine, RuleStore, _installer_filename, _netdisk_filename,
                                       _pick_exe, rule_netdisk_platform, validate_rule)

    data = _load_rule(args.rule, args.select)
    rule = Rule.from_dict(data)
    print("== 规则 ==")
    print(f"  id: {rule.id or '(未填，将自动生成)'} | 名称: {rule.name or '(未填)'}")
    print(f"  监控页面: {rule.monitor_url or '(未填)'}")
    print(f"  版本号正则: {rule.version_regex or '(未填 -> 下载安装包读文件版本)'}")
    print(f"  下载链接正则: {rule.download_regex or '(未填)'}")
    print(f"  固定下载地址: {rule.download_url or '(未填)'}")
    print(f"  已装检测: 显示名正则={rule.detect_name_regex or '-'} | 发布者={rule.detect_publisher or '-'} | 文件={rule.detect_file or '-'}")
    plat = rule_netdisk_platform(rule)
    if plat:
        print(f"  网盘来源: {netdisk.platform_label(plat)} | 提取码: {'已填' if rule.netdisk_pwd else '无'} | 文件名正则: {rule.netdisk_file or '(自动)'}")
        if plat == "pan123":
            print(f"  123 云盘登录态: {'已保存 Token' if netdisk.pan123_token() else '未登录（检查可读目录，下载前需在设置里登录或粘贴 Token）'}")
    print(f"  安装包类型: {rule.installer_type} | 静默参数: {rule.silent_args!r} | 管理员: {rule.elevate} | "
          f"验签: {rule.require_signature} | 自动更新: {rule.auto_update} | 启用: {rule.enabled}")
    if rule.installer_type == "portable":
        print(f"  解压目录: {rule.install_dir or '(未填)'}")
    if rule.installer_type == "external":
        print(f"  启动器路径: {rule.launcher_path or '(未填 -> 更新时用浏览器打开官网)'}")

    errors = validate_rule(rule)
    if errors:
        print("\n[校验失败]")
        for e in errors:
            print("  - " + e)
        return 1
    print("\n[校验通过]")

    print("\n== 联网检查（只读取页面 / 网盘目录 + 本机注册表；没有版本号正则时会下载文件读版本，不安装）==")
    apps = registry.list_installed(refresh=True)
    st = RuleEngine.check(rule, apps=apps, progress=lambda m: print("  .. " + m))
    if st.state == "error":
        print(f"[检查失败] {st.error}")
        return 2
    print(f"  状态: {st.state}（update=可更新 / current=已最新 / not_installed=本机未安装）")
    print(f"  官网最新: {st.latest}")
    print(f"  本机已装: {st.installed or '(无)'}  名称: {st.installed_name or '-'}  来源: {st.installed_source or '-'}")
    if st.file_name:
        print(f"  网盘文件: {st.file_name}（{st.file_size / 1048576:.1f} MB，{netdisk.platform_label(st.platform)}）")
    print(f"  下载地址: {st.download_url}")
    if st.note:
        print(f"  说明: {st.note}")

    # ---- lint / advice
    advice: list[str] = []
    if rule.installer_type == "exe" and not rule.silent_args.strip():
        advice.append("没填静默安装参数：更新时会弹出安装向导（列表里显示「需点向导」），且不会参与自动更新。"
                      "确认厂商确实不支持静默安装时，把 autoUpdate 设为 false。")
        if rule.auto_update:
            advice.append("autoUpdate 现在是 true，但该规则没有静默参数：自动更新会被引擎拒绝（报“规则没有填写静默安装参数”）。建议改成 false。")
    if rule.installer_type == "portable" and not rule.install_dir.strip():
        advice.append("portable（绿色压缩包）规则需要填写 installDir（解压目录，推荐 {portableDir}\\软件名；也支持 %LOCALAPPDATA% 等环境变量）。")
    if rule.installer_type == "external":
        if not rule.launcher_path.strip():
            advice.append("external（外部启动器）规则没填 launcherPath：更新时只能用浏览器打开官网，建议填厂商启动器 exe 的路径。")
        elif not any(ch in rule.launcher_path for ch in ("%", "\\", "/")):
            advice.append("launcherPath 看起来不像完整路径（例如 %ProgramFiles%\\miHoYo Launcher\\launcher.exe）。")
    if not plat and rule.installer_type != "external":
        path_part = st.download_url.split("?", 1)[0].lower()
        ok_ext = (".exe", ".msi", ".zip", ".7z", ".rar") if rule.installer_type == "portable" else (".exe", ".msi")
        if not path_part.endswith(ok_ext):
            advice.append(f"下载地址不是 {'/'.join(ok_ext)} 直链（结尾是 {path_part[-20:]}）：可能拿到的是跳转页，需要用“下载/跳转探测”找到真实地址。")
        if "\\/" in st.download_url:
            advice.append("下载地址里还有 JSON 转义的 \\/，请检查下载链接正则和引擎版本。")
    if rule.require_signature is False:
        advice.append("已关闭数字签名校验：只在厂商安装包确实没有签名时才这样做（如 7-Zip 官方包）。")
    if rule.auto_update and rule.require_signature:
        pass
    for a in advice:
        print("  [提示] " + a)

    dl_result = None
    if args.download_check and rule.installer_type == "external":
        print("\n== 下载校验 ==")
        print("  外部启动器管理（external）：不下载安装包；规则只跟踪版本，更新时打开启动器 / 官网。已跳过下载校验。")
    elif args.download_check:
        print("\n== 下载校验（存到该规则缓存目录，供真正更新时复用；不会运行安装包）==")
        from wingetmate.core.paths import rule_cache_dir
        cache_dir = rule_cache_dir(rule.id or "_skill_check")
        dest = cache_dir / f"{rule.id or 'setup'}.bin"
        dl_url, dl_headers = st.download_url, None
        if plat:
            try:
                listing = netdisk.list_share(rule.monitor_url, rule.netdisk_pwd, plat)
                nf = netdisk.pick_file(listing, rule.netdisk_file)
                direct = netdisk.resolve_download(listing.share_url, rule.netdisk_pwd, nf, plat)
                dl_url, dl_headers = direct.url, direct.headers
                dest = cache_dir / _netdisk_filename(rule, nf.name)
            except netdisk.NetdiskError as e:
                print(f"[下载失败] {e}")
                return 3
        else:
            dest = cache_dir / _installer_filename(rule, st.download_url)
        try:
            for old in cache_dir.iterdir():
                if old.is_file() and old.name != dest.name and old.name.lower().endswith((
                        ".exe", ".msi", ".zip", ".7z", ".rar", ".archive", ".bin", ".part")):
                    old.unlink()
        except OSError:
            pass
        try:
            size, sha = net.download_file(dl_url, dest, label=f"「{rule.name or rule.id}」安装包",
                                          headers=dl_headers, progress=lambda m: print("  " + m))
        except net.NetError as e:
            print(f"[下载失败] {e}")
            return 3
        check_file = dest
        unzip_note = ""
        extract_dir = None
        try:
            kind = archive.archive_kind(dest)
            if kind:
                extract_dir = dest.parent / (dest.stem + "_extracted")
                shutil.rmtree(extract_dir, ignore_errors=True)
                archive.extract_archive(dest, extract_dir)
                inner = _pick_exe(extract_dir, portable=(rule.installer_type == "portable"))
                if inner:
                    check_file = inner
                    unzip_note = f"（{kind} 压缩包内{'主程序' if rule.installer_type == 'portable' else '安装程序'}：{inner.name}）"
        except Exception as e:  # noqa: BLE001
            print(f"  [警告] 压缩包解压检查失败：{e}")
        sig_ok, sig_detail = security.verify_authenticode(check_file)
        fver = registry.get_file_version(str(check_file))
        if extract_dir is not None:  # only the unpacked copy for this check; the archive itself stays cached
            shutil.rmtree(extract_dir, ignore_errors=True)
        print(f"  文件: {dest}{unzip_note}")
        print(f"  大小: {size / 1048576:.2f} MB | SHA-256: {sha}")
        print(f"  Authenticode 数字签名: {'有效' if sig_ok else '无效'}（{sig_detail}）")
        print(f"  安装包文件版本资源: {fver or '(读不到)'}")
        if fver and st.latest and fver != st.latest:
            print(f"  [说明] 文件版本 {fver} 与官网最新 {st.latest} 不一致：很多安装包的文件版本资源不更新，仅作参考，不影响规则。")
        if not sig_ok and rule.require_signature:
            print("  [警告] 安装包没有有效签名，但规则开启了“校验数字签名”：真正更新时会被拦截并中止。")
        if sig_ok and not rule.require_signature:
            print("  [提示] 安装包签名有效，可以考虑把 requireSignature 改为 true。")
        dl_result = {"path": str(dest), "size": size, "sha256": sha, "signature_ok": sig_ok, "sig_detail": sig_detail, "file_version": fver}

    if args.save:
        print("\n== 保存到用户规则库 ==")
        if _app_running() and not args.force:
            print("[中止] 检测到 WingetMate.exe 正在运行。请先退出程序（托盘右键 → 退出）再保存，"
                  "否则程序退出时可能覆盖 rules.json。确认无妨可加 --force。")
            return 4
        store = RuleStore()
        if not rule.id:
            rule.id = store.new_id(rule.name)
        existed = store.get(rule.id) is not None
        store.upsert(rule)
        print(f"  已{'更新' if existed else '新增'}规则 {rule.id} -> {paths.rules_file()}")
        cf = paths.cache_file()
        cache = {}
        if cf.exists():
            try:
                cache = json.loads(cf.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                cache = {}
        if not isinstance(cache, dict):
            cache = {}
        cache.setdefault("ruleStatuses", {})[rule.id] = st.to_dict()
        tmp = cf.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(cf)
        print("  已把这次检查结果写入 cache.json（打开程序即可看到最新状态）。")
        print("  若想让新规则出现在已打开的窗口里：程序里点一下「检查全部」，或重启程序。")

    if args.print_seed:
        print("\n== 可粘贴进 wingetmate/core/seed.py 的 DEFAULT_RULES 列表的块 ==")
        d = rule.to_dict()
        if not d.get("id"):
            d["id"] = rule.id or "my-rule"
        print(_py_literal(d))

    print("\n完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
