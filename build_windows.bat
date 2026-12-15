@echo off
cd /d "%~dp0"

echo === Installing HarmoTab dependencies ===
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

echo === Building HarmoTab.exe (Windows) ===
python -m PyInstaller --noconfirm --onefile --windowed ^
  --add-data "assets;assets" ^
  --name "HarmoTab" ^
  main.py

echo === Done! Check dist\HarmoTab.exe ===
pause
