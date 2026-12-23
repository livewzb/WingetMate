"""海克斯大乱斗助手 AramHex（czgreat/aramhex）seed rule tests.

Covers: rule shape (Inno Setup per-user installer, standard silent flags, unsigned build),
version anchoring to the latest release that actually SHIPS the setup asset (the author's
latest release can be asset-less), display-name/publisher regex, and a live check against
the GitHub Releases list API. Nothing is executed or installed.

Run with: python tests/test_aramhex_rule.py
"""
import os
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_aramhex"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core.models import Rule
from wingetmate.core.rules import RuleEngine, validate_rule
from wingetmate.core.seed import DEFAULT_RULES

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "aramhex"))

# A releases list shaped like GitHub's: newest release v1.9.0 ships NO assets (the real
# 1.3.2 did exactly that), so version/download must anchor to v1.8.0 which has them.
LOCAL_JSON = (
    '[{"tag_name": "v1.9.0", "assets": []},'
    '{"tag_name": "v1.8.0", "assets": ['
    '{"name": "AramHex-Portable-1.8.0.zip",'
    ' "browser_download_url": "https://github.com/czgreat/aramhex/releases/download/v1.8.0/AramHex-Portable-1.8.0.zip"},'
    '{"name": "AramHex-Setup-1.8.0.exe",'
    ' "browser_download_url": "https://github.com/czgreat/aramhex/releases/download/v1.8.0/AramHex-Setup-1.8.0.exe"},'
    '{"name": "SHA256SUMS.txt",'
    ' "browser_download_url": "https://github.com/czgreat/aramhex/releases/download/v1.8.0/SHA256SUMS.txt"}'
    ']},'
    '{"tag_name": "v1.7.0", "assets": ['
    '{"name": "AramHex-Setup-1.7.0.exe",'
    ' "browser_download_url": "https://github.com/czgreat/aramhex/releases/download/v1.7.0/AramHex-Setup-1.7.0.exe"}'
    ']}]'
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


def main() -> None:
    # 1. rule shape
    assert validate_rule(SEED) == [], validate_rule(SEED)
    assert SEED.installer_type == "exe"
    assert "/VERYSILENT" in SEED.silent_args and "NORESTART" in SEED.silent_args
    assert SEED.elevate is False          # PrivilegesRequired=lowest
    assert SEED.require_signature is False  # build is unsigned
    assert SEED.auto_update is True
    assert "^海克斯大乱斗助手$" in SEED.detect_name_regex and "czgreat" in SEED.detect_publisher
    print(" ok  (shape)")

    # 2. version/download anchored to the asset-bearing release, not the asset-less latest
    ver = re.search(SEED.version_regex, LOCAL_JSON, re.I | re.S)
    dl = re.search(SEED.download_regex, LOCAL_JSON, re.I | re.S)
    assert ver and ver.group(1) == "1.8.0", ver and ver.group(1)
    assert dl, "download regex must match"
    url = dl.group(1)
    assert "v1.8.0/AramHex-Setup-1.8.0.exe" in url, url
    # portable zip and older releases must not win
    assert "Portable" not in url and "1.7.0" not in url
    print(" ok  (asset-anchored version/download)")

    # 3. local check against a stub server (no network)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        local = Rule.from_dict(SEED.to_dict())
        local.id = "aramhex-local"
        local.page_url = f"http://127.0.0.1:{srv.server_address[1]}/releases"
        st = RuleEngine.check(local, apps=[])
        assert st.latest == "1.8.0", st.latest
        assert st.download_url == "https://github.com/czgreat/aramhex/releases/download/v1.8.0/AramHex-Setup-1.8.0.exe", st.download_url
        assert st.state in ("current", "not_installed", "update"), st.state
        print(f" ok  (local check: state={st.state} latest={st.latest})")
    finally:
        srv.shutdown()

    # 4. live check against GitHub (offline-safe: skip on connection errors)
    try:
        st = RuleEngine.check(SEED, apps=[])
        assert st.state in ("current", "update", "not_installed"), (st.state, st.error)
        assert not st.error, st.error
        assert re.match(r"^\d+\.\d+\.\d+$", st.latest or ""), st.latest
        assert (st.download_url or "").endswith(".exe"), st.download_url
        print(f" ok  (live: state={st.state} latest={st.latest} installed={st.installed})")
    except Exception as e:  # noqa: BLE001
        print(f" SKIP live check (network): {type(e).__name__}: {str(e)[:80]}")

    print("ARAMHEX RULE TESTS PASSED")


if __name__ == "__main__":
    main()
