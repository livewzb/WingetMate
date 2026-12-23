"""赫思CAD工具（hesicad.com online installer）seed rule tests.

Covers: rule shape (no version regex -> installer file version is the source of truth,
fixed download URL, wizard mode, signed installer, per-user install), the fact that the
registry DisplayVersion "2.0" must NOT be used for comparison, and a live check that
downloads the 1.8 MB installer from the official CDN. Nothing is executed or installed.

Run with: python tests/test_hesicad_rule.py
"""
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_hesicad"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core import registry
from wingetmate.core.models import InstalledApp, Rule
from wingetmate.core.rules import RuleEngine, validate_rule
from wingetmate.core.seed import DEFAULT_RULES

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "hesicad"))


def main():
    print("== 1. validate seed rule ==")
    errs = validate_rule(SEED)
    print("  errors:", errs)
    assert errs == []
    assert SEED.installer_type == "exe"
    # Hand-rolled WPF wizard without documented silent flags -> wizard mode only.
    assert (SEED.silent_args or "").strip() == "" and SEED.auto_update is False
    assert SEED.elevate is False and SEED.require_signature is True
    assert (SEED.version_regex or "").strip() == "" and (SEED.download_regex or "").strip() == ""
    assert SEED.download_url == "https://hesicad.dwg.cn/HST/Install2025/setup/HesiCAD_Setup.exe"
    assert "HesiSoft" in SEED.detect_file and "HesiCAD_Setup.exe" in SEED.detect_file

    print("== 2. registry '赫思CAD工具 2.0' is never used for the version ==")
    ver, name, src = registry.detect_installed(
        SEED,
        apps=[InstalledApp(name="赫思CAD工具", version="2.0", publisher="赫思")],
    )
    detect_path = os.path.expandvars(SEED.detect_file)
    if os.path.isfile(detect_path):
        print("  detect:", ver, "|", name, "|", src)
        assert src == "file" and name == "HesiCAD_Setup.exe", (ver, name, src)
        assert ver != "2.0", ver
        assert re.fullmatch(r"\d+(?:\.\d+)+", ver or ""), ver
    else:
        print("  detectFile not present on this machine ->", ver, src)
        assert ver is None and src == ""
    print(" ok")

    print("== 3. live check (downloads the 1.8 MB online installer, reads its file version) ==")
    apps = registry.list_installed(refresh=True)
    live = RuleEngine.check(SEED, apps=apps)
    print("  state:", live.state, "| latest:", live.latest, "| installed:", live.installed,
          "| name:", live.installed_name, "| src:", live.installed_source, "| err:", live.error)
    print("  note:", live.note)
    assert live.state in ("update", "current", "not_installed"), (live.state, live.error)
    assert re.fullmatch(r"\d+(?:\.\d+)+", live.latest or ""), live.latest
    assert live.download_url == SEED.download_url
    print("HESICAD RULE TESTS PASSED")


if __name__ == "__main__":
    main()
