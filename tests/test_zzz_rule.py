"""绝区零 ZZZ（external 外部启动器管理）seed rule tests.

Covers: rule shape (external type, no download URL, launcher path, autoUpdate off),
validation rules for external, the HoYoPlay getGameBranches version regex (local stub +
live API), registry detection of 绝区零, apply() opening the vendor launcher / falling back
to the homepage / skipping auto-updates, and AppState not pretending the game was updated.
Nothing is launched or installed: the launcher / browser helpers are monkeypatched.

Run with: python tests/test_zzz_rule.py
"""
import json
import os
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_zzz"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core import rules as rules_mod
from wingetmate.core.models import Rule
from wingetmate.core.rules import RuleEngine, _external_launcher, validate_rule
from wingetmate.core.seed import DEFAULT_RULES

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "zzz"))

# A trimmed getGameBranches response: another game first, nap_cn second, and a tempting
# pre_download tag after main — the regex must pick nap_cn's main.tag only.
LOCAL_JSON = json.dumps({
    "retcode": 0, "message": "OK",
    "data": {"game_branches": [
        {"game": {"id": "1Z8W5NHUQb", "biz": "hk4e_cn"}, "main": {"tag": "9.9.9"}, "pre_download": None},
        {"game": {"id": "x6znKlJ0xK", "biz": "nap_cn"},
         "main": {"package_id": "FfGDa3bsvp", "branch": "main", "password": "FJCF1CT6Z4nz",
                  "tag": "3.5.0", "diff_tags": ["3.4.0", "3.3.0"]},
         "pre_download": {"tag": "9.8.7"}},
    ]},
}, ensure_ascii=False)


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
    print("== 1. seed rule shape ==")
    errs = validate_rule(SEED)
    print("  errors:", errs)
    assert errs == []
    assert SEED.installer_type == "external"
    assert SEED.download_regex == "" and SEED.download_url == ""
    assert (SEED.version_regex or "").strip() and "nap_cn" in SEED.version_regex and "tag" in SEED.version_regex
    assert SEED.launcher_path == r"%ProgramFiles%\miHoYo Launcher\launcher.exe"
    assert SEED.auto_update is False
    assert SEED.detect_name_regex == "^绝区零$" and "miHoYo" in SEED.detect_publisher
    print("  ok")

    print("== 2. validation rules for external ==")
    no_ver = Rule.from_dict(SEED.to_dict()); no_ver.version_regex = ""
    e = validate_rule(no_ver)
    assert any("版本号正则" in x for x in e), e
    auto_on = Rule.from_dict(SEED.to_dict()); auto_on.auto_update = True
    e = validate_rule(auto_on)
    assert any("自动更新" in x for x in e), e
    netdisk = Rule.from_dict(SEED.to_dict()); netdisk.page_url = "https://example.lanzouh.com/abc"
    e = validate_rule(netdisk)
    assert any("网盘" in x for x in e), e
    # exe rules still require a download source
    exe_no_dl = Rule.from_dict(SEED.to_dict()); exe_no_dl.installer_type = "exe"
    e = validate_rule(exe_no_dl)
    assert any("下载链接正则" in x for x in e), e
    print("  ok")

    print("== 3. version regex picks nap_cn main.tag ==")
    m = re.search(SEED.version_regex, LOCAL_JSON, re.I | re.S)
    print("  match:", m.group(1) if m else None)
    assert m and m.group(1) == "3.5.0", m and m.group(1)
    print("  ok")

    print("== 4. local check (stub server, no apps installed) ==")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    local_url = f"http://127.0.0.1:{srv.server_address[1]}/branches"
    try:
        local = Rule.from_dict(SEED.to_dict())
        local.id = "zzz-local"
        local.page_url = local_url
        st = RuleEngine.check(local, apps=[])
        print("  state:", st.state, "latest:", st.latest, "download_url:", st.download_url, "| note:", st.note)
        assert st.state == "not_installed" and st.latest == "3.5.0", (st.state, st.latest)
        assert st.download_url == SEED.homepage  # informational only, not a download link
        assert "外部启动器" in st.note
        print("  ok")

        print("== 5. apply() opens launcher / falls back to homepage / skips auto ==")
        fake_launcher = DATA / "fake_launcher.exe"
        fake_launcher.parent.mkdir(parents=True, exist_ok=True)
        fake_launcher.write_bytes(b"MZ fake launcher for tests")
        calls = []
        orig_launch, orig_open = rules_mod._launch_external, rules_mod._open_external_url
        rules_mod._launch_external = lambda p: calls.append(("launch", str(p)))
        rules_mod._open_external_url = lambda u: calls.append(("open", u))
        try:
            r = Rule.from_dict(local.to_dict())
            r.launcher_path = str(fake_launcher)
            assert _external_launcher(r) == fake_launcher
            res = RuleEngine.apply(r, apps=[])
            print("  not installed (apps=[]):", res.ok, res.skipped, res.message)
            assert res.ok and not res.skipped and "安装" in res.message and "已打开启动器" in res.message
            assert calls[-1] == ("launch", str(fake_launcher))

            # real registry on this machine has 绝区零 3.4.0; local stub says 3.5.0 -> update
            res_upd = RuleEngine.apply(r)
            print("  installed (registry):", res_upd.ok, res_upd.skipped, res_upd.message)
            assert res_upd.ok and not res_upd.skipped and "更新" in res_upd.message
            assert calls[-1] == ("launch", str(fake_launcher))

            # update case: pretend 米哈游启动器 (1.20.1.392) is the installed "game" and local stub says 3.5.0
            r2 = Rule.from_dict(local.to_dict())
            r2.detect_name_regex = "^米哈游启动器$"
            r2.launcher_path = str(fake_launcher)
            st2 = RuleEngine.check(r2)
            print("  update case state:", st2.state, st2.installed, "->", st2.latest)
            assert st2.state == "update" and st2.latest == "3.5.0", (st2.state, st2.latest)
            res2 = RuleEngine.apply(r2)
            print("  update:", res2.ok, res2.skipped, res2.message)
            assert res2.ok and not res2.skipped and "更新" in res2.message
            assert calls[-1] == ("launch", str(fake_launcher))

            # missing launcher -> browser opens the homepage
            r3 = Rule.from_dict(r2.to_dict())
            r3.launcher_path = r"%ProgramFiles%\NoSuchLauncherDir\launcher.exe"
            assert _external_launcher(r3) is None
            res3 = RuleEngine.apply(r3)
            print("  fallback:", res3.ok, res3.message)
            assert res3.ok and "打开官网" in res3.message
            assert calls[-1] == ("open", SEED.homepage)

            # never auto-updates
            res4 = RuleEngine.apply(r2, auto=True)
            print("  auto:", res4.ok, res4.skipped, res4.message)
            assert res4.ok and res4.skipped and "不参与自动更新" in res4.message
            print("  ok")
        finally:
            rules_mod._launch_external, rules_mod._open_external_url = orig_launch, orig_open

        print("== 6. AppState keeps the honest status after clicking update ==")
        from wingetmate.ui.state import AppState
        state = AppState()
        rule = Rule.from_dict(local.to_dict())
        rule.id = "zzz-state-test"
        rule.name = "绝区零（状态测试）"
        rule.detect_name_regex = "^米哈游启动器$"
        rule.launcher_path = str(fake_launcher)
        rule.auto_update = False
        for r_ in state.rules.rules:
            if r_.id != rule.id:
                r_.enabled = False
                r_.auto_update = False
        state.rules.save()
        state.save_rule(rule)
        state.set_setting("autoUpdateRules", True)
        state.set_setting("autoUpdateWinget", False)
        state.check_rules_sync([rule.id])
        st3 = state.rule_statuses[rule.id]
        print("  checked:", st3.state, st3.installed, "->", st3.latest)
        assert st3.state == "update"
        calls.clear()
        rules_mod._launch_external = lambda p: calls.append(("launch", str(p)))
        try:
            res = state.update_items([f"rule:{rule.id}"])
        finally:
            rules_mod._launch_external = orig_launch
        item = res["results"][0]
        rs = state.row_state.get(f"rule:{rule.id}", {})
        print("  result:", item["ok"], item["message"], "| row state:", rs.get("state"),
              "| rule state:", state.rule_statuses[rule.id].state)
        assert item["ok"] and calls and calls[0][0] == "launch"
        assert rs.get("state") == "opened", rs
        # crucially: it must NOT flip to "current" — the game is still 3.4.0 until updated in HoYoPlay
        assert state.rule_statuses[rule.id].state == "update"
        keys = [k for k in state.auto_update_sync().get("keys", []) if k == f"rule:{rule.id}"]
        print("  auto-update keys containing the external rule:", keys)
        assert keys == []
        print("  ok")
    finally:
        srv.shutdown()

    print("== 7. live check (real API + real registry) ==")
    try:
        apps_all = None
        st = RuleEngine.check(SEED, apps=apps_all)
        print("  state:", st.state, "latest:", st.latest, "installed:", st.installed,
              "name:", st.installed_name, "source:", st.installed_source, "| note:", st.note)
        assert st.state in ("current", "update", "not_installed"), (st.state, st.error)
        assert not st.error, st.error
        assert re.match(r"^\d+\.\d+\.\d+$", st.latest or ""), st.latest
        assert st.download_url == SEED.homepage
        if st.state == "current":
            assert st.installed == st.latest
        if st.installed_name:
            assert st.installed_name == "绝区零" and st.installed_source == "registry"
        print("  ok")
    except AssertionError:
        raise
    except Exception as e:  # noqa: BLE001
        print(f"  SKIP live check (network): {type(e).__name__}: {str(e)[:90]}")

    print("ZZZ RULE TESTS PASSED")


if __name__ == "__main__":
    main()
