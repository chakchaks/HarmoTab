import unittest
from unittest.mock import Mock, patch

import mido

from midi_engine import MidiProject, ReliableAudioEngine


def song(shared=False, kind=1):
    mid = mido.MidiFile(type=kind)
    mixed = mid.add_track("Mixed")
    for ch, program, volume in [(9, 1, 70), (0, 40, 90), (2, 15, 80)]:
        mixed.append(mido.Message("program_change", channel=ch, program=program))
        mixed.append(mido.Message("control_change", channel=ch, control=7, value=volume))
    mixed.append(mido.Message("pitchwheel", channel=2, pitch=-2048))
    for ch, pitch in [(9, 38), (0, 60), (2, 65)]:
        mixed.append(mido.Message("note_on", channel=ch, note=pitch))
    for ch, pitch in [(9, 38), (0, 60), (2, 65)]:
        mixed.append(mido.Message("note_off", channel=ch, note=pitch, time=480 if ch == 9 else 0))
    if kind == 1:
        other = mid.add_track("Other")
        channel = 0 if shared else 1
        other.append(mido.Message("note_on", channel=channel, note=67))
        other.append(mido.Message("note_off", channel=channel, note=67, time=960))
    project = MidiProject()
    project._parse_midi(mid)
    return project


class RoutingTests(unittest.TestCase):
    def engine(self, project):
        with patch.object(ReliableAudioEngine, "_init_backend"), patch("midi_engine.threading.Thread"):
            engine = ReliableAudioEngine(project)
        engine._outport = Mock()
        return engine

    def run_clock(self, engine, mute=False, times=(1, 501, 1001)):
        engine._playing = True
        engine.get_current_ms = Mock(side_effect=times)

        def advance(_):
            if mute and engine.get_current_ms.call_count == 1:
                engine.set_tracks_audible([0], False)
            if engine.get_current_ms.call_count == len(times):
                engine._stop_flag = True

        with patch("midi_engine.time.sleep", advance):
            engine._loop()
        return [call.args[0] for call in engine._outport.send.call_args_list]

    def test_notes_and_bends(self):
        p = song()
        self.assertEqual(p.tracks_info, {0: "Mixed", 1: "Other"})
        self.assertEqual(p.visible_tracks, {0, 1})
        p.visible_tracks.clear()
        messages = self.run_clock(self.engine(p))
        for kind in ("note_on", "note_off"):
            self.assertCountEqual([(m.channel, m.note) for m in messages if m.type == kind],
                                  [(9, 38), (0, 60), (2, 65), (1, 67)])
        self.assertEqual([(m.channel, m.pitch) for m in messages if m.type == "pitchwheel"],
                         [(2, -2048), (2, 0)])

    def test_boundary_does_not_replay_expired_drum(self):
        p = song()
        for n in p.notes:
            if n.channel == 9:
                n.duration_ms = 35
        messages = self.run_clock(self.engine(p), times=(0, 35, 501, 1001))
        self.assertEqual([m.type for m in messages if m.channel == 9], ["note_on", "note_off"])

    def test_seek_skips_intermediate_notes_and_replays_target(self):
        p = song()
        for n in p.notes:
            n.start_ms = {0: 0, 1: 300, 2: 600, 9: 900}[n.channel]
        p.notes.sort(key=lambda n: n.start_ms)
        e = self.engine(p)
        e._playing = True
        e.get_current_ms = Mock(side_effect=[1, 901, 601])
        targets = iter([900, 600, None])

        def advance(_):
            target = next(targets)
            if target is None:
                e._stop_flag = True
            else:
                e.seek(target)

        with patch("midi_engine.time.sleep", advance):
            e._loop()
        sent = [call.args[0] for call in e._outport.send.call_args_list]
        self.assertEqual([m.channel for m in sent if m.type == "note_on"], [0, 9, 2])

    def test_mute_shared_channel(self):
        messages = self.run_clock(self.engine(song(shared=True)), mute=True)
        self.assertEqual([(m.channel, m.note) for m in messages if m.type == "note_off"],
                         [(9, 38), (0, 60), (2, 65), (0, 67)])

    def test_unison_on_shared_channel_has_one_balanced_voice(self):
        p = song(shared=True)
        for n in p.notes:
            if n.track_idx == 1:
                n.note = 60
        e = self.engine(p)
        with patch.object(e, "_send_note_off", wraps=e._send_note_off) as off:
            messages = self.run_clock(e, mute=True)
        self.assertEqual([m.type for m in messages if m.channel == 0], ["note_on", "note_off"])
        self.assertEqual(off.call_args_list[-1].args, (0, 60))

    def test_dialog_restores_each_channel(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from main import QApplication, QWidget, TrackSettingsDialog

        app = QApplication.instance() or QApplication([])
        window = QWidget()
        window.project = song()
        window.engine = self.engine(window.project)
        window.tr_text = lambda key: key
        dialog = TrackSettingsDialog(window, 0)
        self.assertTrue(dialog.inst_combo.isEnabled())
        dialog.inst_combo.setCurrentIndex(12)
        dialog.vol_spin.setValue(55)
        self.assertEqual(window.project.channel_volumes[9], 55)
        dialog._reset_defaults()
        app.processEvents()
        self.assertEqual(dialog.vol_spin.value(), 90)
        self.assertEqual(window.project.channel_volumes[9], 70)
        self.assertEqual(window.project.channel_programs[2], 15)
        window.close()

    def test_controls_and_reset(self):
        p = song()
        e = self.engine(p)
        e._fs = Mock()
        e._apply_all_tracks_locked()
        self.assertCountEqual([c.args for c in e._fs.program_change.call_args_list],
                              [(0, 40), (2, 15), (1, 0)])
        self.assertCountEqual([c.args for c in e._fs.cc.call_args_list],
                              [(9, 7, 70), (0, 7, 90), (2, 7, 80), (1, 7, 64)])
        e.set_track_program(0, 12)
        e.set_track_volume(0, 55)
        self.assertEqual(p.channel_volumes, {9: 55, 0: 55, 2: 55, 1: 64})
        self.assertEqual([p.channel_programs[ch] for ch in [0, 2, 1]], [12, 12, 0])
        e.reset_track_settings(0)
        self.assertEqual(p.channel_volumes, {9: 70, 0: 90, 2: 80, 1: 64})
        self.assertEqual([p.channel_programs[ch] for ch in [0, 2]], [40, 15])
        e._send_pitch_bend(2, -2048)
        e._fs.pitch_bend.assert_called_once_with(2, -2048)

    def test_type_zero_keeps_channel_rows(self):
        p = song(kind=0)
        self.assertEqual(p.track_channels, {0: 0, 2: 2, 9: 9})
        self.assertEqual(p.audible_tracks, {0, 2, 9})

    def test_shared_channel_is_configured_once_and_override_spares_drums(self):
        p = song(shared=True)
        e = self.engine(p)
        e.set_track_volume(1, 45)
        e.set_track_program(1, 41)
        self.assertEqual(p.channel_volumes[0], 45)
        self.assertEqual(p.channel_programs[0], 41)
        e._outport.reset_mock()
        e.set_override_program(55)
        sent = [call.args[0] for call in e._outport.send.call_args_list]
        self.assertEqual([(m.channel, m.program) for m in sent if m.type == "program_change"],
                         [(0, 55), (2, 55)])
        self.assertEqual([(m.channel, m.value) for m in sent if m.type == "control_change"],
                         [(0, 45), (2, 80), (9, 70)])
        e._outport.reset_mock()
        e.set_override_program(None)
        sent = [call.args[0] for call in e._outport.send.call_args_list]
        self.assertEqual([(m.channel, m.program) for m in sent if m.type == "program_change"],
                         [(0, 41), (2, 15)])

    def test_distinct_starts_on_shared_pitch_retrigger_and_balance(self):
        p = song(shared=True)
        for ev in p.notes:
            if ev.track_idx == 1:
                ev.note = 60
                ev.start_ms = 250
        e = self.engine(p)
        self.run_clock(e, times=(0, 250, 500, 1250))
        sent = [call.args[0] for call in e._outport.send.call_args_list]
        self.assertEqual([m.type for m in sent if m.channel == 0],
                         ["note_on", "note_off", "note_on", "note_off"])
