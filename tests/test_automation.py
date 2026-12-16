import unittest

import mido

from midi_engine import MidiProject


def program(value, delta=0, ch=5):
    return mido.Message("program_change", channel=ch, program=value, time=delta)


def volume(value, delta=0, ch=5):
    return mido.Message("control_change", channel=ch, control=7, value=value, time=delta)


def note(pitch, delta=0, ch=5, velocity=80):
    return mido.Message("note_on", channel=ch, note=pitch, velocity=velocity, time=delta)


def song(*events):
    mid = mido.MidiFile(type=0, ticks_per_beat=500)
    mid.add_track().extend(events)
    p = MidiProject()
    p._parse_midi(mid)
    return p


class EventTests(unittest.TestCase):
    def test_late_events_do_not_change_the_opening(self):
        p = song(note(60), note(60, 400, velocity=0), program(45, 100), volume(30),
                 program(70, 100), volume(95), note(62, 100), note(62, 300, velocity=0))
        self.assertEqual((p.channel_programs[5], p.channel_volumes[5]), (0, 100))
        self.assertEqual([e.ms for e in p.channel_events], [500, 500, 600, 600])
        self.assertEqual(p.file_settings(5, 2), (45, 30))
        self.assertEqual(p.file_settings(5, 4), (70, 95))

    def test_simultaneous_notes_retain_event_boundaries(self):
        p = song(program(8), note(72), program(12), volume(47), note(60),
                 note(60, 100, velocity=0), note(72, 100, velocity=0))
        self.assertEqual([(n.note, n.controls_before) for n in p.notes], [(72, 1), (60, 3)])
        self.assertEqual(p.file_settings(5, 1), (8, 100))
        self.assertEqual(p.file_settings(5, 3), (12, 47))

    def test_type_one_controller_track_and_tempo_change(self):
        mid = mido.MidiFile(type=1, ticks_per_beat=500)
        mid.add_track().extend([program(10), mido.MetaMessage("set_tempo", tempo=1000000, time=500),
                                volume(0, 250), program(0)])
        mid.add_track().extend([note(65), note(65, 750, velocity=0), note(60), note(60, 100, velocity=0)])
        p = MidiProject()
        p._parse_midi(mid)
        self.assertEqual(p.track_routes, {1: (5,)})
        self.assertEqual([e.ms for e in p.channel_events], [0, 1000, 1000])
        self.assertEqual(p.file_settings(5, p.notes[1].controls_before), (0, 0))
