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
                                     [("-12", "draw"), ("+12", "blow"),
                                      ("+<12", "blow_slide"), ("-<12", "draw_slide")])
                    self.assertFalse(tab(99)["playable"])

    def test_tremolo_has_three_complete_octaves(self):
        model = "Tremolo (24 holes, Solo)"
        playable = {n: t["label"] for n in range(128) if (t := H.get_tab(n, model, "C"))["playable"]}
        self.assertEqual(sorted(playable), [60 + octave + pc for octave in (0, 12, 24)
                                             for pc in (0, 2, 4, 5, 7, 9, 11)] + [96])
        self.assertEqual([playable[n] for n in (60, 71, 72, 84, 95, 96)],
                         ["+1", "-8", "+9", "+17", "-24", "+23"])


class DiatonicTests(unittest.TestCase):
    def test_changed_reeds_and_techniques(self):
        # MIDI pitches on instruments with first blow C4. Reference charts in TUNINGS.md.
        cases = {
            "Richter Diatonic": {67: "-2", 68: "-3'''", 82: "+6*", 85: "-7*", 92: "-9*"},
            "Paddy Richter": {68: "+2*", 69: "+3", 70: "-3'", 71: "-3"},
            "Country Tuned": {77: "-5'", 78: "-5", 89: "-9", 90: "+9'"},
            "Melody Maker": {68: "+2*", 69: "+3", 78: "-5", 89: "-8*", 90: "-9"},
            "Natural Minor": {63: "+2", 64: "-2'''", 70: "-3", 71: "+3*", 75: "+5", 76: "-5'",
                              80: "-6'", 81: "-6", 82: "-7", 83: "+7'", 87: "+8", 88: "-8*",
                              93: "-10", 94: "+10''", 96: "+10"},
            "Harmonic Minor": {63: "+2", 64: "-2'''", 70: "-3'", 71: "-3", 75: "+5", 76: "-5'",
                               80: "-6", 81: "+6*", 83: "-7", 87: "+8", 88: "-8*", 92: "-10",
                               93: "+10'''", 94: "+10''", 96: "+10"},
        }
        for name, reference in cases.items():
            for pitch, label in reference.items():
                with self.subTest(name=name, pitch=pitch):
                    tab = H.get_tab(pitch, f"{name} (10 holes)", "C")
                    action = "blow" if label[0] == "+" else "draw"
                    if label.endswith(("'", "*")):
                        action += "_bend"
                    self.assertEqual(tab, {"label": label, "action": action, "playable": True})

    def test_unsupported_pitch_has_no_fictitious_fingering(self):
        model = "Harmonic Minor (10 holes)"
        for mode, expected in (("holes", "[Bb5]"), ("notes", "Bb5")):
            self.assertEqual(H.get_tab(82, model, "C", mode, prefer_flats=True),
                             {"label": expected, "action": "out_of_range", "playable": False})


class LayoutMatrixTests(unittest.TestCase):
    def test_range_actions_and_unique_fingerings_across_keys(self):
        full = set(range(37))
        ranges = {f"{name} (10 holes)": full for name in
                  ("Richter Diatonic", "Paddy Richter", "Country Tuned", "Melody Maker", "Natural Minor")}
        ranges["Harmonic Minor (10 holes)"] = full - {22}
        for size, start in ((12, 0), (14, -5), (16, -12)):
            ranges[f"Chromatic ({size} holes, Solo)"] = range(start, 39)
        ranges["Tremolo (24 holes, Solo)"] = {n for n in full if n % 12 in (0, 2, 4, 5, 7, 9, 11)}

        self.assertEqual(set(H.HARP_TYPES), set(ranges))
        roots = dict(zip("C Db D Eb E F F# G Ab A Bb B".split(), range(60, 72), strict=True))
        roots.update({"Low C": 48, "Low D": 50, "Low F": 53})
        self.assertEqual(set(H.KEY_SHIFTS), set(roots))
        for model, offsets in ranges.items():
            for key, root in roots.items():
                with self.subTest(model=model, key=key):
                    seen = {}
                    for pitch in range(128):
                        tab = H.get_tab(pitch, model, key)
                        notes = H.get_tab(pitch, model, key, "notes")
                        name = H.midi_to_note_name(pitch, key in H.FLAT_KEYS)
                        self.assertEqual(notes, dict(tab, label=name))
                        offset = pitch - root
                        if offset not in offsets:
                            self.assertEqual(tab, {"label": f"[{name}]", "action": "out_of_range", "playable": False})
                            continue

                        label = tab["label"]
                        self.assertTrue(tab["playable"], pitch)
                        self.assertNotIn(label, seen, f"MIDI {seen.get(label)} and {pitch}")
                        seen[label] = pitch
                        action = {"+": "blow", "-": "draw"}[label[0]]
                        if "<" in label:
                            action += "_slide"
                        elif label.endswith(("'", "*")):
                            action += "_bend"
                        self.assertEqual(tab["action"], action)
                        self.assertEqual(tab, H.get_tab(60 + offset, model, "C"))

    def test_unknown_model_or_key_does_not_suggest_a_richter_c_fingering(self):
        for model, key in (("Unknown", "C"), ("Richter Diatonic (10 holes)", "Unknown")):
            self.assertEqual(H.get_tab(60, model, key),
                             {"label": "[C4]", "action": "out_of_range", "playable": False})
