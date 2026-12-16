"""Independent fingering examples for the layouts documented in TUNINGS.md."""
import unittest

from harmonica_models import HarmonicaMapper as H


class SoloTests(unittest.TestCase):
    def test_chromatic_registers_and_last_slide(self):
        for size, low, first in [(12, 60, "+1"), (14, 55, "+•3"), (16, 48, "+•1")]:
            for key, shift in (("C", 0), ("Low C", -12)):
                with self.subTest(size=size, key=key):
                    model = f"Chromatic ({size} holes, Solo)"
                    def tab(n):
                        return H.get_tab(n + shift, model, key)

                    self.assertFalse(tab(low - 1)["playable"])
                    self.assertEqual(tab(low)["label"], first)
                    if size > 12:
                        self.assertEqual([tab(n)["label"] for n in range(55, 60)],
                                         ["+•3", "+<•3", "-•3", "-<•3", "-•4"])
                    self.assertEqual([tab(n)["label"] for n in (60, 61, 72, 84)], ["+1", "+<1", "+5", "+9"])
                    self.assertEqual([(tab(n)["label"], tab(n)["action"]) for n in range(95, 99)],
                                     [("-12", "draw"), ("+12", "blow"), ("+<12", "slide"), ("-<12", "slide")])
                    self.assertFalse(tab(99)["playable"])

    def test_tremolo_has_three_complete_octaves(self):
        model = "Tremolo (24 holes, Solo)"
        playable = {n: t["label"] for n in range(128) if (t := H.get_tab(n, model, "C"))["playable"]}
        self.assertEqual(sorted(playable), [60 + octave + pc for octave in (0, 12, 24)
                                             for pc in (0, 2, 4, 5, 7, 9, 11)] + [96])
        self.assertEqual([playable[n] for n in (60, 71, 72, 84, 95, 96)],
                         ["+1", "-8", "+9", "+17", "-24", "+23"])
