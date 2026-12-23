"""Tiny HTTP helpers built on the standard library."""
from __future__ import annotations

import gzip
import hashlib
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path
from typing import Callable

UA = "WingetMate/1.7 (Windows NT 10.0; Win64; x64)"
MAX_PAGE_BYTES = 8 * 1024 * 1024


class NetError(Exception):
    pass


def _friendly_reason(exc: BaseException) -> str:
    text = str(exc)
    if "10054" in text or "10060" in text or "timed out" in text.lower():
        return "连接超时或被重置"
    if "Name or service not known" in text or "getaddrinfo" in text or "11001" in text:
        return "域名解析失败"
    if "CERTIFICATE_VERIFY_FAILED" in text:
        return "HTTPS 证书校验失败"
    return text[:160]


def _open(url: str, timeout: float, accept_encoding: bool = True,
          extra_headers: dict[str, str] | None = None):
    try:
        url = urllib.parse.quote(url.strip(), safe=":/?&=#%+@[]!$&'()*;,~.-_")
    except Exception:
        pass
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/json,application/octet-stream;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if accept_encoding:
        headers["Accept-Encoding"] = "gzip, deflate"
    if extra_headers:
        headers.update({k: v for k, v in extra_headers.items() if v})
    req = urllib.request.Request(url, headers=headers)
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        raise NetError(f"HTTP {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise NetError(f"无法连接：{_friendly_reason(e.reason) if isinstance(e.reason, BaseException) else str(e.reason)[:160]}") from e
    except TimeoutError as e:
        raise NetError("连接超时") from e
    except Exception as e:  # noqa: BLE001
        raise NetError(_friendly_reason(e)) from e


def _decode_body(data: bytes, encoding: str) -> bytes:
    enc = (encoding or "").lower()
    try:
        if "gzip" in enc:
            return gzip.decompress(data)
        if "deflate" in enc:
            try:
                return zlib.decompress(data)
            except zlib.error:
                return zlib.decompress(data, -zlib.MAX_WBITS)
    except Exception:
        return data
    return data


def _guess_text(data: bytes, headers) -> str:
    candidates: list[str] = []
    ct = ""
    try:
        ct = headers.get("Content-Type", "") or ""
    except Exception:
        pass
    m = re.search(r"charset=[\"']?([\w\-]+)", ct, re.I)
    if m:
        candidates.append(m.group(1))
    m2 = re.search(rb"<meta[^>]+charset=[\"']?([\w\-]+)", data[:8192], re.I)
    if m2:
        try:
            candidates.append(m2.group(1).decode("ascii", "ignore"))
        except Exception:
            pass
    candidates += ["utf-8", "gb18030"]
    seen = set()
    for cs in candidates:
        cs = cs.strip().lower()
        if not cs or cs in seen:
            continue
        seen.add(cs)
        try:
            return data.decode(cs)
        except (LookupError, UnicodeDecodeError):
            continue
    return data.decode("utf-8", "replace")


def fetch_bytes(url: str, timeout: float = 30, max_bytes: int = MAX_PAGE_BYTES,
                extra_headers: dict[str, str] | None = None):
    """GET a page as bytes, retrying transient connection failures.

    Sites behind flaky routes (GitHub API, CDN edges) sometimes drop the TLS
    connection mid-handshake (SSL UNEXPECTED_EOF / connection reset); a quick
    retry usually succeeds, so page checks survive one-off network hiccups.
    HTTP status errors (404/418/503...) are NOT retried — they are permanent.
    """
    attempts = 0
    delays = (1.2, 2.4)
    while True:
        try:
            return _fetch_bytes_once(url, timeout=timeout, max_bytes=max_bytes,
                                     extra_headers=extra_headers)
        except (NetError, TimeoutError, ConnectionError) as e:
            msg = str(e)
            transient = (isinstance(e, (TimeoutError, ConnectionError))
                         or "无法连接" in msg or "连接超时" in msg
                         or "timed out" in msg.lower() or "reset" in msg.lower()
                         or "EOF" in msg)
            if not transient or attempts >= len(delays):
                raise
            time.sleep(delays[attempts])
            attempts += 1


def _fetch_bytes_once(url: str, timeout: float, max_bytes: int,
                      extra_headers: dict[str, str] | None):
    with _open(url, timeout, accept_encoding=True, extra_headers=extra_headers) as resp:
        final_url = resp.geturl()
        headers = resp.headers
        chunks: list[bytes] = []
        total = 0
        while True:
            part = resp.read(65536)
            if not part:
                break
            chunks.append(part)
            total += len(part)
            if total > max_bytes:
                raise NetError("页面内容过大（超过 8 MB），请改用更直接的下载地址")
        raw = _decode_body(b"".join(chunks), headers.get("Content-Encoding", ""))
        return final_url, headers, raw


def fetch_text(url: str, timeout: float = 30) -> tuple[str, str]:
    final_url, headers, raw = fetch_bytes(url, timeout=timeout)
    return final_url, _guess_text(raw, headers)


def download_file(url: str, dest: Path, progress: Callable[[str], None] | None = None,
                  timeout: float = 120, label: str = "",
                  headers: dict[str, str] | None = None) -> tuple[int, str]:
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    h = hashlib.sha256()
    got = 0
    try:
        with _open(url, timeout, accept_encoding=False, extra_headers=headers) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            last_pct = -10
            with open(part, "wb") as fh:
                while True:
                    chunk = resp.read(256 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if progress:
                        if total > 0:
                            pct = int(got * 100 / total)
                            if pct >= last_pct + 5 or pct >= 100:
                                last_pct = pct
                                progress(f"正在下载{label}… {pct}% ({got / 1048576:.1f}/{total / 1048576:.1f} MB)")
                        elif got % (5 * 1024 * 1024) < 256 * 1024:
                            progress(f"正在下载{label}… {got / 1048576:.1f} MB")
        if got == 0:
            raise NetError("下载到的文件为空")
        if total > 0 and got < total:
            # server closed the connection early (flaky routes do this mid-transfer);
            # never promote a truncated download to the final file
            raise NetError(f"下载不完整：只收到 {got / 1048576:.1f} MB / {total / 1048576:.1f} MB，"
                           "连接被中途断开，请稍后重试")
        os.replace(part, dest)
        return got, h.hexdigest()
    except NetError:
        _safe_remove(part)
        raise
    except Exception as e:  # noqa: BLE001
        _safe_remove(part)
        raise NetError(f"下载失败：{_friendly_reason(e)}") from e


def _safe_remove(path: Path) -> None:
    try:
        if path.exists():
            path.unlink()
    except Exception:
        pass


def filename_from_url(url: str, fallback: str) -> str:
    try:
        path = urllib.parse.urlparse(url).path
        name = os.path.basename(path)
    except Exception:
        name = ""
    name = re.sub(r"[^\w.\- ()\u4e00-\u9fff]+", "_", name).strip(" .")
    return name or fallback
