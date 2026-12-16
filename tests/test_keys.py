"""M1: the MIDI file, note attack and display cursor have distinct roles."""
import unittest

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
