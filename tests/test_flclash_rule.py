"""FlClash (GitHub Releases) seed rule tests.

Covers: single-result winget search parsing (no Source column), rule validation,
registry-name detection against the real-world DisplayName format, and a live
check against the GitHub Releases API (no installer download here).

Run with: python tests/test_flclash_rule.py
"""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_flclash_test"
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
from wingetmate.core.versions import compare_versions
from wingetmate.core.winget import _parse_search

SEED = Rule.from_dict(next(r for r in DEFAULT_RULES if r["id"] == "flclash"))


def main():
    print("== 0. winget search parse: single result has only Name / Id / Version ==")
    out = (
        "名称    ID                版本\n"
        "\n"
        "------------------------------------------\n"
        "\n"
        "FlClash chen08209.FlClash 0.9.7+2026122018\n"
    )
    items = _parse_search(out)
    print("  parsed:", [(i.name, i.id, i.version) for i in items])
    assert len(items) == 1
    assert items[0].name == "FlClash" and items[0].id == "chen08209.FlClash"
    assert items[0].version == "0.9.7+2026122018"

    print("== 1. seed rule basics ==")
    errs = validate_rule(SEED)
    print("  errors:", errs)
    assert errs == []
    assert SEED.installer_type == "exe" and "VERYSILENT" in SEED.silent_args
    assert SEED.require_signature is False and SEED.auto_update is True
    assert compare_versions("0.9.7", "0.9.5+2026112607") > 0

    print("== 2. detection against the real-world registry name format ==")
    fake_apps = [
        InstalledApp(name="FlClash 版本 0.9.5+2026112607", version="0.9.5+2026112607", publisher="chen08209"),
        InstalledApp(name="FlClash Helper", version="9.9.9", publisher="chen08209"),
        InstalledApp(name="FlClashHelperService", version="9.9.9", publisher="chen08209"),
        InstalledApp(name="FlClash 版本 0.9.5+2026112607", version="9.9.9", publisher="someone-else"),
    ]
    ver, name, src = registry.detect_installed(SEED, apps=fake_apps)
    print("  detected:", ver, "|", name, "|", src)
    assert ver == "0.9.5+2026112607" and src == "registry" and name == "FlClash 版本 0.9.5+2026112607"

    print("== 3. live check against GitHub Releases API ==")
    apps = registry.list_installed(refresh=True)
    live = RuleEngine.check(SEED, apps=apps)
    print("  state:", live.state, "| latest:", live.latest, "| installed:", live.installed,
          "| name:", live.installed_name, "| err:", live.error)
    print("  note:", live.note)
    print("  url:", live.download_url)
    assert live.state in ("update", "current"), (live.state, live.error)
    assert live.download_url.startswith("https://github.com/concord-net/FlClash/releases/download/v")
    assert live.download_url.endswith("-windows-amd64-setup.exe")
    assert f"/FlClash-{live.latest}-windows-amd64-setup.exe" in live.download_url
    hits = [a for a in apps if a.name.startswith("FlClash")]
    if hits:
        assert live.installed_source == "registry"
        assert live.installed == max(hits, key=lambda a: compare_versions(a.version, "0")).version
    print("FLCLASH RULE TESTS PASSED")


if __name__ == "__main__":
    main()
