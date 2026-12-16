"""Exercise the real transport widgets with isolated settings and a controlled clock."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import mido

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from main import QApplication, HarmoTabApp, QSettings, ReliableAudioEngine


class TimingWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        settings = QSettings(str(Path(folder.name) / "settings.ini"), QSettings.Format.IniFormat)
        with patch("main.QSettings", return_value=settings), \
             patch.object(ReliableAudioEngine, "_init_backend"), \
             patch.object(ReliableAudioEngine, "get_available_outputs", return_value=[("auto", "Test")]), \
             patch("midi_engine.threading.Thread"):
            w = self.window = HarmoTabApp()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        mid = mido.MidiFile(type=1, ticks_per_beat=480)
        mid.add_track().extend([
            mido.MetaMessage("set_tempo", tempo=1_000_000, time=960),
            mido.MetaMessage("time_signature", numerator=3, denominator=4),
            mido.MetaMessage("time_signature", numerator=6, denominator=8, time=1440),
        ])
        mid.add_track().extend([mido.Message("note_on"), mido.Message("note_off", time=4800)])
        path = Path(folder.name) / "meter.mid"
        mid.save(path)
        w.load_midi_path(str(path))
        w.btn_count_in.setChecked(True)

    def test_display_follows_seek_and_visual_clock(self):
        w = self.window
        self.assertIn("4/4 | 120.0 BPM", w.lbl_meta.text())
        w.on_minimap_seek(4000)
        self.assertIn("6/8 | 60.0 BPM", w.lbl_meta.text())
        w.on_canvas_seek(1000)
        self.assertIn("3/4 | 60.0 BPM", w.lbl_meta.text())
        w.audio_latency_ms = 100
        w.on_tick()
        self.assertIn("4/4 | 120.0 BPM", w.lbl_meta.text())
        w.engine.seek(1100)
        w.on_tick()
        self.assertIn("3/4 | 60.0 BPM", w.lbl_meta.text())
        w.stop_playback()
        self.assertIn("4/4 | 120.0 BPM", w.lbl_meta.text())

    def test_count_in_uses_engine_position_despite_display_latency(self):
        w = self.window
        w.on_minimap_seek(1000)
        w.canvas.playhead_ms = 900
        with patch.object(w.engine, "play_metronome_click") as click, \
             patch("main.perf_counter", return_value=10.0) as clock:
            w.toggle_play()
            self.assertEqual(w._count_in_timer.interval(), 1000)
            self.assertEqual(w.btn_count_in.text(), "3")
            for t in (11, 12, 13):
                self.assertFalse(w.engine.is_playing())
                clock.return_value = t
                w._on_count_in_tick()
            self.assertEqual(click.call_args_list, [call(strong=True), call(strong=False), call(strong=False)])
            self.assertTrue(w.engine.is_playing())
            self.assertFalse(w._count_in_timer.isActive())

    def test_loop_start_and_speed_change_during_six_eighths(self):
        w = self.window
        w.btn_loop.setChecked(True)
        w.canvas.loop_start_ms, w.canvas.loop_end_ms = 4000, 6000
        w.slider_speed.setValue(125)
        with patch.object(w.engine, "play_metronome_click") as click, \
             patch("main.perf_counter", return_value=10.0) as clock:
            w.toggle_play()
            self.assertEqual(w.engine.get_current_ms(), 4000)
            self.assertIn("6/8 | 60.0 BPM", w.lbl_meta.text())
            self.assertEqual(w.btn_count_in.text(), "6")
            self.assertEqual(w._count_in_timer.interval(), 400)
            clock.return_value = 10.2
            w.slider_speed.setValue(50)
            self.assertEqual(w._count_in_timer.interval(), 500)
            for i in range(1, 6):
                clock.return_value = 9.7 + i
                w._on_count_in_tick()
                self.assertEqual(w._count_in_timer.interval(), 1000)
            self.assertEqual(click.call_args_list, [call(strong=True)] + [call(strong=False)] * 5)
            w.toggle_play()
            self.assertFalse(w.engine.is_playing())
            self.assertFalse(w._count_in_timer.isActive())

    def test_seek_cancels_old_count_in(self):
        w = self.window
        with patch.object(w.engine, "play_metronome_click") as click:
            w.toggle_play()
            w.on_canvas_seek(4200)
            w._on_count_in_tick()
            self.assertFalse(w.engine.is_playing())
            self.assertFalse(w._count_in_timer.isActive())
            self.assertEqual(w.btn_count_in.text(), "123")
            click.assert_called_once_with(strong=True)

    def test_fast_count_in_releases_previous_click_before_retrigger(self):
        engine = self.window.engine
        engine._outport = Mock()
        with patch("midi_engine.threading.Timer", side_effect=[Mock(), Mock()]) as timer:
            engine.play_metronome_click(strong=True)
            engine.play_metronome_click()
            timer.call_args_list[0].args[1]()
            timer.call_args_list[1].args[1]()
        self.assertEqual([(args[0].type, args[0].note) for args, _ in engine._outport.send.call_args_list],
                         [("note_on", 76), ("note_off", 76), ("note_on", 77), ("note_off", 77)])
