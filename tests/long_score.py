"""B1. Repeatable long-song measurements, separate from the fast unit suite."""
import os
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

import mido

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PyQt6.QtWidgets import QApplication
from canvas_widget import ModernTabCanvas
from midi_engine import MidiProject, ReliableAudioEngine
from midi_timing import RepeatRange


def write_score(path, minutes):
    mid = mido.MidiFile(type=1, ticks_per_beat=480)
    melody = mid.add_track()
    drums = mid.add_track()
    for i in range(minutes * 120):
        pitch = 60 + i % 12
        melody.extend([
            mido.Message("note_on", note=pitch, velocity=80),
            mido.Message("pitchwheel", pitch=-4096, time=240),
            mido.Message("note_off", note=pitch, time=240),
            mido.Message("pitchwheel", pitch=0),
        ])
        drums.extend([
            mido.Message("note_on", note=36, channel=9, velocity=72),
            mido.Message("note_off", note=36, channel=9, time=480),
        ])
    mid.save(path)


def measure(path, minutes):
    write_score(path, minutes)
    start = perf_counter()
    project = MidiProject.from_file(str(path))
    load = perf_counter() - start
    end = minutes * 60000
    assert project.total_duration_ms == end and len(project.notes) == minutes * 240
    # The grid intentionally continues after the last release.
    bars = sum(bar.ms < end for bar in project.measures)
    assert bars == minutes * 30
    assert project.measure_at_ms(end - 1).bar_number == minutes * 30

    with patch.object(ReliableAudioEngine, "_init_backend"), patch("midi_engine.threading.Thread"):
        engine = ReliableAudioEngine(project)
    times = []
    # Seek into the last sustained note. Only its melodic voice can resume.
    interval = RepeatRange(end - 250, end)
    for _ in range(21):
        start = perf_counter()
        engine.seek(interval.start_ms, selection=interval)
        with engine._lock:
            engine._advance_locked(interval.start_ms)
        times.append((perf_counter() - start) * 1000)
        assert set(engine._voices) == {(0, 71)}
        assert engine._channel_pitch[0] == -4096
    engine.shutdown()

    canvas = ModernTabCanvas(project)
    canvas.resize(1600, 850)
    canvas.set_scroll_y(400)
    canvas.set_playback_active(True)
    canvas.px_per_ms = 0.1
    frames = []
    for i in range(121):
        canvas.playhead_ms = end - 12000 + 16 * i
        canvas.set_view_start_ms(canvas.playhead_ms - 5000)
        start = perf_counter()
        image = canvas.grab()
        frames.append((perf_counter() - start) * 1000)
        assert not image.isNull()
    canvas.close()
    print(f"{minutes} min, {len(project.notes)} notes, {bars} bars, "
          f"load {load:.3f} s, seek+dispatch {times[0]:.2f}/{median(times[1:]):.3f} ms "
          f"(first/median), frame {frames[0]:.2f}/{median(frames[1:]):.2f}/"
          f"{sorted(frames[1:])[113]:.2f} ms (first/median/p95)", flush=True)


if __name__ == "__main__":
    app = QApplication([])
    with TemporaryDirectory() as tmp:
        for duration in (30, 120):
            measure(Path(tmp) / "long.mid", duration)
