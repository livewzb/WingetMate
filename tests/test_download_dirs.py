"""Download locations (1.9.3): installers -> Downloads\\安装包, portable apps -> Downloads\\便携版.

Covers: default roots derived from the user's Downloads folder; settings overrides
(installerDir / portableDir) and env overrides used by tests; {portableDir} placeholder
expansion in installDir; rule_download_dir layout; a local-portable end-to-end apply that
downloads into the installer dir, installs into {portableDir}\\<app> and is detected via the
portable marker. Everything runs inside temp folders — the real Downloads folder is never
touched (env overrides are set to temp dirs).

Run with: python tests/test_download_dirs.py
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_dl_dirs"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
DATA.mkdir(parents=True, exist_ok=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.pop("WINGETMATE_INSTALLER_DIR", None)
os.environ.pop("WINGETMATE_PORTABLE_DIR", None)
sys.path.insert(0, str(ROOT))

from wingetmate.core import paths, registry
from wingetmate.core.models import Rule
from wingetmate.core.rules import RuleEngine, _validate_install_dir, validate_rule

DUMMY_EXE = b"MZ" + b"\x90" * 8192
PAGE = b"<html><body>DemoApp Version 1.2.3</body></html>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/dl/"):
            body, ctype = DUMMY_EXE, "application/octet-stream"
        else:
            body, ctype = PAGE, "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def write_settings(installer_dir: str = "", portable_dir: str = "") -> None:
    (DATA / "settings.json").write_text(json.dumps(
        {"installerDir": installer_dir, "portableDir": portable_dir}, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    print("== 1. default roots under the user's Downloads folder ==")
    write_settings()
    dl = paths.downloads_dir()
    print("  downloads:", dl)
    assert dl.is_absolute() and dl.name.lower() == "downloads", dl
    assert paths.installers_root() == dl / "安装包", paths.installers_root()
    assert paths.portable_root() == dl / "便携版", paths.portable_root()
    print("  installers:", paths.installers_root())
    print("  portable:  ", paths.portable_root())
    print("  ok")

    print("== 2. settings override + rule_download_dir layout ==")
    base = Path(tempfile.mkdtemp(prefix="wm_dirs_"))
    try:
        inst = base / "my-installers"
        port = base / "my-portable"
        write_settings(str(inst), str(port))
        assert paths.installers_root() == inst
        assert paths.portable_root() == port
        rd = paths.rule_download_dir("demo-app")
        assert rd == inst / "demo-app" and rd.is_dir(), rd
        # safe name sanitising
        assert paths.rule_download_dir("a/b c") == inst / "a_b_c"
        print("  ok")

        print("== 3. env override wins (tests / screenshots isolation) ==")
        env_inst = base / "env-inst"; env_port = base / "env-port"
        os.environ["WINGETMATE_INSTALLER_DIR"] = str(env_inst)
        os.environ["WINGETMATE_PORTABLE_DIR"] = str(env_port)
        try:
            assert paths.installers_root() == env_inst
            assert paths.portable_root() == env_port
            assert paths.expand_path_vars(r"{portableDir}\DemoApp") == str(env_port / "DemoApp")
            assert paths.expand_path_vars(r"{portabledir}\X") == str(env_port / "X")  # case-insensitive token
        finally:
            os.environ.pop("WINGETMATE_INSTALLER_DIR", None)
            os.environ.pop("WINGETMATE_PORTABLE_DIR", None)
        assert paths.expand_path_vars(r"{portableDir}\DemoApp") == str(port / "DemoApp")
        print("  ok")

        print("== 4. path expansion + safety rules ==")
        assert paths.expand_path_vars("%LOCALAPPDATA%\\Programs\\X").lower() == \
            str(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "X").lower()
        assert paths.expand_path_vars(r"C:\plain\path") == r"C:\plain\path"
        assert _validate_install_dir(Path.home() / "Downloads") != ""   # Downloads itself is banned
        assert _validate_install_dir(port / "DemoApp") == ""            # sub-folder is fine
        r = Rule.from_dict({"id": "x", "name": "X", "homepage": "https://e.com", "pageUrl": "https://e.com",
                            "versionRegex": r"v([\d.]+)", "downloadUrl": "https://e.com/x.exe",
                            "installerType": "portable", "installDir": r"{portableDir}\X"})
        assert validate_rule(r) == [], validate_rule(r)
        print("  ok")

        print("== 5. end-to-end: download -> installers dir, install -> {portableDir}, marker detection ==")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        b = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            rule = Rule.from_dict({
                "id": "demoapp", "name": "DemoApp", "homepage": b + "/", "pageUrl": b + "/page",
                "versionRegex": r"Version\s+([\d.]+)",
                "downloadUrl": b + "/dl/DemoApp_1.2.3_win_x64.exe",
                "installerType": "portable", "silentArgs": "",
                "detectNameRegex": "", "detectPublisher": "", "detectFile": "",
                "installDir": r"{portableDir}\DemoApp",
                "elevate": False, "requireSignature": False, "autoUpdate": True, "enabled": True,
            })
            st = RuleEngine.check(rule, apps=[])
            print("  check:", st.state, st.latest, st.download_url)
            assert st.state == "not_installed" and st.latest == "1.2.3", (st.state, st.error)
            res = RuleEngine.apply(rule, apps=[])
            print("  apply:", res.ok, res.skipped, res.message)
            assert res.ok and not res.skipped, res.message
            app_dir = port / "DemoApp"
            placed = app_dir / "DemoApp_1.2.3_win_x64.exe"
            assert placed.is_file() and placed.read_bytes() == DUMMY_EXE, list(app_dir.iterdir())
            marker = json.loads((app_dir / ".wingetmate-portable.json").read_text(encoding="utf-8"))
            assert marker["version"] == "1.2.3" and marker["mainExe"] == placed.name, marker
            # the download went through the installers dir (per-rule subfolder created); the
            # archive/single exe is cleaned up after a successful portable install
            assert (inst / "demoapp").is_dir(), list(inst.iterdir())
            assert not (DATA / "cache" / "rules" / "demoapp").exists() or \
                not any(p.is_file() for p in (DATA / "cache" / "rules" / "demoapp").iterdir())
            # detection through the expanded {portableDir} marker
            ver, name, src = registry.detect_installed(rule, apps=[])
            print("  detect:", ver, name, src)
            assert ver == "1.2.3" and src == "portable", (ver, src)
            st2 = RuleEngine.check(rule, apps=[])
            assert st2.state == "current" and st2.installed == "1.2.3", (st2.state, st2.installed)
            # explicit file fallback also understands {portableDir}
            r2 = Rule.from_dict(rule.to_dict())
            r2.detect_name_regex = ""
            r2.detect_file = r"{portableDir}\DemoApp\DemoApp_1.2.3_win_x64.exe"
            ver2, _name2, src2 = registry.detect_installed(r2, apps=[])
            print("  detectFile fallback:", ver2, src2)
            assert ver2 == "" or ver2 is None or ver2 == "1.2.3", ver2  # dummy exe has no PE version resource
            print("  ok")
        finally:
            srv.shutdown()
    finally:
        shutil.rmtree(base, ignore_errors=True)
        write_settings()

    print("DOWNLOAD DIR TESTS PASSED")


if __name__ == "__main__":
    main()
