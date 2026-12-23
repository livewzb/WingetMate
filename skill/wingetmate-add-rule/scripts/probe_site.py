#!/usr/bin/env python
"""Probe an official software site (or a Windows .url shortcut) for WingetMate rule inputs.

Examples:
  python probe_site.py "D:\\path\\to\\app.url" --keyword 火绒 --winget
  python probe_site.py https://www.7-zip.org/ --keyword 7-Zip
  python probe_site.py https://www.huorong.cn/ --probe "https://www.huorong.cn/product/downloadHr60.php?pro=hr60&plat=x64UrlAll"

Read-only: it fetches pages, inspects local registry / winget, and (with --probe)
sends a 2-byte ranged request to reveal where a download redirects. It never
downloads the full installer and never runs anything.
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from _bootstrap import setup


def parse_input(raw: str) -> tuple[str, str]:
    p = Path(raw.strip().strip('"').strip("'"))
    try:
        is_file = p.is_file()
    except OSError:
        is_file = False
    if is_file:
        data = p.read_bytes()
        text = ""
        for enc in ("utf-8-sig", "utf-16", "gbk", "latin-1"):
            try:
                text = data.decode(enc)
                break
            except (UnicodeDecodeError, UnicodeError):
                continue
        m = re.search(r"^\s*URL\s*=\s*(\S+)\s*$", text, re.I | re.M)
        if m:
            return m.group(1), f"来自快捷方式 {p.name}"
        m = re.search(r"https?://\S+", text)
        if m:
            return m.group(0).strip('"'), f"来自文件 {p.name}"
        raise SystemExit(f"文件里没有找到 URL：{raw}")
    url = raw.strip().strip('"').strip("'")
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return url, "来自命令行"


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _ctx(text: str, pos: int, span: int = 0, pad: int = 90) -> str:
    end = pos + span
    return _norm(text[max(0, pos - pad): end + pad])[: pad * 2 + span + 20]


def _dedupe(items, limit: int):
    seen, out = set(), []
    for it in items:
        key = it.lower() if isinstance(it, str) else it
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
        if len(out) >= limit:
            break
    return out


def _walk_json(obj, prefix: str = "", out=None):
    out = [] if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            _walk_json(v, f"{prefix}.{k}" if prefix else str(k), out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:4]):
            _walk_json(v, f"{prefix}[{i}]", out)
    else:
        s = str(obj).strip()
        if s:
            out.append((prefix, s))
    return out


INTERESTING_KEY = re.compile(r"version|ver\b|url|link|name|size|date|time|download|file|href|src|api", re.I)
VERSION_RE = re.compile(r"(?<![\d.])(\d+\.\d+(?:\.\d+){1,2}(?:[a-zA-Z])?)(?![\d.])")
URL_RE = re.compile(r'"(?:https?:)?//[^"\s]+"')
INSTALLER_EXT_RE = re.compile(r"\.(?:exe|msi|zip|7z|rar)(?:\?|$)", re.I)


def _print_versions(text: str, limit: int = 10) -> None:
    matches = list(VERSION_RE.finditer(text))
    if not matches:
        print("  （页面文本里没有看到类似 x.y.z 的版本号；可能是纯 JS 渲染，需要找它的 JSON 接口）")
        return
    counts = Counter(m.group(1) for m in matches)
    first: dict[str, re.Match] = {}
    for m in matches:
        first.setdefault(m.group(1), m)
    ranked = sorted(counts, key=lambda v: (-counts[v], first[v].start()))[:limit]
    for v in ranked:
        m = first[v]
        print(f"  {v:<16} 出现 {counts[v]:>3} 次 | 上下文: ...{_ctx(text, m.start(), len(v), 70)}...")


def _print_html(text: str, final_url: str, scan_js: bool, net) -> None:
    m = re.search(r"<title[^>]*>(.*?)</title>", text, re.S | re.I)
    if m:
        print("页面标题:", _norm(html_lib.unescape(re.sub(r"<[^>]+>", " ", m.group(1))))[:120])

    print("\n== 安装包/压缩包直链候选 ==")
    abs_links = [html_lib.unescape(x) for x in re.findall(
        r'(?:https?:)?//[^\s"\'<>()]+?\.(?:exe|msi|zip|7z|rar)(?:\?[^\s"\'<>()]*)?', text, re.I)]
    rel_links = [html_lib.unescape(x) for x in re.findall(
        r'''(?:href|src|data-url|data-href|data-src|value)\s*=\s*["']([^"']+?\.(?:exe|msi|zip|7z|rar)(?:\?[^"']*)?)["']''',
        text, re.I)]
    links = _dedupe([x for x in rel_links if not x.lower().startswith("http")] + abs_links + rel_links, 14)
    if not links:
        print("  （源码里没有直接的 .exe/.msi 链接：下载按钮可能是 JS 触发或跳转接口，继续看下面的“接口/跳转候选”）")
    for link in links:
        pos = text.find(link.split("?")[0][:40])
        label = ""
        if pos >= 0:
            around = re.sub(r"<[^>]+>", " ", _ctx(text, pos, len(link), 110))
            label = _norm(html_lib.unescape(around))[-140:]
        print(f"  {link}")
        if label:
            print(f"      周围文字: ...{label}")

    print("\n== 接口 / 跳转 / JSON 候选（下载按钮、版本号常藏在这里）==")
    cands: list[str] = []
    for x in re.findall(r'''(?:data-url|data-href|data-src|data-api)\s*=\s*["']([^"']+)["']''', text, re.I):
        cands.append(html_lib.unescape(x))
    for x in re.findall(r'''(?:https?:)?//[^\s"'<>\\]+''', text):
        if re.search(r"download|setup|install|version|update|upgrade|release|latest|check|api|\.json|\.php", x, re.I) \
                and not re.search(r"\.(?:png|jpe?g|gif|svg|webp|css|woff2?|ico)(?:\?|$)", x, re.I):
            cands.append(html_lib.unescape(x))
    for x in re.findall(r'''["'](/[^"'\s<>]*\.(?:php|json|ashx|aspx|do|action)[^"'\s<>]*)["']''', text, re.I):
        cands.append(html_lib.unescape(x))
    for x in re.findall(r'''["']([^"'\s<>]{0,80}(?:download|getversion|version|update|latest)[^"'\s<>]{0,80}\.json[^"'\s<>]*)["']''', text, re.I):
        cands.append(html_lib.unescape(x))
    cands = [c for c in _dedupe(cands, 60) if len(c) < 220]
    shown = 0
    for c in cands:
        low = c.lower()
        if low.startswith("javascript:") or low.startswith("data:"):
            continue
        if low.startswith("http") and urllib.parse.urlparse(c).netloc == urllib.parse.urlparse(final_url).netloc \
                and re.search(r"\.(?:css|js|png|jpg|ico)(?:\?|$)", low) and not re.search(r"version|download|json|api", low):
            continue
        pos = text.find(c[:60])
        ctx = _norm(html_lib.unescape(re.sub(r"<[^>]+>", " ", _ctx(text, pos, len(c), 80)))) if pos >= 0 else ""
        print(f"  {c}")
        if ctx:
            print(f"      附近文字: ...{ctx[-150:]}")
        shown += 1
        if shown >= 18:
            break
    if not shown:
        print("  （页面源码里没有明显接口；如果页面靠 JS 加载，看看下面脚本里的线索或手动 F12 网络面板）")

    scripts = _dedupe(re.findall(r'''<script[^>]+src\s*=\s*["']([^"']+)["']''', text, re.I), 8)
    if scripts:
        print("\n== 页面引用的脚本 ==")
        for s in scripts[:8]:
            print("  " + s)

    if scan_js and scripts:
        print("\n== 脚本里发现的版本/下载接口线索 ==")
        origin = final_url
        found: list[str] = []
        for s in scripts[:5]:
            if not re.search(r"\.js(?:\?|$)", s, re.I):
                continue
            js_url = urllib.parse.urljoin(origin, s)
            try:
                _, js = net.fetch_text(js_url, timeout=15)
            except Exception as e:  # noqa: BLE001
                print(f"  （读取脚本失败 {s[:60]}：{e}）")
                continue
            if not re.search(r"version|download|update|upgrade", js, re.I):
                continue
            for x in re.findall(r'''["']((?:https?:)?//[^"'\s<>]{4,180}|/[A-Za-z0-9_\-./]{3,120}\.(?:php|json|ashx|aspx)[^"'\s<>]{0,80})["']''', js):
                if re.search(r"version|download|update|upgrade|check|latest", x, re.I):
                    found.append(f"{x}    <- {s.split('/')[-1].split('?')[0]}")
            for x in re.findall(r'''(?:url|href|api)\s*[:=]\s*["']([^"']{3,160})["']''', js, re.I):
                if re.search(r"version|download|update|upgrade|check|latest|\.json|\.php", x, re.I):
                    found.append(f"{x}    <- {s.split('/')[-1].split('?')[0]}")
        found = _dedupe(found, 16)
        if found:
            for f in found:
                print("  " + f)
        else:
            print("  （脚本里没找到明显线索）")

    print("\n== 版本号候选（按出现次数排序，取上下文判断哪个才是软件最新版）==")
    _print_versions(text)


def _print_netdisk(url: str, plat: str, pwd: str) -> bool:
    """Handle a netdisk share URL: print platform, file list, version hints and token status."""
    from wingetmate.core import netdisk
    print(f"\n== 网盘分享（{netdisk.platform_label(plat)}）==")
    if plat == "ilanzou":
        print("  蓝奏云优享版需要登录，暂不支持；请改用蓝奏云普通分享或 123 云盘。")
        return False
    if plat == "pan123":
        tok = netdisk.pan123_token()
        print(f"  123 云盘登录态: {'已保存 Token' if tok else '未登录 — 可检查目录/文件名，下载需在 WingetMate「设置 → 网盘账号」登录或粘贴 Token'}")
    try:
        listing = netdisk.list_share(url, pwd, plat)
    except Exception as e:  # noqa: BLE001
        print(f"  [错误] {e}")
        return False
    print(f"  分享标题: {listing.title} | 文件数: {len([f for f in listing.files if not f.is_dir])}")
    for f in listing.files[:30]:
        print(f"    {f.display_path} | {f.size / 1048576:.2f} MB | {f.updated or '-'} | id={f.fid}")
    if len(listing.files) > 30:
        print(f"    …（还有 {len(listing.files) - 30} 个）")
    print("\n  规则写法：pageUrl 填这个分享链接；installerType 若为绿色 zip/7z/rar 选 portable 并填 installDir；")
    print("  在 rule.json 里填 netdiskFile（从上面列表挑文件的正则，例如 ^名字_[\\d.]+\\.exe$），")
    print("  版本号正则也匹配文件名（例如 ([\\d.]+)）；不填则首次检查会下载文件读 PE 版本。")
    print("  提取码用 --pwd 传入，或写进 rule.json 的 netdiskPwd。")
    return True


def _search_installed(keyword: str | None) -> None:
    from wingetmate.core import registry
    print("\n== 本机已装软件（注册表“应用和功能”）==")
    apps = registry.list_installed(refresh=True)
    if keyword:
        kws = [k.strip().lower() for k in re.split(r"[,，]", keyword) if k.strip()]
        hits = [a for a in apps if any(k in (a.name + " " + a.publisher).lower() for k in kws)]
        if hits:
            for a in hits:
                print(f"  {a.name} | 版本 {a.version} | 发布者 {a.publisher} | {a.hive}\\{a.key}")
            print("  -> 已装显示名正则 / 发布者 可参考上面第一行。")
        else:
            print(f"  没有找到包含「{keyword}」的已装软件（可能还没装，或名字/发布者是别的写法）。")
    else:
        print(f"  共 {len(apps)} 条。加 --keyword 关键字 可筛选，例如 --keyword 火绒")


def _search_winget(keyword: str | None) -> None:
    print("\n== winget 是否已收录 ==")
    if not keyword:
        print("  需要配合 --keyword 使用（例如 --keyword 7-Zip）。")
        return
    from wingetmate.core.winget import WingetClient
    for kw in [k.strip() for k in re.split(r"[,，]", keyword) if k.strip()][:3]:
        try:
            items = WingetClient().search(kw)
            print(f"  搜索「{kw}」: {len(items)} 条结果")
            for it in items[:6]:
                print(f"    {it.name} | {it.id} | {it.version}")
            print("  -> winget 已收录：通常不需要写规则，程序会自动用 winget 更新它。" if items else "  -> winget 没有匹配的包；值得写一条官网规则。")
        except Exception as e:  # noqa: BLE001
            print(f"  搜索「{kw}」: {e}")
            print("  -> winget 可能没有收录，或搜索词不匹配；值得写一条官网规则。")


def main() -> int:
    ap = argparse.ArgumentParser(description="探测软件官网，为 WingetMate 官网规则收集线索（只读）")
    ap.add_argument("target", help="官网地址、下载页 URL，或 .url 快捷方式文件路径")
    ap.add_argument("--keyword", "-k", help="在本机已装软件 / winget 里搜索的关键字（中文名或英文名，可逗号分隔），如 火绒")
    ap.add_argument("--winget", action="store_true", help="同时用 winget 搜索该关键字，判断是否已被 winget 收录")
    ap.add_argument("--probe", action="append", default=[], metavar="URL",
                    help="探测一个下载/跳转地址：只发 Range: bytes=0-1 请求，打印最终落地 URL、文件名和大小（可重复）")
    ap.add_argument("--no-scan-js", action="store_true", help="不抓取页面引用的 JS 脚本寻找接口线索")
    ap.add_argument("--pwd", default="", help="网盘分享的提取码（蓝奏云 / 123 云盘，可选）")
    ap.add_argument("--project", help="WingetMate 源码目录（默认自动查找）")
    args = ap.parse_args()

    setup(args.project)
    from wingetmate.core import net, netdisk, registry

    url, origin = parse_input(args.target)
    print("== 输入 ==")
    print(f"  {url}  （{origin}）")
    plat = netdisk.platform_of(url)
    if plat in ("lanzou", "pan123", "ilanzou"):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        pwd = args.pwd or next((v[0] for k in ("pwd", "pass", "passcode", "password") if (v := q.get(k))), "")
        _print_netdisk(url, plat, pwd)
        _search_installed(args.keyword)
        if args.winget:
            _search_winget(args.keyword)
        print("\n== 下一步 ==")
        print("  1) 按上面的文件列表写 rule.json（pageUrl=分享链接，netdiskFile=挑文件的正则，绿色包加 installerType=portable + installDir）")
        print("  2) 运行: python add_rule.py --rule rule.json --download-check")
        print("  3) 满意后加 --save 写入规则库，并刷新缓存")
        return 0
    try:
        final_url, text = net.fetch_text(url)
    except net.NetError as e:
        print(f"[错误] 页面读取失败：{e}")
        return 2
    print(f"  最终地址: {final_url}")
    print(f"  内容长度: {len(text)} 字符")

    is_json = False
    data = None
    if text.lstrip()[:1] in "{[":
        try:
            data = json.loads(text)
            is_json = True
        except Exception:  # noqa: BLE001
            is_json = False

    if is_json:
        print("\n== 这是一个 JSON 接口：字段一览（* 标记看起来和版本/下载有关的字段）==")
        leaves = _walk_json(data)
        for key, val in leaves[:45]:
            star = "*" if (INTERESTING_KEY.search(key) or VERSION_RE.fullmatch(val) or URL_RE.search(f'"{val}"')) else " "
            print(f" {star} {key} = {val[:150]}")
        if len(leaves) > 45:
            print(f"  …（还有 {len(leaves) - 45} 个字段未显示）")
        print("\n== JSON 里的版本号候选 ==")
        vers = _dedupe([v for _, v in leaves if VERSION_RE.fullmatch(v)], 10)
        print("  " + (", ".join(vers) if vers else "（无）"))
        print("\n提示：JSON 里的链接常写成 https:\\/\\/... ，下载链接正则要按转义后的样子写（引擎会自动还原）。")
    else:
        _print_html(text, final_url, not args.no_scan_js, net)

    # ---- 本机已装软件
    print("\n== 本机已装软件（注册表“应用和功能”）==")
    apps = registry.list_installed(refresh=True)
    if args.keyword:
        kws = [k.strip().lower() for k in re.split(r"[,，]", args.keyword) if k.strip()]
        hits = [a for a in apps if any(k in (a.name + " " + a.publisher).lower() for k in kws)]
        if hits:
            for a in hits:
                print(f"  {a.name} | 版本 {a.version} | 发布者 {a.publisher} | {a.hive}\\{a.key}")
            print("  -> 已装显示名正则 / 发布者 可参考上面第一行。")
        else:
            print(f"  没有找到包含「{args.keyword}」的已装软件（说明还没装，或名字/发布者是别的写法；换个关键字再试）。")
    else:
        print(f"  共 {len(apps)} 条。加 --keyword 关键字 可筛选，例如 --keyword 火绒")

    # ---- winget
    if args.winget:
        print("\n== winget 是否已收录 ==")
        if not args.keyword:
            print("  需要配合 --keyword 使用（例如 --keyword 7-Zip）。")
        else:
            from wingetmate.core.winget import WingetClient
            for kw in [k.strip() for k in re.split(r"[,，]", args.keyword) if k.strip()][:3]:
                try:
                    items = WingetClient().search(kw)
                    print(f"  搜索「{kw}」: {len(items)} 条结果")
                    for it in items[:6]:
                        print(f"    {it.name} | {it.id} | {it.version}")
                    if items:
                        print("  -> winget 已收录：通常不需要写规则，程序会自动用 winget 更新它。")
                    else:
                        print("  -> winget 没有匹配的包；值得写一条官网规则。")
                except Exception as e:  # noqa: BLE001
                    print(f"  搜索「{kw}」: {e}")
                    print("  -> winget 可能没有收录，或搜索词不匹配；值得写一条官网规则。")

    # ---- 下载/跳转探测
    if args.probe:
        print("\n== 下载/跳转地址探测（只取 2 字节，不下载整个文件）==")
        for u in args.probe:
            req = urllib.request.Request(u, headers={"User-Agent": net.UA, "Range": "bytes=0-1",
                                                     "Referer": final_url})
            try:
                resp = urllib.request.urlopen(req, timeout=25)
                final = resp.geturl()
                size = resp.headers.get("Content-Range") or resp.headers.get("Content-Length") or "?"
                resp.read(8)
                disp = resp.headers.get("Content-Disposition") or ""
                print(f"  {u}")
                print(f"    HTTP {resp.status} | 最终地址: {final}")
                print(f"    大小: {size} | Content-Disposition: {disp or '-'}")
                nums = _dedupe(re.findall(r"\d+(?:\.\d+){1,3}", urllib.parse.urlparse(final).path.rsplit("/", 1)[-1]), 4)
                if nums:
                    print(f"    文件名里的数字（可能含版本号）: {', '.join(nums)}")
                print(f"    文件名: {urllib.parse.unquote(urllib.parse.urlparse(final).path.rsplit('/', 1)[-1])}")
            except urllib.error.HTTPError as e:
                print(f"  {u}\n    HTTP {e.code} {e.reason} | 最终地址: {e.geturl()}")
            except Exception as e:  # noqa: BLE001
                print(f"  {u}\n    探测失败：{e}")
            print()

    print("== 下一步 ==")
    print("  1) 选好版本号正则、下载链接正则（或固定地址），写成 rule.json")
    print("  2) 运行: python add_rule.py --rule rule.json --download-check")
    print("  3) 满意后加 --save 写入你的 WingetMate 规则库，并刷新缓存")
    return 0


if __name__ == "__main__":
    sys.exit(main())
