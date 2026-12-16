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
