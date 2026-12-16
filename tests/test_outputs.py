import sys
import unittest
from unittest.mock import Mock, patch

from midi_engine import MidiProject, ReliableAudioEngine


class OutputTests(unittest.TestCase):
    def setUp(self):
        self.library = Mock()
        self.synth = self.library.Synth.return_value
        self.synth.sfload.return_value = 3
        self.synth.audio_driver = object()
        for override in (
            patch.dict(sys.modules, fluidsynth=self.library),
            patch.object(ReliableAudioEngine, "_find_soundfont", return_value="score.sf2"),
            patch.object(ReliableAudioEngine, "_init_backend"),
            patch("midi_engine.threading.Thread"),
            patch("midi_engine._enum_winmm_outputs", return_value=[]),
            patch("midi_engine.mido.get_output_names", return_value=[]),
        ):
            override.start()
            self.addCleanup(override.stop)
        self.engine = ReliableAudioEngine(MidiProject())
        self.addCleanup(self.engine.shutdown)

    def test_invalid_soundfont_falls_back_to_midi(self):
        self.synth.sfload.return_value = -1
        with patch("midi_engine.mido.get_output_names", return_value=["piano"]), \
             patch("midi_engine.mido.open_output") as open_port:
            self.assertTrue(self.engine.set_output_device("auto"))
        self.assertEqual(self.engine.output_id, "port:piano")
        self.assertIs(self.engine._outport, open_port.return_value)
        self.synth.program_select.assert_not_called()
        self.synth.delete.assert_called_once()
        self.assertIsNone(self.engine._fs)

    def test_driver_failure_releases_instance_before_retry(self):
        failed = Mock(audio_driver=None)
        self.library.Synth.side_effect = [failed, self.synth]
        self.assertTrue(self.engine.set_output_device("auto"))
        failed.delete.assert_called_once()
        self.assertIs(self.engine._fs, self.synth)
        self.synth.program_select.assert_any_call(9, 3, 128, 0)

    def test_failed_drivers_not_reported_as_playable(self):
        self.synth.audio_driver = None
        self.assertFalse(self.engine.set_output_device("auto"))
        self.assertEqual(self.engine.output_id, "none")
        self.assertIsNone(self.engine._fs)
        self.assertIn("none", dict(self.engine.get_available_outputs()))

    def test_disconnect_during_stop_still_closes_port(self):
        port = Mock()
        self.engine._outport = port
        port.send.side_effect = OSError("unplugged")
        with self.assertLogs(level="WARNING"):
            self.engine.shutdown()
        port.close.assert_called_once()
        self.assertIsNone(self.engine._outport)

    def test_failed_port_does_not_keep_a_stale_route(self):
        port = Mock()
        self.engine._outport = port
        self.engine.output_id = "port:piano"
        port.send.side_effect = OSError("unplugged")
        with self.assertLogs(level="WARNING"):
            self.engine._send_note_on(0, 65, 80)
        self.engine._send_note_off(0, 65)
        port.close.assert_called_once()
        port.send.assert_called_once()
        self.assertIsNone(self.engine._outport)
        self.assertEqual(self.engine.output_id, "none")
