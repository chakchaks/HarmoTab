"""Exercise the visible ruler grips and clear target through Qt mouse events."""
import os
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QSignalSpy, QTest
from PyQt6.QtWidgets import QApplication

from canvas_widget import ModernTabCanvas
from midi_engine import MidiProject
from midi_timing import RepeatRange


class LoopControlsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        path = Path(__file__).parent / "fixtures" / "tab-readability.mid"
        self.canvas = ModernTabCanvas(MidiProject.from_file(str(path)))
        self.canvas.resize(720, 400)
        self.canvas.px_per_ms = 0.2
        self.canvas.loop_start_ms = 500
        self.canvas.loop_end_ms = 2000
        self.canvas.show()
        self.app.processEvents()
        self.addCleanup(self.canvas.close)

    def drag(self, edge, offset, modifiers=Qt.KeyboardModifier.NoModifier):
        controls, _, _ = self.canvas._loop_ruler_controls()
        start = next(rect.center().toPoint() for role, _, rect in controls if role == edge)
        end = start + QPoint(offset, 0)
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, modifiers, start)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, modifiers, end)

    def test_resize_end_snaps_to_beat_without_seeking(self):
        seek = QSignalSpy(self.canvas.seek_requested)
        changed = QSignalSpy(self.canvas.loop_changed)
        self.drag(1, 110)
        self.assertEqual(self.canvas.selected_repeat(), RepeatRange(500, 2500))
        self.assertEqual(len(seek), 0)
        self.assertEqual(len(changed), 1)

    def test_shift_flips_snap_policy_and_does_not_move_other_edge(self):
        self.drag(0, 25, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.canvas.selected_repeat(), RepeatRange(625, 2000))
        self.canvas.snap_to_beats = False
        self.drag(1, 88, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.canvas.selected_repeat(), RepeatRange(625, 2500))

    def test_click_and_attempt_to_cross_keep_original_selection(self):
        self.drag(0, 0)
        self.drag(0, 410)
        self.assertEqual(self.canvas.selected_repeat(), RepeatRange(500, 2000))

    def test_clear_target_does_not_seek(self):
        _, _, clear = self.canvas._loop_ruler_controls()
        seek = QSignalSpy(self.canvas.seek_requested)
        QTest.mouseClick(self.canvas, Qt.MouseButton.LeftButton, pos=clear.center().toPoint())
        self.assertIsNone(self.canvas.selected_repeat())
        self.assertEqual(len(seek), 0)

    def test_scrolling_reuses_the_loop_badge_until_the_range_changes(self):
        self.canvas.set_playback_active(True)
        self.canvas.grab()
        before = self.canvas._loop_badge_image
        self.assertIsNotNone(before)
        self.canvas.set_view_start_ms(80)
        self.canvas.grab()
        self.assertIs(self.canvas._loop_badge_image, before)
        self.canvas.loop_end_ms = 2100
        self.canvas.grab()
        self.assertIsNot(self.canvas._loop_badge_image, before)
