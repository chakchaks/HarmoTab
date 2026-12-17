import unittest
from unittest.mock import Mock

import mido

from main import HarmoTabApp
from midi_engine import MidiProject
from midi_timing import PlaybackPosition


class DurationTests(unittest.TestCase):
    def setUp(self):
        self.mid = mido.MidiFile(type=1, ticks_per_beat=500)
        self.track = self.mid.add_track()
        self.project = MidiProject()

    def test_split_channels_end_with_source_track_across_tempo_changes(self):
        self.mid.add_track().extend([
            mido.MetaMessage("set_tempo", tempo=1000000, time=500),
            mido.MetaMessage("lyrics", text="End", time=750),
            mido.MetaMessage("end_of_track", time=250),
        ])
        self.track.extend([
            mido.Message("note_on", note=60, channel=3, time=100),
            mido.Message("note_on", note=38, channel=9, time=100),
            mido.Message("note_on", note=38, channel=9, velocity=0, time=100),
            mido.MetaMessage("end_of_track", time=700),
        ])
        self.project._parse_midi(self.mid)
        self.assertEqual([(n.track_idx, n.duration_ms) for n in self.project.notes],
                         [(3, 1400), (9, 100)])
        self.assertEqual(self.project.lyrics[-1].ms, 2000)
        self.assertEqual(self.project.total_duration_ms, 2500)

    def test_no_room_after_last_attack_uses_existing_minimum(self):
        self.track.append(mido.Message("note_on", note=60, time=100))
        self.project._parse_midi(self.mid)
        self.assertEqual(self.project.notes[0].duration_ms, 35)
        self.assertEqual(self.project.total_duration_ms, 135)

    def test_explicit_release_and_final_rest_are_distinct(self):
        self.track.extend([
            mido.Message("note_on", note=60),
            mido.Message("note_off", note=60, time=250),
            mido.MetaMessage("end_of_track", time=1750),
        ])
        self.project._parse_midi(self.mid)
        self.assertEqual(self.project.notes[0].duration_ms, 250)
        self.assertEqual(self.project.total_duration_ms, 2000)

    def test_final_lyric_survives_positive_latency(self):
        self.track.extend([
            mido.Message("note_on", note=60),
            mido.Message("note_off", note=60, time=250),
            mido.MetaMessage("lyrics", text="End", time=1750),
        ])
        self.project._parse_midi(self.mid)
        w = Mock(project=self.project, audio_latency_ms=600, scroll_mode="off")
        w.engine.playback_position.side_effect = [PlaybackPosition(3200, 2), PlaybackPosition(3700, 2)]
        w._set_cursor_ms.side_effect = lambda ms: HarmoTabApp._set_cursor_ms(w, ms)
        HarmoTabApp.on_tick(w)
        w.stop_playback.assert_not_called()
        w.karaoke_bar.set_time_ms.assert_called_with(2000)
        HarmoTabApp.on_tick(w)
        w.stop_playback.assert_called_once()
