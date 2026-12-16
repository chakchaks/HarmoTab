"""D1 output contracts, including public transport and a real worker thread."""
import threading
import unittest
from unittest.mock import Mock, patch

import mido

from midi_engine import MidiProject, ReliableAudioEngine


def parse(*messages):
    mid = mido.MidiFile(type=0, ticks_per_beat=500)
    mid.add_track().extend(messages)  # one tick per ms
    project = MidiProject()
    project._parse_midi(mid)
    return project


def on(note=60, **kwargs):
    return mido.Message("note_on", note=note, **kwargs)


def off(note=60, **kwargs):
    return mido.Message("note_off", note=note, **kwargs)


class PlaybackTests(unittest.TestCase):
    def make_engine(self, project):
        with patch.object(ReliableAudioEngine, "_init_backend"), patch("midi_engine.threading.Thread"):
            engine = ReliableAudioEngine(project)
        engine._outport = Mock()
        self.messages = []
        self.now = 0
        engine._outport.send.side_effect = lambda msg: self.messages.append((self.now, msg))
        return engine

    def drive(self, engine, *times):
        engine._playing = True
        ticks = iter(times)

        def clock():
            self.now = next(ticks)
            return self.now

        def advance(_):
            if self.now == times[-1]:
                engine._stop_flag = True

        with patch.object(engine, "get_current_ms", clock), patch("midi_engine.time.sleep", advance):
            engine._loop()

    def notes(self):
        return [(t, m.type, m.note) for t, m in self.messages if m.type in ("note_on", "note_off")]

    def test_exact_output_across_tempo_change_and_two_channels(self):
        p = parse(mido.Message("program_change", channel=1, program=40),
                  on(60), on(60, channel=1), off(60, time=500), on(62),
                  mido.MetaMessage("set_tempo", tempo=1_000_000, time=500),
                  mido.Message("pitchwheel", channel=1, pitch=2048),
                  mido.Message("control_change", channel=1, control=7, value=85),
                  off(62), on(64), off(64, time=500), off(60, channel=1))
        e = self.make_engine(p)
        e.play()
        self.drive(e, 0, 1, 500, 1000, 1500, 2000)
        self.assertEqual([(t, m.bytes()) for t, m in self.messages], [
            (0, [0xC0, 0]), (0, [0xB0, 7, 64]), (0, [0xC1, 40]), (0, [0xB1, 7, 100]),
            (0, [0x90, 60, 64]), (0, [0x91, 60, 64]),
            (500, [0x80, 60, 0]), (500, [0x90, 62, 64]),
            (1000, [0x80, 62, 0]), (1000, [0xE1, 0, 80]), (1000, [0xB1, 7, 85]),
            (1000, [0x90, 64, 64]),
            (2000, [0x81, 60, 0]), (2000, [0x80, 64, 0]), (2000, [0xE1, 0, 64]),
        ])

    def test_late_poll_skips_ended_notes_but_keeps_channel_changes(self):
        e = self.make_engine(parse(on(60), off(60, time=40),
                                   mido.Message("program_change", program=22),
                                   on(38, channel=9), off(38, channel=9, time=40),
                                   on(64), off(64, time=80)))
        self.drive(e, 80, 81, 160)
        self.assertEqual([(t, m.bytes()) for t, m in self.messages], [
            (80, [0xC0, 22]), (80, [0x90, 64, 64]), (160, [0x80, 64, 0]),
        ])

    def test_transposed_unison_keeps_longer_duration_in_either_pitch_order(self):
        # Two different notes collapse to the same upper limit after transposition.
        p = parse(on(106), on(107), off(107, time=100), off(106, time=400))
        p.transpose_tracks(5)
        self.drive(self.make_engine(p), 0, 100, 500)
        self.assertEqual(self.notes(), [(0, "note_on", 108), (500, "note_off", 108)])

    def test_small_bend_is_audible_and_not_reset_by_chord_member(self):
        p = parse(on(), mido.Message("pitchwheel", pitch=256, time=10),
                  on(64, time=10), off(time=80), off(64, time=50))
        self.drive(self.make_engine(p), 0, 10, 20, 100, 150)
        self.assertEqual([(t, m.pitch) for t, m in self.messages if m.type == "pitchwheel"],
                         [(10, 256), (150, 0)])

    def test_metronome_does_not_double_an_active_drum(self):
        e = self.make_engine(parse(on(76, channel=9), off(76, channel=9, time=200)))
        e.metronome_enabled = True
        self.drive(e, 0, 60, 200)
        self.assertEqual(self.notes(), [(0, "note_on", 76), (200, "note_off", 76)])

    def test_speed_change_before_first_tick_does_not_skip_start(self):
        e = self.make_engine(parse(on(62), off(62, time=250)))
        with patch("midi_engine.time.perf_counter", return_value=10) as clock:
            e.play()
            clock.return_value = 10.001
            e.set_speed(1.5)
        self.drive(e, 2, 250)
        self.assertEqual(self.notes(), [(2, "note_on", 62), (250, "note_off", 62)])

    def test_stale_count_in_cannot_stop_note_after_seek_or_shutdown(self):
        for action in ("seek", "shutdown"):
            with self.subTest(action=action):
                e = self.make_engine(parse(on(), off(time=200)))
                with patch("midi_engine.threading.Timer") as timer:
                    e.play_metronome_click(strong=True)
                    callback = timer.call_args.args[1]
                    if action == "seek":
                        e.seek(100)
                    else:
                        e.shutdown()
                    self.messages.clear()
                    callback()
                    self.assertEqual(self.messages, [])

    def test_real_worker_stops_before_device_release_and_shutdown_is_idempotent(self):
        sent = threading.Event()
        port = Mock()
        port.send.side_effect = lambda m: sent.set() if m.type == "note_on" and m.velocity else None
        with patch.object(ReliableAudioEngine, "_init_backend"):
            e = ReliableAudioEngine(parse(on(), off(time=5000)))
        e._outport = port
        try:
            e.play()
            self.assertTrue(sent.wait(2))
        finally:
            e.shutdown()
        self.assertFalse(e._thread.is_alive())
        e.shutdown()
        port.close.assert_called_once()
        self.assertIsNone(e._outport)

    def test_window_resume_keeps_engine_time_and_only_restores_held_melody(self):
        from main import HarmoTabApp

        p = parse(mido.Message("pitchwheel", pitch=1700), on(), on(38, channel=9),
                  off(time=1000), off(38, channel=9))
        e = self.make_engine(p)
        window = Mock(engine=e)
        window.canvas.playhead_ms = 150  # delayed screen, actual pause at 250
        window.canvas.view_start_ms = 0
        window.canvas.get_visible_duration_ms.return_value = 2000
        e.play()
        times = iter([0, 250, 251, 1000])
        def clock():
            self.now = next(times)
            return self.now

        def advance(_):
            if self.now == 0:
                e.pause()
                HarmoTabApp._start_engine_immediately(window)
            elif self.now == 1000:
                e._stop_flag = True

        with patch.object(e, "get_current_ms", clock), patch("midi_engine.time.sleep", advance):
            e._loop()
        self.assertEqual(e._base_ms, 250)
        self.assertEqual([m.note for _, m in self.messages if m.type == "note_on"], [38, 60, 60])
        self.assertEqual([m.pitch for _, m in self.messages if m.type == "pitchwheel" and m.channel == 0],
                         [1700, 0, 1700, 0])
        self.assertEqual(self.notes()[-1], (1000, "note_off", 60))

    def test_idle_worker_releases_replaced_project(self):
        import gc
        import weakref

        p = parse(on(), off(time=5000))
        old_note = weakref.ref(p.notes[0])
        sent = threading.Event()
        with patch.object(ReliableAudioEngine, "_init_backend"):
            e = ReliableAudioEngine(p)
        self.addCleanup(e.shutdown)
        e._send_note_on = lambda *args: sent.set()
        e.play()
        self.assertTrue(sent.wait(2))
        e.pause()
        p.replace_with(parse(on(70), off(70, time=200)))
        e.seek(0)
        gc.collect()
        self.assertIsNone(old_note())
