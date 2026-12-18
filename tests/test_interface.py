"""Stage 8: main window with a disposable profile and no physical MIDI output."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from main import QApplication, HarmoTabApp, QSettings, ReliableAudioEngine


class InterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.profile = self.root / "profile.ini"
        self.enterContext(patch.object(ReliableAudioEngine, "_init_backend"))
        self.enterContext(patch.object(ReliableAudioEngine, "get_available_outputs",
                                       return_value=[("auto", "Test")]))
        self.enterContext(patch("midi_engine.threading.Thread"))
        self.enterContext(patch.object(HarmoTabApp, "_get_lang_dirs", return_value=[str(self.root)]))

    def window(self):
        settings = QSettings(str(self.profile), QSettings.Format.IniFormat)
        with patch("main.QSettings", return_value=settings):
            w = HarmoTabApp()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        return w

    def test_bad_fields_are_isolated_and_valid_legacy_values_survive(self):
        self.profile.write_text("""[General]
font_size=oops
font_family=
zoom_x=99999999999999
zoom_y=oops
audio_latency_ms=-999
tab_height_scale=-8
count_in_enabled=nonsense
metronome_enabled=1
tracks_visible=false
harp_type="Chromatic (14 holes, Solo)"
harp_key=Db
language=en
recent_files=older.mid
[theme]
slide=#112233
""")
        w = self.window()
        self.assertEqual((w.canvas.tab_font_size, w.canvas.tab_font_family), (12, "JetBrains Mono"))
        self.assertEqual((w.slider_zoom_x.value(), w.canvas.row_height), (35, 22))
        self.assertEqual((w.canvas.tab_height_scale, w.audio_latency_ms), (0.8, -600))
        self.assertFalse(w.btn_count_in.isChecked())
        self.assertTrue(w.canvas.snap_to_beats)
        self.assertTrue(w.engine.metronome_enabled)
        self.assertTrue(w.track_box.isHidden())
        self.assertEqual(w.current_lang, "en")
        self.assertEqual(w.canvas.harp_type, "Chromatic (14 holes, Solo)")
        self.assertEqual(w.canvas.harp_key, "Db")
        self.assertEqual(w.canvas.theme["blow_slide"].name(), "#112233")
        self.assertEqual(w.recent_files, ["older.mid"])

    def test_restart_preserves_modes_and_preferences_without_starting_playback(self):
        first = self.window()
        first.apply_language("en")
        first.slider_zoom_y.setValue(32)
        first.audio_latency_ms = -75
        first.canvas.tab_height_scale = 1.65
        first.btn_count_in.setChecked(True)
        first.btn_loop.setChecked(True)
        first.btn_toggle_tracks.setChecked(False)
        first.acc_actions["sharps"][0].trigger()
        for combo in (first.color_mode_combo, first.tab_display_combo, first.scroll_mode_combo, first.loop_mode_combo):
            combo.setCurrentIndex(1)
        first.close()
        first.settings.sync()
        w = self.window()
        self.assertEqual((w.current_lang, w.audio_latency_ms), ("en", -75))
        self.assertEqual((w.canvas.row_height, w.canvas.tab_height_scale), (32, 1.65))
        self.assertEqual((w.canvas.color_mode, w.canvas.tab_display_mode, w.scroll_mode),
                         ("action", "notes", "page"))
        self.assertEqual(w.canvas.accidental_mode, "sharps")
        self.assertTrue(w.btn_count_in.isChecked() and w.btn_loop.isChecked())
        self.assertFalse(w.canvas.snap_to_beats)
        self.assertEqual(w.loop_mode_combo.currentText(), "Free")
        w.apply_language("uk")
        self.assertEqual(w.loop_mode_combo.currentText(), "Вільно")
        self.assertTrue(w.track_box.isHidden())
        self.assertFalse(w._count_in_timer.isActive() or w.engine.is_playing())

    def test_language_switch_updates_loaded_rows_without_accumulating_actions(self):
        from main import QAction, BUILTIN_TRANSLATIONS

        self.assertEqual(BUILTIN_TRANSLATIONS["uk"].keys(), BUILTIN_TRANSLATIONS["en"].keys())
        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "S1-Clock.mid"))
        w.midi_out_combo.addItem("", "none")
        actions = len(w.findChildren(QAction))
        for code in ("en", "uk") * 4:
            next(a for a in w.lang_group.actions() if a.data() == code).trigger()
            self.assertEqual(w.current_lang, code)
            self.assertEqual(w.main_toolbar.windowTitle(), w.tr_text("main_toolbar"))
            self.assertEqual(w.view_toolbar.windowTitle(), w.tr_text("view_toolbar"))
            self.assertEqual(len(w.findChildren(QAction)), actions)
            self.assertEqual(w.track_table.item(0, 2).toolTip(), w.tr_text("dlg_color_track"))
            self.assertEqual(w.track_table.cellWidget(0, 4).toolTip(), w.tr_text("track_gear_tip"))
            self.assertEqual(w.midi_out_combo.itemText(1), w.tr_text("no_output"))
            self.assertEqual(w.canvas.bar_label_prefix, w.tr_text("bar_prefix"))
            self.assertEqual(w.act_open.text(), w.tr_text("act_open"))

    def test_external_pack_rejects_broken_fields_individually(self):
        import json
        from main import BUILTIN_TRANSLATIONS

        (self.root / "uk.json").write_text(json.dumps({
            "btn_file": "Меню", "lbl_speed": "{wrong}", "lbl_meta": "{num",
            "track_sources": None, "act_print": " ", "pdf_progress": "{total} / {cur}"
        }), encoding="utf-8-sig")
        w = self.window()
        self.assertEqual(w.btn_file.text(), "Меню")
        for key in ("lbl_speed", "lbl_meta", "track_sources", "act_print", "_lang_name"):
            self.assertEqual(w.tr_text(key), BUILTIN_TRANSLATIONS["uk"][key])
        self.assertEqual(w.tr_text("pdf_progress").format(cur=1, total=2), "2 / 1")

    def test_keyboard_after_language_switch_and_in_other_widgets(self):
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QLineEdit
        from main import Qt

        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "S1-Clock.mid"))
        w.resize(800, 600)  # Force the Tools button into toolbar overflow.
        w.show()
        w.apply_language("en")
        w.activateWindow()
        self.app.processEvents()
        ctrl = Qt.KeyboardModifier.ControlModifier
        QTest.keyClick(w.canvas, Qt.Key.Key_Tab)
        self.assertTrue(w.track_box.isHidden())
        QTest.keyClick(w.canvas, Qt.Key.Key_U, ctrl)
        self.assertEqual(len(w.project.transpose_history), 1)
        QTest.keyClick(w.canvas, Qt.Key.Key_Z, ctrl)
        self.assertFalse(w.project.transpose_history)
        with patch("main.QFileDialog.getOpenFileName", return_value=("", "")) as choose:
            QTest.keyClick(w.canvas, Qt.Key.Key_O, ctrl)
            choose.assert_called_once()
        other = QLineEdit()
        QTest.keyClick(other, Qt.Key.Key_Space)
        self.assertEqual(other.text(), " ")
        QTest.keyClick(w.canvas, Qt.Key.Key_Space, ctrl)
        self.assertFalse(w.engine.is_playing())
        QTest.keyClick(w.canvas, Qt.Key.Key_Space)
        self.assertTrue(w.engine.is_playing())
        QTest.keyClick(w.canvas, Qt.Key.Key_Space)
        self.assertFalse(w.engine.is_playing())

    def test_disabling_count_in_or_changing_its_target_prevents_stale_start(self):
        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "S1-Clock.mid"))
        with patch.object(w.engine, "play_metronome_click") as click:
            for change_target in (False, True):
                w.btn_count_in.setChecked(True)
                w.toggle_play()
                self.assertEqual(w.btn_count_in.text(), "4")
                if change_target:
                    w.canvas.loop_start_ms, w.canvas.loop_end_ms = 2000, 6000
                    w.btn_loop.setChecked(True)
                else:
                    w.btn_count_in.click()
                w._on_count_in_tick()
                self.assertFalse(w._count_in_active or w._count_in_timer.isActive())
                self.assertEqual(w.btn_count_in.text(), "123")
                self.assertEqual(w.btn_play.text(), "▶")
                self.assertFalse(w.engine.is_playing())
            self.assertEqual(click.call_count, 2)
            w.toggle_play()
            self.assertEqual(w.engine.get_current_ms(), 2000)
            self.assertTrue(w._count_in_active)

    def test_open_failure_localized_and_keeps_current_project(self):
        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "S1-Clock.mid"))
        notes = w.project.notes
        broken = self.root / "short.mid"
        broken.write_bytes(b"MThd")
        with patch("main.QMessageBox.warning") as warning:
            for code in ("uk", "en"):
                w.apply_language(code)
                w.load_midi_path(str(broken))
                self.assertIn(w.tr_text("file_incomplete"), warning.call_args.args[2])
                w._open_recent_file(str(self.root / "lost.mid"))
                self.assertIn(w.tr_text("file_missing"), warning.call_args.args[2])
                self.assertIs(w.project.notes, notes)
                self.assertNotIn(str(broken), w.recent_files)

    def test_template_export_keeps_custom_files_and_reports_unwritable_paths(self):
        w = self.window()
        lang = self.root / "lang"
        lang.mkdir()
        custom = lang / "uk.json"
        custom.write_text('{"btn_file":"Custom"}')
        with patch.object(w, "_get_app_dir", return_value=str(self.root)), \
             patch("main.QStandardPaths.writableLocation", return_value=str(self.root / "settings")), \
             patch("main.QMessageBox.information") as info, patch("main.QMessageBox.warning") as warning:
            w.export_translation_templates()
            self.assertEqual(custom.read_text(), '{"btn_file":"Custom"}')
            self.assertTrue((lang / "en.json").is_file())
            with patch("main.os.makedirs", side_effect=PermissionError("denied")):
                w.export_translation_templates()
            warning.assert_called_once()
            self.assertEqual(warning.call_args.args[1], w.tr_text("lang_failed"))
            info.assert_called_once()

    def test_render_error_is_distinct_from_cancel_and_preserves_pdf(self):
        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "S1-Clock.mid"))
        pdf = self.root / "keep.pdf"
        pdf.write_bytes(b"original")
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(pdf), "")), \
             patch("main.QMessageBox.warning") as warning, \
             patch.object(w.canvas, "export_multipage_pdf", return_value=False):
            w.export_pdf_file()
            warning.assert_called_once()
            self.assertEqual(warning.call_args.args[2], w.tr_text("render_failed"))
            with patch("main.QProgressDialog") as progress:
                progress.return_value.wasCanceled.return_value = True
                w.export_pdf_file()
            warning.assert_called_once()
        self.assertEqual(pdf.read_bytes(), b"original")

    def test_print_to_file_cancel_preserves_original_and_passes_page_range(self):
        from PyQt6.QtPrintSupport import QPrintDialog, QPrinter
        from PyQt6.QtGui import QPdfWriter

        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "S1-Clock.mid"))
        pdf = self.root / "print.pdf"
        pdf.write_bytes(b"previous")
        accepted = QPrintDialog.DialogCode.Accepted

        def cancel(device, title):
            self.assertIsInstance(device, QPdfWriter)
            self.assertEqual(device.pageRanges().toString(), "1")
            return w.canvas.export_multipage_pdf(device, lambda *_: False)

        with patch("main.QPrintDialog") as dialog, patch.object(w, "_run_paged_export", side_effect=cancel) as run:
            def accept():
                printer = dialog.call_args.args[0]
                printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
                printer.setOutputFileName(str(pdf))
                printer.setFromTo(1, 1)
                printer.setPrintRange(QPrinter.PrintRange.PageRange)
                return accepted

            dialog.DialogCode.Accepted = accepted
            dialog.return_value.exec.side_effect = accept
            w.print_tabs()
            run.assert_called_once()
        self.assertEqual(pdf.read_bytes(), b"previous")

    def test_fullscreen_and_tracks_shortcuts_survive_toolbar_overflow(self):
        from PyQt6.QtTest import QTest
        from main import Qt

        w = self.window()
        w.show()
        w.activateWindow()
        self.app.processEvents()
        w.btn_fullscreen.hide()
        w.btn_toggle_tracks.hide()
        QTest.keyClick(w.canvas, Qt.Key.Key_F11)
        self.app.processEvents()
        self.assertTrue(w.isFullScreen())
        QTest.keyClick(w.canvas, Qt.Key.Key_Tab)
        self.assertTrue(w.track_box.isHidden())
        QTest.keyClick(w.canvas, Qt.Key.Key_F11)
        self.app.processEvents()
        self.assertFalse(w.isFullScreen())

    def test_manual_browse_does_not_seek_or_interrupt_repeat(self):
        import mido
        from midi_timing import RepeatRange

        song = self.root / "practice.mid"
        midi = mido.MidiFile(ticks_per_beat=480)
        midi.add_track().extend([mido.Message("note_on", note=60),
                                 mido.Message("note_off", note=60, time=480 * 120)])
        midi.save(song)
        w = self.window()
        w.show()
        self.app.processEvents()
        w.load_midi_path(str(song))
        w.btn_count_in.setChecked(False)
        w.audio_latency_ms = 0
        w.canvas.loop_start_ms, w.canvas.loop_end_ms = 2_000, 12_000
        w.btn_loop.setChecked(True)
        with patch("midi_engine.time.perf_counter", return_value=0.0) as clock:
            w.toggle_play()
            clock.return_value = 1.0
            w.on_tick()
            w.hbar.setValue(20_000)
            self.assertTrue(w.btn_follow_cursor.isChecked())
            self.assertEqual(w.canvas.view_start_ms, 20_000)

            clock.return_value = 2.0
            w.on_tick()
            self.assertEqual(w.canvas.view_start_ms, 20_000)
            transport_before = w.engine.playback_position()
            self.assertAlmostEqual(w.canvas.playhead_ms, 4000)
            self.assertEqual(transport_before.repeat, RepeatRange(2_000, 12_000))

            w.btn_follow_cursor.click()
            self.assertFalse(w.btn_follow_cursor.isChecked())
            self.assertLessEqual(w.canvas.view_start_ms, w.canvas.playhead_ms)
            self.assertGreater(w.canvas.view_start_ms + w.canvas.get_visible_duration_ms(),
                               w.canvas.playhead_ms)
            self.assertTrue(w.engine.is_playing())
            self.assertEqual(w.engine.playback_position(), transport_before)

            prior_view = w.canvas.view_start_ms
            clock.return_value = 3.0
            w.on_tick()
            self.assertGreater(w.canvas.view_start_ms, prior_view)

    def test_return_to_playhead_does_not_override_off_mode(self):
        w = self.window()
        w.load_midi_path(str(Path(__file__).parent / "fixtures" / "A-Sound-Check.mid"))
        w.scroll_mode_combo.setCurrentIndex(w.scroll_mode_combo.findData("off"))
        w.btn_follow_cursor.click()
        self.assertEqual(w.scroll_mode, "off")
        self.assertFalse(w.btn_follow_cursor.isChecked())

    def test_practice_layout_keeps_transport_and_restores_track_preference(self):
        from PyQt6.QtTest import QTest
        from main import Qt

        w = self.window()
        w.resize(1400, 800)
        w.show()
        w.activateWindow()
        self.app.processEvents()
        w.slider_speed.setValue(75)
        w.btn_count_in.setChecked(True)
        self.assertTrue(w.view_toolbar.isVisible())
        self.assertTrue(w.track_box.isVisible())
        w.btn_practice.click()
        self.app.processEvents()
        self.assertTrue(w.view_toolbar.isHidden())
        self.assertTrue(w.track_box.isHidden())
        for widget in (w.btn_play, w.btn_loop, w.slider_speed, w.btn_count_in,
                       w.minimap, w.btn_follow_cursor, w.btn_practice):
            self.assertTrue(widget.isVisible(), widget)
        QTest.keyClick(w.canvas, Qt.Key.Key_Tab)
        self.assertTrue(w.track_box.isHidden())
        self.assertTrue(w.btn_toggle_tracks.isChecked())
        self.assertTrue(w.btn_count_in.isChecked())
        self.assertEqual(w.slider_speed.value(), 75)
        w.btn_practice.click()
        self.assertTrue(w.track_box.isVisible())
        self.assertTrue(w.view_toolbar.isVisible())

        w.btn_toggle_tracks.setChecked(False)
        w.btn_practice.click()
        w.btn_practice.click()
        self.assertTrue(w.track_box.isHidden())
