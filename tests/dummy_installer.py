"""Tiny silent installer used only by tests: registers a fake uninstall entry."""
import os
import re
import sys
import winreg

name = os.path.basename(sys.executable if getattr(sys, "frozen", False) else sys.argv[0])
m = re.search(r"WingetMateDummy-([\d.]+)\.exe", name)
ver = m.group(1) if m else "9.9.9"
with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WingetMateDummy") as key:
    winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, "WingetMateDummy")
    winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, ver)
    winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, "WingetMate Test")
sys.exit(0)
