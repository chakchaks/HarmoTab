"""MIDI key signatures shared by the score and tablature."""

FLAT_SONG_KEYS = {
    "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb",
    "Dm", "Gm", "Cm", "Fm", "Bbm", "Ebm", "Abm"
}

KEY_TO_PC_MODE = {
    "C": (0, False), "G": (7, False), "D": (2, False), "A": (9, False),
    "E": (4, False), "B": (11, False), "F#": (6, False), "C#": (1, False),
    "F": (5, False), "Bb": (10, False), "Eb": (3, False), "Ab": (8, False),
    "Db": (1, False), "Gb": (6, False), "Cb": (11, False),
    "Am": (9, True), "Em": (4, True), "Bm": (11, True), "F#m": (6, True),
    "C#m": (1, True), "G#m": (8, True), "D#m": (3, True), "A#m": (10, True),
    "Dm": (2, True), "Gm": (7, True), "Cm": (0, True), "Fm": (5, True),
    "Bbm": (10, True), "Ebm": (3, True), "Abm": (8, True)
}

# Prefer the key signature with fewer signs. With six signs either spelling
# is possible, so keep the source's sharp/flat orientation.
_MAJOR = ("C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
_MINOR = ("Cm", "C#m", "Dm", "D#m", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm")


def key_name(pc: int, minor: bool, prefer_flats: bool = False) -> str:
    name = (_MINOR if minor else _MAJOR)[pc % 12]
    if prefer_flats:
        return {"F#": "Gb", "D#m": "Ebm"}.get(name, name)
    return name


def transpose_key(key: str, semitones: int) -> str:
    if semitones % 12 == 0 or key not in KEY_TO_PC_MODE:
        return key
    pc, minor = KEY_TO_PC_MODE[key]
    return key_name(pc + semitones, minor, key in FLAT_SONG_KEYS)
