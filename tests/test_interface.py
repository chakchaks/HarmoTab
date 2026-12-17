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
        for combo in (first.color_mode_combo, first.tab_display_combo, first.scroll_mode_combo):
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
