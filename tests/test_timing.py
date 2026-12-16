import unittest

import mido

from midi_engine import MidiProject
from midi_timing import TempoMap


def song(*events, ppq=480):
    midi = mido.MidiFile(type=1, ticks_per_beat=ppq)
    midi.add_track().extend(events)
    project = MidiProject()
    project._parse_midi(midi)
    return project


class TempoTests(unittest.TestCase):
    def test_first_change_does_not_affect_opening(self):
        project = song(mido.MetaMessage("set_tempo", tempo=1_000_000, time=960),
                       mido.Message("note_on"), mido.Message("note_off", time=480))
        self.assertEqual(project.bpm, 120)
        self.assertEqual(project.tempo_map.bpm_at_ms(999.99), 120)
        self.assertEqual(project.tempo_map.bpm_at_ms(1000), 60)
        self.assertEqual(project.notes[0].start_ms, 1000)
        self.assertEqual(project.total_duration_ms, 2000)
        self.assertEqual(project.measures[1].ms, 3000)

    def test_simultaneous_changes_follow_file_order(self):
        midi = mido.MidiFile(type=1, ticks_per_beat=480)
        for tempo in (600_000, 750_000):
            midi.add_track().extend([mido.MetaMessage("set_tempo", tempo=tempo),
                                     mido.MetaMessage("set_tempo", tempo=tempo // 2, time=480)])
        project = MidiProject()
        project._parse_midi(midi)
        self.assertEqual(project.bpm, 80)
        self.assertEqual(project.tempo_map.tick_to_ms(960), 1125)
        self.assertEqual(project.tempo_map.bpm_at_ms(750), 160)

    def test_fractional_queries_across_tempo_boundaries(self):
        tempo = TempoMap(97, [(29, 666_667), (300, 428_571)])
        self.assertEqual(tempo.tick_to_ms(-1), 0)
        self.assertEqual(tempo.ms_to_tick(-1), 0)
        for tick in (0, 28.75, 29, 30, 299.99, 300, 300.01, 25_000.5):
            self.assertAlmostEqual(tempo.ms_to_tick(tempo.tick_to_ms(tick)), tick)
        self.assertEqual(tempo.tempo_at_ms(tempo.tick_to_ms(29)), 666_667)
        self.assertEqual(tempo.tick_to_ms(310), (29 * 500_000 + 271 * 666_667 + 10 * 428_571) / 97_000)

    def test_many_changes_keep_exact_elapsed_time(self):
        values = [500_001 + i % 47 for i in range(20_000)]
        tempo = TempoMap(960, enumerate(values))
        self.assertEqual(tempo.tick_to_ms(len(values)), sum(values) / 960_000)
