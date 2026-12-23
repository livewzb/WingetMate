"""BatteryHub (ferloom/Wireless-Device-Battery-Monitor) seed rule tests.

Covers: rule shape (per-user installer, silent flags from the official README/source),
picking the x64 setup asset even when an -arm64 asset is listed first, registry detection
of the installed app (DisplayName "BatteryHub Taskbar" / publisher "ferloom"), and a live
check against the GitHub Releases API. Nothing is executed or installed.

Run with: python tests/test_batteryhub_rule.py
"""
import os
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_batteryhub"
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

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "batteryhub"))

# A release JSON shaped like GitHub's, with the arm64 asset deliberately listed before the x64 one.
LOCAL_JSON = (
    '{"tag_name": "v3.10", "assets": ['
    '{"name": "BatteryHub-Taskbar-Setup-v3.10-arm64.exe",'
    ' "browser_download_url": "https://github.com/ferloom/Wireless-Device-Battery-Monitor/releases/download/v3.10/BatteryHub-Taskbar-Setup-v3.10-arm64.exe"},'
    '{"name": "BatteryHub-Taskbar-Setup-v3.10.exe",'
    ' "browser_download_url": "https://github.com/ferloom/Wireless-Device-Battery-Monitor/releases/download/v3.10/BatteryHub-Taskbar-Setup-v3.10.exe"},'
    '{"name": "SHA256SUMS.txt",'
    ' "browser_download_url": "https://github.com/ferloom/Wireless-Device-Battery-Monitor/releases/download/v3.10/SHA256SUMS.txt"}'
    ']}'
)
EXPECTED_LOCAL_URL = (
    "https://github.com/ferloom/Wireless-Device-Battery-Monitor/releases/download/"
    "v3.10/BatteryHub-Taskbar-Setup-v3.10.exe"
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
    print("  silentArgs:", SEED.silent_args)
    # /S alone auto-detects install vs update (installer/src/setup.rs: run_silent -> install() -> plan());
    # an explicit /install or /update would break one of the two cases.
    assert "/S" in args and "/nolaunch" in args and "/nonotify" in args
    assert "/install" not in args and "/update" not in args and "/uninstall" not in args
    assert SEED.elevate is False and SEED.require_signature is False and SEED.auto_update is True
    assert SEED.detect_name_regex == "^BatteryHub Taskbar$" and SEED.detect_publisher == "ferloom"

    print("== 2. x64 asset picked, arm64 skipped (local server) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    local = Rule.from_dict(SEED.to_dict())
    local.id = "batteryhub-local"
    local.page_url = f"http://127.0.0.1:{srv.server_address[1]}/latest"
    local.detect_file = ""  # ignore the copy installed on this PC for the local assertion
    st = RuleEngine.check(local, apps=[])
    print("  state:", st.state, "| latest:", st.latest, "| url:", st.download_url, "| err:", st.error)
    assert st.state == "not_installed", st.error
    assert st.latest == "3.10" and st.download_url == EXPECTED_LOCAL_URL, (st.latest, st.download_url)
    srv.shutdown()

    print("== 3. display-name regex ==")
    import re
    rx = re.compile(SEED.detect_name_regex, re.I)
    assert rx.search("BatteryHub Taskbar")
    for other in ("BatteryHub", "BatteryHub 2", "BatteryHub Taskbar Helper", "Bluetooth Battery Monitor"):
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
    assert live.download_url.endswith(f"/BatteryHub-Taskbar-Setup-v{live.latest}.exe"), live.download_url
    assert "-arm64" not in live.download_url
    hits = [a for a in apps if a.name == "BatteryHub Taskbar" and "ferloom" in (a.publisher or "").lower()]
    if hits:
        assert live.installed == max((a.version for a in hits), key=lambda v: tuple(int(x) for x in v.split(".")))
        assert live.installed_name == "BatteryHub Taskbar" and live.installed_source == "registry"
        print("  registry hit:", hits[0].version, "->", live.state)
    print("BATTERYHUB RULE TESTS PASSED")


if __name__ == "__main__":
    main()
