"""Seed rules added on 2026-12-22 (batch 2): HEU KMS Activator / Windows11轻松设置 / 右键小守卫.

Also covers the engine features introduced for them (1.5.0):
- Lanzou folder pages in the newer ``filemoreajax.php?file=<fid>`` JS style, including the
  acw_sc__v2 challenge that the ajax endpoint answers POSTs with;
- RAR green packages unpacked through Windows' own bsdtar (``%SystemRoot%\\System32\\tar.exe``);
- portable rule polish: a single wrapper folder (e.g. ``windows11轻松设置_1.14(20261205)/``) is
  stripped on install, and the ``.wingetmate-portable.json`` marker is used for installed-version
  detection when the exe has a versioned name / no registry entry;
- validation: portable rules may leave both detection fields empty.

Run with: python tests/test_new_rules.py
"""
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_new_rules"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core import archive, netdisk, registry  # noqa: E402
from wingetmate.core.models import Rule  # noqa: E402
from wingetmate.core.rules import RuleEngine, _apply_portable, validate_rule  # noqa: E402
from wingetmate.core.seed import DEFAULT_RULES  # noqa: E402

BY_ID = {r["id"]: Rule.from_dict(r) for r in DEFAULT_RULES}
NEW_IDS = ["heukms", "win11easyset", "rightclickguardian"]


def _cached_heu_rar() -> Path | None:
    """Find the RAR package already cached by WingetMate / add_rule --download-check."""
    dirs = [DATA / "cache" / "rules" / "heukms"]
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "WingetMate" / "cache" / "rules" / "heukms")
    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir(), key=lambda x: x.stat().st_size, reverse=True):
            if p.is_file() and p.stat().st_size > 1_000_000:
                with open(p, "rb") as fh:
                    if fh.read(4) == b"Rar!":
                        return p
    return None


