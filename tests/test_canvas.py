"""Canvas and print checks using the same MIDI as the Windows examples."""
import os
from pathlib import Path
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from canvas_widget import ModernTabCanvas
from midi_engine import MidiProject, NoteEvent, PitchBendPoint


class TabPainter(QPainter):
    def __init__(self, image):
        super().__init__(image)
        self.labels = []
        self.bends = []
        self.font_heights = {}
        self.text_widths = {}
        self.clefs = {}

    def drawText(self, pos, alignment, text):
        if isinstance(pos, QRectF):
            self.labels.append((text, QRectF(pos)))
            self.font_heights[text, pos.x()] = self.fontMetrics().height()
            self.text_widths[text, pos.x()] = self.fontMetrics().horizontalAdvance(text)
        elif text in ("𝄞", "𝄢"):
            self.clefs[text] = self.fontMetrics().tightBoundingRect(text).translated(pos, alignment)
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
                                              diatonic_bounds=(23, 43))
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

    def test_only_covered_label_moves_into_the_exposed_strip(self):
        for printing, row, font in ((False, 30, 18), (False, 22, 28), (True, 32, 15)):
            for cursor in (1900, 2300):
                self.canvas.playhead_ms = cursor
                with self.subTest(printing=printing, cursor=cursor, row=row):
                    painter = self.render(printing, row, font=font, start=2000)
                    lower, single = sorted((r for s, r in painter.labels if s == "-<1"), key=QRectF.x)
                    upper = next(r for s, r in painter.labels if s == "-<2")
                    self.assertAlmostEqual(single.center().y() - upper.center().y(), row)
                    self.assertAlmostEqual(lower.center().y(), upper.bottom() + row / 2)
                    self.assertLessEqual(painter.font_heights["-<1", lower.x()], row - 2)

    def test_touching_tabs_keep_full_size_even_when_the_label_extends_past_the_box(self):
        p = self.canvas.project
        self.canvas.accidental_mode = "flats"
        duration = 434.7825
        p.notes = [NoteEvent(0, 0, 68, 90, 0, duration),
                   NoteEvent(0, 0, 70, 90, duration, duration)]
        for printing in (False, True):
            for scale in (0.13, 0.06):
                def label():
                    painter = self.render(printing, row=19, scale=scale, font=23)
                    rect = next(r for s, r in painter.labels if s == "+<3")
                    return rect, painter.font_heights["+<3", rect.x()]

                p.notes[1].start_ms = 1200
                clear = label()
                p.notes[1].start_ms = duration
                self.assertEqual(label(), clear)

    def test_adjacent_slide_labels_fit_before_the_next_attack(self):
        c = self.canvas
        c.tab_font_family = "DejaVu Sans Mono"
        # The two Ab4 attacks in bar 32 are 375 ms apart.
        c.project.notes = [NoteEvent(0, 0, 68, 90, 0, 225),
                           NoteEvent(0, 0, 68, 90, 375, 550)]
        for printing in (False, True):
            for scale in (0.07, 0.14):
                painter = self.render(printing, scale=scale)
                rect = next(rect for label, rect in painter.labels
                            if label == "+<3" and rect.x() < c.left_margin + 5)
                width = painter.text_widths["+<3", rect.x()]
                self.assertLessEqual(width, rect.width())
                self.assertLess(rect.left() + width, c.left_margin + 375 * scale)

    def test_overlap_after_text_and_hidden_track_leave_label_centered(self):
        p = self.canvas.project
        p.notes = [NoteEvent(0, 0, 63, 90, 0, 800), NoteEvent(1, 1, 66, 90, 150, 600)]
        p.notes[0].prefer_flat = True  # Eb4 and F#4 are on adjacent staff rows.
        p.visible_tracks = {0, 1}

        def label_y(scale):
            return next(r.center().y() for s, r in self.render(scale=scale).labels if s == "-<1")

        clear_y = label_y(0.35)
        self.assertGreater(label_y(0.12), clear_y)
        p.visible_tracks.remove(1)
        self.assertEqual(label_y(0.12), clear_y)

    def test_bent_neighbour_only_affects_the_part_over_the_label(self):
        p = self.canvas.project
        self.canvas.tab_display_mode = "notes"
        low = NoteEvent(0, 0, 60, 90, 0, 1000)
        high = NoteEvent(0, 0, 64, 90, 0, 1000)
        p.notes = [low, high]
        high.bend_points = [PitchBendPoint(500, -2, -8192)]
        for printing in (False, True):
            with self.subTest(printing=printing):
                normal = dict(self.render(printing).labels)
                continued = dict(self.render(printing, start=600).labels)
                self.assertAlmostEqual(normal["C4"].height(), 49.5)
                self.assertAlmostEqual(continued["E4"].top() - normal["E4"].top(), 0.58 * 30 * 2)
                self.assertAlmostEqual(continued["C4"].top(), continued["E4"].bottom())

    def test_clefs_fit_left_margin_at_all_zoom_levels(self):
        for printing, row in ((False, 14), (False, 30), (False, 38), (True, 32)):
            with self.subTest(printing=printing, row=row):
                clefs = self.render(printing, row).clefs
                self.assertEqual(set(clefs), {"𝄞", "𝄢"})
                for rect in clefs.values():
                    self.assertGreaterEqual(rect.left(), 0)
                    self.assertLess(rect.right(), self.canvas.left_margin)

    def test_short_label_cannot_paint_outside_the_slice(self):
        self.canvas.project.notes = [NoteEvent(0, 0, 61, 90, 1050, 35)]
        image = QImage(360, 240, QImage.Format.Format_ARGB32)
        margin = QColor("#FF00FF")
        for printing in (False, True):
            image.fill(margin)
            painter = QPainter(image)
            try:
                self.canvas.render_viewport_slice(painter, 0, 1100, QRectF(0, 0, 300, 240),
                                                  0.2, 30, 20, is_printing=printing,
                                                  diatonic_bounds=(26, 31))
            finally:
                painter.end()
            self.assertTrue(all(image.pixel(x, y) == margin.rgb()
                                for x in range(300, 360) for y in range(240)))

    def test_visible_index_keeps_sustained_notes_then_skips_the_finished_group(self):
        c = self.canvas
        p = c.project
        p.notes = [NoteEvent(0, 0, 60, 90, 0, 2000), NoteEvent(0, 0, 64, 90, 0, 500),
                   NoteEvent(0, 0, 67, 90, 1000, 1500), NoteEvent(0, 0, 72, 90, 2500, 500)]
        self.assertEqual([c._get_note_search_range(t) for t in (1999, 2000, 2500, 3000, 0)],
                         [0, 2, 3, 4, 0])
        self.assertCountEqual([s for s, _ in self.render(start=2000, end=2500).labels], ["+3"])
        p.notes = [NoteEvent(0, 0, 60, 90, i * 100, 100) for i in range(4)]
        self.assertEqual(c._get_note_search_range(2000), 4)
        p.notes.append(NoteEvent(0, 0, 67, 90, 1000, 2000))
        self.assertEqual(c._get_note_search_range(2000), 4)
        p.notes[0].duration_ms = 3000
        c.invalidate_cache()
        self.assertEqual(c._get_note_search_range(2000), 0)

    def test_cached_labels_follow_model_key_and_spelling(self):
        c = self.canvas
        c.project.notes = [NoteEvent(0, 0, 61, 90, 0, 800)]

        def label():
            return self.render().labels[0][0]

        self.assertEqual(label(), "+<1")
        c.harp_key = "Db"
        self.assertEqual(label(), "+1")
        c.harp_key = "C"
        c.harp_type = "Richter Diatonic (10 holes)"
        self.assertEqual(label(), "-1'")
        c.tab_display_mode = "notes"
        c.accidental_mode = "sharps"
        self.assertEqual(label(), "C#4")
        c.accidental_mode = "flats"
        self.assertEqual(label(), "Db4")
        c.accidental_mode = "sharps"
        self.assertEqual(label(), "C#4")
