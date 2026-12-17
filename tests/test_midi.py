import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import mido

from midi_engine import MidiProject


class MidiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "song.mid"
        self.project = MidiProject()

    def load(self, *metadata):
        mid = mido.MidiFile(type=0)
        track = mid.add_track()
        track.extend(metadata)
        for channel, pitch in [(0, 107), (0, 22), (9, 38)]:
            track.append(mido.Message("note_on", note=pitch, channel=channel))
            track.append(mido.Message("note_off", note=pitch, channel=channel, time=480))
        mid.save(self.path)
        self.project.load_file(self.path)

    def test_new_song_defaults(self):
        self.load(mido.MetaMessage("set_tempo", tempo=1000000),
                  mido.MetaMessage("time_signature", numerator=3))
        self.assertEqual((self.project.bpm, self.project.time_sig), (60, (3, 4)))
        self.load()
        self.assertEqual((self.project.bpm, self.project.time_sig), (120, (4, 4)))

    def write_type_zero_kar(self, *extra_events):
        mid = mido.MidiFile(type=1, ticks_per_beat=120)
        mid.add_track().extend([
            mido.Message("note_on", channel=0, note=60),
            mido.Message("note_on", channel=9, note=38),
            mido.Message("note_off", channel=9, note=38, time=30),
            mido.Message("note_off", channel=0, note=60, time=90),
        ])
        mid.add_track().extend([
            mido.MetaMessage("midi_port", port=0),
            mido.MetaMessage("track_name", name="<midiX extra track>"),
            *extra_events,
        ])
        path = self.path.with_suffix(".kar")
        mid.save(path)
        # Mido only writes multi-track files as type 1 or 2.
        raw = path.read_bytes()
        path.write_bytes(raw[:8] + b"\x00\x00" + raw[10:])
        return path

    def test_type_zero_kar_with_extra_metadata_track(self):
        path = self.write_type_zero_kar(mido.MetaMessage("text", text="/La", time=60))
        song = MidiProject.from_file(path)
        self.assertEqual(song.track_routes, {0: (0,), 9: (9,)})
        self.assertEqual([(n.note, n.release_ms) for n in song.notes], [(38, 125), (60, 500)])
        self.assertEqual([(lyric.text, lyric.ms) for lyric in song.lyrics], [("La", 250)])
        self.assertEqual(song.total_duration_ms, 500)

    def test_type_zero_still_rejects_multiple_event_streams(self):
        self.load()
        notes = self.project.notes
        path = self.write_type_zero_kar(mido.Message("control_change", control=7, value=0))
        with self.assertRaisesRegex(ValueError, "track count"):
            self.project.load_file(path)
        self.assertIs(self.project.notes, notes)

    def test_failed_import_preserves_song(self):
        self.load()
        self.project.transpose_tracks(1)
        with self.assertRaises(ValueError):
            self.load(mido.MetaMessage("set_tempo", tempo=0))
        self.assertTrue(self.project.undo_transpose())
        self.assertEqual([n.note for n in self.project.notes], [107, 22, 38])

    def test_truncated_header_warns_without_replacing_song(self):
        from main import HarmoTabApp

        self.load()
        self.path.write_bytes(b"MThd")
        window = Mock(project=self.project)
        with patch("main.QMessageBox.warning") as warning:
            HarmoTabApp.load_midi_path(window, str(self.path))
            warning.assert_called_once()
        window._add_recent_file.assert_not_called()
        window.canvas.clear_loop.assert_not_called()
        self.assertEqual([n.note for n in self.project.notes], [107, 22, 38])

    def test_nested_undo_at_limits(self):
        self.load(mido.MetaMessage("key_signature", key="Bb"))
        p = self.project
        p.transpose_tracks(5)
        self.assertEqual([n.note for n in p.notes], [108, 27, 38])
        p.transpose_tracks(-12, {p.notes[0].track_idx})
        self.assertEqual([n.note for n in p.notes], [96, 21, 38])
        self.assertTrue(p.undo_transpose())
        self.assertEqual([n.note for n in p.notes], [108, 27, 38])
        self.assertTrue(p.undo_transpose())
        self.assertEqual([n.note for n in p.notes], [107, 22, 38])
        self.assertEqual(p.song_key, "Bb")
        self.assertFalse(p.undo_transpose())

    def test_reset_key_changes(self):
        self.load(mido.MetaMessage("key_signature", key="Bb"),
                  mido.MetaMessage("key_signature", key="Gm", time=480))
        p = self.project
        expected = list(p.key_changes)
        p.transpose_tracks(2)
        p.reset_transpose()
        self.assertEqual(p.key_changes, expected)
        self.assertFalse(p.undo_transpose())

    def test_bad_file_does_not_stop_playback_or_publish_new_state(self):
        from main import HarmoTabApp

        self.load(mido.MetaMessage("key_signature", key="C"))
        data = self.path.read_bytes()
        key = data.index(b"\xff\x59\x02") + 3
        errors = {
            "bad key": data[:key] + b"\x08" + data[key + 1:],
            "unknown format": data[:8] + b"\x00\x03" + data[10:],
            "missing track": data[:10] + b"\x00\x00" + data[12:],
            "truncated": data[:10],
        }
        notes = self.project.notes
        for label, raw in errors.items():
            with self.subTest(label=label):
                self.path.write_bytes(raw)
                window = Mock(project=self.project)
                with patch("main.QMessageBox.warning") as warning:
                    HarmoTabApp.load_midi_path(window, str(self.path))
                    warning.assert_called_once()
                window.stop_playback.assert_not_called()
                window._add_recent_file.assert_not_called()
                self.assertIs(self.project.notes, notes)