def main() -> int:
    print("== 1. validate + config expectations ==")
    for rid in NEW_IDS:
        r = BY_ID[rid]
        errs = validate_rule(r)
        print(f"  {rid}: errs={errs} | type={r.installer_type} | installDir={r.install_dir}")
        assert not errs, errs
        assert r.installer_type == "portable" and r.install_dir.startswith("{portableDir}\\")
        assert r.require_signature is False and r.auto_update is True and r.elevate is False
    assert BY_ID["heukms"].detect_file == "" and BY_ID["heukms"].detect_name_regex == ""
    assert ".rar)" in BY_ID["heukms"].download_regex
    assert BY_ID["win11easyset"].netdisk == "lanzou" and BY_ID["win11easyset"].version_regex == ""
    assert BY_ID["win11easyset"].netdisk_file
    assert BY_ID["rightclickguardian"].detect_file.endswith("右键小守卫.exe")
    print(" ok")

    print("== 2. validation: detection fields optional only for portable rules ==")
    base = {"name": "X", "pageUrl": "https://example.com/", "downloadUrl": "https://example.com/x.zip"}
    exe_errs = validate_rule(Rule.from_dict({**base, "installerType": "exe"}))
    port_errs = validate_rule(Rule.from_dict({**base, "installerType": "portable", "installDir": "%LOCALAPPDATA%\\Programs\\X"}))
    print("  exe without detect:", exe_errs)
    print("  portable without detect:", port_errs)
    assert any("已装显示名正则" in e for e in exe_errs)
    assert not port_errs
    print(" ok")

    print("== 3. Lanzou folder listing (new filemoreajax style) ==")
    share = BY_ID["win11easyset"].monitor_url
    listing = netdisk.list_share(share, "", "lanzou")
    picked = netdisk.pick_file(listing, BY_ID["win11easyset"].netdisk_file)
    print(f"  title={listing.title} files={len(listing.files)} picked={picked.name} ({picked.size} bytes)")
    assert listing.platform == "lanzou" and len(listing.files) >= 10
    assert re.match(r"windows11\s*轻松设置_1\.\d+", picked.name) and picked.name.endswith(".zip")
    # 1.14 > 1.12 / 1.10 / 1.0x
    assert picked.name.startswith("windows11轻松设置_1.14"), picked.name
    print(" ok")

    print("== 4. RAR archive: kind detection + extraction ==")
    heu_rar = _cached_heu_rar()
    if heu_rar is None:
        print("  skip: no cached HEU rar found (run add_rule --download-check once to exercise this)")
    else:
        assert archive.archive_kind(heu_rar) == "rar"
        out = DATA / "heu_extract"
        archive.extract_archive(heu_rar, out)
        exes = list(out.rglob("*.exe"))
        print("  extracted:", [p.name for p in exes])
        assert len(exes) == 1 and exes[0].name.startswith("HEU_KMS_Activator_v")
        ver = registry.get_file_version(str(exes[0]))
        print("  inner exe file version:", ver)
        assert ver and re.match(r"\d+\.\d+", ver)
    print(" ok")

    print("== 5. portable: wrapper folder is flattened, junk docs are dropped ==")
    src_exe = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "timeout.exe"
    assert src_exe.is_file()
    tmp = DATA / "portable"
    tmp.mkdir(parents=True, exist_ok=True)
    wrapped = tmp / "Wrapped-2.0.zip"
    with zipfile.ZipFile(wrapped, "w") as zf:
        zf.write(src_exe, "Wrapped-2.0/App.exe")
        zf.writestr("Wrapped-2.0/data/conf.ini", "k=v")
        zf.writestr("Wrapped-2.0/readme.txt", "hi")
        zf.writestr("ad.url", "[InternetShortcut]\nURL=https://example.com/\n")
        zf.writestr("promo.jpg", b"\xff\xd8\xff\xe0")
    inst = tmp / "installed" / "Wrapped"
    rule = Rule(id="wrapped-test", name="Wrapped", installer_type="portable",
                install_dir=str(inst), require_signature=False)
    res = _apply_portable(rule, wrapped, "2.0.0", lambda m: None, None)
    print("  apply:", res.ok, res.message)
    top = sorted(p.name for p in inst.iterdir())
    print("  installed top-level:", top)
    assert res.ok and (inst / "App.exe").is_file() and (inst / "data" / "conf.ini").is_file()
    assert "Wrapped-2.0" not in top and "ad.url" not in top and "promo.jpg" not in top
    marker = json.loads((inst / ".wingetmate-portable.json").read_text(encoding="utf-8"))
    assert marker["mainExe"] == "App.exe" and marker["version"] == "2.0.0", marker
    print(" ok")

    print("== 6. portable: a real bin/ layout (exe in sub-folder with siblings) is kept ==")
    binzip = tmp / "Tool-1.0.zip"
    with zipfile.ZipFile(binzip, "w") as zf:
        zf.write(src_exe, "bin/tool.exe")
        zf.writestr("data/readme.txt", "hello")
    inst2 = tmp / "installed" / "Tool"
    rule2 = Rule(id="tool-test", name="Tool", installer_type="portable",
                 install_dir=str(inst2), require_signature=False)
    res2 = _apply_portable(rule2, binzip, "1.0.0", lambda m: None, None)
    print("  apply:", res2.ok, res2.message)
    assert res2.ok and (inst2 / "bin" / "tool.exe").is_file() and (inst2 / "data" / "readme.txt").is_file()
    print(" ok")

    print("== 7. marker-based detection (no registry entry, no detectFile) ==")
    ver, name, source = registry.detect_installed(rule, apps=[])
    print("  detected:", ver, name, source)
    assert ver == "2.0.0" and source == "portable" and name == "Wrapped"
    # marker is ignored when the recorded main exe has been deleted
    (inst / "App.exe").unlink()
    gone = registry.detect_installed(rule, apps=[])
    print("  after removing exe:", gone)
    assert gone == (None, "", "")
    print(" ok")

    print("== 8. live checks against official sources (read-only, nothing installed) ==")
    expectations = {
        "heukms": r"HEU_KMS_Activator_v[\d.]+\.rar$",
        "win11easyset": None,
        "rightclickguardian": r"RightClickGuardian-v[\d.]+-win-x64\.zip$",
    }
    for rid in NEW_IDS:
        r = BY_ID[rid]
        st = RuleEngine.check(r, apps=[], progress=lambda m: None)
        print(f"  {rid}: state={st.state} latest={st.latest} installed={st.installed!r} "
              f"url={st.download_url[-70:]} file={st.file_name} err={st.error}")
        assert st.state != "error", st.error
        assert re.search(r"\d+\.\d+", st.latest or ""), st.latest
        pat = expectations[rid]
        if pat:
            assert re.search(pat, st.download_url), st.download_url
        if rid == "win11easyset":
            assert st.platform == "lanzou" and "windows11" in (st.file_name or "")
            assert st.latest.startswith("1."), st.latest
    print("ALL NEW RULE TESTS DONE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
