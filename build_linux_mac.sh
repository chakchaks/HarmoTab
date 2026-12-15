#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "=== Встановлення залежностей HarmoTab ==="
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt

echo "=== Збірка HarmoTab (Linux / macOS) ==="
python3 -m PyInstaller --noconfirm --onefile --windowed \
  --add-data "assets:assets" \
  --name "HarmoTab" \
  main.py

echo "=== Готово! Виконуваний файл знаходиться у папці dist/ ==="
