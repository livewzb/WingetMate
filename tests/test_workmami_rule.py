"""WorkMami（Tauri 绿色单文件应用，portable 规则）seed rule tests.

Covers: seed shape (portable + installDir, no detect fields, no Authenticode signature,
autoUpdate on), validate_rule, GitHub Releases API regex (local stub: version / download
URL pick the Windows x64 asset only, excluding dmg/deb), local check via a stub server,
portable single-exe apply from the stub payload (places the exe + marker, no registry
needed), and a live check against the real GitHub API.

Nothing is installed into %LOCALAPPDATA%: apply tests redirect installDir into a temp dir.

Run with: python tests/test_workmami_rule.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_workmami"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core.models import Rule
from wingetmate.core.rules import RuleEngine, validate_rule
from wingetmate.core.seed import DEFAULT_RULES

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "workmami"))

# A trimmed GitHub releases/latest response: macOS dmg and Linux deb assets come first,
# the Windows x64 exe last — the regex must pick only the Windows exe.
LOCAL_JSON = json.dumps({
    "tag_name": "v0.9.9",
    "name": "WorkMami v0.9.9",
    "assets": [
        {"name": "WorkMami_0.9.9_aarch64.dmg",
         "browser_download_url": "https://github.com/majiabin2020/WorkMami-Release/releases/download/v0.9.9/WorkMami_0.9.9_aarch64.dmg"},
        {"name": "WorkMami_0.9.9_amd64.deb",
         "browser_download_url": "https://github.com/majiabin2020/WorkMami-Release/releases/download/v0.9.9/WorkMami_0.9.9_amd64.deb"},
        {"name": "WorkMami_0.9.9_x64.dmg",
         "browser_download_url": "https://github.com/majiabin2020/WorkMami-Release/releases/download/v0.9.9/WorkMami_0.9.9_x64.dmg"},
        {"name": "WorkMami_0.9.9_win_x64.exe",
         "browser_download_url": "https://github.com/majiabin2020/WorkMami-Release/releases/download/v0.9.9/WorkMami_0.9.9_win_x64.exe"},
    ],
}, ensure_ascii=False)

DUMMY_EXE = b"MZ" + b"\x90" * 8192


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/releases"):
            body = LOCAL_JSON.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
        else:
            body = DUMMY_EXE
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    global LOCAL_JSON
    print("== 1. seed rule shape ==")
    errs = validate_rule(SEED)
    print("  errors:", errs)
    assert errs == []
    assert SEED.installer_type == "portable"
    assert SEED.install_dir == r"{portableDir}\WorkMami"
    assert SEED.detect_name_regex == "" and SEED.detect_file == ""
    assert SEED.require_signature is False and SEED.elevate is False
    assert SEED.auto_update is True
    assert "WorkMami-Release" in SEED.page_url and SEED.download_url == ""
    assert "win_x64" in SEED.download_regex and "dmg" not in SEED.download_regex
    print("  ok")

    print("== 2. portable validation ==")
    no_dir = Rule.from_dict(SEED.to_dict()); no_dir.install_dir = ""
    e = validate_rule(no_dir)
    assert any("解压目录" in x for x in e), e
    no_dl = Rule.from_dict(SEED.to_dict()); no_dl.download_regex = ""
    e = validate_rule(no_dl)
    assert any("下载链接正则" in x for x in e), e
    print("  ok")

    print("== 3. GitHub API regex picks the Windows x64 exe only ==")
    mv = re.search(SEED.version_regex, LOCAL_JSON, re.I | re.S)
    print("  version:", mv.group(1) if mv else None)
    assert mv and mv.group(1) == "0.9.9", mv and mv.group(1)
    urls = [m.group(1) for m in re.finditer(SEED.download_regex, LOCAL_JSON, re.I | re.S)]
    print("  urls:", urls)
    assert urls == ["https://github.com/majiabin2020/WorkMami-Release/releases/download/v0.9.9/WorkMami_0.9.9_win_x64.exe"], urls
    print("  ok")

    print("== 4. local check + portable single-exe apply (stub server) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    tmp = tempfile.mkdtemp(prefix="wm_workmami_")
    try:
        local = Rule.from_dict(SEED.to_dict())
        local.id = "workmami-local"
        local.page_url = base + "/releases/latest"
        local.download_regex = r'"browser_download_url"\s*:\s*"(http://127\.0\.0\.1:\d+/dl/WorkMami_[\d.]+_win_x64\.exe)"'
        local.install_dir = os.path.join(tmp, "Programs", "WorkMami")
        # switch the stub to hand out local URLs
        LOCAL_JSON = LOCAL_JSON.replace(
            "https://github.com/majiabin2020/WorkMami-Release/releases/download/v0.9.9/", base + "/dl/")
        st = RuleEngine.check(local, apps=[])
        print("  state:", st.state, "latest:", st.latest, "url:", st.download_url, "| note:", st.note)
        assert st.state == "not_installed" and st.latest == "0.9.9", (st.state, st.error)
        assert st.download_url == base + "/dl/WorkMami_0.9.9_win_x64.exe"

        res = RuleEngine.apply(local, apps=[])
        print("  apply:", res.ok, res.skipped, res.message)
        assert res.ok and not res.skipped, res.message
        placed = Path(local.install_dir) / "WorkMami_0.9.9_win_x64.exe"
        assert placed.is_file() and placed.read_bytes() == DUMMY_EXE
        marker = json.loads((Path(local.install_dir) / ".wingetmate-portable.json").read_text(encoding="utf-8"))
        assert marker["version"] == "0.9.9" and marker["mainExe"] == "WorkMami_0.9.9_win_x64.exe", marker

        st2 = RuleEngine.check(local, apps=[])
        print("  after install:", st2.state, "installed:", st2.installed, "source:", st2.installed_source)
        assert st2.state == "current" and st2.installed == "0.9.9" and st2.installed_source == "portable"
        print("  ok")
    finally:
        srv.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)

    print("== 5. live check (real GitHub API) ==")
    try:
        st = RuleEngine.check(SEED)
        print("  state:", st.state, "latest:", st.latest, "installed:", st.installed,
              "url:", st.download_url, "| note:", st.note)
        assert st.state in ("current", "update", "not_installed"), (st.state, st.error)
        assert not st.error, st.error
        assert re.match(r"^\d+\.\d+\.\d+$", st.latest or ""), st.latest
        assert st.download_url.endswith(f"/WorkMami_{st.latest}_win_x64.exe"), st.download_url
        print("  ok")
    except AssertionError:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"  SKIP live check (network): {type(e).__name__}: {str(e)[:90]}")

    print("WORKMAMI RULE TESTS PASSED")


if __name__ == "__main__":
    main()
