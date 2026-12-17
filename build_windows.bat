@echo off
setlocal
cd /d "%~dp0"

echo === Installing HarmoTab dependencies ===
python -m pip install -r requirements.txt || exit /b 1

echo === Building HarmoTab.exe (Windows) ===
python build_release.py || exit /b 1

echo === Done! Check dist\HarmoTab.exe ===
