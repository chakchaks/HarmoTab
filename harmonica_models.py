import music_keys


# Semitones above the first blow, ordered by hole. See TUNINGS.md.
_RICHTER_BLOW = (0, 4, 7, 12, 16, 19, 24, 28, 31, 36)
_RICHTER_DRAW = (2, 7, 11, 14, 17, 21, 23, 26, 29, 33)
_PADDY_BLOW = (0, 4, 9, 12, 16, 19, 24, 28, 31, 36)
_COUNTRY_DRAW = (2, 7, 11, 14, 18, 21, 23, 26, 29, 33)
_MELODY_DRAW = (2, 7, 11, 14, 18, 21, 23, 26, 30, 33)
_MINOR_BLOW = (0, 3, 7, 12, 15, 19, 24, 27, 31, 36)
_NATURAL_DRAW = (2, 7, 10, 14, 17, 21, 22, 26, 29, 33)
_HARMONIC_DRAW = (2, 7, 11, 14, 17, 20, 23, 26, 29, 32)


def _diatonic(blow: tuple[int, ...], draw: tuple[int, ...]) -> dict[int, tuple[str, str]]:
    """Prefer open notes, then conventional bends, then overbends within the range."""
    layout = {}
    holes = list(enumerate(zip(blow, draw, strict=True), start=1))
    for hole, (outward, inward) in holes:
        # Lower hole wins a tie, e.g. -2 rather than +3 for Richter G4.
        layout.setdefault(outward, (f"+{hole}", "blow"))
        layout.setdefault(inward, (f"-{hole}", "draw"))

    for hole, (outward, inward) in holes:
        low, high = sorted((outward, inward))
        sign, action = ("-", "draw_bend") if inward > outward else ("+", "blow_bend")
        for pitch in range(low + 1, high):
            marks = "'" * (high - pitch)
            layout.setdefault(pitch, (f"{sign}{hole}{marks}", action))

    for hole, (outward, inward) in holes:
        pitch = max(outward, inward) + 1
        if pitch <= blow[-1]:
            sign, action = ("+", "blow_bend") if inward > outward else ("-", "draw_bend")
            layout.setdefault(pitch, (f"{sign}{hole}*", action))
    return layout


def _chromatic_solo(lowest: int) -> dict[int, tuple[str, str]]:
    # Prefer unslid F and the next group's first blow for repeated C notes.
    octave = (
        ("+", 1), ("+<", 1), ("-", 1), ("-<", 1),
        ("+", 2), ("-", 2), ("-<", 2),
        ("+", 3), ("+<", 3), ("-", 3), ("-<", 3), ("-", 4),
    )
    actions = {"+": "blow", "-": "draw", "+<": "blow_slide", "-<": "draw_slide"}
    layout = {}
    for pitch in range(lowest, 36):
        group, degree = divmod(pitch, 12)
        prefix, hole = octave[degree]
        number = f"•{hole}" if group < 0 else str(4 * group + hole)
        layout[pitch] = (prefix + number, actions[prefix])

    # The high D is played on the final draw with the slide in.
    for pitch, prefix in enumerate(("+", "+<", "-<"), start=36):
        layout[pitch] = (prefix + "12", actions[prefix])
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

    RICHTER_MAP = _diatonic(_RICHTER_BLOW, _RICHTER_DRAW)
    _LAYOUTS = {
        "Richter Diatonic (10 holes)": RICHTER_MAP,
        "Paddy Richter (10 holes)": _diatonic(_PADDY_BLOW, _RICHTER_DRAW),
        "Country Tuned (10 holes)": _diatonic(_RICHTER_BLOW, _COUNTRY_DRAW),
        "Melody Maker (10 holes)": _diatonic(_PADDY_BLOW, _MELODY_DRAW),
        "Natural Minor (10 holes)": _diatonic(_MINOR_BLOW, _NATURAL_DRAW),
        "Harmonic Minor (10 holes)": _diatonic(_MINOR_BLOW, _HARMONIC_DRAW),
        "Chromatic (12 holes, Solo)": _chromatic_solo(0),
        "Chromatic (14 holes, Solo)": _chromatic_solo(-5),
        "Chromatic (16 holes, Solo)": _chromatic_solo(-12),
        "Tremolo (24 holes, Solo)": _tremolo_solo(),
    }

    HARP_TYPES = list(_LAYOUTS)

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
        key_shift = cls.KEY_SHIFTS.get(harp_key)
        layout = cls._LAYOUTS.get(harp_type)
        if layout is not None and key_shift is not None:
            fingering = layout.get(midi_note - 60 - key_shift)
            if fingering is not None:
                hole_label, action = fingering
                label = cls.midi_to_note_name(midi_note, prefer_flats) if display_mode == "notes" else hole_label
                return {"label": label, "playable": True, "action": action}

        note_str = cls.midi_to_note_name(midi_note, prefer_flats)
        label = note_str if display_mode == "notes" else f"[{note_str}]"
        return {"label": label, "playable": False, "action": "out_of_range"}
