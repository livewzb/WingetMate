"""捷传（biandangroup/JCTP on GitCode）seed rule tests.

Covers: rule shape (wizard-mode installer, per-user, GitCode Releases API), picking the
Windows x64 asset out of a release that also lists Android APKs and source archives,
display-name regex against the registry entry, and a live check against the GitCode API.
Nothing is executed or installed.

Run with: python tests/test_jiechuan_rule.py
"""
import os
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_jiechuan"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core import registry
from wingetmate.core.models import Rule
from wingetmate.core.rules import RuleEngine, validate_rule
from wingetmate.core.seed import DEFAULT_RULES

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "jiechuan"))

# A release JSON shaped like GitCode's, with the APK and source archives listed first.
LOCAL_JSON = (
    '{"tag_name":"v3.20","release_status":"latest","prerelease":false,'
    '"assets":['
    '{"name":"v3.20.zip","type":"source","browser_download_url":"https://raw.gitcode.com/biandangroup/JCTP/archive/refs/heads/v3.20.zip"},'
    '{"name":"JieChuan-3.20.2007101-android-arm64-v8a-sdk26.apk","type":"attach",'
    '"browser_download_url":"https://gitcode.com/biandangroup/JCTP/releases/download/v3.20/JieChuan-3.20.2007101-android-arm64-v8a-sdk26.apk"},'
    '{"name":"Jiechuan-3.20.41001-win-x64.exe","type":"attach",'
    '"browser_download_url":"https://gitcode.com/biandangroup/JCTP/releases/download/v3.20/Jiechuan-3.20.41001-win-x64.exe"}'
    ']}'
)
EXPECTED_LOCAL_URL = (
    "https://gitcode.com/biandangroup/JCTP/releases/download/v3.20/Jiechuan-3.20.41001-win-x64.exe"
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        body = LOCAL_JSON.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    print("== 1. validate seed rule ==")
    errs = validate_rule(SEED)
    print("  errors:", errs)
    assert errs == []
    assert SEED.installer_type == "exe"
    # The installer is a hand-rolled WPF wizard without documented silent flags:
    # must stay in wizard mode and be excluded from auto-update.
    assert (SEED.silent_args or "").strip() == "" and SEED.auto_update is False
    assert SEED.elevate is False and SEED.require_signature is False
    assert "update.biandangroup.com" in SEED.page_url and "jiechuan" in SEED.page_url
    assert r"gitcode\.com/biandangroup/JCTP" in SEED.download_regex

    print("== 2. Windows asset picked, APK/source skipped (local server) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    local = Rule.from_dict(SEED.to_dict())
    local.id = "jiechuan-local"
    local.page_url = f"http://127.0.0.1:{srv.server_address[1]}/latest"
    st = RuleEngine.check(local, apps=[])
    print("  state:", st.state, "| latest:", st.latest, "| url:", st.download_url, "| err:", st.error)
    assert st.state == "not_installed", st.error
    assert st.latest == "3.20" and st.download_url == EXPECTED_LOCAL_URL, (st.latest, st.download_url)
    srv.shutdown()

    print("== 3. display-name / publisher regex ==")
    rx = re.compile(SEED.detect_name_regex, re.I)
    assert rx.search("捷传")
    for other in ("捷传小助手", "捷传网页版", "极速传输"):
        assert not rx.search(other), other
    assert "扁担" in SEED.detect_publisher and "扁担" in "南京扁担软件有限公司"
    print(" ok")

    print("== 4. live check against GitCode Releases API ==")
    apps = registry.list_installed(refresh=True)
    live = RuleEngine.check(SEED, apps=apps)
    print("  state:", live.state, "| latest:", live.latest, "| installed:", live.installed,
          "| name:", live.installed_name, "| src:", live.installed_source, "| err:", live.error)
    print("  note:", live.note)
    print("  url:", live.download_url)
    assert live.state in ("update", "current", "not_installed"), (live.state, live.error)
    assert re.fullmatch(r"\d+(?:\.\d+)+", live.latest or ""), live.latest
    assert re.search(r"/Jie[Cc]huan-[\d.]+\.\d+-win-x64\.exe$", live.download_url or ""), live.download_url
    hits = [a for a in apps if a.name == "捷传" and "扁担" in (a.publisher or "")]
    if hits:
        assert live.installed_name == "捷传" and live.installed_source == "registry"
        print("  registry hit:", hits[0].version, "->", live.state)
    print("JIECHUAN RULE TESTS PASSED")


if __name__ == "__main__":
    main()
