@echo off
rem WingetMate 打包脚本：双击或在仓库根目录执行即可（需要已安装 Python + requirements.txt 里的依赖）
setlocal
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name WingetMate ^
  --icon wingetmate\resources\app.ico ^
  --add-data "wingetmate\resources;wingetmate\resources" ^
  --version-file wingetmate\resources\version_info.txt ^
  --exclude-module tkinter --exclude-module unittest --exclude-module pydoc ^
  --distpath dist --workpath build\pyinstaller --specpath build\pyinstaller run.py
echo.
echo 完成：dist\WingetMate.exe
endlocal
