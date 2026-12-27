"""Exercise the real transport widgets with isolated settings and a controlled clock."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

import mido

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from main import QApplication, HarmoTabApp, QSettings
from midi_engine import MidiProject, ReliableAudioEngine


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
        mid.add_track().extend([mido.Message("note_on"), mido.Message("note_off", time=5760)])
        path = Path(folder.name) / "meter.mid"
        mid.save(path)
        w.load_midi_path(str(path))
        w.btn_count_in.setChecked(True)

    def test_ruler_uses_real_beats_in_both_directions_and_on_release(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from midi_timing import RepeatRange

        w = self.window
        c = w.canvas
        w.btn_loop.setChecked(True)
        c.px_per_ms = 0.1
        left = Qt.MouseButton.LeftButton
        normal = Qt.KeyboardModifier.NoModifier

        def at(ms):
            return QPoint(c.left_margin + round(ms * c.px_per_ms), 10)

        # The second bar is 3/4 at 60 BPM. Release without a final move.
        QTest.mousePress(c, left, normal, at(3920))
        QTest.mouseMove(c, at(2070))
        QTest.mouseRelease(c, left, normal, at(1080))
        self.assertEqual(c.selected_repeat(), RepeatRange(1000, 4000))
        self.assertEqual(w.engine.playback_position().repeat, c.selected_repeat())
        self.assertEqual(w.engine.get_current_ms(), 1000)
        self.assertEqual(c._loop_caption(), "2.1 → 3.1 · 1 такт")
        # The next bar is 6/8. Adjust its edge by one eighth.
        QTest.mouseClick(c, Qt.MouseButton.RightButton, normal, at(4440))
        self.assertEqual(c.selected_repeat(), RepeatRange(1000, 4500))
        self.assertEqual(c._loop_caption(), "2.1 → 3.2")
        QTest.mouseClick(c, Qt.MouseButton.RightButton, normal, at(530))
        self.assertEqual(w.engine.get_current_ms(), 500)
        self.assertEqual(c.selected_repeat(), RepeatRange(500, 4500))
        QTest.mouseDClick(c, left, normal, at(2000))
        self.assertIsNone(c.selected_repeat())

    def test_fractional_bar_lines_repeat_hidden_drums_without_the_next_downbeat(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest

        # 69 BPM, 120 PPQ. Both bar lines land between screen pixels.
        mid = mido.MidiFile(ticks_per_beat=120)
        track = mid.add_track()
        track.append(mido.MetaMessage("set_tempo", tempo=869565))
        for note, delta in ((36, 480), (38, 90), (49, 330)):
            track.append(mido.Message("note_on", channel=9, note=note, time=delta))
            track.append(mido.Message("note_off", channel=9, note=note, time=30))
        w = self.window
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "beats.mid"
            mid.save(path)
            w.load_midi_path(str(path))
        w.project.visible_tracks.clear()
        w.btn_loop.setChecked(True)
        w.btn_count_in.setChecked(False)
        c = w.canvas
        c.px_per_ms = 0.13
        e = w.engine
        e._outport = Mock()
        for mode, offset in ((0, 2), (1, 0)):
            c.view_start_ms = 3
            w.loop_mode_combo.setCurrentIndex(mode)
            QTest.mousePress(c, Qt.MouseButton.LeftButton, pos=QPoint(c.left_margin + 452 + offset, 8))
            QTest.mouseRelease(c, Qt.MouseButton.LeftButton, pos=QPoint(c.left_margin + 904 + offset, 8))
            self.assertEqual(c._loop_caption(), "2.1 → 3.1 · 1 такт")
            e._outport.send.reset_mock()
            with patch("midi_engine.time.perf_counter", return_value=0.) as clock:
                w.toggle_play()
                for ms in (0, 870, 3479, 4348, 6957, 7827):
                    clock.return_value = ms / 1000
                    e._advance_locked(e._transport_position_locked())
                w.toggle_play()
            messages = [sent.args[0] for sent in e._outport.send.call_args_list]
            self.assertEqual([m.note for m in messages if m.type == "note_on"], [36, 38] * 3)
            self.assertFalse(e._voices)

    def test_live_selection_is_installed_before_the_first_audio_tick(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest

        w = self.window
        c = w.canvas
        c.px_per_ms = 0.1
        w.btn_loop.setChecked(True)
        w.engine.play()
        left = Qt.MouseButton.LeftButton
        QTest.mousePress(c, left, pos=QPoint(c.left_margin + 100, 10))
        # Simulate the worker running while Qt is still updating the cursor.
        with patch.object(w, "_set_cursor_ms", side_effect=w.engine._advance_locked):
            QTest.mouseRelease(c, left, pos=QPoint(c.left_margin + 400, 10))
        self.assertEqual(len(w.engine._voices), 1)

    def test_free_ruler_uses_exact_bar_pixels_and_shift_only_for_one_drag(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from midi_timing import RepeatRange

        w = self.window
        c = w.canvas
        c.px_per_ms = 0.1
        c.view_start_ms = 3
        left = Qt.MouseButton.LeftButton
        shift = Qt.KeyboardModifier.ShiftModifier
        normal = Qt.KeyboardModifier.NoModifier

        def drag(offset, modifier):
            QTest.mousePress(c, left, modifier, QPoint(c.left_margin + 100 + offset, 10))
            QTest.mouseRelease(c, left, modifier, QPoint(c.left_margin + 400 + offset, 10))
            return c.selected_repeat()

        self.assertEqual(drag(1, shift), RepeatRange(1013, 4013))
        self.assertEqual(c._loop_caption(), "0:01.013 → 0:04.013")
        self.assertEqual(drag(1, normal), RepeatRange(1000, 4000))
        w.loop_mode_combo.setCurrentIndex(1)
        self.assertEqual(drag(0, normal), RepeatRange(1000, 4000))
        self.assertEqual(drag(-1, shift), RepeatRange(1000, 4000))
        self.assertEqual(drag(-1, normal), RepeatRange(993, 3993))
        QTest.mouseClick(c, left, normal, QPoint(c.left_margin + 100, 80))
        self.assertEqual(w.engine.get_current_ms(), 1003)

    def test_display_follows_seek_and_visual_clock(self):
        w = self.window
        self.assertIn("4/4 | 120.0 BPM", w.lbl_meta.text())
        w.on_minimap_seek(4000)
        self.assertIn("6/8 | 60.0 BPM", w.lbl_meta.text())
        w.on_canvas_seek(1000)
        self.assertIn("3/4 | 60.0 BPM", w.lbl_meta.text())
        w.audio_latency_ms = 100
        w.on_minimap_seek(0)
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            w.engine.play()
            clock.return_value = 1.0
            w.on_tick()
            self.assertIn("4/4 | 120.0 BPM", w.lbl_meta.text())
            clock.return_value = 1.1
            w.on_tick()
            self.assertIn("3/4 | 60.0 BPM", w.lbl_meta.text())
            w.engine.pause()
        w.stop_playback()
        self.assertIn("4/4 | 120.0 BPM", w.lbl_meta.text())

    def test_seek_sets_display_floor_and_pause_samples_between_ticks(self):
        from midi_engine import LyricEvent

        w = self.window
        w.project.lyrics = [LyricEvent(2010, "A"), LyricEvent(2150, "B")]
        w.audio_latency_ms = 100
        w.btn_count_in.setChecked(False)
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            w.toggle_play()
            w.on_minimap_seek(2000)
            clock.return_value = 0.020
            w.on_tick()
            w.canvas.grab()
            self.assertIsNotNone(w.canvas._strip)
            self.assertEqual(w.canvas.playhead_ms, 2000)
            self.assertEqual(w.karaoke_bar._find_active_idx(w.karaoke_bar.current_ms), -1)
            clock.return_value = 0.250
            w.toggle_play()
            self.assertIsNone(w.canvas._strip)
            self.assertEqual(w.engine.get_current_ms(), 2250)
            self.assertEqual(w.canvas.playhead_ms, 2150)
            self.assertEqual(w.karaoke_bar.current_ms, 2150)
            self.assertEqual(w.karaoke_bar._find_active_idx(2150), 1)
            w.on_canvas_seek(1200)
            self.assertEqual(w.engine.get_current_ms(), 1200)
            self.assertEqual(w.karaoke_bar.current_ms, 1200)
            self.assertEqual(w.karaoke_bar._find_active_idx(1200), -1)

    def test_pause_resume_and_transpose_matrix_does_not_seek(self):
        w = self.window
        w.btn_count_in.setChecked(False)
        for percent in (50, 100, 150):
            for latency in (-100, 0, 100):
                with self.subTest(percent=percent, latency=latency), \
                     patch("midi_engine.time.perf_counter", return_value=0) as clock:
                    w.slider_speed.setValue(percent)
                    w.audio_latency_ms = latency
                    w.on_canvas_seek(1000)
                    speed = percent / 100
                    with patch.object(w.engine, "seek", wraps=w.engine.seek) as seek:
                        w.toggle_play()
                        clock.return_value = 0.5
                        w.on_tick()
                        w.transpose_scope(2, "all")
                        w.undo_last_transpose()
                        w.transpose_scope(-1, "visible")
                        w.reset_all_transpose()
                        for _ in range(3):
                            w.toggle_play()
                            clock.return_value += 5  # Time spent paused is excluded.
                            self.assertEqual(w.engine.get_current_ms(), 1000 + 500 * speed)
                            self.assertEqual(w.canvas.playhead_ms, 1000 + (500 - latency) * speed)
                            w.toggle_play()
                        clock.return_value += 0.25
                        w.on_tick()
                        self.assertEqual(w.engine.get_current_ms(), 1000 + 750 * speed)
                        self.assertEqual(w.canvas.playhead_ms, 1000 + (750 - latency) * speed)
                        self.assertEqual(w.karaoke_bar.current_ms, w.canvas.playhead_ms)
                        seek.assert_not_called()
                    w.stop_playback()

    def test_repeat_cursor_crosses_boundary_once_without_qt_seeks(self):
        w = self.window
        w.btn_count_in.setChecked(False)
        w.canvas.loop_start_ms, w.canvas.loop_end_ms = 1000, 2000
        w.btn_loop.setChecked(True)
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            w.toggle_play()
            w.audio_latency_ms = -100
            clock.return_value = 0.95
            w.on_tick()
            self.assertEqual(w.canvas.playhead_ms, 1050)
            self.assertEqual(w.engine.get_current_ms(), 1950)
            w.audio_latency_ms = 100
            with patch.object(w.engine, "seek", wraps=w.engine.seek) as seek:
                for i in range(1, 11):
                    clock.return_value = i * 1.013
                    w.engine._advance_locked(w.engine._transport_position_locked())
                    w.on_tick()
                    self.assertAlmostEqual(w.engine.get_current_ms(), 1000 + 13 * i)
                    self.assertAlmostEqual(w.canvas.playhead_ms, 1000 + (13 * i - 100) % 1000)
                    self.assertEqual(w.canvas.playhead_ms, w.karaoke_bar.current_ms)
                seek.assert_not_called()
            w.on_minimap_seek(3500)
            self.assertEqual(w.canvas.playhead_ms, 1000)
            self.assertEqual(w.engine.get_current_ms(), 1000)
            w.btn_loop.setChecked(False)
            w.on_minimap_seek(3500)
            self.assertEqual(w.canvas.playhead_ms, 3500)
            self.assertEqual(w.engine.get_current_ms(), 3500)

    def test_full_song_repeat_respects_file_length_and_new_song(self):
        w = self.window
        w.btn_count_in.setChecked(False)
        w.btn_loop.setChecked(True)
        w.canvas.loop_start_ms, w.canvas.loop_end_ms = 4000, 6000
        w.canvas.loop_changed.emit()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "tab-readability.mid"))
        self.assertIsNone(w.canvas.selected_repeat())
        self.assertEqual(w.project.total_duration_ms, 4000)
        w.audio_latency_ms = 100
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            w.toggle_play()
            clock.return_value = 4.0625
            w.on_tick()
            self.assertEqual(w.engine.get_current_ms(), 62.5)
            self.assertEqual(w.canvas.playhead_ms, 3962.5)
            clock.return_value = 4.125
            w.toggle_play()
            self.assertEqual(w.canvas.playhead_ms, 25)
            w.btn_loop.setChecked(False)
            w.toggle_play()
            clock.return_value += 4.5
            w.on_tick()
            self.assertFalse(w.engine.is_playing())
            self.assertEqual(w.canvas.playhead_ms, 0)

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

    def test_slide_theme_upgrade_and_independent_choices(self):
        from PyQt6.QtGui import QColor

        w = self.window
        # Even an old custom color matching the new draw default must stay distinct.
        previous = w.canvas.theme["draw_slide"]
        w.settings.setValue("theme/slide", previous.name())
        w.load_settings()
        self.assertEqual(w.canvas.theme["blow_slide"], previous)
        self.assertNotEqual(w.canvas.theme["draw_slide"], previous)

        choices = {"blow_slide": QColor("#117788"), "draw_slide": QColor("#993344")}
        for key, color in choices.items():
            with patch("main.QColorDialog.getColor", return_value=color):
                w.theme_actions[f"theme_{key}"].trigger()
        w.save_settings()
        w.canvas.theme.update(dict.fromkeys(choices, QColor("#000000")))
        w.load_settings()
        for key, color in choices.items():
            self.assertEqual(w.canvas.theme[key], color)

    def test_reopening_output_list_finds_reconnected_port_without_switching(self):
        w = self.window
        combo = w.midi_out_combo
        w.engine.output_id = "none"
        outputs = [("port:new", "New keyboard"), ("none", "(No MIDI Output)")]
        with patch.object(w.engine, "get_available_outputs", return_value=outputs), \
             patch.object(w.engine, "set_output_device") as switch, \
             patch("main.QComboBox.showPopup"):
            combo.showPopup()
            self.assertEqual(combo.currentData(), "none")
            switch.assert_not_called()
            combo.setCurrentIndex(combo.findData("port:new"))
            switch.assert_called_once_with("port:new")

    def test_screen_and_print_use_actual_beat_positions(self):
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QImage, QPainter

        canvas = self.window.canvas
        mid = mido.MidiFile(type=0, ticks_per_beat=480)
        mid.add_track().extend([mido.MetaMessage("set_tempo", tempo=1_000_000, time=240),
                                mido.MetaMessage("time_signature", numerator=3, time=960)])
        project = MidiProject()
        project._parse_midi(mid)
        self.window.project.replace_with(project)
        for printing in (False, True):
            with self.subTest(printing=printing):
                image = QImage(600, 480, QImage.Format.Format_ARGB32)
                painter = QPainter(image)
                recorder = Mock(wraps=painter)
                try:
                    canvas.render_viewport_slice(recorder, 0, 2250, QRectF(0, 0, 600, 480),
                                                 0.2, 16, 12, is_printing=printing)
                finally:
                    painter.end()
                lines = [x1 - canvas.left_margin for (x1, y1, x2, _), _kwargs in recorder.drawLine.call_args_list
                         if x1 == x2 and y1 == 22]
                self.assertEqual(lines, [150, 350])  # Beats at 750 and 1750 ms before the change at 2250.

    def test_pdf_page_turn_at_actual_fifth_bar(self):
        from PyQt6.QtGui import QPdfWriter

        canvas = self.window.canvas
        # Bar starts: 0, 1000, 4000, 7000, 10000, 13000 ms.
        with tempfile.TemporaryDirectory() as tmp:
            writer = QPdfWriter(str(Path(tmp) / "meter.pdf"))
            with patch.object(canvas, "render_viewport_slice", wraps=canvas.render_viewport_slice) as draw:
                self.assertTrue(canvas.export_multipage_pdf(writer))
            del writer
        self.assertEqual([(c.kwargs["start_ms"], c.kwargs["end_ms"]) for c in draw.call_args_list],
                         [(0, 10_000), (10_000, 13_000)])

    def test_zooming_out_at_bottom_keeps_staff_in_view(self):
        w = self.window
        w.canvas.resize(1000, 500)
        w.on_zoom_y(38)
        w.vbar.setValue(w.vbar.maximum())
        w.on_zoom_y(14)
        self.assertEqual(w.canvas.scroll_y, w.vbar.maximum())
        self.assertEqual(w.canvas.scroll_y, w.vbar.value())

    def test_long_midi_scroll_round_trip_and_return_to_normal_scale(self):
        w = self.window
        midi = mido.MidiFile(type=0, ticks_per_beat=480)
        midi.add_track().extend([mido.MetaMessage("set_tempo", tempo=16_000_000),
                                 mido.MetaMessage("time_signature", numerator=128, denominator=1),
                                 mido.MetaMessage("end_of_track", time=72_000_000)])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "long.mid"
            midi.save(path)
            w.load_midi_path(str(path))
        self.assertEqual(w.project.total_duration_ms, 2_400_000_000)
        w.hbar.setValue(w.hbar.maximum())
        end = w.project.total_duration_ms + 500 - w.canvas.get_visible_duration_ms() * 0.5
        self.assertAlmostEqual(w.canvas.view_start_ms, end, delta=1)
        w.hbar.setValue(w.hbar.maximum() // 2)
        self.assertAlmostEqual(w.canvas.view_start_ms, end / 2, delta=2)
        w.project.total_duration_ms = 60_000
        w.rewind_to_start()
        w.hbar.setValue(1234)
        self.assertEqual(w.canvas.view_start_ms, 1234)

    def test_delayed_count_in_does_not_burst_or_shorten_last_beat(self):
        w = self.window
        with patch.object(w.engine, "play_metronome_click") as click, \
             patch("main.perf_counter", return_value=10.0) as clock:
            w.toggle_play()
            # Qt was busy until after the original deadline for all four beats.
            for t in (12.1, 12.6, 13.1):
                clock.return_value = t
                w._on_count_in_tick()
                self.assertEqual(w._count_in_timer.interval(), 500)
                self.assertFalse(w.engine.is_playing())
            self.assertEqual(click.call_count, 4)
            clock.return_value = 13.6
            w._on_count_in_tick()
            self.assertTrue(w.engine.is_playing())

    def test_count_in_jitter_and_resume_keep_engine_position(self):
        w = self.window
        w.on_canvas_seek(1000)
        with patch.object(w.engine, "play_metronome_click"), \
             patch("midi_engine.time.perf_counter", return_value=5.0) as audio, \
             patch("main.perf_counter", return_value=10.0) as clock:
            w.engine.play()
            audio.return_value = 5.25
            w.toggle_play()
            self.assertEqual(w.engine.get_current_ms(), 1250)
            w.toggle_play()
            clock.return_value = 11.01
            w._on_count_in_tick()
            self.assertEqual(w._count_in_timer.interval(), 990)
            clock.return_value = 12.0
            w._on_count_in_tick()
            clock.return_value = 13.0
            audio.return_value = 9.0
            w._on_count_in_tick()
            self.assertTrue(w.engine.is_playing())
            self.assertEqual(w.engine.get_current_ms(), 1250)

    def test_exact_page_boundary_omits_zero_length_notes_and_next_bar_label(self):
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QImage, QPainter
        from midi_engine import NoteEvent

        w = self.window
        row = w.project.notes[0].track_idx
        w.project.notes = [
            NoteEvent(row, 0, 60, 90, 9000, 1000),   # Ends on the page boundary.
            NoteEvent(row, 0, 62, 90, 9500, 1000),   # Crosses it.
            NoteEvent(row, 0, 64, 90, 10000, 1000),  # Starts there.
        ]
        for printing in (True, False):
            for start, end in ((0, 10000), (10000, 13000)):
                with self.subTest(printing=printing, start=start):
                    image = QImage(1200, 800, QImage.Format.Format_ARGB32)
                    painter = QPainter(image)
                    recorder = Mock(wraps=painter)
                    try:
                        w.canvas.render_viewport_slice(recorder, start, end, QRectF(0, 0, 1200, 800),
                                                       0.1, 16, 12, is_printing=printing)
                    finally:
                        painter.end()
                    rects = recorder.drawRect if printing else recorder.drawRoundedRect
                    widths = sorted(c.args[0].width() for c in rects.call_args_list)
                    self.assertEqual(widths, [50, 100])
                    if printing:
                        labels = [c.args[-1] for c in recorder.drawText.call_args_list]
                        self.assertNotIn(f"{w.canvas.bar_label_prefix} {5 if start == 0 else 6}", labels)

    def test_bend_preserves_time_and_pitch_across_page_break(self):
        from midi_engine import NoteEvent, PitchBendPoint

        note = NoteEvent(0, 0, 60, 80, 9500, 1000)
        note.bend_points = [PitchBendPoint(300, 1, 4096), PitchBendPoint(700, 0, 0)]

        def bounds(start, end):
            return self.window.canvas._build_bent_note_path(
                note, start, end, 0, 0.1, 50, 10, 16
            ).boundingRect()

        first, second = bounds(0, 10000), bounds(10000, 13000)
        self.assertEqual((first.left(), first.right()), (950, 1000))
        self.assertEqual((second.left(), second.right()), (0, 50))
        held = bounds(9800, 10200)
        self.assertEqual((held.width(), held.height()), (40, 10))
        self.assertAlmostEqual(held.center().y(), 50 - 16 * 0.58)
        self.assertEqual(bounds(10200, 10500).center().y(), 50)

    def test_key_only_change_follows_cursor_latency_and_undo(self):
        w = self.window
        midi = mido.MidiFile(type=0, ticks_per_beat=500)
        midi.add_track().extend([mido.Message("note_on", note=60),
                                 mido.Message("note_off", note=60, time=1000),
                                 mido.MetaMessage("key_signature", key="Db"),
                                 mido.Message("note_on", note=61),
                                 mido.Message("note_off", note=61, time=1000)])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "keys.mid"
            midi.save(path)
            w.load_midi_path(str(path))

        w.apply_language("en")
        self.assertTrue(w.lbl_meta.text().endswith("Key: C (est.)"))
        w.audio_latency_ms = 100
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            w.engine.play()
            clock.return_value = 1.096
            w.on_tick()
            self.assertTrue(w.lbl_meta.text().endswith("Key: C (est.)"))
            clock.return_value = 1.1
            w.on_tick()
            self.assertTrue(w.lbl_meta.text().endswith("Key: Db"))
            w.engine.pause()
        w.transpose_scope(2, "all")
        self.assertTrue(w.lbl_meta.text().endswith("Key: Eb"))
        w.undo_last_transpose()
        self.assertTrue(w.lbl_meta.text().endswith("Key: Db"))
        w.on_minimap_seek(996)
        self.assertTrue(w.lbl_meta.text().endswith("Key: C (est.)"))

    def test_page_turn_during_layout_change_and_on_next_page(self):
        from PyQt6.QtCore import QSignalBlocker

        w = self.window
        w.resize(1120, 690)
        # Keep three page turns inside the short fixture even on a 4K display.
        w.canvas.setMaximumWidth(1440)
        w.show()
        self.app.processEvents()
        w.scroll_mode_combo.setCurrentIndex(w.scroll_mode_combo.findData("page"))
        w.on_zoom_x(35)
        w.btn_count_in.setChecked(False)
        c = w.canvas
        # The MIDI clock keeps running while Qt rearranges the toolbars between ticks.
        with patch("midi_engine.time.perf_counter", return_value=0.) as clock, QSignalBlocker(w.ui_timer):
            w.toggle_play()
            w.on_tick()
            with patch.object(w.engine, "seek", wraps=w.engine.seek) as seek:
                clock.return_value = c.get_visible_duration_ms() * .95 / 1000
                w.practice_button.click()
                self.app.processEvents()
                self.assertGreater(c.view_start_ms, 0)
                self.assertAlmostEqual(c.playhead_ms, clock.return_value * 1000)
                self.assertFalse(w.follow_button.isChecked())
                for full in (True, False):
                    w._apply_fullscreen_state(full)
                    self.app.processEvents()
                    start = c.view_start_ms
                    span = c.get_visible_duration_ms()
                    clock.return_value = (start + span * .95) / 1000
                    w.on_tick()
                    self.assertGreater(c.view_start_ms, start)
                    self.assertAlmostEqual(c.playhead_ms - c.view_start_ms, span * .04)
                    self.assertTrue(w.engine.is_playing())
                c.browse_to(0)
                w.practice_button.click()
                self.app.processEvents()
                w.on_tick()
                self.assertTrue(w.follow_button.isChecked())
                self.assertEqual(c.view_start_ms, 0)
                seek.assert_not_called()

    def test_browse_across_wrap_then_rejoin_without_touching_transport(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from midi_timing import RepeatRange

        w = self.window
        w.show()
        w.raise_()
        w.activateWindow()
        w.canvas.setFocus()
        # Window shortcuts require native activation, which is asynchronous on Cocoa.
        self.assertTrue(QTest.qWaitForWindowActive(w))
        w.canvas.resize(780, 400)
        w.on_zoom_x(35)
        w.btn_count_in.setChecked(False)
        w.canvas.loop_start_ms, w.canvas.loop_end_ms = 1000, 4000
        w.btn_loop.setChecked(True)
        with patch("midi_engine.time.perf_counter", return_value=0.) as clock:
            w.on_minimap_seek(3700)
            w.toggle_play()
            with patch.object(w.engine, "seek", wraps=w.engine.seek) as seek:
                w.hbar.setValue(6000)
                clock.return_value = 0.6
                w.on_tick()
                self.assertEqual(w.canvas.view_start_ms, 6000)
                self.assertAlmostEqual(w.canvas.playhead_ms, 1300)
                self.assertTrue(w.follow_button.isChecked())
                w.on_zoom_x(30)
                self.assertEqual(w.canvas.view_start_ms, 6000)
                w.follow_button.click()
                self.assertLess(w.canvas.view_start_ms, 1300)
                self.assertFalse(w.follow_button.isChecked())
                QTest.keyClick(w.canvas, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
                self.assertTrue(w.follow_button.isChecked())
                QTest.keyClick(w.canvas, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
                self.assertFalse(w.follow_button.isChecked())
                self.assertTrue(w.engine.is_playing())
                self.assertEqual(w.engine.playback_position().repeat, RepeatRange(1000, 4000))
                seek.assert_not_called()
            w.canvas.browse_to(6000)
            w.on_minimap_seek(2000)
            self.assertEqual(w.engine.get_current_ms(), 2000)
            self.assertFalse(w.follow_button.isChecked())

    def test_manual_browse_respects_off_mode_and_vertical_wheel(self):
        from PyQt6.QtCore import QPoint, QPointF, Qt
        from PyQt6.QtGui import QWheelEvent

        w = self.window
        w.canvas.resize(640, 450)
        w.on_zoom_x(25)
        for mod in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ShiftModifier):
            wheel = QWheelEvent(QPointF(), QPointF(), QPoint(), QPoint(0, -120),
                                Qt.MouseButton.NoButton, mod, Qt.ScrollPhase.ScrollUpdate, False)
            self.app.sendEvent(w.canvas, wheel)
            self.assertEqual(w.follow_button.isChecked(), bool(mod & Qt.KeyboardModifier.ShiftModifier))
        w.scroll_mode_combo.setCurrentIndex(w.scroll_mode_combo.findData("off"))
        w.canvas.browse_to(5500)
        w.follow_button.click()
        self.assertEqual(w.canvas.view_start_ms, 0)
        self.assertEqual(w.scroll_mode, "off")
        self.assertFalse(w.follow_button.isChecked())

    def test_grips_preview_without_replacing_active_repeat_and_reject_crossing(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from midi_timing import RepeatRange

        w, c = self.window, self.window.canvas
        c.resize(850, 450)
        c.px_per_ms = 0.1
        c.loop_start_ms, c.loop_end_ms = 1000, 4000
        c.loop_changed.emit()
        w.btn_loop.setChecked(True)
        original = RepeatRange(1000, 4000)
        self.assertEqual(w.selection_caption.text(), "2.1 → 3.1 · 1 такт")
        left = Qt.MouseButton.LeftButton
        pos = QPoint(c.left_margin + 96, 20)
        with patch.object(w.engine, "set_repeat", wraps=w.engine.set_repeat) as commit:
            for cancel in (False, True):
                QTest.mousePress(c, left, pos=pos)
                QTest.mouseMove(c, pos + QPoint(107, 0))
                self.assertEqual(c.loop_start_ms, 2000)
                self.assertEqual(w.engine.playback_position().repeat, original)
                if cancel:
                    QTest.keyClick(c, Qt.Key.Key_Escape)
                QTest.mouseRelease(c, left, pos=pos + QPoint(320, 0))
                self.assertEqual(c.selected_repeat(), original)
                self.assertEqual(w.selection_caption.text(), "2.1 → 3.1 · 1 такт")
            commit.assert_not_called()
            end = QPoint(c.left_margin + 404, 20)
            QTest.mousePress(c, left, pos=end)
            QTest.mouseRelease(c, left, pos=end + QPoint(51, 0))
            commit.assert_called_once_with(RepeatRange(1000, 4500))
        shift = Qt.KeyboardModifier.ShiftModifier
        QTest.mousePress(c, left, shift, pos)
        QTest.mouseRelease(c, left, shift, pos + QPoint(25, 0))
        self.assertEqual(c.selected_repeat(), RepeatRange(1250, 4500))
        with patch.object(w.engine, "seek") as seek:
            w.clear_selection.click()
            self.assertIsNone(c.selected_repeat())
            self.assertTrue(w.clear_selection.isHidden())
            self.assertEqual(w.engine.playback_position().repeat, RepeatRange(0, w.project.total_duration_ms))
            seek.assert_not_called()
