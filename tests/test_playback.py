"""D1 output contracts, including public transport and a real worker thread."""
import threading
import unittest
from unittest.mock import Mock, patch

import mido

from midi_engine import MidiProject, ReliableAudioEngine
from midi_timing import RepeatRange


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

    def test_worker_repeats_without_ui_ticks_and_excludes_end_events(self):
        e = self.make_engine(parse(
            mido.Message("program_change", program=8), on(60, time=500),
            mido.Message("program_change", program=19, time=250),
            off(60, time=250), on(62), off(62, time=500)))
        e.set_repeat(RepeatRange(500, 1000))
        e.metronome_enabled = True
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            e.play()
            # Exact boundary, a late poll, then two entire passes missed.
            ticks = iter([250, 500, 501, 1013, 2130])
            def advance(_):
                self.now = next(ticks, None)
                if self.now is None:
                    e._stop_flag = True
                else:
                    clock.return_value = self.now / 1000

            with patch("midi_engine.time.sleep", advance):
                e._loop()
            self.assertAlmostEqual(e.get_current_ms(), 630)
        self.assertEqual([(t, n) for t, kind, n in self.notes() if kind == "note_on"],
                         [(t, n) for t in (0, 500, 1013, 2130) for n in (60, 77)])
        self.assertEqual([m.program for _, m in self.messages if m.type == "program_change"],
                         [8, 19, 8, 8, 8])

    def test_repeat_restores_only_sounding_melody_with_controls_and_exact_attacks(self):
        p = parse(on(48), on(59, channel=1), on(42, channel=9),
                  mido.Message("program_change", program=33, time=100),
                  mido.Message("control_change", control=7, value=76),
                  mido.Message("pitchwheel", pitch=-1024),
                  on(62, time=385), off(62, time=15),  # 35 ms display minimum crosses the edge
                  on(36, channel=9), on(70), off(36, channel=9, time=60),
                  off(42, channel=9), off(48, time=140), off(59, channel=1),
                  on(72, time=300), off(70, time=200), off(72))
        p.visible_tracks.clear()
        e = self.make_engine(p)
        e.mute_track_now(1)
        e.seek(500)  # Ruler seeks before enabling the new region.
        e.set_repeat(RepeatRange(500, 1000))
        with patch("midi_engine.time.perf_counter", return_value=0.) as clock:
            e.play()
            for self.now in (0, 60, 200, 503, 560, 700):
                clock.return_value = self.now / 1000
                e._advance_locked(e._transport_position_locked())
        self.assertEqual([(t, n) for t, kind, n in self.notes() if kind == "note_on"],
                         [(t, n) for t in (0, 503) for n in (36, 70, 48)])
        self.assertEqual([(t, n) for t, kind, n in self.notes() if kind == "note_off"],
                         [(60, 36), (200, 48), (503, 70), (560, 36), (700, 48)])
        for t in (0, 503):
            sent = [m.bytes() for time, m in self.messages if time == t]
            for command in ([0xC0, 33], [0xB0, 7, 76], [0xE0, 0, 56]):
                self.assertLess(sent.index(command), sent.index([0x90, 48, 64]))

    def test_repeat_attack_wins_unison_and_late_poll_skips_ended_tails(self):
        p = parse(on(60), on(61), on(62, time=500, velocity=88),
                  off(61, time=5), off(62, time=95), off(60, time=200))
        p.notes[2].note = 60  # A transposition can collapse two pitches onto one key.
        e = self.make_engine(p)
        e.set_repeat(RepeatRange(500, 1000))
        e.play()
        for self.now in (510, 600, 800):
            e._advance_locked(self.now)
        self.assertEqual(self.notes(), [(510, "note_on", 60), (800, "note_off", 60)])
        self.assertEqual([m.velocity for _, m in self.messages if m.type == "note_on"], [88])

    def test_wrap_before_pause_and_slow_reset_keep_fractional_progress(self):
        e = self.make_engine(parse(on(), off(time=1000)))
        e.set_repeat(RepeatRange(0, 1000))
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            e.play()
            e._advance_locked(0)
            clock.return_value = 1.125
            e.pause()  # The worker has not reached the boundary yet.
            self.assertEqual(e.get_current_ms(), 125)
            self.assertFalse(e._paused_notes)
            clock.return_value = 4
            e.play()
            e.set_speed(1.5)
            clock.return_value = 4.625
            self.assertEqual(e.get_current_ms(), 62.5)
            with patch.object(e, "_apply_all_tracks_locked",
                              side_effect=lambda: setattr(clock, "return_value", 4.75)):
                e._advance_locked(e._transport_position_locked())
            e.set_repeat(None)
            self.assertEqual(e.get_current_ms(), 250)
            self.assertEqual([n for _, kind, n in self.notes() if kind == "note_on"], [60, 60])

    def test_delayed_position_across_speed_changes_wrap_and_seek(self):
        e = self.make_engine(parse(on(), off(time=2000)))
        e.set_repeat(RepeatRange(500, 1500))
        with patch("midi_engine.time.perf_counter", return_value=0) as clock:
            e.play()
            clock.return_value = 0.875
            e.set_speed(2)
            clock.return_value = 0.9375
            e.set_speed(0.5)
            clock.return_value = 1
            # The last 250 ms span 125 ms at 1x, then 62.5 ms each at 2x and 0.5x.
            before = e.playback_position()
            self.assertEqual(before.display_ms(250, 2000), 1250)
            self.assertEqual(before.display_ms(-100, 2000), 581.25)
            e._advance_locked(e._transport_position_locked())
            self.assertEqual(e.get_current_ms(), 531.25)
            self.assertEqual(e.playback_position().display_ms(250, 2000), 1250)
            e.seek(900)
            clock.return_value = 1.125
            self.assertEqual(e.playback_position().display_ms(250, 2000), 900)
            self.assertEqual(e.get_current_ms(), 962.5)

    def test_slow_output_switch_preserves_clock_and_only_held_melody(self):
        e = self.make_engine(parse(on(60), on(38, channel=9),
                                   mido.Message("program_change", program=45, time=100),
                                   mido.Message("control_change", control=7, value=56),
                                   mido.Message("pitchwheel", pitch=1024),
                                   off(38, channel=9, time=400), on(64), off(64, time=250), off(60, time=250)))
        old = e._outport
        new = Mock()
        with patch("midi_engine.time.perf_counter", return_value=10) as clock:
            e.set_speed(2)
            e.play()
            e._advance_locked(0)
            clock.return_value += 0.125
            e._advance_locked(e.get_current_ms())

            def slow_open(name):
                old.close.assert_called_once()
                clock.return_value += 2
                return new

            with patch("midi_engine.mido.get_output_names", return_value=["next"]), \
                 patch("midi_engine.mido.open_output", side_effect=slow_open):
                self.assertTrue(e.set_output_device("port:next"))
            self.assertEqual(e.get_current_ms(), 250)
            self.assertTrue(e.is_playing())
            for delta in (0, 0.125, 0.125, 0.125):
                clock.return_value += delta
                e._advance_locked(e.get_current_ms())
        self.assertEqual([m.note for _, m in self.messages if m.type == "note_off"], [38, 60])
        self.assertEqual([c.args[0].bytes() for c in new.send.call_args_list], [
            [0xC0, 45], [0xB0, 7, 56], [0xB9, 7, 64], [0xE0, 0, 72], [0x90, 60, 64],
            [0x90, 64, 64], [0x80, 64, 0], [0x80, 60, 0], [0xE0, 0, 64],
        ])

    def test_repeated_seek_discards_intermediate_attacks_and_paused_tails(self):
        e = self.make_engine(parse(on(60), off(60, time=500), on(62), off(62, time=500),
                                   on(64, time=1000), off(64, time=500)))
        with patch("midi_engine.time.perf_counter", return_value=10) as clock:
            e.play()
            for _ in range(20):
                e.seek(0)
                e._advance_locked(0)
                clock.return_value += 0.25
                e.pause()
                e.seek(2000)
                e.play()
                e._advance_locked(2000)
                e._advance_locked(2001)
            e.shutdown()
        self.assertEqual([(kind, n) for _, kind, n in self.notes()],
                         [("note_on", 60), ("note_off", 60), ("note_on", 64), ("note_off", 64)] * 20)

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
