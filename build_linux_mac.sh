#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "=== Встановлення залежностей HarmoTab ==="
python3 -m pip install -r requirements.txt

echo "=== Збірка HarmoTab (Linux / macOS) ==="
python3 build_release.py

echo "=== Готово! Виконуваний файл знаходиться у папці dist/ ==="
