"""Core smoke tests (no GUI). Run with: python tests/test_core.py"""
import os
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("WINGETMATE_DATA_DIR", str(ROOT / ".devdata"))
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(ROOT / ".devdata" / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(ROOT / ".devdata" / "便携版"))

from wingetmate.core import registry, security
from wingetmate.core.models import Rule
from wingetmate.core.rules import RuleEngine, RuleStore, validate_rule
from wingetmate.core.seed import DEFAULT_RULES
from wingetmate.core.versions import compare_versions
from wingetmate.core.winget import WingetClient


def main():
    print("== versions ==")
    assert compare_versions("4.2.1", "4.2.1.0") == 0
    assert compare_versions("4.2.1.57", "4.2.1.11") == 1
    assert compare_versions("1.5.0.1423b", "1.4.1.1032") == 1
    print(" ok")

    print("== registry ==")
    apps = registry.list_installed(refresh=True)
    print(" installed entries:", len(apps))
    for name in ("Everything", "微信", "7-Zip"):
        hits = [f"{a.name} {a.version} | {a.publisher}" for a in apps if name.lower() in a.name.lower()]
        print("  ", name, "->", hits[:3])

    print("== seed rule validation/check ==")
    for d in DEFAULT_RULES:
        r = Rule.from_dict(d)
        errs = validate_rule(r)
        print(" ", r.name, "validate:", errs)
        st = RuleEngine.check(r, apps=apps, progress=lambda m: None)
        print("   status:", st.state, "latest:", st.latest, "installed:", st.installed,
              "src:", st.installed_source, "url:", st.download_url[:90], "err:", st.error, "note:", st.note)

    print("== winget ==")
    wc = WingetClient()
    print(" exe:", wc.exe, "version:", wc.version())
    res = wc.search("7-Zip")
    print(" search 7-Zip:", [(i.name, i.id, i.version) for i in res[:3]])
    ups = wc.list_upgrades()
    print(" upgrades:", len(ups))
    for u in ups:
        print("   ", u.id, "|", u.installed, "->", u.available, "|", u.source, "|", u.name)
    assert any(u.id == "Tencent.WeChat.Universal" and re.match(r"^\d+(?:\.\d+)+$", u.available or "")
               and compare_versions(u.available, u.installed) > 0 for u in ups)

    print("== security ==")
    ps = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
    print(" signed powershell:", security.verify_authenticode(ps))
    with tempfile.NamedTemporaryFile(suffix=".exe", delete=False) as fh:
        fh.write(b"MZ" + b"not a real signed file" * 20)
        fake = fh.name
    print(" unsigned temp:", security.verify_authenticode(fake))
    os.unlink(fake)

    print("== download + verify 7-Zip installer ==")
    z = Rule.from_dict(DEFAULT_RULES[0])
    z.id = "7zip-test"
    st = RuleEngine.check(z, apps=apps)
    if st.state == "error":
        print(" check error:", st.error)
    else:
        from wingetmate.core import net
        dest = ROOT / ".devdata" / "cache" / "rules" / "7zip-test" / "7z-x64.exe"
        size, sha = net.download_file(st.download_url, dest, progress=lambda m: None, label=" 7-Zip")
        print(" downloaded:", size, "bytes sha:", sha[:16])
        print(" signature:", security.verify_authenticode(dest))
        print(" file version:", registry.get_file_version(str(dest)))

    print("== rule store ==")
    store = RuleStore()
    print(" store rules:", [(r.id, r.name) for r in store.rules])
    print("ALL CORE TESTS DONE")


if __name__ == "__main__":
    main()
