from io import BytesIO
import unittest
from unittest.mock import patch

import mido

from midi_engine import MidiProject, ReliableAudioEngine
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


class MetronomeTests(unittest.TestCase):
    def player(self, *events):
        project = song(*events, mido.MetaMessage("end_of_track", time=3840))
        with patch.object(ReliableAudioEngine, "_init_backend"), patch("midi_engine.threading.Thread"):
            engine = ReliableAudioEngine(project)
        engine.metronome_enabled = True
        self.clicks = []
        engine._send_note_on = lambda ch, note, vel: self.clicks.append((self.now, ch, note, vel))
        self.engine = engine
        return engine

    def advance(self, *times):
        for self.now in times:
            with self.engine._lock:
                self.engine._advance_locked(self.now)

    def test_tempo_and_meter_change_reset_accent(self):
        self.player(mido.MetaMessage("set_tempo", tempo=1_000_000, time=960), meter(3))
        self.advance(0, 1, 499, 500, 1000, 1500, 1999, 2000, 3000, 4000)
        self.assertEqual(self.clicks, [(0, 9, 76, 105), (500, 9, 77, 75), (1000, 9, 76, 105),
                                       (2000, 9, 77, 75), (3000, 9, 77, 75), (4000, 9, 76, 105)])

    def test_tempo_change_does_not_restart_beat(self):
        self.player(mido.MetaMessage("set_tempo", tempo=1_000_000, time=240))
        self.advance(2, 250, 500, 749, 750, 1000, 1750, 2750, 3750)
        self.assertEqual([(t, n) for t, _, n, _ in self.clicks],
                         [(2, 76), (750, 77), (1750, 77), (2750, 77), (3750, 76)])

    def test_seek_between_beats_and_loop_to_downbeat(self):
        engine = self.player(meter(6, 8, time=720))
        engine.seek(850)
        self.advance(851, 999, 1000, 1000, 1001)
        engine.seek(750)
        self.advance(751, 1000, 1250, 1500, 1750, 2000, 2250)
        self.assertEqual([(t, n) for t, _, n, _ in self.clicks],
                         [(1000, 77), (751, 76), (1000, 77), (1250, 77),
                          (1500, 77), (1750, 77), (2000, 77), (2250, 76)])

    def test_disabled_late_and_end_of_file(self):
        e = self.player()
        e.metronome_enabled = False
        self.advance(0, 500)
        e.metronome_enabled = True
        self.advance(570, 1000, 3010, 3500, 4000, 4050)
        self.assertEqual([t for t, *_ in self.clicks], [1000, 3010, 3500])

    def test_pause_and_speed_changes_use_one_clock(self):
        e = self.player(meter(6, 8))
        with patch("midi_engine.time.perf_counter", return_value=10) as clock:
            e.set_speed(2)
            e.play()
            self.advance(e.get_current_ms())
            clock.return_value += 0.125
            self.advance(e.get_current_ms())
            e.pause()
            clock.return_value += 6
            e.set_speed(0.5)
            e.play()
            self.advance(e.get_current_ms())
            clock.return_value += 0.5
            self.advance(e.get_current_ms())
        self.assertEqual([t for t, *_ in self.clicks], [0, 250, 500])

    def test_fast_pulses_can_retrigger_the_metronomes_own_voice(self):
        self.player(meter(6, 32), mido.MetaMessage("set_tempo", tempo=320_000))
        self.advance(0, 40, 80, 120, 160, 200, 240)
        self.assertEqual([note for _, _, note, _ in self.clicks], [76, 77, 77, 77, 77, 77, 76])


class TimelineIntegrationTests(unittest.TestCase):
    def test_shared_timestamps_after_multiple_tempo_changes(self):
        source = mido.MidiFile(type=1, ticks_per_beat=480)
        source.add_track().extend([
            mido.MetaMessage("set_tempo", tempo=1_000_000, time=240),
            mido.MetaMessage("set_tempo", tempo=500_000, time=720),
            meter(6, 8, time=240),
            mido.MetaMessage("set_tempo", tempo=250_000, time=720),
        ])
        source.add_track().extend([
            mido.Message("note_on", note=60),
            mido.Message("pitchwheel", pitch=2048, time=1200),
            mido.Message("control_change", control=7, value=72),
            mido.Message("program_change", program=22),
            mido.MetaMessage("lyrics", text="Hello"),
            mido.Message("note_on", note=62),
            mido.Message("note_off", note=60, time=720),
            mido.Message("note_off", note=62, time=720),
            mido.MetaMessage("lyrics", text="End"),
        ])
        merged = mido.MidiFile(type=0, ticks_per_beat=480)
        merged.tracks.append(mido.merge_tracks(source.tracks))
        for mid in (source, merged):
            with self.subTest(midi_type=mid.type):
                data = BytesIO()
                mid.save(file=data)
                data.seek(0)
                p = MidiProject()
                p._parse_midi(mido.MidiFile(file=data))
                # Tick 1200: 250 + 1500 + 250 ms. Tick 2640: 2000 + 750 + 375 ms.
                self.assertEqual(p.measures[0].beat_ms, (0, 750, 1750))
                self.assertEqual(p.measures[1].beat_ms, (2000, 2250, 2500, 2750, 2875, 3000))
                self.assertEqual(p.measures[2].ms, 3125)
                self.assertEqual([n.start_ms for n in p.notes], [0, 2000])
                self.assertEqual([n.duration_ms for n in p.notes], [2750, 1125])
                self.assertEqual([lyric.ms for lyric in p.lyrics], [2000, 3125])
                self.assertEqual([c.ms for c in p.channel_events], [2000, 2000])
                self.assertEqual(p.notes[0].bend_points[0].offset_ms, 2000)
                self.assertEqual(p.channel_bends[0], [(2000, 2048)])
                self.assertEqual(p.total_duration_ms, 3125)
                self.assertEqual(p.count_in_at_ms(2750), (6, 125))


class TimingAuditTests(unittest.TestCase):
    def test_fraction_oracle_for_odd_ppq_and_changing_tempo(self):
        from fractions import Fraction

        for ppq in (7, 101, 480, 32767):
            with self.subTest(ppq=ppq):
                p = song(meter(7, 16),
                         mido.MetaMessage("set_tempo", tempo=333_333, time=1),
                         mido.MetaMessage("set_tempo", tempo=777_777, time=ppq),
                         meter(5, 8, time=ppq), ppq=ppq)

                def expected(tick):
                    # Integrate three fixed segments independently using rational arithmetic.
                    elapsed = (min(tick, 1) * 500_000
                               + min(max(tick - 1, 0), ppq) * 333_333
                               + max(tick - 1 - ppq, 0) * 777_777)
                    return float(elapsed / (1000 * ppq))

                change = 2 * ppq + 1
                ticks = [Fraction(i * ppq, 4) for i in range(11) if i * ppq < 4 * change]
                ticks += [change + Fraction(i * ppq, 2) for i in range(5)]
                beats = [ms for bar in p.measures[:3] for ms in bar.beat_ms]
                self.assertEqual(beats, [expected(tick) for tick in ticks])
                for tick, ms in zip(ticks, beats):
                    self.assertAlmostEqual(p.tempo_map.ms_to_tick(ms), float(tick))
