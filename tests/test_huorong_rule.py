"""Huorong (火绒安全软件) seed rule: JSON escaping, live check and auto-update guard.

Run with: python tests/test_huorong_rule.py
"""
import os
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_huorong"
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

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "huorong"))
EXPECTED_URL = "https://down-tencent.huorong.cn/sysdiag-all-x64-6.0.13.5-2026.12.22.1.exe"

# Raw JSON shape returned by https://www.huorong.cn/product/versionShow60.php:
# slashes inside URLs are escaped as \/ — the engine must normalise them.
LOCAL_JSON = (
    '{"request_type":1,"virusVersion":"2026.12.22.1","version":"6.0.13.5",'
    '"x64UrlAll":"https:\\/\\/down-tencent.huorong.cn\\/sysdiag-all-x64-6.0.13.5-2026.12.22.1.exe"}'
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
    assert SEED.installer_type == "exe" and SEED.silent_args == ""
    assert SEED.auto_update is False and SEED.require_signature is True

    print("== 2. JSON \\/ unescape + no-silent auto guard (local server) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    local = Rule.from_dict(SEED.to_dict())
    local.id = "huorong-local"
    local.page_url = base + "/versionShow60.php"
    local.version_regex = r'"version"\s*:\s*"([\d.]+)"'
    local.download_regex = r'"x64UrlAll"\s*:\s*"(https:\\/\\/[^"]+?\.exe)"'
    st = RuleEngine.check(local, apps=[])
    print("  state:", st.state, "| latest:", st.latest, "| url:", st.download_url, "| err:", st.error)
    assert st.state == "not_installed", st.error
    assert st.latest == "6.0.13.5"
    assert st.download_url == EXPECTED_URL, st.download_url
    res = RuleEngine.apply(local, auto=True, apps=[])
    print("  auto apply without silent args -> ok:", res.ok, "| msg:", res.message)
    assert res.ok is False and "静默" in res.message
    srv.shutdown()

    print("== 3. live check against huorong.cn ==")
    apps = registry.list_installed(refresh=True)
    live = RuleEngine.check(SEED, apps=apps)
    print("  state:", live.state, "| latest:", live.latest, "| installed:", live.installed,
          "| name:", live.installed_name, "| src:", live.installed_source, "| err:", live.error)
    print("  note:", live.note)
    print("  url:", live.download_url)
    assert live.state in ("update", "current"), (live.state, live.error)
    assert live.download_url.startswith("https://down-tencent.huorong.cn/sysdiag-all-x64-")
    assert live.download_url.endswith(".exe")
    hits = [a for a in apps if a.name == "火绒安全软件"]
    if hits:
        assert live.installed == max((a.version for a in hits), key=lambda v: tuple(int(x) for x in v.split(".")))
        assert live.installed_name == "火绒安全软件" and live.installed_source == "registry"
    print("HUORONG RULE TESTS PASSED")


if __name__ == "__main__":
    main()
