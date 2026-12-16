"""Canvas and print checks using the same MIDI as the Windows examples."""
import os
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

from canvas_widget import ModernTabCanvas
from midi_engine import MidiProject


class TabPainter(QPainter):
    def __init__(self, image):
        super().__init__(image)
        self.labels = []
        self.bends = []

    def drawText(self, pos, alignment, text):
        if isinstance(pos, QRectF):
            self.labels.append((text, QRectF(pos)))
        super().drawText(pos, alignment, text)

    def drawPath(self, path):
        self.bends.append((path.boundingRect(), self.brush().color()))
        super().drawPath(path)


class CanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        path = Path(__file__).parent / "fixtures" / "tab-readability.mid"
        self.canvas = ModernTabCanvas(MidiProject.from_file(str(path)))
        self.canvas.harp_type = "Chromatic (14 holes, Solo)"
        self.canvas.color_mode = "action"
        self.canvas.tab_height_scale = 1.65
        self.canvas.playhead_ms = 1900

    def render(self, printing=False, row=30, scale=0.22, font=18, start=0, end=4000):
        image = QImage(1100, 700, QImage.Format.Format_ARGB32)
        painter = TabPainter(image)
        try:
            self.canvas.render_viewport_slice(painter, start, end, QRectF(image.rect()),
                                              scale, row, font, is_printing=printing,
                                              diatonic_bounds=(25, 43))
        finally:
            painter.end()
        return painter

    def test_pitch_bend_has_one_attack_label_and_retains_shape_and_color(self):
        for model in (12, 14):
            self.canvas.harp_type = f"Chromatic ({model} holes, Solo)"
            for mode, labels in (("holes", ["-<3", "-<6", "-<7"]), ("notes", ["Bb4", "F#5", "Bb5"])):
                self.canvas.tab_display_mode = mode
                for printing in (False, True):
                    with self.subTest(model=model, mode=mode, printing=printing):
                        painter = self.render(printing, end=2000)
                        self.assertCountEqual([s for s, _ in painter.labels], labels * 2)
                        self.assertEqual(len(painter.bends), 3)
                        for bounds, color in painter.bends:
                            self.assertAlmostEqual(bounds.width(), 220)
                            self.assertGreater(bounds.height(), 30 * 1.65)
                            self.assertEqual(color, self.canvas.theme["draw_slide"])
