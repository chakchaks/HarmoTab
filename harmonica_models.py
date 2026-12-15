class HarmonicaMapper:
    '''Моделі губних гармонік та розрахунок табулатури й позиції на діатонічному стані.'''

    HARP_TYPES = [
        "Richter Diatonic (10 holes)",
        "Paddy Richter (10 holes)",
        "Country Tuned (10 holes)",
        "Melody Maker (10 holes)",
        "Natural Minor (10 holes)",
        "Harmonic Minor (10 holes)",
        "Chromatic (12 holes, Solo)",
        "Chromatic (14 holes, Solo)",
        "Chromatic (16 holes, Solo)",
        "Tremolo (24 holes, Solo)",
    ]

    KEY_SHIFTS = {
        "C": 0, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5,
        "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11,
        "Low F": -7, "Low D": -10, "Low C": -12
    }

    FLAT_KEYS = {"F", "Bb", "Eb", "Ab", "Db", "Low F"}

    NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    NOTE_NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

    RICHTER_MAP = {
        0: ("+1", "blow"),
        1: ("-1'", "draw_bend"),
        2: ("-1", "draw"),
        3: ("+1*", "blow_bend"),
        4: ("+2", "blow"),
        5: ("-2''", "draw_bend"),
        6: ("-2'", "draw_bend"),
        7: ("-2", "draw"),
        8: ("-3'''", "draw_bend"),
        9: ("-3''", "draw_bend"),
        10: ("-3'", "draw_bend"),
        11: ("-3", "draw"),
        12: ("+4", "blow"),
        13: ("-4'", "draw_bend"),
        14: ("-4", "draw"),
        15: ("+4*", "blow_bend"),
        16: ("+5", "blow"),
        17: ("-5", "draw"),
        18: ("+5*", "blow_bend"),
        19: ("+6", "blow"),
        20: ("-6'", "draw_bend"),
        21: ("-6", "draw"),
        22: ("-6*", "blow_bend"),
        23: ("-7", "draw"),
        24: ("+7", "blow"),
        25: ("-8'", "blow_bend"),
        26: ("-8", "draw"),
        27: ("+8'", "blow_bend"),
        28: ("+8", "blow"),
        29: ("-9", "draw"),
        30: ("+9'", "blow_bend"),
        31: ("+9", "blow"),
        32: ("-9*", "draw_bend"),
        33: ("-10", "draw"),
        34: ("+10''", "blow_bend"),
        35: ("+10'", "blow_bend"),
        36: ("+10", "blow"),
    }

    @classmethod
    def get_staff_position(cls, midi_note: int, prefer_flats: bool = False) -> tuple[int, str]:
        octave = (midi_note // 12) - 1
        pc = midi_note % 12

        if prefer_flats:
            pc_to_step = {
                0: (0, ""), 1: (1, "♭"), 2: (1, ""), 3: (2, "♭"), 4: (2, ""),
                5: (3, ""), 6: (4, "♭"), 7: (4, ""), 8: (5, "♭"), 9: (5, ""),
                10: (6, "♭"), 11: (6, "")
            }
        else:
            pc_to_step = {
                0: (0, ""), 1: (0, "♯"), 2: (1, ""), 3: (1, "♯"), 4: (2, ""),
                5: (3, ""), 6: (3, "♯"), 7: (4, ""), 8: (4, "♯"), 9: (5, ""),
                10: (5, "♯"), 11: (6, "")
            }

        step_in_oct, acc = pc_to_step[pc]
        d_idx = octave * 7 + step_in_oct
        return d_idx, acc

    @classmethod
    def midi_to_note_name(cls, midi_note: int, prefer_flats: bool = False) -> str:
        octave = (midi_note // 12) - 1
        pc = midi_note % 12
        names = cls.NOTE_NAMES_FLAT if prefer_flats else cls.NOTE_NAMES_SHARP
        return f"{names[pc]}{octave}"

    @classmethod
    def get_tab(cls, midi_note: int, harp_type: str, harp_key: str, display_mode: str = "holes") -> dict:
        prefer_flats = harp_key in cls.FLAT_KEYS
        key_shift = cls.KEY_SHIFTS.get(harp_key, 0)
        base_root = 60 + key_shift
        rel = midi_note - base_root

        if "Chromatic" in harp_type:
            if "16" in harp_type:
                start_offset = -12  # C3
                num_holes = 16
            elif "14" in harp_type:
                start_offset = -5   # G3 (отвори 1-2: G3..B3, отвори 3-14: C4..D7)
                num_holes = 14
            else:
                start_offset = 0    # C4
                num_holes = 12

            rel_c = rel - start_offset
            max_span = num_holes * 3
            if 0 <= rel_c <= max_span:
                if "14" in harp_type:
                    if rel_c < 5:
                        low_map = {
                            0: (1, "+", "blow"),
                            1: (1, "+<", "slide"),
                            2: (1, "-", "draw"),
                            3: (1, "-<", "slide"),
                            4: (2, "-", "draw"),
                        }
                        hole_num, prefix, action = low_map[rel_c]
                        hole_label = f"{prefix}{hole_num}"
                        label = cls.midi_to_note_name(midi_note, prefer_flats) if display_mode == "notes" else hole_label
                        return {"label": label, "playable": True, "action": action}
                    adj_rel = rel_c - 5
                    oct_idx = adj_rel // 12
                    pc = adj_rel % 12
                    hole_base = 3 + oct_idx * 4
                else:
                    oct_idx = rel_c // 12
                    pc = rel_c % 12
                    hole_base = 1 + oct_idx * 4

                solo_map = {
                    0: (0, "+", False, "blow"),
                    1: (0, "+<", True, "slide"),
                    2: (0, "-", False, "draw"),
                    3: (0, "-<", True, "slide"),
                    4: (1, "+", False, "blow"),
                    5: (1, "-", False, "draw"),
                    6: (1, "-<", True, "slide"),
                    7: (2, "+", False, "blow"),
                    8: (2, "+<", True, "slide"),
                    9: (2, "-", False, "draw"),
                    10: (2, "-<", True, "slide"),
                    11: (3, "-", False, "draw"),
                }
                h_off, prefix, is_slide, action = solo_map[pc]
                hole_num = hole_base + h_off
                if hole_num <= num_holes:
                    hole_label = f"{prefix}{hole_num}"
                    label = cls.midi_to_note_name(midi_note, prefer_flats) if display_mode == "notes" else hole_label
                    return {"label": label, "playable": True, "action": action}

            note_str = cls.midi_to_note_name(midi_note, prefer_flats)
            label = note_str if display_mode == "notes" else f"[{note_str}]"
            return {"label": label, "playable": False, "action": "out_of_range"}

        if "Tremolo" in harp_type:
            if 0 <= rel <= 35:
                oct_idx = rel // 12
                pc = rel % 12
                tremolo_map = {
                    0: (1, "+"), 2: (2, "-"), 4: (3, "+"), 5: (4, "-"),
                    7: (5, "+"), 9: (6, "-"), 11: (8, "-")
                }
                if pc in tremolo_map:
                    h_off, sign = tremolo_map[pc]
                    hole_num = oct_idx * 8 + h_off
                    hole_label = f"{sign}{hole_num}"
                    label = cls.midi_to_note_name(midi_note, prefer_flats) if display_mode == "notes" else hole_label
                    return {"label": label, "playable": True, "action": "blow" if sign == "+" else "draw"}

            note_str = cls.midi_to_note_name(midi_note, prefer_flats)
            label = note_str if display_mode == "notes" else f"[{note_str}]"
            return {"label": label, "playable": False, "action": "out_of_range"}

        mapping = dict(cls.RICHTER_MAP)
        if "Paddy Richter" in harp_type:
            mapping[9] = ("+3", "blow")
            mapping[8] = ("+3'", "blow_bend")
        elif "Country" in harp_type:
            mapping[18] = ("-5", "draw")
            mapping[17] = ("-5'", "draw_bend")
        elif "Melody Maker" in harp_type:
            mapping[9] = ("+3", "blow")
            mapping[8] = ("+3'", "blow_bend")
            mapping[18] = ("-5", "draw")
            mapping[17] = ("-5'", "draw_bend")
            mapping[30] = ("-9", "draw")
        elif "Natural Minor" in harp_type:
            mapping[3] = ("+2", "blow")
            mapping[10] = ("-3", "draw")
            mapping[9] = ("-3'", "draw_bend")
            mapping[8] = ("-3''", "draw_bend")
            mapping[15] = ("+5", "blow")
            mapping[20] = ("-6", "draw")
            mapping[22] = ("-7", "draw")
            mapping[27] = ("+8", "blow")
            mapping[34] = ("+10", "blow")
        elif "Harmonic Minor" in harp_type:
            mapping[3] = ("+2", "blow")
            mapping[10] = ("-3", "draw")
            mapping[9] = ("-3'", "draw_bend")
            mapping[15] = ("+5", "blow")
            mapping[20] = ("-6", "draw")
            mapping[27] = ("+8", "blow")
            mapping[34] = ("+10", "blow")

        if rel in mapping:
            hole_label, action = mapping[rel]
            label = cls.midi_to_note_name(midi_note, prefer_flats) if display_mode == "notes" else hole_label
            return {"label": label, "playable": True, "action": action}

        note_str = cls.midi_to_note_name(midi_note, prefer_flats)
        label = note_str if display_mode == "notes" else f"[{note_str}]"
        return {"label": label, "playable": False, "action": "out_of_range"}
