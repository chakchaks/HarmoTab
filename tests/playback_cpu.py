"""Manual Perelaz comparison. The optional archive includes two historical UIs."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from PyQt6.QtCore import QEventLoop, QSettings, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, Qt.TimerType.PreciseTimer, loop.quit)
    loop.exec()


def measure(version, song, device):
    if version in ("8.6", "9"):
        old = ROOT / "baselines" / version
        if not all((old / f).is_file() for f in ("main.py", "canvas_widget.py")):
            raise FileNotFoundError(old)
        sys.path.insert(0, str(old))
    import main

    with tempfile.TemporaryDirectory() as folder:
        settings = QSettings(str(Path(folder) / "test.ini"), QSettings.Format.IniFormat)
        for key, value in (("harp_type", "Chromatic (14 holes, Solo)"), ("color_mode", "action"),
                           ("zoom_x", 7), ("zoom_y", 30), ("tab_height_scale", 165), ("font_size", 14)):
            settings.setValue(key, value)
        with patch.object(main, "QSettings", return_value=settings), \
                patch.object(main.ReliableAudioEngine, "_init_backend"):
            window = main.HarmoTabApp()
        try:
            window.engine.set_output_device(device)
            if window.engine.output_id != device:
                raise RuntimeError("MIDI output unavailable")
            window._populate_midi_out_combo()
            window.apply_preset("classic")
            window.load_midi_path(song)
            if window.project.total_duration_ms < 102000 or not {1, 9} <= window.project.visible_tracks:
                raise ValueError("Select Perelaz mij perelaz.mid")
            window.project.visible_tracks = {1, 9}
            window._sync_visibility_checkboxes()
            window.canvas.invalidate_cache()
            window.setWindowTitle(f"HarmoTab {version} · CPU")
            window.showMaximized()
            wait(300)
            if not window.isVisible():
                return
            window.on_minimap_seek(90000)
            ticks = 0

            def tick():
                nonlocal ticks
                ticks += 1

            window.ui_timer.timeout.connect(tick)
            window.toggle_play()
            wait(1000)
            ticks = 0
            start = time.perf_counter()
            cpu = time.process_time()
            wait(10000)
            cpu = time.process_time() - cpu
            elapsed = time.perf_counter() - start
            if not window.isVisible():
                return
            if (window.engine.output_id != device or not ticks or window.isMinimized()
                    or abs(window.engine.get_current_ms() - 101000) > 500):
                raise RuntimeError("Playback interrupted")
            print(json.dumps([100 * cpu / elapsed / (os.cpu_count() or 1),
                              cpu * 1000 / ticks, ticks / elapsed]))
        finally:
            window.close()


def compare():
    from midi_engine import ReliableAudioEngine

    song, _ = QFileDialog.getOpenFileName(None, "Виберіть Perelaz mij perelaz.mid", "", "MIDI (*.mid)")
    if not song:
        return
    outputs = {f"{name} ({code.split(':')[0]})": code
               for code, name in ReliableAudioEngine._midi_outputs()}
    outputs["Без звуку"] = "none"
    label, ok = QInputDialog.getItem(None, "HarmoTab · CPU",
                                     "Вихід MIDI для трьох програвань по 11 с",
                                     list(outputs), 0, False)
    if not ok:
        return
    versions = ["8.6", "9", "CPU"] if (ROOT / "baselines").is_dir() else ["CPU"]
    results = [label, "Версія     CPU процесу     мс/оновлення     оновлень/с"]
    for version in versions:
        # Each version loads its own modules and starts with fresh caches.
        run = subprocess.run([sys.executable, "-B", __file__, "--run", version, song, outputs[label]],
                             stdout=subprocess.PIPE)
        if run.returncode:
            QMessageBox.warning(None, "HarmoTab", f"Перевірку {version} перервано. "
                                "Перевірте файл, доступність виходу і повідомлення в консолі.")
            return
        if not run.stdout.strip():
            return
        cpu, ms, rate = json.loads(run.stdout.splitlines()[-1])
        line = f"{version:6}        {cpu:.2f}%                {ms:.2f}                    {rate:.1f}"
        print(line, flush=True)
        results.append(line)
    QMessageBox.information(None, "HarmoTab · CPU", "\n".join(results))


if __name__ == "__main__":
    app = QApplication([])
    if sys.argv[1:2] == ["--run"]:
        measure(*sys.argv[2:])
    else:
        compare()
