"""End-to-end test for website rules: check -> auto update -> install -> version bump -> update.

Uses a local HTTP server and a harmless dummy installer that only writes a test
uninstall key under HKCU (which is removed at the end).
"""
import json
import os
import shutil
import sys
import threading
import time
import winreg
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_e2e"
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
from wingetmate.ui.state import AppState

DUMMY = (ROOT / "tests" / "bin" / "WingetMateDummy.exe").read_bytes()
SERVE = {"version": "9.9.9"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = (
                "<html><body><h1>WingetMate Dummy App</h1>"
                f"<p>Latest version {SERVE['version']}</p>"
                f'<a class="dl" href="/WingetMateDummy-{SERVE["version"]}.exe">Download x64</a>'
                "</body></html>"
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path.startswith("/WingetMateDummy-") and self.path.endswith(".exe"):
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(DUMMY)))
            self.end_headers()
            self.wfile.write(DUMMY)
        else:
            self.send_response(404)
            self.end_headers()


def reg_get():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WingetMateDummy") as k:
            return winreg.QueryValueEx(k, "DisplayVersion")[0]
    except OSError:
        return None


def reg_cleanup():
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WingetMateDummy")
    except OSError:
        pass


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}/"
    reg_cleanup()
    try:
        state = AppState()
        rule = Rule(
            id="dummy-app", name="WingetMate 测试应用", homepage=base, page_url=base,
            version_regex=r"Latest version\s+([\d.]+)",
            download_regex=r'href="(/WingetMateDummy-[\d.]+\.exe)"',
            installer_type="exe", silent_args="", detect_name_regex=r"^WingetMateDummy$",
            detect_publisher="WingetMate Test", elevate=False, require_signature=False,
            auto_update=True, enabled=True, notes="端到端自动测试用",
        )
        print("validate:", validate_rule(rule))
        assert not validate_rule(rule)
        state.save_rule(rule)
        # isolate the dummy rule from the built-in seed rules (Everything etc. may really have updates)
        for r in state.rules.rules:
            if r.id != rule.id:
                r.enabled = False
                r.auto_update = False
        state.rules.save()
        logs = []
        state.check_rules_sync([rule.id], progress=logs.append)
        st = state.rule_statuses[rule.id]
        print("1) check not installed:", st.state, st.latest, st.installed, st.error, st.download_url)
        assert st.state == "not_installed" and st.latest == "9.9.9"

        # automatic updates only touch installed apps: the not-installed rule is left alone
        state.set_setting("autoUpdateRules", True)
        state.set_setting("autoUpdateWinget", False)
        state.check_rules_sync(None, progress=logs.append)
        res = state.auto_update_sync(progress=logs.append)
        print("1b) auto update with only a not-installed rule:", res.get("keys"), reg_get())
        assert reg_get() is None and not res.get("keys")

        # manual batch action installs the not-installed rule
        res = state.update_items([f"rule:{rule.id}"], progress=logs.append)
        print("2) manual install results:", [(r["name"], r["ok"], r["message"]) for r in res.get("results", [])])
        print("   registry version:", reg_get(), "| rule state:", state.rule_statuses[rule.id].state,
              "| installed:", state.rule_statuses[rule.id].installed)
        assert reg_get() == "9.9.9"
        assert state.rule_statuses[rule.id].state == "current"
        assert any(h["kind"] == "rule-install" for h in state.history.entries)

        # bump the website to 10.0.0 and let auto update upgrade the already-installed app
        SERVE["version"] = "10.0.0"
        state.check_rules_sync([rule.id], progress=logs.append)
        st = state.rule_statuses[rule.id]
        print("3) after bump:", st.state, st.installed, "->", st.latest, st.note)
        assert st.state == "update" and st.latest == "10.0.0"
        assert len(state.rule_updates()) == 1
        res = state.auto_update_sync(progress=logs.append)
        print("4) auto update results:", res.get("summary"), [(r["name"], r["ok"], r["message"]) for r in res.get("results", [])])
        print("   registry version:", reg_get(), "| rule state:", state.rule_statuses[rule.id].state)
        assert reg_get() == "10.0.0"
        assert state.rule_statuses[rule.id].state == "current"

        # verify an unsigned installer is blocked when signature check is required
        z = Rule.from_dict(DEFAULT_RULES[0])
        z.id = "7zip-signed-check"
        z.require_signature = True
        r = RuleEngine.apply(z, auto=False)
        print("5) unsigned 7-Zip with require_signature:", r.ok, r.message)
        assert (not r.ok) and ("数字签名" in r.message)

        # verify invalid regex validation
        bad = Rule(name="bad", homepage="https://example.com", version_regex="(unclosed",
                   download_regex="https://x", detect_name_regex="[")
        print("6) validation errors:", validate_rule(bad))
        assert len(validate_rule(bad)) >= 2

        print("7) history entries:", [(h["kind"], h["ok"], h["title"][:20]) for h in state.history.entries[:6]])
        print("E2E RULE TEST PASSED")
    finally:
        reg_cleanup()
        server.shutdown()


if __name__ == "__main__":
    main()
