"""Single-exe portable support (1.8.3): a `portable` rule may ship a single .exe.

Covers: the single-exe path (place exe into installDir + marker, replace the previous
versioned exe, reject non-exe payloads, reject unmanaged non-empty dirs) and the
Content-Length completeness guard in net.download_file (truncated downloads must never
be promoted to the final file). Uses anonymous rules — no seed/network needed.

Run with: python tests/test_single_exe_portable.py
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_single_exe"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core import net
from wingetmate.core.models import Rule
from wingetmate.core.rules import _apply_portable_single_exe

DUMMY_EXE = b"MZ" + b"\x90" * 2048


def main() -> None:
    base = tempfile.mkdtemp(prefix="wm_single_")
    try:
        rule = Rule(
            id="single", name="单文件绿色测试", homepage="https://example.com",
            page_url="https://example.com/", download_url="https://example.com/app.exe",
            installer_type="portable", silent_args="",
            install_dir=os.path.join(base, "Programs", "SingleApp"),
            require_signature=False, auto_update=True, enabled=True,
        )
        payload = os.path.join(base, "SingleApp_0.2.0_win_x64.exe")
        Path(payload).write_bytes(DUMMY_EXE)
        res = _apply_portable_single_exe(rule, Path(payload), "0.2.0", lambda m: None, lambda m: None)
        assert res.ok, res.message
        inst = Path(rule.install_dir)
        placed = inst / "SingleApp_0.2.0_win_x64.exe"
        assert placed.is_file() and placed.read_bytes() == DUMMY_EXE
        assert (inst / ".wingetmate-portable.json").is_file()
        marker = __import__("json").loads((inst / ".wingetmate-portable.json").read_text(encoding="utf-8"))
        assert marker["version"] == "0.2.0" and marker["mainExe"] == "SingleApp_0.2.0_win_x64.exe"
        print(" ok  (single-exe placed + marker)")

        # newer release replaces the old versioned exe
        payload2 = os.path.join(base, "SingleApp_0.3.0_win_x64.exe")
        Path(payload2).write_bytes(DUMMY_EXE + b"\x00")
        res2 = _apply_portable_single_exe(rule, Path(payload2), "0.3.0", lambda m: None, lambda m: None)
        assert res2.ok, res2.message
        assert not placed.is_file() and (inst / "SingleApp_0.3.0_win_x64.exe").is_file()
        print(" ok  (old versioned exe replaced)")

        # non-exe payloads rejected (html, wrong suffix)
        fake = os.path.join(base, "fake.exe")
        Path(fake).write_bytes(b"<html>not an exe</html>" * 100)
        assert not _apply_portable_single_exe(rule, Path(fake), "0.4.0", lambda m: None, lambda m: None).ok
        html = os.path.join(base, "page.html")
        Path(html).write_text("<html></html>" * 50, encoding="utf-8")
        assert not _apply_portable_single_exe(rule, Path(html), "0.4.0", lambda m: None, lambda m: None).ok
        print(" ok  (non-exe rejected)")

        # unmanaged non-empty target dir must not be touched
        other = os.path.join(base, "userdir")
        os.makedirs(other)
        Path(other, "important.txt").write_text("keep me", encoding="utf-8")
        r2 = Rule.from_dict(rule.to_dict())
        r2.install_dir = other
        res3 = _apply_portable_single_exe(r2, Path(payload2), "0.3.0", lambda m: None, lambda m: None)
        assert not res3.ok and "不是 WingetMate 管理" in res3.message
        assert Path(other, "important.txt").read_text(encoding="utf-8") == "keep me"
        print(" ok  (unmanaged dir protected)")

        # truncated download must not be promoted (Content-Length guard)
        class _FakeResp:
            def __init__(self, total):
                self.headers = {"Content-Length": str(total)}
                self._n = 0

            def read(self, n):
                if self._n >= 4096:
                    return b""
                chunk_n = min(n, 4096 - self._n)
                self._n += chunk_n
                return b"MZ" + b"\x00" * (chunk_n - 2)

            def geturl(self):
                return "http://stub/"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        orig = net._open
        net._open = lambda *a, **k: _FakeResp(total=10 * 1024 * 1024)
        try:
            dest = DATA / "dl" / "stub.exe"
            try:
                net.download_file("http://stub/x.exe", dest)
                raise AssertionError("truncated download must raise")
            except net.NetError as e:
                assert "下载不完整" in str(e), str(e)
            assert not dest.exists()
            print(" ok  (truncated download rejected)")
        finally:
            net._open = orig
    finally:
        shutil.rmtree(base, ignore_errors=True)

    print("SINGLE-EXE PORTABLE TESTS PASSED")


if __name__ == "__main__":
    main()
