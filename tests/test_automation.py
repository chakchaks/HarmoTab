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


class PlaybackTests(unittest.TestCase):
    def start(self, p):
        from unittest.mock import Mock, patch
        from midi_engine import ReliableAudioEngine

        with patch.object(ReliableAudioEngine, "_init_backend"), patch("midi_engine.threading.Thread"):
            self.e = ReliableAudioEngine(p)
        self.sent = []
        self.e._outport = Mock()
        self.e._outport.send.side_effect = self.sent.append
        self.e.play()

    def tick(self, ms):
        with self.e._lock:
            self.e._advance_locked(ms)

    def commands(self):
        return [m.bytes() for m in self.sent if m.type in ("note_on", "program_change")
                or (m.type == "control_change" and m.control == 7)]

    def test_late_poll_preserves_interleaved_commands(self):
        self.start(song(program(1), volume(90), note(72, 10), program(3), note(60),
                        volume(22, 5), program(9, 5), note(64), note(72, 100, velocity=0),
                        note(60, velocity=0), note(64, velocity=0)))
        self.tick(25)
        self.tick(25)
        self.assertEqual(self.commands(), [
            [0xC5, 1], [0xB5, 7, 90], [0x95, 72, 80], [0xC5, 3], [0x95, 60, 80],
            [0xB5, 7, 22], [0xC5, 9], [0x95, 64, 80]])

    def test_seek_and_loop_do_not_replay_skipped_notes(self):
        self.start(song(note(60), program(7, 100), volume(30), note(62, 100), program(8, 100),
                        note(65), program(12), note(66), note(65, 100, velocity=0)))
        for target, expected in [
            (300, [[0xC5, 8], [0xB5, 7, 30], [0x95, 65, 80], [0xC5, 12], [0x95, 66, 80]]),
            (0, [[0xC5, 0], [0xB5, 7, 100], [0x95, 60, 80]]),
            (250, [[0xC5, 7], [0xB5, 7, 30]]),
        ]:
            self.sent.clear()
            self.e.seek(target)
            self.tick(target)
            self.assertEqual(self.commands(), expected)

    def test_silent_attack_can_fade_in_and_drum_program_is_protected(self):
        self.start(song(volume(0, ch=9), note(38, ch=9), program(11, 50, ch=9),
                        volume(75, 50, ch=9), note(38, 500, ch=9, velocity=0)))
        self.tick(0)
        self.tick(100)
        self.assertEqual(self.commands(), [[0xB9, 7, 0], [0x99, 38, 80], [0xB9, 7, 75]])

    def test_paused_seek_and_new_device_apply_current_values(self):
        from unittest.mock import Mock, patch

        self.start(song(note(60), program(45, 100), volume(30), note(60, 400, velocity=0)))
        self.e.pause()
        self.sent.clear()
        self.e.seek(200)
        self.assertEqual(self.commands(), [])
        self.e.play()
        self.tick(201)
        self.assertEqual(self.commands(), [[0xC5, 45], [0xB5, 7, 30]])
        new_port = Mock()
        new_port.send.side_effect = self.sent.append
        self.sent.clear()
        with patch("midi_engine.mido.get_output_names", return_value=["new"]), \
             patch("midi_engine.mido.open_output", return_value=new_port):
            self.assertTrue(self.e.set_output_device("port:new"))
        self.assertEqual(self.commands(), [[0xC5, 45], [0xB5, 7, 30]])

    def test_manual_controls_are_independent_and_reset_at_current_position(self):
        p = song(program(2), volume(60), note(60), program(5, 50), volume(40),
                 program(7, 50), volume(80), note(60, 400, velocity=0))
        self.start(p)
        self.e.set_track_volume(0, 17)
        self.tick(50)
        self.assertEqual((p.channel_programs[5], p.channel_volumes[5]), (5, 17))
        self.e.set_track_program(0, 9)
        self.e.seek(200)
        self.assertEqual((p.channel_programs[5], p.channel_volumes[5]), (9, 17))
        self.e.reset_track_settings(0)
        self.assertEqual((p.channel_programs[5], p.channel_volumes[5]), (7, 80))
        self.e.seek(0)
        self.e.set_track_program(0, 9)
        self.tick(100)
        self.assertEqual((p.channel_programs[5], p.channel_volumes[5]), (9, 80))

    def test_global_program_follows_underlying_file_state(self):
        self.start(song(program(1), note(60), program(10, 30), volume(45), note(60, 100, velocity=0)))
        self.tick(0)
        self.sent.clear()
        self.e.set_override_program(88)
        self.tick(40)
        self.e.set_override_program(None)
        # D1 reapplies the full channel on both explicit override changes.
        self.assertEqual(self.commands(), [[0xC5, 88], [0xB5, 7, 100], [0xB5, 7, 45],
                                           [0xC5, 10], [0xB5, 7, 45]])

    def test_dialog_follows_automation_without_creating_overrides(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from main import QApplication, QWidget, TrackSettingsDialog

        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.project = song(note(60), program(22, 50), volume(55), volume(33, 50),
                              note(60, 100, velocity=0))
        self.start(window.project)
        window.engine = self.e
        window.tr_text = lambda key: key
        dialog = TrackSettingsDialog(window, 0)
        dialog.show()
        app.processEvents()
        self.tick(50)
        dialog._sync_midi_controls()
        self.assertEqual((dialog.inst_combo.currentIndex(), dialog.vol_spin.value()), (22, 55))
        self.assertFalse(window.project.manual_programs or window.project.manual_volumes)
        dialog.vol_slider.setValue(10)
        self.tick(100)
        dialog._reset_defaults()
        self.assertEqual(dialog.vol_spin.value(), 33)
        self.assertFalse(window.project.manual_volumes)
        dialog.close()
        window.close()

    def test_audit_file_round_trip(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        mid = mido.MidiFile(type=1, ticks_per_beat=500, charset="utf8")
        mid.add_track().extend([
            note(60), note(60, 400, velocity=0), program(45, 100), volume(30),
            program(70, 100), volume(95), note(62, 100),
            mido.MetaMessage("lyrics", text="Кінець", time=800),
            mido.MetaMessage("end_of_track", time=500),
        ])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "audit.kar"
            mid.save(path)
            p = MidiProject.from_file(path)
        self.assertEqual((p.lyrics[-1].ms, p.lyrics[-1].text), (1500, "Кінець"))
        self.assertEqual((p.notes[-1].duration_ms, p.total_duration_ms), (1300, 2000))
        self.start(p)
        for ms, settings in [(0, (0, 100)), (499, (0, 100)), (500, (45, 30)), (600, (70, 95))]:
            self.tick(ms)
            self.assertEqual(self.e.channel_settings(5)[:2], settings)
        self.tick(700)
        self.tick(1500)
        self.assertEqual(self.sent[-1].type, "note_on")
        self.tick(2000)
        self.assertEqual(self.sent[-1].bytes(), [0x85, 62, 0])

    def test_independent_type_one_tracks_keep_initial_instrument_names(self):
        from midi_engine import GM_INSTRUMENTS

        mid = mido.MidiFile(type=1)
        for ch, prog in ((0, 2), (1, 46)):
            mid.add_track().extend([program(prog, ch=ch), note(60, ch=ch),
                                    note(60, 480, ch=ch, velocity=0)])
        p = MidiProject()
        p._parse_midi(mid)
        self.assertEqual(p.tracks_info[1], GM_INSTRUMENTS[46].split(": ", 1)[-1])
