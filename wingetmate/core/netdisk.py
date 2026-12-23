"""Netdisk share resolvers used by website rules.

Supported platforms
-------------------
* 蓝奏云 (lanzou* / lanz* hosts): anonymous share page -> file list (single file or
  folder) -> one-time download link.  Handles the acw_sc__v2 JS challenge and
  password-protected shares/folders without a browser.
* 123 云盘 (123pan / 123865 / share.123pan.cn): anonymous share listing; fetching a
  download link needs a logged-in account token (stored in settings) and the signed
  ``auth-key`` / ``auth-value`` headers.

Protocol details were cross-checked against the open-source YunX-Desktop project
(https://github.com/tidain/YunX-Desktop, AGPL-3.0); this module is an independent
Python implementation written for WingetMate.
"""
from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import http.cookiejar
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from dataclasses import dataclass, field
from typing import Any, Callable

from wingetmate.core.paths import settings_file

BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PAN123_WEB_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/127.0.0.0 Safari/537.36"
)
DART_UA = "Dart/3.12 (dart:io)"
MAX_TEXT_BYTES = 4 * 1024 * 1024
Progress = Callable[[str], None] | None


class NetdiskError(Exception):
    """A user-facing error while resolving a netdisk share."""


@dataclass
class ShareFile:
    fid: str
    name: str
    size: int = 0
    is_dir: bool = False
    path: str = ""
    updated: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def display_path(self) -> str:
        return f"{self.path}/{self.name}" if self.path else self.name


@dataclass
class ShareListing:
    platform: str
    share_url: str
    title: str
    files: list[ShareFile]
    pwd: str = ""


@dataclass
class ResolvedDownload:
    url: str
    filename: str = ""
    size: int = 0
    headers: dict[str, str] = field(default_factory=dict)


# ------------------------------------------------------------------ platform detection

_LANZOU_HOST_RE = re.compile(
    r"^(?:[a-z0-9-]+\.)*(?:lanzou[a-z0-9-]*|lan[zs]o[ux])\.(?:com|net|org|cn)$", re.I
)
_ILANZOU_RE = re.compile(r"(?:^|[/.])ilanzou\.(?:com|net|org|cn)", re.I)
_PAN123_URL_RE = re.compile(
    r"(?:123(?:pan|865|684|912)\.(?:com|cn)/s/|share\.123pan\.(?:cn|com)/123pan/|[/?&]sk=[A-Za-z0-9-]+)",
    re.I,
)


def platform_of(url: str) -> str:
    """Return 'lanzou' | 'pan123' | 'ilanzou' | '' for a URL."""
    u = (url or "").strip()
    if not u:
        return ""
    try:
        host = urllib.parse.urlparse(u).netloc.split("@")[-1].split(":")[0]
    except Exception:
        host = ""
    if _ILANZOU_RE.search(u):
        return "ilanzou"
    if host and _LANZOU_HOST_RE.match(host):
        return "lanzou"
    if _PAN123_URL_RE.search(u):
        return "pan123"
    return ""


def platform_label(platform: str) -> str:
    return {"lanzou": "蓝奏云", "pan123": "123 云盘", "ilanzou": "蓝奏云优享版"}.get(platform, platform or "网盘")


def supported_platforms() -> tuple[str, ...]:
    return ("lanzou", "pan123")


# ------------------------------------------------------------------ helpers

def _parse_size(text: str) -> int:
    m = re.match(r"\s*([\d.]+)\s*([KMGT]?)", text or "", re.I)
    if not m:
        return 0
    mult = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4}.get(m.group(2).upper(), 1)
    try:
        return int(float(m.group(1)) * mult)
    except ValueError:
        return 0


def _decode_body(raw: bytes, headers) -> bytes:
    enc = (headers.get("Content-Encoding", "") or "").lower() if headers else ""
    try:
        if "gzip" in enc:
            return gzip.decompress(raw)
        if "deflate" in enc:
            try:
                return zlib.decompress(raw)
            except zlib.error:
                return zlib.decompress(raw, -zlib.MAX_WBITS)
    except Exception:
        return raw
    return raw


def _decode_text(raw: bytes, headers) -> str:
    ct = ""
    try:
        ct = headers.get("Content-Type", "") or ""
    except Exception:
        pass
    m = re.search(r"charset=[\"']?([\w\-]+)", ct, re.I)
    candidates = [m.group(1)] if m else []
    m2 = re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", raw[:4096], re.I)
    if m2:
        try:
            candidates.append(m2.group(1).decode("ascii", "ignore"))
        except Exception:
            pass
    candidates += ["utf-8", "gb18030"]
    for cs in candidates:
        cs = (cs or "").strip().lower()
        if not cs:
            continue
        try:
            return raw.decode(cs)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def _friendly_err(exc: BaseException) -> str:
    text = str(exc)
    if "CERTIFICATE_VERIFY_FAILED" in text:
        return "HTTPS 证书校验失败"
    if "timed out" in text.lower() or "10060" in text:
        return "连接超时"
    if "getaddrinfo" in text or "11001" in text:
        return "域名解析失败"
    if "ConnectionResetError" in text or "10054" in text:
        return "连接被重置"
    return text[:160]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D401
        return None


