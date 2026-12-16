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


def meter(numerator, denominator=4, time=0):
    return mido.MetaMessage("time_signature", numerator=numerator, denominator=denominator, time=time)


class MeterTests(unittest.TestCase):
    def test_mid_bar_change_truncates_instead_of_stretching(self):
        p = song(meter(3, time=720))
        self.assertEqual(p.time_sig, (4, 4))
        self.assertEqual(p.signature_at_ms(749.99), (4, 4))
        self.assertEqual(p.signature_at_ms(750), (3, 4))
        self.assertEqual(p.measures[0].beat_ms, (0, 500))
        self.assertEqual(p.measures[0].end_ms, 750)
        self.assertEqual(p.measures[1].beat_ms, (750, 1250, 1750))
        self.assertEqual(p.measures[2].ms, 2250)

    def test_boundary_and_repeated_signatures(self):
        p = song(meter(4, time=240), meter(3, time=1680), meter(3, time=120))
        self.assertEqual([(m.bar_number, m.ms, m.is_signature_change) for m in p.measures[:3]],
                         [(1, 0, True), (2, 2000, True), (3, 3500, False)])

    def test_six_eighths_and_same_tick_replacement(self):
        p = song(meter(3), meter(6, 8), meter(2, time=720), meter(6, 8))
        self.assertEqual(p.time_sig, (6, 8))
        self.assertEqual(p.measures[0].beat_ms, (0, 250, 500, 750, 1000, 1250))
        self.assertEqual(p.measures[1].ms, 1500)

    def test_fractional_ticks_do_not_accumulate_rounding(self):
        p = song(meter(3, 8), mido.MetaMessage("end_of_track", time=15150), ppq=101)
        self.assertEqual(p.measures[1].tick, 151.5)
        self.assertEqual(p.measures[100].tick, 15150)
        self.assertEqual(p.measures[100].ms, 75_000)
        self.assertEqual(p.measures[100].beat_ms, (75_000, 75_250, 75_500))

    def test_tempo_change_inside_a_beat(self):
        p = song(mido.MetaMessage("set_tempo", tempo=1_000_000, time=240))
        self.assertEqual(p.measures[0].beat_ms, (0, 750, 1750, 2750))
        self.assertEqual(p.measures[0].end_ms, 3750)

    def test_invalid_or_unbounded_meters(self):
        for event in (meter(0), meter(1, 2**30)):
            with self.subTest(event=event), self.assertRaises(ValueError):
                song(event)
