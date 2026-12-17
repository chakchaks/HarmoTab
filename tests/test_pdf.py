import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from main import QApplication, HarmoTabApp
from midi_engine import MidiProject, NoteEvent, MeasureEvent
from canvas_widget import ModernTabCanvas


class PdfTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "score.pdf"
        self.path.write_bytes(b"previous document")
        project = MidiProject()
        project.notes = [NoteEvent(0, 0, 60, 90, 0, 9000)]
        project.visible_tracks.add(0)
        project.measures = [MeasureEvent(i + 1, 2000 * i, 4, 4) for i in range(6)]
        self.window = Mock(project=project, canvas=ModernTabCanvas(project))
        self.window.tr_text.side_effect = lambda key: key

    def export(self, callback):
        self.window._run_paged_export.side_effect = lambda writer, title: (
            self.window.canvas.export_multipage_pdf(writer, callback)
        )
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(self.path), "")):
            HarmoTabApp.export_pdf_file(self.window)

    def test_cancel_second_page_preserves_existing_file(self):
        pages = []

        def progress(page, total):
            pages.append(page)
            return page < 2

        self.export(progress)
        self.assertEqual(pages, [1, 2])
        self.assertEqual(self.path.read_bytes(), b"previous document")

    def test_success_replaces_file(self):
        self.export(lambda page, total: True)
        result = self.path.read_bytes()
        self.assertTrue(result.startswith(b"%PDF-"))
        self.assertTrue(result.rstrip().endswith(b"%%EOF"))

    def test_high_chromatic_slide_reaches_screen_and_pdf(self):
        canvas = self.window.canvas
        canvas.harp_type = "Chromatic (14 holes, Solo)"
        canvas.accidental_mode = "flats"
        canvas.resize(900, canvas.get_total_content_height())
        note = self.window.project.notes[0]
        note.duration_ms = 1000
        render = canvas.render_viewport_slice

        def capture(painter, **kwargs):
            draw = painter.drawText
            texts = labels[kwargs["is_printing"]] = []

            def record_text(*args):
                texts.append(args[-1])
                draw(*args)

            with patch.object(painter, "drawText", record_text):
                render(painter, **kwargs)

        # The same slide gives D7 in C, and C#8 (spelled Db8 here) in B.
        for key, pitch in (("C", 98), ("B", 109)):
            with self.subTest(key=key), patch.object(canvas, "render_viewport_slice", capture):
                labels = {}
                canvas.harp_key = key
                note.note = pitch
                canvas.grab()
                self.export(lambda page, total: True)
                self.assertIn("-<12", labels[False])
                self.assertIn("-<12", labels[True])

    def test_slide_colors_by_breath_on_screen_and_in_print(self):
        from PyQt6.QtCore import QRectF
        from PyQt6.QtGui import QColor, QImage, QPainter

        canvas = self.window.canvas
        canvas.harp_type = "Chromatic (14 holes, Solo)"
        # +<3, -<3, +<5, -<5 on one track. Sample the fill to the right of each label.
        canvas.project.notes = [NoteEvent(0, 0, pitch, 90, i * 500, 450)
                                for i, pitch in enumerate((68, 70, 73, 75))]
        track = canvas.project.track_colors[0] = QColor("#123456")
        blow, draw = canvas.theme["blow_slide"], canvas.theme["draw_slide"]
        self.assertNotEqual(blow, draw)
        image = QImage(920, 400, QImage.Format.Format_ARGB32)
        for mode, expected in (("action", [blow, draw] * 2), ("track", [track] * 4)):
            canvas.color_mode = mode
            for display in ("holes", "notes"):
                canvas.tab_display_mode = display
                for printing in (False, True):
                    with self.subTest(mode=mode, display=display, printing=printing):
                        painter = QPainter(image)
                        try:
                            canvas.render_viewport_slice(painter, 0, 2000, QRectF(image.rect()), 0.4, 20, 14,
                                                         is_printing=printing, diatonic_bounds=(28, 41),
                                                         override_playhead_ms=-1)
                        finally:
                            painter.end()
                        for i, color in enumerate(expected):
                            x = canvas.left_margin + i * 200 + 130
                            self.assertIn(color.rgb(), {image.pixel(x, y) for y in range(image.height())})

    def test_hidden_tracks_preserve_file(self):
        self.window.project.visible_tracks.clear()
        with patch("main.QMessageBox.information") as info:
            self.export(lambda page, total: True)
            info.assert_called_once()
        self.assertEqual(self.path.read_bytes(), b"previous document")

    def test_late_cancellation_preserves_previous_file(self):
        # A Qt event can cancel export after the last progress callback.
        progress = Mock()
        progress.wasCanceled.return_value = False

        def render(device, progress_callback):
            self.assertTrue(progress_callback(1, 1))
            progress.wasCanceled.return_value = True
            return True

        self.window._run_paged_export.side_effect = lambda device, title: (
            HarmoTabApp._run_paged_export(self.window, device, title)
        )
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(self.path), "")), \
             patch("main.QProgressDialog", return_value=progress), \
             patch.object(self.window.canvas, "export_multipage_pdf", render):
            HarmoTabApp.export_pdf_file(self.window)
        self.assertEqual(self.path.read_bytes(), b"previous document")

    def test_implicit_extension_does_not_silently_replace_existing_file(self):
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(self.path.with_suffix("")), "")), \
             patch("main.QMessageBox.question", return_value=0) as confirm:
            HarmoTabApp.export_pdf_file(self.window)
        confirm.assert_called_once()
        self.window._run_paged_export.assert_not_called()
        self.assertEqual(self.path.read_bytes(), b"previous document")

    def test_trailing_rest_does_not_add_an_empty_page(self):
        self.window.project.notes[0].duration_ms = 8000
        self.window.project.total_duration_ms = 12000
        pages = []
        self.export(lambda page, total: not pages.append((page, total)))
        self.assertEqual(pages, [(1, 1)])

    def test_short_release_ends_on_page_but_next_attack_starts_new_page(self):
        p = self.window.project
        short = NoteEvent(0, 0, 60, 90, 7990, 0)
        short.set_release(8000)
        self.assertEqual(short.duration_ms, 35)
        p.notes = [short, NoteEvent(1, 1, 65, 90, 8200, 500)]
        pages = []
        self.export(lambda page, total: not pages.append((page, total)))
        self.assertEqual(pages, [(1, 1)])
        next_note = NoteEvent(0, 0, 67, 90, 8000, 0)
        next_note.set_release(8000)
        p.notes = [short, next_note]
        pages.clear()
        canvas = self.window.canvas
        with patch.object(canvas, "render_viewport_slice", wraps=canvas.render_viewport_slice) as draw:
            self.export(lambda page, total: not pages.append((page, total)))
        self.assertEqual(pages, [(1, 2), (2, 2)])
        self.assertEqual([(x.kwargs["start_ms"], x.kwargs["end_ms"]) for x in draw.call_args_list],
                         [(0, 8000), (8000, 10000)])

    def test_print_range_includes_bends_and_notes_outside_the_screen(self):
        from midi_engine import PitchBendPoint

        canvas = self.window.canvas
        low = NoteEvent(0, 0, 24, 90, 0, 400)
        high = NoteEvent(0, 0, 120, 90, 0, 400)
        low.bend_points = [PitchBendPoint(100, -12, -8192)]
        high.bend_points = [PitchBendPoint(100, 12, 8191)]
        canvas.project.notes = [low, high]
        self.assertEqual(canvas._print_bounds([low, high]), (-2, 72))

    def test_four_five_and_eight_bar_exports_keep_the_last_label_and_crossing_bend(self):
        from PyQt6.QtCore import QRectF

        canvas = self.window.canvas
        canvas.harp_type = "Chromatic (14 holes, Solo)"
        draw = canvas.render_viewport_slice
        for bars, count in ((4, 1), (5, 2), (8, 2)):
            path = Path(__file__).parent / "fixtures" / "g1" / f"G1-{bars}.mid"
            self.window.project.load_file(str(path))
            self.window.project.visible_tracks = {1}
            pages = []

            def capture(painter, **kwargs):
                with patch.object(painter, "drawText", wraps=painter.drawText) as text:
                    draw(painter, **kwargs)
                pages.append([c.args[-1] for c in text.call_args_list if isinstance(c.args[0], QRectF)])

            with self.subTest(bars=bars), patch.object(canvas, "render_viewport_slice", capture):
                self.assertEqual(canvas.print_page_count(), count)
                self.export(lambda *_: True)
                self.assertEqual(len(pages), count)
                self.assertEqual(pages[0].count("+<3"), 2)
                self.assertEqual(pages[-1][-1], "+<5")
                self.assertEqual([labels.count("+3") for labels in pages], [1] * count)
                self.window.project.visible_tracks.add(2)
                self.assertEqual(canvas.print_page_count(), bars // 4 + 1)

    def test_printer_range_starts_with_requested_page_and_no_blank_sheet(self):
        from PyQt6.QtPrintSupport import QPrinter

        canvas = self.window.canvas
        self.assertEqual(canvas.print_page_count(), 2)
        printer = QPrinter()
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(self.path))
        printer.setFromTo(2, 2)
        printer.setPrintRange(QPrinter.PrintRange.PageRange)
        progress = []
        with patch.object(canvas, "render_viewport_slice", wraps=canvas.render_viewport_slice) as render, \
             patch.object(printer, "newPage", wraps=printer.newPage) as new_page:
            self.assertTrue(canvas.export_multipage_pdf(printer, lambda i, n: not progress.append((i, n))))
            new_page.assert_not_called()
            self.assertEqual(render.call_args.kwargs["start_ms"], 8000)
            self.assertEqual(progress, [(1, 1)])
        self.assertFalse(printer.paintingActive())

    def test_failed_page_break_closes_painter_without_committing(self):
        canvas = self.window.canvas
        def fail(writer, title):
            with patch.object(writer, "newPage", return_value=False):
                result = canvas.export_multipage_pdf(writer)
            self.assertFalse(writer.paintingActive())
            return result

        self.window._run_paged_export.side_effect = fail
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(self.path), "")):
            HarmoTabApp.export_pdf_file(self.window)
        self.assertEqual(self.path.read_bytes(), b"previous document")
