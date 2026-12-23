"""Netdisk support tests: Lanzou / 123pan share resolution, rule validation and portable helpers.

Run with: python tests/test_netdisk.py
Network calls hit the real shares (read-only); the DirectX 7z archive is not downloaded here.
"""
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DATA = Path(tempfile.mkdtemp(prefix="wingetmate-nd-test-"))
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))

from wingetmate.core import netdisk, registry  # noqa: E402
from wingetmate.core.models import Rule  # noqa: E402
from wingetmate.core.netdisk import NetdiskError, ShareFile  # noqa: E402
from wingetmate.core.rules import RuleEngine, _apply_portable, _pick_exe, _validate_install_dir, validate_rule  # noqa: E402
from wingetmate.core.seed import DEFAULT_RULES  # noqa: E402


def section(title: str) -> None:
    print(f"== {title} ==", flush=True)


def main() -> None:
    section("platform detection")
    assert netdisk.platform_of("https://zhangyue667.lanzouh.com/DirectXRepairEnhanced") == "lanzou"
    assert netdisk.platform_of("https://www.lanzoux.com/b015bjrji") == "lanzou"
    assert netdisk.platform_of("https://wwi.lanzoup.com/iAbCd1234") == "lanzou"
    assert netdisk.platform_of("https://www.ilanzou.com/s/abc") == "ilanzou"
    assert netdisk.platform_of("https://1847923186.share.123pan.cn/123pan/K4u3vd-7cc0A?notoken=1") == "pan123"
    assert netdisk.platform_of("https://www.123pan.com/s/abcd-efgh") == "pan123"
    assert netdisk.platform_of("https://www.123865.com/s/abcd-efgh") == "pan123"
    assert netdisk.platform_of("https://www.ovital.com/download/") == ""
    assert len(netdisk.acw_sc_v2("A" * 40)) == 40
    assert netdisk.acw_sc_v2("A" * 40) != netdisk.acw_sc_v2("B" * 40)
    print(" ok")

    section("Lanzou single file share (DirectX Repair)")
    t0 = time.time()
    lst = netdisk.list_share("https://zhangyue667.lanzouh.com/DirectXRepairEnhanced")
    print("  title:", lst.title, "| files:", [(f.name, f.size) for f in lst.files], "|", round(time.time() - t0, 1), "s")
    assert lst.platform == "lanzou" and len(lst.files) == 1
    f = netdisk.pick_file(lst, r"DirectX_Repair\(Enhanced_Edition\)\.7z$")
    dl = netdisk.resolve_download(lst.share_url, "", f)
    print("  direct url host:", dl.url.split("/")[2], "| headers:", sorted(dl.headers))
    assert dl.url.startswith("http") and "webgetstore" in dl.url
    req = urllib.request.Request(dl.url, headers={**dl.headers, "Range": "bytes=0-15"})
    with urllib.request.urlopen(req, timeout=30) as r:
        head = r.read(16)
        assert r.status == 206 and head.startswith(b"7z\xbc\xaf\x27\x1c"), head
    print("  range check ok")

    section("Lanzou folder share with password")
    bad = False
    try:
        netdisk.list_share("https://www.lanzoux.com/b015bjrji", "0000")
    except NetdiskError as e:
        bad = True
        print("  wrong pwd ->", e)
    assert bad
    listing = netdisk.list_share("https://www.lanzoux.com/b015bjrji", "c90w")
    print("  folder:", listing.title, "| files:", len(listing.files))
    assert listing.platform == "lanzou" and len(listing.files) >= 5
    small = netdisk.pick_file(listing, r"\.txt$")
    dl2 = netdisk.resolve_download(listing.share_url, "c90w", small)
    with urllib.request.urlopen(urllib.request.Request(dl2.url, headers={**dl2.headers, "Range": "bytes=0-"}), timeout=30) as r:
        body = r.read()
    print("  downloaded:", small.name, len(body), "bytes")
    assert 50 <= len(body) <= 500

    section("123pan share (GRLPackage)")
    t0 = time.time()
    pl = netdisk.list_share("https://1847923186.share.123pan.cn/123pan/K4u3vd-7cc0A?notoken=1")
    print("  files:", len(pl.files), "|", round(time.time() - t0, 1), "s")
    assert pl.platform == "pan123" and len(pl.files) == 9
    assert all(f.name.startswith("GRLPackage_") and f.path == "GRLPackage" for f in pl.files)
    g = netdisk.pick_file(pl, r"^GRLPackage_[\d.]+_mefcl\.exe$")
    print("  picked:", g.name, f"{g.size / 1048576:.1f} MB")
    assert g.name == "GRLPackage_7.12.26.1209_mefcl.exe"
    assert "5928ee505927d03320bbbc695d610140" in netdisk.file_fingerprint("pan123", g)
    try:
        netdisk.resolve_download(pl.share_url, "", g)
        raise AssertionError("resolve should require a token")
    except NetdiskError as e:
        print("  no token ->", str(e)[:40], "…")
        assert "登录" in str(e)
    ak, av = netdisk._pan123_sign("/b/api/share/download/info")  # noqa: SLF001
    print("  sign:", ak, av[:24] + "…")
    assert len(ak) <= 8 and all(c in "0123456789abcdef" for c in ak)
    assert av.count("-") == 2

    section("rule validation for netdisk / portable rules")
    dx = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "directxrepair"))
    gr = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "grlpackage"))
    assert validate_rule(dx) == [] and validate_rule(gr) == []
    assert dx.installer_type == "portable" and dx.install_dir.endswith("DirectXRepair")
    assert gr.netdisk == "pan123" and gr.version_regex
    bad_rule = Rule.from_dict({"name": "x", "pageUrl": "https://zhangyue667.lanzouh.com/DirectXRepairEnhanced",
                               "installerType": "portable", "detectFile": "x.exe", "netdiskFile": ".*"})
    errs = validate_rule(bad_rule)
    print("  portable without installDir:", errs)
    assert any("解压目录" in e for e in errs)
    bad_ilz = Rule.from_dict({"name": "x", "pageUrl": "https://www.ilanzou.com/s/abc", "detectFile": "x.exe"})
    assert any("优享版" in e for e in validate_rule(bad_ilz))
    print(" ok")

    section("engine check for 123pan rule (no token, anonymous listing)")
    st = RuleEngine.check(gr)
    print("  ->", st.state, st.latest, "|", st.file_name, "|", st.platform, "|", st.note)
    assert st.state == "not_installed" and st.latest == "7.12.26.1209"
    assert st.platform == "pan123" and "GRLPackage_7.12.26.1209_mefcl.exe" in st.file_name
    assert "登录" in st.note and not st.error

    section("portable helpers (tiny zip, no shortcuts)")
    tmp = DATA / "portable"
    tmp.mkdir(parents=True, exist_ok=True)
    src_exe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "timeout.exe"
    if not src_exe.is_file():
        print("  skip: timeout.exe not found")
    else:
        zpath = tmp / "MyApp-1.0.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.write(src_exe, "MyApp/App.exe")
            zf.writestr("MyApp/readme.txt", "hello")
        install_dir = tmp / "installed" / "MyApp"
        rule = Rule(id="myapp-test", name="MyApp", installer_type="portable",
                    install_dir=str(install_dir), require_signature=False)
        os.environ["WINGETMATE_NO_SHORTCUTS"] = "1"
        res = _apply_portable(rule, zpath, "1.0.0", lambda m: None, None)
        print("  apply:", res.ok, res.message, "| installed:", res.installed)
        # 1.5.0: a single wrapper folder (MyApp/) is stripped so the exe lands at the top level
        assert res.ok and (install_dir / "App.exe").is_file() and not (install_dir / "MyApp").exists()
        assert (install_dir / ".wingetmate-portable.json").is_file()
        marker = json.loads((install_dir / ".wingetmate-portable.json").read_text(encoding="utf-8"))
        assert marker["mainExe"] == "App.exe" and marker["version"] == "1.0.0", marker
        assert _pick_exe(tmp / "x", portable=True) is None
        # managed dir can be replaced on update
        res2 = _apply_portable(rule, zpath, "1.0.1", lambda m: None, None)
        assert res2.ok, res2.message
        # non-managed non-empty dir is refused
        other = tmp / "installed" / "Other"
        other.mkdir(parents=True, exist_ok=True)
        (other / "keep.txt").write_text("x", encoding="utf-8")
        rule2 = Rule(id="myapp-test2", name="Other", installer_type="portable",
                     install_dir=str(other), require_signature=False)
        res3 = _apply_portable(rule2, zpath, "1.0.0", lambda m: None, None)
        print("  unmanaged dir ->", res3.ok, res3.message[:40])
        assert not res3.ok and ("拒绝覆盖" in res3.message or "为了安全" in res3.message)
        # dangerous dirs refused
        assert _validate_install_dir(Path("C:/")) != ""
        assert _validate_install_dir(Path(os.environ.get("USERPROFILE", "C:/Users"))) != ""
        print(" ok")

    shutil.rmtree(DATA, ignore_errors=True)
    print("NETDISK TESTS PASSED")


if __name__ == "__main__":
    main()
