# HarmoTab — Cross-Platform Harmonica Tablature & MIDI Studio

Кросплатформенний редактор та плеєр табулатур для губної гармоніки (Linux, Windows, macOS) на базі Python 3 та PyQt6.

## Структура проєкту

* `main.py` — головне вікно, меню файлу з історією 10 останніх треків, панель керування, зумування по X/Y, налаштування вигляду та перекладів.
* `midi_engine.py` — парсер MIDI Type 0 / Type 1 / KAR, визначення тональності, захищене від ударних транспонування та кросплатформенний синтезатор (FluidSynth + системні MIDI-порти).
* `canvas_widget.py` — діатонічний нотний стан, підсвічування активних нот, луп-регіони, караоке-рядок, мінікарта та багатосторінковий експорт у PDF.
* `harmonica_models.py` — моделі гармонік (Richter, Paddy Richter, Country, Chromatic 12/16) та мапінг нот.
* `assets/` — папка для файлу SoundFont (`.sf2`), який автоматично підхоплюється програмою на будь-якій ОС.
* `build_linux_mac.sh` — скрипт локальної компіляції для Linux та macOS.
* `build_windows.bat` — скрипт локальної компіляції для Windows.
* `.github/workflows/build.yml` — автоматична хмарна збірка під усі 3 ОС у GitHub Actions.

## Як додати студійний звук (SoundFont `.sf2`)

Покладіть будь-який General MIDI SoundFont (наприклад, `FluidR3_GM.sf2` або `GeneralUser_GS.sf2`) у папку `assets/` перед запуском або компіляцією — програма автоматично вшиє його всередину виконуваного файлу.

## Локальна збірка

* **Linux / macOS:**
  ```bash
  chmod +x build_linux_mac.sh
  ./build_linux_mac.sh
  ```
* **Windows:**
  Запустіть `build_windows.bat` подвійним кліком або в терміналі.
