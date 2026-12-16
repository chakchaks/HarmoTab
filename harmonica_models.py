import music_keys


def _chromatic_solo(lowest: int) -> dict[int, tuple[str, str]]:
    # Prefer unslid F and the next group's first blow for repeated C notes.
    octave = (
        ("+", 1), ("+<", 1), ("-", 1), ("-<", 1),
        ("+", 2), ("-", 2), ("-<", 2),
        ("+", 3), ("+<", 3), ("-", 3), ("-<", 3), ("-", 4),
    )
    actions = {"+": "blow", "-": "draw", "+<": "slide", "-<": "slide"}
    layout = {}
    for pitch in range(lowest, 36):
        group, degree = divmod(pitch, 12)
        prefix, hole = octave[degree]
        number = f"•{hole}" if group < 0 else str(4 * group + hole)
        layout[pitch] = (prefix + number, actions[prefix])

    # The high D is played on the final draw with the slide in.
    layout[36] = ("+12", "blow")
    layout[37] = ("+<12", "slide")
    layout[38] = ("-<12", "slide")
    return layout


def _tremolo_solo() -> dict[int, tuple[str, str]]:
    layout = {}
    for group in range(3):
        for hole, degree in enumerate((0, 2, 4, 5, 7, 9, 12, 11), start=1):
            sign, action = ("+", "blow") if hole % 2 else ("-", "draw")
            # For repeated C, the next group takes priority over holes 7 and 15.
            layout[12 * group + degree] = (f"{sign}{8 * group + hole}", action)
    return layout


class HarmonicaMapper:
    '''Моделі губних гармонік та розрахунок табулатури й позиції на діатонічному стані.'''

    _SOLO_LAYOUTS = {
        "Chromatic (12 holes, Solo)": _chromatic_solo(0),
        "Chromatic (14 holes, Solo)": _chromatic_solo(-5),
        "Chromatic (16 holes, Solo)": _chromatic_solo(-12),
        "Tremolo (24 holes, Solo)": _tremolo_solo(),
    }

    HARP_TYPES = [
        "Richter Diatonic (10 holes)",
        "Paddy Richter (10 holes)",
        "Country Tuned (10 holes)",
        "Melody Maker (10 holes)",
        "Natural Minor (10 holes)",
        "Harmonic Minor (10 holes)",
        *_SOLO_LAYOUTS,
    ]

    KEY_SHIFTS = {
        "C": 0, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5,
        "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11,
        "Low F": -7, "Low D": -10, "Low C": -12
    }

    FLAT_KEYS = {"F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb", "Low F"}
    FLAT_SONG_KEYS = music_keys.FLAT_SONG_KEYS

    NOTE_NAMES_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    NOTE_NAMES_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]

    @classmethod
    def should_prefer_flats(
        cls,
        harp_key: str,
        song_key: str = "—",
        mode: str = "auto",
        detected_prefer_flats: bool | None = None
    ) -> bool:
        if mode == "flats":
            return True
        if mode == "sharps":
            return False
        if detected_prefer_flats is not None:
            return detected_prefer_flats
        if song_key and song_key != "—":
            return song_key in cls.FLAT_SONG_KEYS
        return harp_key in cls.FLAT_KEYS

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
    def get_tab(
        cls,
        midi_note: int,
        harp_type: str,
        harp_key: str,
        display_mode: str = "holes",
        prefer_flats: bool | None = None
    ) -> dict:
        if prefer_flats is None:
            prefer_flats = harp_key in cls.FLAT_KEYS
        key_shift = cls.KEY_SHIFTS.get(harp_key, 0)
        base_root = 60 + key_shift
        rel = midi_note - base_root

        mapping = cls._SOLO_LAYOUTS.get(harp_type)
        if mapping is None:
            mapping = cls._diatonic_layout(harp_type)

        if rel in mapping:
            hole_label, action = mapping[rel]
            label = cls.midi_to_note_name(midi_note, prefer_flats) if display_mode == "notes" else hole_label
            return {"label": label, "playable": True, "action": action}

        note_str = cls.midi_to_note_name(midi_note, prefer_flats)
        label = note_str if display_mode == "notes" else f"[{note_str}]"
        return {"label": label, "playable": False, "action": "out_of_range"}

    @classmethod
    def _diatonic_layout(cls, harp_type: str):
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

        return mapping
