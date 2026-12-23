"""1.8.0 core tests: catalog store, same-name hints, hidden-winget filter, view building.

Run with: python tests/test_catalog.py
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / ".devdata_catalog"
if DATA.exists():
    shutil.rmtree(DATA, ignore_errors=True)
os.environ["WINGETMATE_DATA_DIR"] = str(DATA)
os.environ.setdefault("WINGETMATE_INSTALLER_DIR", str(DATA / "安装包"))
os.environ.setdefault("WINGETMATE_PORTABLE_DIR", str(DATA / "便携版"))
sys.path.insert(0, str(ROOT))

from wingetmate.core import catalog as C
from wingetmate.core.models import InstalledApp, Rule, RuleStatus, WingetUpgrade


def main():
    print("== 1. keys / norm / plan validation ==")
    assert C.make_key("rule", "jiechuan") == "rule:jiechuan"
    assert C.make_key("winget", "7Zip.7zip") == "winget:7zip.7zip"
    assert C.make_key("manual", "某软件 V2").startswith("manual:")
    assert C.norm_name("Everything  (Beta)") == C.norm_name("everything beta")
    assert C.PLAN_LABELS["install"] == "待安装"
    print(" ok")

    print("== 2. store CRUD + persistence + dedupe ==")
    store = C.CatalogStore()
    n = store.add([
        C.CatalogEntry(key="", name="捷传（Jevylo Drop）", kind="rule", ref="jiechuan"),
        C.CatalogEntry(key="", name="7-Zip", kind="winget", ref="7zip.7zip"),
        C.CatalogEntry(key="", name="某自用脚本", kind="manual", ref="某自用脚本", note="仅办公机"),
    ])
    assert n == 3, n
    n2 = store.add([C.CatalogEntry(key="", name="捷传", kind="rule", ref="jiechuan")])
    assert n2 == 0, n2
    store.update("winget:7zip.7zip", plan="install", note="装机必装")
    e = store.get("winget:7zip.7zip")
    assert e.plan == "install" and e.note == "装机必装"
    # reload from disk
    store2 = C.CatalogStore()
    assert len(store2.all()) == 3
    assert store2.get("winget:7zip.7zip").plan == "install"
    assert store2.remove("manual:" + C.norm_name("某自用脚本"))
    assert len(store2.all()) == 2
    print(" ok  (catalog.json:", (DATA / "catalog.json").is_file(), ")")

    print("== 3. filter_hidden ==")
    ups = [WingetUpgrade(id="A.B", name="A", installed="1", available="2"),
           WingetUpgrade(id="C.D", name="C", installed="1", available="2")]
    assert len(C.filter_hidden(ups, set())) == 2
    out = C.filter_hidden(ups, {"a.b"})
    assert [u.id for u in out] == ["C.D"]
    assert len(C.filter_hidden(ups, set())) == 2
    print(" ok")

    print("== 4. build_views: rule / winget / hints ==")
    rule = Rule(id="jiechuan", name="捷传（Jevylo Drop）", page_url="https://example.com")
    st = RuleStatus(rule_id="jiechuan", state="update", latest="2.5.1", installed="2.3.2")
    ups = [WingetUpgrade(id="jiechuan.pkg", name="捷传", installed="2.3.2", available="2.5.1")]
    apps = [InstalledApp(name="捷传", version="2.3.2", publisher="扁担")]
    entries = [
        C.CatalogEntry(key="rule:jiechuan", name="捷传（Jevylo Drop）", kind="rule", ref="jiechuan"),
        C.CatalogEntry(key="winget:jiechuan.pkg", name="捷传", kind="winget", ref="jiechuan.pkg"),
        C.CatalogEntry(key="manual:foo", name="Foo 工具", kind="manual", ref="Foo 工具"),
    ]
    views = C.build_views(entries, {"jiechuan": rule}, {"jiechuan": st}, ups, apps)
    by_key = {v["entry"].key: v for v in views}
    rv = by_key["rule:jiechuan"]
    assert rv["installed"] == "2.3.2" and rv["latest"] == "2.5.1" and "可更新" in rv["status_text"]
    assert "winget" in rv.get("hint", ""), rv.get("hint")
    assert rv["action"] == "update", rv.get("action")
    wv = by_key["winget:jiechuan.pkg"]
    assert wv["installed"] == "2.3.2" and wv["latest"] == "2.5.1" and "可更新" in wv["status_text"]
    assert "官网规则" in wv.get("hint", ""), wv.get("hint")
    assert wv["action"] == "update", wv.get("action")
    mv = by_key["manual:foo"]
    assert mv["status_text"] in ("keep", "保持更新")
    assert mv.get("action") is None
    # action: not-installed rule -> install; winget absent from upgrade list -> install / None
    st_none = RuleStatus(rule_id="jiechuan", state="not_installed", latest="2.5.1", installed="")
    views_b = C.build_views(entries, {"jiechuan": rule}, {"jiechuan": st_none}, [], [])
    by_key_b = {v["entry"].key: v for v in views_b}
    assert by_key_b["rule:jiechuan"]["action"] == "install"
    assert by_key_b["winget:jiechuan.pkg"]["action"] == "install"  # not installed, no upgrade entry
    views_c = C.build_views(entries, {"jiechuan": rule}, {"jiechuan": st}, [], apps)
    by_key_c = {v["entry"].key: v for v in views_c}
    assert by_key_c["winget:jiechuan.pkg"]["action"] is None  # installed and up to date
    # plan sort: install first
    e_install = C.CatalogEntry(key="manual:x", name="AAA 工具", kind="manual", ref="x", plan="install")
    views2 = C.build_views([entries[0], e_install], {"jiechuan": rule}, {"jiechuan": st}, [], [])
    assert views2[0]["entry"].key == "manual:x", views2[0]["entry"].key
    print(" ok")

    print("== 5. settings round-trip for hidden ids ==")
    from wingetmate.core.settings import Settings
    s = Settings()
    s.set("hiddenWingetIds", ["a.b"])
    s.set("hiddenWingetNames", {"a.b": "A"})
    s2 = Settings()
    assert s2.get("hiddenWingetIds") == ["a.b"]
    assert s2.get("hiddenWingetNames") == {"a.b": "A"}
    print(" ok")

    print("CATALOG CORE TESTS PASSED")


if __name__ == "__main__":
    main()
