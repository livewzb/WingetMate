"""Smoke-test the packaged WingetMate.exe (CLI auto-check + GUI launch)."""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXE = ROOT / "dist" / "WingetMate.exe"
DATA = ROOT / ".devdata_exe"

shutil.rmtree(DATA, ignore_errors=True)
env = os.environ.copy()
env["WINGETMATE_DATA_DIR"] = str(DATA)
env["WINGETMATE_INSTALLER_DIR"] = str(DATA / "安装包")
env["WINGETMATE_PORTABLE_DIR"] = str(DATA / "便携版")

print("== 1) exe --auto-check ==", flush=True)
p = subprocess.run([str(EXE), "--auto-check"], env=env, timeout=240, creationflags=subprocess.CREATE_NO_WINDOW)
print("rc:", p.returncode)
log = DATA / "logs" / "auto.log"
print("auto.log tail:\n" + (log.read_text(encoding="utf-8")[-500:] if log.exists() else "MISSING"))
print("rules.json:", (DATA / "rules.json").exists(), "| cache.json:", (DATA / "cache.json").exists(),
      "| history.json:", (DATA / "history.json").exists())
assert p.returncode == 0 and log.exists()

print("== 2) exe GUI launch ==", flush=True)
proc = subprocess.Popen([str(EXE)], env=env)
time.sleep(7)
alive = proc.poll() is None
print("alive after 7s:", alive, "| poll:", proc.poll())
subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
time.sleep(1)
print("poll after taskkill:", proc.poll())
assert alive
print("EXE SMOKE TEST PASSED")