class _Session:
    """Tiny HTTP session with its own cookie jar and no automatic redirects."""

    def __init__(self, timeout: float = 30.0) -> None:
        self.timeout = timeout
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect()
        )

    def set_cookie(self, host: str, name: str, value: str) -> None:
        ck = http.cookiejar.Cookie(
            0, name, value, None, False, host, False, False, "/", True, False,
            None, False, None, None, {},
        )
        self.jar.set_cookie(ck)

    def open(self, url: str, data: bytes | None = None, headers: dict[str, str] | None = None,
             timeout: float | None = None, max_bytes: int | None = None):
        """Single request without following redirects. Returns (status, headers, raw)."""
        h = {
            "User-Agent": BROWSER_UA,
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        }
        if headers:
            h.update({k: v for k, v in headers.items() if v})
        if data is not None and "Content-Type" not in h:
            h["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(url, data=data, headers=h)
        try:
            resp = self.opener.open(req, timeout=timeout or self.timeout)
            try:
                raw = resp.read(max_bytes) if max_bytes else resp.read()
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
            return resp.status, resp.headers, raw
        except urllib.error.HTTPError as e:
            try:
                raw = e.read(max_bytes) if max_bytes else e.read()
            except Exception:
                raw = b""
            return e.code, e.headers, raw
        except urllib.error.URLError as e:
            raise NetdiskError(f"无法连接：{_friendly_err(e.reason) if isinstance(e.reason, BaseException) else str(e.reason)[:160]}") from e
        except TimeoutError as e:
            raise NetdiskError("连接超时") from e
        except Exception as e:  # noqa: BLE001
            raise NetdiskError(_friendly_err(e)) from e

    def text(self, status: int, headers, raw: bytes) -> str:
        return _decode_text(_decode_body(raw, headers), headers)

    def post(self, url: str, data: dict, referer: str = "", origin: str = "",
             max_challenges: int = 3) -> tuple[int, dict, str]:
        """POST form data and solve acw_sc__v2 challenges (lanzou folder listing APIs).

        The ajax endpoints answer an unsolved client with a tiny JS challenge page instead of
        JSON; setting the cookie derived from ``arg1`` and retrying returns the real payload.
        """
        host = _host_of(url)
        headers = {"X-Requested-With": "XMLHttpRequest"}
        if referer:
            headers["Referer"] = referer
        if origin:
            headers["Origin"] = origin
        body = urllib.parse.urlencode(data).encode()
        for _ in range(max_challenges + 1):
            status, hdrs, raw = self.open(url, data=body, headers=headers)
            text = self.text(status, hdrs, raw)
            m = re.search(r"\barg1\s*=\s*'([0-9A-Fa-f]{40})'", text)
            if m and len(text) < 12000:
                self.set_cookie(host, "acw_sc__v2", acw_sc_v2(m.group(1)))
                time.sleep(0.35)
                continue
            return status, hdrs, text
        raise NetdiskError("蓝奏云人机校验未通过，请稍后重试")


# ------------------------------------------------------------------ file selection

def _version_key(name: str) -> tuple:
    m = re.search(r"(\d+(?:\.\d+){1,4})", name or "")
    if not m:
        return ()
    try:
        return tuple(int(x) for x in m.group(1).split("."))
    except ValueError:
        return ()


_INSTALL_EXTS = (".exe", ".msi", ".zip", ".7z")


def pick_file(listing: ShareListing, pattern: str = "") -> ShareFile:
    """Pick the target file inside a share by regex (or auto when unambiguous)."""
    files = [f for f in listing.files if not f.is_dir]
    if not files:
        raise NetdiskError("网盘分享里没有文件（可能只有空文件夹）")
    pat = (pattern or "").strip()
    if pat:
        try:
            rx = re.compile(pat, re.I)
        except re.error as e:
            raise NetdiskError(f"网盘文件名正则不合法：{e}") from e
        matched = [f for f in files if rx.search(f.name) or rx.search(f.display_path)]
        if not matched:
            names = "、".join(f.name for f in files[:3])
            more = f" 等 {len(files)} 个文件" if len(files) > 3 else ""
            raise NetdiskError(f"网盘文件名正则没有匹配到文件（分享里是：{names}{more}）。请检查“网盘文件名正则”")
        files = matched
    else:
        files = [f for f in files if f.name.lower().endswith(_INSTALL_EXTS)]
        if not files:
            raise NetdiskError("分享里没有找到 .exe / .msi / .zip / .7z 安装包；请填写“网盘文件名正则”指定文件")
        if len(files) > 1:
            names = "、".join(f.name for f in files[:3])
            more = f" 等 {len(files)} 个" if len(files) > 3 else ""
            raise NetdiskError(f"分享里有多个可安装文件（{names}{more}），请填写“网盘文件名正则”指定要装的那个")
    if len(files) > 1:
        # several matches: prefer the newest-looking version number in the name
        files = sorted(files, key=lambda f: (_version_key(f.name), f.name))
        return files[-1]
    return files[0]


def file_fingerprint(platform: str, f: ShareFile) -> str:
    """Stable identity of a share file, used to skip re-downloading unchanged files."""
    if platform == "pan123":
        extra = f.extra or {}
        parts = [f.fid, str(f.size), str(extra.get("etag", "")), str(extra.get("s3", "")), str(f.updated)]
        return "|".join(parts)
    parts = [f.fid, f.name, str(f.size)]
    return "|".join(parts)


# ================================================================== Lanzou

_LZ_POS = [15, 35, 29, 24, 33, 16, 1, 38, 10, 9, 19, 31, 40, 27, 22, 23, 25, 13, 6, 11,
           39, 18, 20, 8, 14, 21, 32, 26, 2, 30, 7, 4, 17, 5, 3, 28, 34, 37, 12, 36]
_LZ_MASK = "3000176000856006061501533003690027800375"


def acw_sc_v2(arg1: str) -> str:
    """Solve the acw_sc__v2 cookie challenge (fixed character permutation + XOR mask)."""
    q = ["0"] * 40
    for x, ch in enumerate(arg1):
        for z, pos in enumerate(_LZ_POS):
            if pos == x + 1:
                q[z] = ch
    u = "".join(q)
    return "".join(f"{int(u[i:i + 2], 16) ^ int(_LZ_MASK[i:i + 2], 16):02x}" for i in range(0, 40, 2))


def _is_lanzou_host(host: str) -> bool:
    return bool(_LANZOU_HOST_RE.match(host or ""))


def _host_of(url: str) -> str:
    try:
        return urllib.parse.urlparse(url).netloc.split("@")[-1].split(":")[0]
    except Exception:
        return ""


def _js_var(text: str, name: str) -> str:
    pats = (
        r"var\s+%s\s*=\s*'([^']*)'" % re.escape(name),
        r'var\s+%s\s*=\s*"([^"]*)"' % re.escape(name),
        r"var\s+%s\s*=\s*([^;]+);" % re.escape(name),
    )
    for pat in pats:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip().strip("'\"")
    return ""


def _lanzou_alt_url(url: str) -> list[str]:
    """Alternative lanzou mirrors for the same path (domains rotate constantly)."""
    try:
        pu = urllib.parse.urlparse(url)
    except Exception:
        return []
    path = pu.path + (("?" + pu.query) if pu.query else "")
    out = []
    for host in ("www.lanzouh.com", "www.lanzoux.com", "www.lanzouw.com", "www.lanzouq.com"):
        if host != pu.netloc.lower():
            out.append(f"{pu.scheme or 'https'}://{host}{path}")
    return out


class _LanzouSession(_Session):
    def fetch_page(self, url: str, referer: str | None = None, allow_cross: bool = False,
                   max_hops: int = 8) -> tuple[str, str]:
        """Follow redirects + solve acw challenge; returns (html, final_url)."""
        cur = url
        challenged: dict[str, int] = {}
        for _ in range(max_hops):
            host = _host_of(cur)
            headers = {"Referer": referer} if referer else None
            status, hdrs, raw = self.open(cur, headers=headers)
            if status in (301, 302, 303, 307, 308):
                loc = (hdrs.get("Location") or "").strip()
                if not loc:
                    raise NetdiskError("蓝奏云页面跳转异常")
                nxt = urllib.parse.urljoin(cur, loc)
                if not allow_cross and not (_is_lanzou_host(host) and _is_lanzou_host(_host_of(nxt))):
                    raise NetdiskError("蓝奏云分享链接跳转到了未知域名，已中止")
                cur = nxt
                continue
            text = self.text(status, hdrs, raw)
            m = re.search(r"\barg1\s*=\s*'([0-9A-Fa-f]{40})'", text)
            if m and ("acw_sc__v2" in text or len(text) < 12000):
                if challenged.get(host, 0) >= 2:
                    raise NetdiskError("蓝奏云人机校验未通过，请稍后重试")
                challenged[host] = challenged.get(host, 0) + 1
                self.set_cookie(host, "acw_sc__v2", acw_sc_v2(m.group(1)))
                time.sleep(0.35)
                continue
            if status >= 400:
                raise NetdiskError(f"蓝奏云页面打开失败（HTTP {status}）")
            return text, cur
        raise NetdiskError("蓝奏云页面跳转次数过多")


def _lanzou_fetch(url: str, referer: str | None = None) -> tuple[_LanzouSession, str, str]:
    """Open a lanzou page; retries mirror domains when a host keeps challenging / fails TLS."""
    errors: list[str] = []
    for candidate in [url] + _lanzou_alt_url(url):
        sess = _LanzouSession()
        try:
            html, final = sess.fetch_page(candidate, referer=referer)
            return sess, html, final
        except NetdiskError as e:
            errors.append(str(e))
            if "需要提取码" in str(e):
                raise
    raise NetdiskError(errors[0] if errors else "蓝奏云页面打开失败")


def _lanzou_check_dead(text: str) -> None:
    if any(k in text for k in ("文件已取消", "来晚啦", "文件不存在", "分享已过期")):
        raise NetdiskError("蓝奏云文件已取消分享或不存在")
    if "请求过于频繁" in text or "稍后再试" in text:
        raise NetdiskError("蓝奏云请求过于频繁，请稍后再试")


def _lanzou_needs_pwd(text: str) -> bool:
    return any(k in text for k in ("请输入密码", "文件受密码保护", "input_password", "pwdload", 'id="pwd"', "id='pwd'"))


def _find_iframe(text: str, base_url: str) -> str:
    m = re.search(r"<iframe[^>]+src=[\"']([^\"']+)[\"']", text)
    return urllib.parse.urljoin(base_url, m.group(1)) if m else ""


def _lanzou_page_meta(text: str, final_url: str) -> dict[str, Any]:
    title = (re.search(r"<title>(.*?)</title>", text, re.S) or [None, ""])[1]
    title = re.sub(r"\s*-\s*蓝奏云\s*$", "", title).strip()
    m = re.search(r"(?:文件)?大小\s*[:：]\s*([\d.]+)\s*([KMGT]?)", text, re.I)
    size_text = (m.group(1) + m.group(2)) if m else ""
    is_folder = ("filemore" in text) or ("ajaxfolder.php" in text and "pwdload" in text) or ("file_more" in text)
    origin = f"{urllib.parse.urlparse(final_url).scheme}://{urllib.parse.urlparse(final_url).netloc}"
    fid = urllib.parse.urlparse(final_url).path.rstrip("/").split("/")[-1]
    return {"title": title, "size": _parse_size(size_text), "is_folder": is_folder, "origin": origin, "fid": fid}


def _parse_js_data(block: str, page_text: str, page_no: int, pwd: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(
        r"['\"]?(\w+)['\"]?\s*:\s*(?:'([^']*)'|\"([^\"]*)\"|(\d+)|([A-Za-z_$][\w$]*))", block
    ):
        key = m.group(1)
        if m.group(2) is not None:
            val = m.group(2)
        elif m.group(3) is not None:
            val = m.group(3)
        elif m.group(4) is not None:
            val = m.group(4)
        else:
            var = m.group(5)
            if var == "pwd":
                val = pwd or ""
            elif var in ("pgs", "pg"):
                val = str(page_no)
            else:
                val = _js_var(page_text, var)
        out[key] = val
    return out


_FOLDER_AJAX_RE = re.compile(
    r"url\s*:\s*['\"]([^'\"]*?(?:ajaxfolder|filemoreajax|filemore)\.php[^'\"]*)['\"]\s*,\s*data\s*:\s*\{([^}]*)\}",
    re.S,
)


def _lanzou_list_folder(sess: _LanzouSession, text: str, final_url: str, pwd: str) -> list[ShareFile]:
    meta = _lanzou_page_meta(text, final_url)
    files: list[ShareFile] = []
    # Every known folder page style posts a JS literal to an ajax endpoint:
    #   current:  url: '/filemoreajax.php?file=7734738', data: { 'lx':2, 'fid':7734738, 'uid':'...',
    #                                                          'puid':'...', 'pg':pgs, 't':ib2jmd, 'k':_h0vo6, ... }
    #   older:    url: 'https://apifile2.woozooo.com/ajaxfolder.php?file=123', data: { 'lx':2, ..., 'pwd':pwd }
    m = _FOLDER_AJAX_RE.search(text)
    if m:
        ajax_url = urllib.parse.urljoin(final_url, m.group(1))
        block = m.group(2)

        def make_data(pg: int) -> dict:
            d = _parse_js_data(block, text, pg, pwd)
            d["pg"] = str(pg)
            if pwd and not d.get("pwd"):
                d["pwd"] = pwd
            return d
    else:
        # Very old style: the endpoint takes no ?file= and reads lx/fid/t/k from global JS vars.
        lx, fid, t, k = (_js_var(text, n) for n in ("lx", "fid", "t", "k"))
        if not (lx and t and k):
            raise NetdiskError("蓝奏云文件夹页面结构异常，无法列出文件")
        ajax_url = meta["origin"] + "/filemoreajax.php"

        def make_data(pg: int) -> dict:
            return {"lx": lx, "fid": fid or meta["fid"], "t": t, "k": k, "pwd": pwd or "", "pg": str(pg)}

    seen: set[str] = set()
    for pg in range(1, 60):
        status, hdrs, txt = sess.post(ajax_url, make_data(pg), referer=final_url, origin=meta["origin"])
        try:
            d = json.loads(txt)
        except Exception as e:
            raise NetdiskError("蓝奏云文件夹列表解析失败") from e
        zt = str(d.get("zt", ""))
        if zt == "2":
            break
        if zt == "3":
            raise NetdiskError("蓝奏云提取码不正确：" + str(d.get("info") or "请检查提取码"))
        if zt == "6":
            raise NetdiskError("蓝奏云分享不可用：" + str(d.get("info") or "文件夹已失效"))
        if zt != "1":
            if zt == "4":
                time.sleep(1.0)
                continue
            raise NetdiskError("蓝奏云文件夹列表获取失败：" + str(d.get("info") or "请稍后重试"))
        items = d.get("text") or []
        added = 0
        for it in items:
            fid2 = str(it.get("id") or "")
            if not fid2 or fid2 == "-1" or fid2 in seen:
                continue
            if str(it.get("t", "0")) == "1":  # promo row
                continue
            seen.add(fid2)
            name = str(it.get("name_all") or it.get("name") or fid2).replace("\x7f", "").strip()
            files.append(ShareFile(fid=fid2, name=name, size=_parse_size(str(it.get("size") or "")),
                                   updated=str(it.get("time") or "")))
            added += 1
        if len(items) < 50 or added == 0:
            break
    return files


def _lanzou_list(share_url: str, pwd: str = "") -> ShareListing:
    sess, text, final = _lanzou_fetch(share_url)
    _lanzou_check_dead(text)
    meta = _lanzou_page_meta(text, final)
    if _lanzou_needs_pwd(text) and not pwd:
        raise NetdiskError("此蓝奏云分享需要提取码，请在规则的“提取码”里填写")
    if meta["is_folder"]:
        files = _lanzou_list_folder(sess, text, final, pwd)
        if not files:
            raise NetdiskError("蓝奏云文件夹里没有文件")
        title = meta["title"] or "蓝奏云分享"
    else:
        if not meta["title"]:
            raise NetdiskError("蓝奏云分享页解析失败（未找到文件名）")
        files = [ShareFile(fid=meta["fid"], name=meta["title"], size=meta["size"])]
    return ShareListing(platform="lanzou", share_url=final, title=meta["title"] or "蓝奏云分享", files=files, pwd=pwd)


def _lanzou_direct(share_url: str, pwd: str, file: ShareFile) -> ResolvedDownload:
    # Step 1: open the share (or the folder entry page) to locate the download iframe.
    sess, text, final = _lanzou_fetch(share_url)
    _lanzou_check_dead(text)
    meta = _lanzou_page_meta(text, final)
    if meta["is_folder"]:
        if not re.match(r"^[A-Za-z0-9_-]+$", file.fid or ""):
            raise NetdiskError("蓝奏云文件 ID 异常")
        page_url = meta["origin"] + "/" + file.fid
        sess, text, final = _lanzou_fetch(page_url)
        _lanzou_check_dead(text)
        # folder entries lead to single-file pages (no share password needed there)
        pwd = ""
    elif _lanzou_needs_pwd(text) and not pwd:
        raise NetdiskError("此蓝奏云分享需要提取码，请在规则的“提取码”里填写")

    # Step 2: download iframe (same-site) holds the ajax parameters.
    work_html = text
    work_url = final
    iframe = _find_iframe(text, final)
    if iframe:
        ih = _host_of(iframe)
        if ih and not _is_lanzou_host(ih) and ih != _host_of(final):
            raise NetdiskError("蓝奏云下载页面地址异常，已中止")
        work_html, work_url = sess.fetch_page(iframe, referer=final)
        _lanzou_check_dead(work_html)

    # Step 3: parse sign/ajaxdata/kdns and POST downprocess.
    m = re.search(r"url\s*:\s*'([^']+)'", work_html)
    ajax_url = ""
    if m and "ajax" in m.group(1):
        ajax_url = urllib.parse.urljoin(work_url, m.group(1))
    if not ajax_url:
        m2 = re.search(r"(ajaxm|ajaxfiles|ajaxfile)\.php\?file=(\d+)", work_html) or \
            re.search(r"(ajaxm|ajaxfiles|ajaxfile)\.php\?file=(\d+)", text)
        if m2:
            ajax_url = urllib.parse.urljoin(final, f"/{m2.group(1)}.php?file={m2.group(2)}")
    if not ajax_url:
        raise NetdiskError("蓝奏云解析失败：未找到下载接口（可能页面已改版）")
    sign = _js_var(work_html, "wp_sign") or _js_var(work_html, "sign") or _js_var(text, "wp_sign") or _js_var(text, "sign")
    if not sign:
        m3 = re.search(r"name=[\"']sign[\"'][^>]*value=[\"']([^\"']+)[\"']", work_html)
        sign = m3.group(1) if m3 else ""
    if not sign:
        raise NetdiskError("蓝奏云分享页缺少下载参数（可能需要提取码或页面已改版）")
    fields: dict[str, str] = {"action": "downprocess", "sign": sign}
    if pwd:
        fields.update({"p": pwd, "kd": "1"})
    else:
        key = _js_var(work_html, "ajaxdata") or _js_var(work_html, "websignkey") or ""
        fields.update({
            "signs": _js_var(work_html, "signs") or key,
            "websignkey": key,
            "websign": _js_var(work_html, "websign"),
            "kd": _js_var(work_html, "kdns") or "1",
            "ves": "1",
        })
    status, hdrs, raw = sess.open(
        ajax_url, data=urllib.parse.urlencode(fields).encode(),
        headers={"Referer": work_url, "Origin": f"{urllib.parse.urlparse(work_url).scheme}://{urllib.parse.urlparse(work_url).netloc}",
                 "X-Requested-With": "XMLHttpRequest"},
    )
    try:
        d = json.loads(sess.text(status, hdrs, raw))
    except Exception as e:
        raise NetdiskError("蓝奏云下载接口未返回有效数据（可能请求过于频繁）") from e
    if str(d.get("zt")) != "1":
        info = str(d.get("inf") or d.get("info") or "")
        if "密码" in info or "提取码" in info:
            raise NetdiskError("蓝奏云提取码不正确：" + info)
        if "频繁" in info or "稍后" in info:
            raise NetdiskError("蓝奏云请求过于频繁，请稍后再试")
        raise NetdiskError("蓝奏云解析失败：" + (info or "请检查分享链接或提取码"))
    dom, rel = str(d.get("dom") or ""), str(d.get("url") or "")
    if not dom or not rel or rel.startswith("/") or "://" in rel:
        raise NetdiskError("蓝奏云返回的下载地址异常")
    jump = dom.rstrip("/") + "/file/" + rel

    # Step 4: request the node; solve its acw challenge, then read the 302 target.
    node_host = _host_of(jump)
    sess.set_cookie(node_host, "down_ip", "1")
    for _attempt in range(5):
        status, hdrs, raw = sess.open(jump, headers={"Referer": final, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
        if status in (301, 302, 303, 307, 308):
            loc = (hdrs.get("Location") or "").strip()
            if not loc:
                raise NetdiskError("蓝奏云下载地址跳转异常")
            final_link = urllib.parse.urljoin(jump, loc)
            if not re.match(r"^https?://", final_link, re.I):
                raise NetdiskError("蓝奏云返回的下载地址无效")
            return ResolvedDownload(
                url=final_link, filename=file.name, size=file.size,
                headers={"User-Agent": BROWSER_UA, "Referer": f"{urllib.parse.urlparse(final).scheme}://{urllib.parse.urlparse(final).netloc}/"},
            )
        if status == 200:
            text = sess.text(status, hdrs, raw)
            m = re.search(r"\barg1\s*=\s*'([0-9A-Fa-f]{40})'", text)
            if m and ("acw_sc__v2" in text or len(text) < 12000):
                sess.set_cookie(node_host, "acw_sc__v2", acw_sc_v2(m.group(1)))
                time.sleep(0.45)
                continue
            if "验证并下载" in text:
                raise NetdiskError("蓝奏云要求额外验证：请先用浏览器打开分享页完成验证，再重新检查")
            ct = (hdrs.get("Content-Type") or "").lower()
            if "html" not in ct:
                return ResolvedDownload(
                    url=jump, filename=file.name, size=file.size,
                    headers={"User-Agent": BROWSER_UA, "Referer": f"{urllib.parse.urlparse(final).scheme}://{urllib.parse.urlparse(final).netloc}/"},
                )
            raise NetdiskError("蓝奏云返回的是验证页面，未创建下载任务，请稍后重试")
        if status in (403, 404, 410):
            raise NetdiskError("蓝奏云下载地址已失效，请稍后重试")
        if status == 429:
            raise NetdiskError("蓝奏云请求过于频繁，请稍后再试")
        raise NetdiskError(f"蓝奏云下载节点返回异常（HTTP {status}）")
    raise NetdiskError("蓝奏云下载地址暂时不可用，请稍后重试")


# ================================================================== 123pan

_PAN123_SIGN_TABLE = "adefghlmyijnopkqrstubcvwsz"
_PAN123_DOWNLOAD_REFERER = "https://yun.123pan.cn/"


def _pan123_share_key(url: str) -> str:
    u = (url or "").strip()
    for pat in (
        r"123(?:pan|865|684|912)\.(?:com|cn)/s/([A-Za-z0-9-]+)",
        r"share\.123pan\.(?:cn|com)/123pan/([A-Za-z0-9-]+)",
        r"[/?&]sk=([A-Za-z0-9-]+)",
    ):
        m = re.search(pat, u, re.I)
        if m:
            return m.group(1)
    raise NetdiskError("无法从链接中识别 123 云盘分享码")


def _pan123_uuid() -> str:
    """Stable device id for 123pan (loginuuid header)."""
    key = "pan123Uuid"
    data = _read_settings_raw()
    val = str(data.get(key) or "")
    if re.fullmatch(r"[0-9a-fA-F]{32}", val):
        return val
    val = uuid.uuid4().hex
    _write_setting(key, val)
    return val


def _read_settings_raw() -> dict:
    try:
        p = settings_file()
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {}


def _write_setting(key: str, value: Any) -> None:
    """Persist a single key into settings.json without importing the UI settings class."""
    from wingetmate.core.settings import Settings

    s = Settings()
    s.set(key, value)


def pan123_token() -> str:
    return str(_read_settings_raw().get("pan123Token") or "").strip()


def _crc32_hex(text: str) -> str:
    return format(zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF, "x")


def _pan123_sign(path: str, ts: int | None = None) -> tuple[str, str]:
    """Return (auth-key, auth-value) headers for a 123pan request."""
    ts = int(ts if ts is not None else time.time())
    base = time.gmtime(ts + 57600)  # +16h, formatted as UTC YYYYMMDDHHmm
    minute = time.strftime("%Y%m%d%H%M", base)
    substituted = "".join(_PAN123_SIGN_TABLE[int(ch)] for ch in minute if ch.isdigit())
    auth_key = _crc32_hex(substituted)
    rnd = int.from_bytes(os.urandom(4), "big") % 10_000_000
    data = f"{ts}|{rnd}|{path}|web|3|{auth_key}"
    auth_value = f"{ts}-{rnd}-{_crc32_hex(data)}"
    return auth_key, auth_value


def _pan123_headers(token: str, path: str | None = None, platform: str = "web", app_version: str = "3") -> dict[str, str]:
    h = {
        "User-Agent": PAN123_WEB_UA,
        "Accept": "application/json, text/plain, */*",
        "platform": platform,
        "app-version": app_version,
        "loginuuid": _pan123_uuid(),
    }
    if path:
        ak, av = _pan123_sign(path)
        h["auth-key"] = ak
        h["auth-value"] = av
    if token:
        h["authorization"] = f"Bearer {token}"
    return h


def _pan123_get_page(share_key: str, pwd: str, parent_fid: str, page: int) -> tuple[list[dict], bool]:
    params = {
        "limit": "100", "next": "0", "orderBy": "file_name", "orderDirection": "asc",
        "shareKey": share_key, "ParentFileId": parent_fid, "Page": str(page),
    }
    if pwd:
        params["SharePwd"] = pwd
    url = "https://yun.123pan.cn/b/api/share/get?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": DART_UA, "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        raise NetdiskError(f"123 云盘列表请求失败（HTTP {e.code}）") from e
    except Exception as e:  # noqa: BLE001
        raise NetdiskError(f"无法连接 123 云盘：{_friendly_err(e)}") from e
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        raise NetdiskError("123 云盘返回了无法解析的内容") from e
    code = d.get("code", -1)
    if code != 0:
        msg = str(d.get("message") or "获取文件列表失败")
        if "密码" in msg or "提取" in msg:
            raise NetdiskError("123 云盘分享需要提取码，请在规则的“提取码”里填写（或检查是否正确）")
        if "失效" in msg or "过期" in msg or "取消" in msg:
            raise NetdiskError("123 云盘分享已失效：" + msg)
        raise NetdiskError(f"123 云盘：{msg}（code={code}）")
    data = d.get("data") or {}
    if data.get("Expired"):
        raise NetdiskError("123 云盘分享已失效")
    items = [x for x in (data.get("InfoList") or []) if isinstance(x, dict)]
    nxt = str(data.get("Next", "-1"))
    return items, nxt != "-1"



def _pan123_list(share_url: str, pwd: str = "") -> ShareListing:
    share_key = _pan123_share_key(share_url)
    files: list[ShareFile] = []
    title = ""

    def walk(parent_fid: str, prefix: str, depth: int) -> None:
        nonlocal title
        page = 1
        while page <= 50:
            items, has_next = _pan123_get_page(share_key, pwd, parent_fid, page)
            if not items:
                break
            for it in items:
                name = str(it.get("FileName") or "").strip()
                if not name:
                    continue
                is_dir = int(it.get("Type") or 0) == 1
                if is_dir:
                    if depth < 4:
                        walk(str(it.get("FileId") or ""), f"{prefix}/{name}".strip("/"), depth + 1)
                    continue
                if not title and not prefix:
                    title = name
                files.append(ShareFile(
                    fid=str(it.get("FileId") or ""), name=name, size=int(it.get("Size") or 0),
                    path=prefix, updated=str(it.get("UpdateAt") or ""),
                    extra={"s3": str(it.get("S3KeyFlag") or ""), "etag": str(it.get("Etag") or ""),
                           "node": str(it.get("StorageNode") or "")},
                ))
            if not has_next:
                break
            page += 1

    walk("0", "", 0)
    if not files:
        raise NetdiskError("123 云盘分享里没有找到文件")
    return ShareListing(platform="pan123", share_url=share_url, title=title or share_key, files=files, pwd=pwd)




def _pan123_decode_url(download_url: str) -> str:
    """Decode the wrapped DownloadURL into a real URL (`download-v2?params=` or plain base64)."""
    s = (download_url or "").strip()
    if "://" not in s:
        try:
            pad = "=" * (-len(s) % 4)
            out = base64.b64decode(s + pad).decode("utf-8", "replace")
            return out if out.lower().startswith("http") else ""
        except Exception:
            return ""
    i = s.find("params=")
    if i < 0:
        return s
    p = s[i + len("params="):].split("&", 1)[0]
    try:
        p = urllib.parse.unquote(p)
    except Exception:
        pass
    p = p.replace("-", "+").replace("_", "/")
    try:
        out = base64.b64decode(p + "=" * (-len(p) % 4)).decode("utf-8", "replace")
        return out if out.lower().startswith("http") else s
    except (binascii.Error, Exception):
        return s


def _pan123_follow_redirects(url: str) -> str:
    cur = url
    for _ in range(5):
        try:
            req = urllib.request.Request(cur, headers={
                "User-Agent": DART_UA, "Referer": _PAN123_DOWNLOAD_REFERER, "Accept": "*/*",
            })
            with urllib.request.urlopen(req, timeout=30) as r:
                length = r.headers.get("Content-Length")
                ctype = (r.headers.get("Content-Type") or "").lower()
                if length is not None and length.isdigit() and int(length) > 8192:
                    return cur
                raw = r.read(8192)
                if not (ctype.startswith("application/json") or raw.lstrip().startswith(b"{")):
                    return cur
                try:
                    d = json.loads(raw.decode("utf-8", "replace"))
                except Exception:
                    return cur
                nxt = str(((d.get("data") or {}) if isinstance(d.get("data"), dict) else {}).get("redirect_url") or "")
                if nxt.startswith("http"):
                    cur = nxt
                    continue
                return cur
        except Exception:
            return cur
    return cur


def _pan123_download(share_url: str, file: ShareFile, token: str = "") -> ResolvedDownload:
    share_key = _pan123_share_key(share_url)
    token = (token or pan123_token() or "").strip()
    if not token:
        raise NetdiskError("123 云盘需要登录后才能获取下载直链：请打开「设置 → 网盘账号」登录 123 云盘（或粘贴 Token）")
    extra = file.extra or {}
    body = json.dumps({
        "ShareKey": share_key,
        "FileID": file.fid,
        "S3KeyFlag": str(extra.get("s3") or ""),
        "Size": int(file.size or 0),
        "Etag": str(extra.get("etag") or ""),
    })
    path = "/b/api/share/download/info"
    headers = _pan123_headers(token, path, platform="android", app_version="39")
    headers["Content-Type"] = "application/json;charset=UTF-8"
    req = urllib.request.Request("https://www.123865.com" + path, data=body.encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        raise NetdiskError(f"123 云盘下载接口请求失败（HTTP {e.code}）{('：' + detail) if detail else ''}") from e
    except Exception as e:  # noqa: BLE001
        raise NetdiskError(f"无法连接 123 云盘下载接口：{_friendly_err(e)}") from e
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        raise NetdiskError("123 云盘下载接口返回了无法解析的内容") from e
    code = d.get("code", -1)
    if code != 0:
        msg = str(d.get("message") or "获取下载链接失败")
        if code == 5112 or "登录" in msg or "付费" in msg:
            raise NetdiskError("123 云盘要求登录后才能下载：" + msg + "。请到「设置 → 网盘账号」登录 123 云盘（或粘贴 Token）")
        if "失效" in msg or "过期" in msg:
            raise NetdiskError("123 云盘分享已失效：" + msg)
        raise NetdiskError(f"123 云盘：{msg}（code={code}）")
    data = d.get("data") or {}
    wrapped = str(data.get("DownloadURL") or "")
    if not wrapped:
        raise NetdiskError("123 云盘没有返回下载地址（可能该文件需要付费或已被限制）")
    real = _pan123_decode_url(wrapped)
    if not real:
        raise NetdiskError("123 云盘返回的下载地址无法解码")
    real = _pan123_follow_redirects(real)
    return ResolvedDownload(
        url=real, filename=file.name, size=file.size,
        headers={"User-Agent": PAN123_WEB_UA, "Referer": _PAN123_DOWNLOAD_REFERER},
    )


def login_pan123(account: str, password: str) -> str:
    """Sign in to 123pan with account/password; returns the authorToken (JWT)."""
    account = (account or "").strip()
    if not account or not password:
        raise NetdiskError("请输入 123 云盘账号和密码")
    body = json.dumps({"passport": account, "password": password, "remember": False})
    headers = {
        "User-Agent": PAN123_WEB_UA,
        "Content-Type": "application/json;charset=UTF-8",
        "platform": "web",
        "app-version": "132",
        "loginuuid": _pan123_uuid(),
        "Origin": "https://user.123pan.cn",
        "Referer": "https://user.123pan.cn/",
        "Accept": "application/json, text/plain, */*",
    }
    req = urllib.request.Request("https://user.123pan.cn/api/user/sign_in", data=body.encode("utf-8"), headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except Exception:
            raw = b""
        if not raw:
            raise NetdiskError(f"123 云盘登录请求失败（HTTP {e.code}）") from e
    except Exception as e:  # noqa: BLE001
        raise NetdiskError(f"无法连接 123 云盘登录服务：{_friendly_err(e)}") from e
    try:
        d = json.loads(raw.decode("utf-8", "replace"))
    except Exception as e:
        raise NetdiskError("123 云盘登录接口返回了无法解析的内容（可能触发了人机验证）") from e
    code = d.get("code", -1)
    token = str(((d.get("data") or {}) if isinstance(d.get("data"), dict) else {}).get("token") or "")
    if code == 200 and len(token) > 20:
        return token
    msg = str(d.get("message") or "账号或密码不正确")
    raise NetdiskError("123 云盘登录失败：" + msg)


# ================================================================== public API

def list_share(url: str, pwd: str = "", platform: str = "") -> ShareListing:
    plat = platform if platform in supported_platforms() else platform_of(url)
    if plat == "ilanzou":
        raise NetdiskError("蓝奏云优享版（ilanzou）需要登录，暂不支持")
    if plat == "lanzou":
        return _lanzou_list(url, pwd)
    if plat == "pan123":
        return _pan123_list(url, pwd)
    raise NetdiskError(f"无法识别的网盘分享链接：{url[:80]}")


def resolve_download(url: str, pwd: str, file: ShareFile, platform: str = "", token: str = "") -> ResolvedDownload:
    plat = platform if platform in supported_platforms() else platform_of(url)
    if plat == "lanzou":
        # Lanzou occasionally rate-limits / re-challenges bursty requests: retry a couple of times.
        last: NetdiskError | None = None
        for attempt in range(3):
            try:
                return _lanzou_direct(url, pwd, file)
            except NetdiskError as e:
                last = e
                if attempt < 2 and any(k in str(e) for k in ("频繁", "人机校验", "暂时不可用", "稍后")):
                    time.sleep(1.2)
                    continue
                raise
        raise last if last else NetdiskError("蓝奏云解析失败")
    if plat == "pan123":
        return _pan123_download(url, file, token=token)
    raise NetdiskError(f"无法识别的网盘分享链接：{url[:80]}")
