"""云析 YunX-Desktop（tidain/YunX-Desktop）seed rule tests.

Covers: rule shape (Inno Setup per-user installer from the repo's .iss, standard silent
flags, unsigned build), picking the setup exe out of a release that also ships a portable
zip, display-name/publisher regex, and a live check against the GitHub Releases API.
Nothing is executed or installed.

Run with: python tests/test_yunx_rule.py
"""
import os
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_yunx"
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

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "yunxdesktop"))

# A release JSON shaped like GitHub's, with the portable zip listed before the setup exe.
LOCAL_JSON = (
    '{"tag_name": "v2.10", "assets": ['
    '{"name": "YunX-Desktop-v2.10-win64-portable.zip",'
    ' "browser_download_url": "https://github.com/tidain/YunX-Desktop/releases/download/v2.10/YunX-Desktop-v2.10-win64-portable.zip"},'
    '{"name": "YunX-Desktop-setup-2.10.exe",'
    ' "browser_download_url": "https://github.com/tidain/YunX-Desktop/releases/download/v2.10/YunX-Desktop-setup-2.10.exe"},'
    '{"name": "Source code (zip)",'
    ' "browser_download_url": "https://github.com/tidain/YunX-Desktop/archive/refs/tags/v2.10.zip"}'
    ']}'
)
EXPECTED_LOCAL_URL = (
    "https://github.com/tidain/YunX-Desktop/releases/download/v2.10/YunX-Desktop-setup-2.10.exe"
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
    args = SEED.silent_args.split()
    # Inno Setup flags from installer/YunX-Desktop.iss; per-user install (PrivilegesRequired=lowest).
    assert "/VERYSILENT" in args and "/SUPPRESSMSGBOXES" in args and "/NORESTART" in args
    assert SEED.elevate is False and SEED.auto_update is True and SEED.require_signature is False
    assert SEED.detect_name_regex == "^云析$" and SEED.detect_publisher == "YunX-Desktop"

    print("== 2. setup exe picked, portable zip skipped (local server) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    local = Rule.from_dict(SEED.to_dict())
    local.id = "yunxdesktop-local"
    local.page_url = f"http://127.0.0.1:{srv.server_address[1]}/latest"
    st = RuleEngine.check(local, apps=[])
    print("  state:", st.state, "| latest:", st.latest, "| url:", st.download_url, "| err:", st.error)
    assert st.state == "not_installed", st.error
    assert st.latest == "2.10" and st.download_url == EXPECTED_LOCAL_URL, (st.latest, st.download_url)
    srv.shutdown()

    print("== 3. display-name / publisher regex ==")
    rx = re.compile(SEED.detect_name_regex, re.I)
    assert rx.search("云析")
    for other in ("云析网页版", "云析助手", "云析安卓版"):
        assert not rx.search(other), other
    print(" ok")

    print("== 4. live check against GitHub Releases API ==")
    apps = registry.list_installed(refresh=True)
    live = RuleEngine.check(SEED, apps=apps)
    print("  state:", live.state, "| latest:", live.latest, "| installed:", live.installed,
          "| name:", live.installed_name, "| src:", live.installed_source, "| err:", live.error)
    print("  note:", live.note)
    print("  url:", live.download_url)
    assert live.state in ("update", "current", "not_installed"), (live.state, live.error)
    assert re.fullmatch(r"\d+(?:\.\d+)+", live.latest or ""), live.latest
    assert (live.download_url or "").endswith(f"/YunX-Desktop-setup-{live.latest}.exe"), live.download_url
    assert "portable" not in (live.download_url or "")
    print("YUNX RULE TESTS PASSED")


if __name__ == "__main__":
    main()
