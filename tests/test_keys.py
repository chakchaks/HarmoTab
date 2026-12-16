"""M1: the MIDI file, note attack and display cursor have distinct roles."""
import os
import unittest
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import mido

from midi_engine import MidiProject


def key(name, time=0):
    return mido.MetaMessage("key_signature", key=name, time=time)


def on(note=61, time=0, channel=0):
    return mido.Message("note_on", note=note, channel=channel, time=time)


def off(note=61, time=0, channel=0):
    return mido.Message("note_off", note=note, channel=channel, time=time)


def project(*tracks):
    midi = mido.MidiFile(type=1 if len(tracks) > 1 else 0, ticks_per_beat=500)
    for track in tracks:
        midi.add_track().extend(track)
    result = MidiProject()
    result._parse_midi(midi)
    return result


class KeyTimelineTests(unittest.TestCase):
    def test_exact_boundary_and_track_order(self):
        p = project([key("Db", 1000)], [key("D"), on(time=996), off(time=20)])
        self.assertEqual(p.song_key, "D")
        self.assertEqual([p._get_active_key_at_ms(t) for t in (996, 999.999, 1000, 1001)],
                         ["D", "D", "Db", "Db"])

    def test_simultaneous_keys_and_explicit_c_take_priority(self):
        p = project([key("F"), key("D", 500)], [key("C"), on(), key("Bb", 500), off(time=500)])
        self.assertEqual(p.key_changes, [(0, "C"), (500, "Bb")])
        self.assertEqual(p.key_info_at_ms(0), ("C", False))
        self.assertEqual(p.key_info_at_ms(500), ("Bb", False))

    def test_only_intro_contributes_to_opening_estimate(self):
        p = project([key("Db", 500)], [on(60), off(60, 500), on(61), off(61, 9000)])
        self.assertEqual(p.key_info_at_ms(499), ("C", True))
        self.assertEqual(p.key_info_at_ms(500), ("Db", False))
        drums = project([on(36, channel=9), key("G", 500), off(36, 50, channel=9)])
        self.assertEqual(drums.key_info_at_ms(0), ("—", False))
        self.assertEqual(drums.key_info_at_ms(500), ("G", False))


class SpellingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def render_text(self, canvas, printing):
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QImage, QPainter

        image = QImage(1000, 900, QImage.Format.Format_ARGB32)
        painter = QPainter(image)
        recorder = Mock(wraps=painter)
        try:
            canvas.render_viewport_slice(recorder, 0, 2000, QRectF(0, 0, 1000, 900),
                                         0.4, 16, 14, is_printing=printing)
        finally:
            painter.end()
        # The active note is painted last. Read left to right as the player does.
        labels = [(x.x() if isinstance(x, QRectF) else x, text)
                  for (x, _, text), _kwargs in recorder.drawText.call_args_list]
        return [text for _, text in sorted(labels)]

    def test_modulation_and_manual_overrides_on_both_surfaces(self):
        from canvas_widget import ModernTabCanvas

        p = project([key("D"), key("Db", 1000)], [on(), off(time=1000), on(), off(time=1000)])
        canvas = ModernTabCanvas(p)
        canvas.tab_display_mode = "notes"
        for mode, names, signs in [
            ("auto", ["C#4", "Db4"], ["♯", "♭"]),
            ("flats", ["Db4", "Db4"], ["♭", "♭"]),
            ("sharps", ["C#4", "C#4"], ["♯", "♯"]),
        ]:
            canvas.accidental_mode = mode
            for printing in (False, True):
                with self.subTest(mode=mode, printing=printing):
                    labels = self.render_text(canvas, printing)
                    self.assertEqual([s for s in labels if s in ("C#4", "Db4")], names)
                    self.assertEqual([s for s in labels if s in ("♯", "♭")], signs)
        self.assertEqual([(n.note, n.prefer_flat) for n in p.notes], [(61, False), (61, True)])

    def test_bend_keeps_attack_key_without_changing_pitch_or_wheel(self):
        from canvas_widget import ModernTabCanvas

        p = project([key("Fm"), key("Em", 500)],
                    [on(60), mido.Message("pitchwheel", pitch=4096, time=700), off(60, 300)])
        canvas = ModernTabCanvas(p)
        note = p.notes[0]
        self.assertTrue(canvas._prefer_flats_for(note, 61))
        canvas.accidental_mode = "sharps"
        self.assertFalse(canvas._prefer_flats_for(note, 61))
        self.assertEqual((note.note, note.prefer_flat), (60, None))
        self.assertEqual(p.channel_bends[0], [(700, 4096)])

    def test_neutral_and_unsigned_music_keep_mixed_spelling(self):
        for signature in ([], [key("C")], [key("Am")]):
            p = project(signature + [on(n) for n in (61, 63, 66, 68, 70)])
            self.assertEqual([n.prefer_flat for n in p.notes], [False, True, False, True, True])
