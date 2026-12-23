"""New seed rules added on 2026-12-22: 奥维互动地图 / 果核看图 / 华为家庭存储 / WeGame.

Covers: validation + config expectations, installer filename fix for URLs without
an extension (GuoheView), registry-without-version fallback to the file version
(WeGame), zip-unpack + inner-exe run path (Huawei, mocked installer), and live
checks against each vendor page/API.

Run with: python tests/test_extra_rules.py
"""
import io
import os
import shutil
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_extra_rules"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

import re

import wingetmate.core.rules as rules_mod
from wingetmate.core import registry
from wingetmate.core.models import InstalledApp, Rule
from wingetmate.core.rules import RuleEngine, _installer_filename, validate_rule
from wingetmate.core.seed import DEFAULT_RULES

BY_ID = {r["id"]: Rule.from_dict(r) for r in DEFAULT_RULES}
NEW_IDS = ["ovital", "guoheview", "huaweimemospace", "wegame"]

ZIP_BYTES = io.BytesIO()
with zipfile.ZipFile(ZIP_BYTES, "w", zipfile.ZIP_DEFLATED) as zf:
    zf.writestr("Nested/", "")
    zf.writestr("Nested/readme.txt", "hello")
    zf.writestr("Nested/InnerSetup.exe", b"MZ" + b"\x00" * 128)
    zf.writestr("Nested/Other.exe", b"MZ")
ZIP_DATA = ZIP_BYTES.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/meta.json":
            body = ('{"version":"9.9.9","url":"http://127.0.0.1:%d/pkg.zip"}' % self.server.server_address[1]).encode()
        elif self.path == "/pkg.zip":
            body = ZIP_DATA
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    print("== 1. validate + config expectations ==")
    for rid in NEW_IDS:
        rule = BY_ID[rid]
        errs = validate_rule(rule)
        print(f"  {rid:<15} errors={errs} silent={rule.silent_args!r} auto={rule.auto_update}")
        assert errs == []
    assert BY_ID["ovital"].silent_args == "" and BY_ID["ovital"].auto_update is False
    assert BY_ID["wegame"].silent_args == "" and BY_ID["wegame"].auto_update is False
    assert BY_ID["guoheview"].silent_args == "/S" and BY_ID["guoheview"].auto_update is True
    assert BY_ID["huaweimemospace"].silent_args == "/S" and BY_ID["huaweimemospace"].auto_update is True
    assert BY_ID["wegame"].download_url.endswith(".exe")
    print("  ok")

    print("== 2. installer filename: URLs without extension get .exe ==")
    r = BY_ID["guoheview"]
    name = _installer_filename(r, "https://rj.lovestu.com/api/v1/release-files/269/download")
    print("  guoheview ->", name)
    assert name == "guoheview.exe"
    name2 = _installer_filename(BY_ID["ovital"], "https://cdn.ovital.com/pub/omapX64V1078Setup.exe")
    assert name2 == "omapX64V1078Setup.exe", name2
    print("  ok")

    print("== 3. WeGame: registry without DisplayVersion falls back to file version ==")
    wg = BY_ID["wegame"]
    fake = [InstalledApp(name="WeGame", version="", publisher="WeGame")]
    ver, disp, src = registry.detect_installed(wg, apps=fake)
    print("  detected:", ver, "|", disp, "|", src)
    exe_path = Path(os.path.expandvars(r"%ProgramFiles(x86)%\WeGame\WeGame.exe"))
    if exe_path.exists():
        assert src == "file" and ver == registry.get_file_version(str(exe_path))
    print("  ok")

    print("== 4. zip download -> unpack -> run inner exe (mocked installer) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    local = Rule(
        id="ziptest", name="ZipTest", homepage=base, page_url=base + "/meta.json",
        version_regex=r'"version"\s*:\s*"([\d.]+)"',
        download_regex=r'"url"\s*:\s*"([^"]+)"',
        detect_name_regex=r"^ZipTest$",
        installer_type="exe", silent_args="/S",
    )
    calls = []
    orig_run, orig_verify = rules_mod.run_installer, rules_mod.verify_authenticode
    rules_mod.run_installer = lambda target, args, elevate=False, timeout=0: (calls.append((target, args, elevate)) or (0, ""))
    rules_mod.verify_authenticode = lambda path: (True, "test")
    try:
        res = RuleEngine.apply(local, apps=[])
    finally:
        rules_mod.run_installer, rules_mod.verify_authenticode = orig_run, orig_verify
        srv.shutdown()
    print("  apply ok:", res.ok, "| msg:", res.message)
    print("  installer calls:", calls)
    assert calls and calls[0][0].endswith("InnerSetup.exe") and calls[0][1] == "/S"
    assert "压缩包内" in (res.output or "")
    print("  ok")

    print("== 5. live checks ==")
    apps = registry.list_installed(refresh=True)
    live = {}
    for rid in NEW_IDS:
        st = RuleEngine.check(BY_ID[rid], apps=apps)
        live[rid] = st
        print(f"  {rid:<15} state={st.state:<13} latest={st.latest:<12} installed={st.installed:<12} err={st.error}")
        print("                  url:", st.download_url)
        assert st.state in ("current", "update", "not_installed"), (rid, st.state, st.error)

    st = live["ovital"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", st.latest), st.latest
    assert st.download_url.startswith("https://cdn.ovital.com/pub/omapX64V") and st.download_url.endswith("Setup.exe")

    st = live["guoheview"]
    assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", st.latest), st.latest
    assert st.download_url.startswith("https://rj.lovestu.com/api/v1/release-files/")
    if any(a.name == "GuoheView" for a in apps):
        assert st.installed_name == "GuoheView" and st.installed_source == "registry"

    st = live["huaweimemospace"]
    assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", st.latest), st.latest
    assert st.download_url.startswith("https://consumer-tkb.huawei.com/weknow/servlet/download/public?contextNo=W00044110")
    if any(a.name == "华为家庭存储" for a in apps):
        assert st.installed_source == "registry"

    st = live["wegame"]
    assert re.fullmatch(r"\d+\.\d+\.\d+\.\d+", st.latest), st.latest
    assert st.download_url.startswith("https://dldir1.qq.com/tgc/wegame/miniloader/WeGameMiniLoader.std.")
    if exe_path.exists():
        assert st.state == "current", (st.state, st.installed, st.latest)
        assert st.installed_source == "file"
    print("EXTRA RULE TESTS PASSED")


if __name__ == "__main__":
    main()
