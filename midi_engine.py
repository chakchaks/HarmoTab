import logging
import os
import sys
import time
import threading
import bisect
from collections.abc import Iterable
from dataclasses import dataclass
from operator import itemgetter
from typing import Literal

import mido

if sys.platform == "win32":
    base_dir = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    for sub in ("", "assets", os.path.join("assets", "fluidsynth_bin")):
        dll_dir = os.path.join(base_dir, sub) if sub else base_dir
        if os.path.isdir(dll_dir):
            try:
                os.add_dll_directory(dll_dir)
            except Exception:
                pass
            os.environ["PATH"] = dll_dir + os.pathsep + os.environ.get("PATH", "")


GM_INSTRUMENTS = [
    "0: Acoustic Grand Piano", "1: Bright Acoustic Piano", "2: Electric Grand Piano",
    "3: Honky-tonk Piano", "4: Electric Piano 1", "5: Electric Piano 2",
    "6: Harpsichord", "7: Clavi", "8: Celesta", "9: Glockenspiel",
    "10: Music Box", "11: Vibraphone", "12: Marimba", "13: Xylophone",
    "14: Tubular Bells", "15: Dulcimer", "16: Drawbar Organ", "17: Percussive Organ",
    "18: Rock Organ", "19: Church Organ", "20: Reed Organ", "21: Accordion",
    "22: Harmonica", "23: Tango Accordion", "24: Acoustic Guitar (nylon)",
    "25: Acoustic Guitar (steel)", "26: Electric Guitar (jazz)", "27: Electric Guitar (clean)",
    "28: Electric Guitar (muted)", "29: Overdriven Guitar", "30: Distortion Guitar",
    "31: Guitar Harmonics", "32: Acoustic Bass", "33: Electric Bass (finger)",
    "34: Electric Bass (pick)", "35: Fretless Bass", "36: Slap Bass 1",
    "37: Slap Bass 2", "38: Synth Bass 1", "39: Synth Bass 2",
    "40: Violin", "41: Viola", "42: Cello", "43: Contrabass",
    "44: Tremolo Strings", "45: Pizzicato Strings", "46: Orchestral Harp",
    "47: Timpani", "48: String Ensemble 1", "49: String Ensemble 2",
    "50: SynthStrings 1", "51: SynthStrings 2", "52: Choir Aahs",
    "53: Voice Oohs", "54: Synth Voice", "55: Orchestra Hit",
    "56: Trumpet", "57: Trombone", "58: Tuba", "59: Muted Trumpet",
    "60: French Horn", "61: Brass Section", "62: SynthBrass 1", "63: SynthBrass 2",
    "64: Soprano Sax", "65: Alto Sax", "66: Tenor Sax", "67: Baritone Sax",
    "68: Oboe", "69: English Horn", "70: Bassoon", "71: Clarinet",
    "72: Piccolo", "73: Flute", "74: Recorder", "75: Pan Flute",
    "76: Blown Bottle", "77: Shakuhachi", "78: Whistle", "79: Ocarina",
    "80: Lead 1 (square)", "81: Lead 2 (sawtooth)", "82: Lead 3 (calliope)",
    "83: Lead 4 (chiff)", "84: Lead 5 (charang)", "85: Lead 6 (voice)",
    "86: Lead 7 (fifths)", "87: Lead 8 (bass + lead)", "88: Pad 1 (new age)",
    "89: Pad 2 (warm)", "90: Pad 3 (polysynth)", "91: Pad 4 (choir)",
    "92: Pad 5 (bowed)", "93: Pad 6 (metallic)", "94: Pad 7 (halo)",
    "95: Pad 8 (sweep)", "96: FX 1 (rain)", "97: FX 2 (soundtrack)",
    "98: FX 3 (crystal)", "99: FX 4 (atmosphere)", "100: FX 5 (brightness)",
    "101: FX 6 (goblins)", "102: FX 7 (echoes)", "103: FX 8 (sci-fi)",
    "104: Sitar", "105: Banjo", "106: Shamisen", "107: Koto",
    "108: Kalimba", "109: Bag pipe", "110: Fiddle", "111: Shanai",
    "112: Tinkle Bell", "113: Agogo", "114: Steel Drums", "115: Woodblock",
    "116: Taiko Drum", "117: Melodic Tom", "118: Synth Drum", "119: Reverse Cymbal",
    "120: Guitar Fret Noise", "121: Breath Noise", "122: Seashore",
    "123: Bird Tweet", "124: Telephone Ring", "125: Helicopter",
    "126: Applause", "127: Gunshot"
]


class _WinMMOutput:
    """Нативний вивід MIDI через winmm.dll для Windows (підтримує MIDI Mapper, Microsoft GS Wavetable Synth, loopMIDI)."""
    def __init__(self, dev_id: int, name: str):
        import ctypes
        self._winmm = ctypes.windll.winmm
        self.name = name
        self._handle = ctypes.c_void_p()
        res = self._winmm.midiOutOpen(ctypes.byref(self._handle), ctypes.c_uint(dev_id), 0, 0, 0)
        if res != 0:
            raise RuntimeError(f"midiOutOpen failed with code {res}")

    def send(self, msg):
        if not self._handle:
            return
        raw = msg.bytes()
        if not raw:
            return
        dword = raw[0]
        if len(raw) > 1:
            dword |= (raw[1] << 8)
        if len(raw) > 2:
            dword |= (raw[2] << 16)
        status = self._winmm.midiOutShortMsg(self._handle, dword)
        if status:
            raise OSError(f"midiOutShortMsg failed with code {status}")

    def close(self):
        if self._handle:
            try:
                self._winmm.midiOutReset(self._handle)
                self._winmm.midiOutClose(self._handle)
            except Exception:
                pass
            self._handle = None


def _enum_winmm_outputs() -> list[tuple[int, str]]:
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    class MIDIOUTCAPSW(ctypes.Structure):
        _fields_ = [
            ("wMid", wintypes.WORD),
            ("wPid", wintypes.WORD),
            ("vDriverVersion", wintypes.UINT),
            ("szPname", wintypes.WCHAR * 32),
            ("wTechnology", wintypes.WORD),
            ("wVoices", wintypes.WORD),
            ("wNotes", wintypes.WORD),
            ("wChannelMask", wintypes.WORD),
            ("dwSupport", wintypes.DWORD),
        ]

    winmm = ctypes.windll.winmm
    devices: list[tuple[int, str]] = []
    caps = MIDIOUTCAPSW()
    if winmm.midiOutGetDevCapsW(ctypes.c_uint(0xFFFFFFFF), ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
        name = caps.szPname.strip() or "MIDI Mapper"
        devices.append((-1, name))

    count = winmm.midiOutGetNumDevs()
    for dev_id in range(count):
        caps = MIDIOUTCAPSW()
        if winmm.midiOutGetDevCapsW(ctypes.c_uint(dev_id), ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            name = caps.szPname.strip() or f"Windows MIDI Out {dev_id}"
            devices.append((dev_id, name))
    return devices


class PitchBendPoint:
    def __init__(self, offset_ms: float, semitones: float, raw_pitch: int):
        self.offset_ms = offset_ms
        self.semitones = semitones
        self.raw_pitch = raw_pitch


@dataclass(frozen=True, slots=True)
class ChannelEvent:
    ms: float
    channel: int
    kind: Literal["program", "volume"]
    value: int


class NoteEvent:
    def __init__(self, track_idx: int, channel: int, note: int, velocity: int, start_ms: float, duration_ms: float):
        self.track_idx = track_idx
        self.channel = channel
        self.note = note
        self.original_note = note
        self.controls_before = 0
        self.velocity = velocity
        self.start_ms = start_ms
        self.duration_ms = duration_ms
        self.prefer_flat: bool | None = None
        self.bend_points: list[PitchBendPoint] = []


class MeasureEvent:
    def __init__(self, bar_number: int, ms: float, numerator: int, denominator: int, is_signature_change: bool = False):
        self.bar_number = bar_number
        self.ms = ms
        self.numerator = numerator
        self.denominator = denominator
        self.is_signature_change = is_signature_change


class LyricEvent:
    def __init__(self, ms: float, text: str, is_new_line: bool = False):
        self.ms = ms
        self.text = text
        self.is_new_line = is_new_line


@dataclass(frozen=True)
class TransposeState:
    pitches: bytes
    song_key: str
    key_pc: int
    prefer_flats: bool | None
    key_changes: tuple[tuple[float, str], ...]


class MidiProject:
    DEFAULT_PALETTE = [
        "#2ECC71", "#3498DB", "#E67E22", "#9B59B6", "#1ABC9C",
        "#F1C40F", "#E74C3C", "#E84393", "#00CEC9", "#FF7675",
        "#A29BFE", "#55EFC4", "#FAB1A0", "#74B9FF"
    ]

    MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
    MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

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

    PC_NAMES_SHARP = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

    def __init__(self):
        self.notes: list[NoteEvent] = []
        self.measures: list[MeasureEvent] = []
        self.lyrics: list[LyricEvent] = []
        self.tracks_info: dict[int, str] = {}
        self.track_channels: dict[int, int] = {}
        # track_channels is the representative channel for the settings dialog.
        self.track_routes: dict[int, tuple[int, ...]] = {}
        # Playback uses the channel wheel, including motion below the visual threshold.
        self.channel_bends: dict[int, list[tuple[float, int]]] = {}
        self.channel_events: list[ChannelEvent] = []
        self._control_history: dict[tuple[int, str], list[tuple[int, int]]] = {}
        self.channel_programs: dict[int, int] = {}
        self.channel_volumes: dict[int, int] = {}
        self.manual_programs: set[int] = set()
        self.manual_volumes: set[int] = set()
        self._default_volumes: dict[int, int] = {}
        self.track_opacities: dict[int, float] = {}
        self.track_colors: dict[int, object] = {}
        self.visible_tracks: set[int] = set()
        self.audible_tracks: set[int] = set()
        self.bpm = 120.0
        self.time_sig = (4, 4)
        self.song_key = "—"
        self.song_key_is_estimated = False
        self.key_changes: list[tuple[float, str]] = []
        self.prefer_flats_by_notes: bool | None = None
        self._key_pc = 0
        self._key_is_minor = False
        self._orig_song_key = "—"
        self._orig_key_pc = 0
        self._orig_key_is_minor = False
        self.total_duration_ms = 0.0
        self.transpose_history: list[TransposeState] = []
        self._orig_key_changes = []

    @staticmethod
    def _detect_and_decode_lyrics(raw_items: list[tuple[float, str, bool]]) -> list[LyricEvent]:
        """Автоматично визначає кодування тексту караоке (UTF-8, Windows-1251, KOI8-R, CP866) по всьому файлу."""
        if not raw_items:
            return []

        raw_bytes_list: list[bytes] = []
        has_native_unicode = False
        for _, txt, _ in raw_items:
            if any(ord(ch) > 255 for ch in txt):
                has_native_unicode = True
            try:
                raw_bytes_list.append(txt.encode("latin-1"))
            except UnicodeEncodeError:
                has_native_unicode = True

        if has_native_unicode:
            return [LyricEvent(ms, txt, is_nl) for ms, txt, is_nl in raw_items]

        joined = b" ".join(raw_bytes_list)
        if not any(b >= 0x80 for b in joined):
            return [LyricEvent(ms, txt, is_nl) for ms, txt, is_nl in raw_items]

        try:
            joined.decode("utf-8")
            return [LyricEvent(ms, b.decode("utf-8", errors="replace"), is_nl)
                    for (ms, _, is_nl), b in zip(raw_items, raw_bytes_list)]
        except UnicodeDecodeError:
            pass

        common_lower = set("оеаинтсрвлкмдпуяыьгзбчйхжшюцщэфїієґ")
        candidates = ("cp1251", "koi8-r", "cp866")
        best_enc = "cp1251"
        best_score = -1e9

        for enc in candidates:
            decoded_all = joined.decode(enc, errors="replace")
            score = 0.0
            for ch in decoded_all:
                if ch in common_lower:
                    score += 3.0
                elif "А" <= ch <= "Я" or ch in "ІЇЄҐЁ":
                    score += 1.5
                elif "а" <= ch <= "я" or ch in "іїєґё":
                    score += 2.0
                elif ch in " 	.,!?-–—'’\"():;":
                    score += 0.2
                elif ord(ch) >= 128:
                    score -= 4.0
            if score > best_score:
                best_score = score
                best_enc = enc

        return [
            LyricEvent(ms, b.decode(best_enc, errors="replace"), is_nl)
            for (ms, _, is_nl), b in zip(raw_items, raw_bytes_list)
        ]

    def _estimate_key_from_notes(self) -> tuple[str, int, bool]:
        weights = [0.0] * 12
        for ev in self.notes:
            if ev.channel == 9:
                continue
            weights[ev.note % 12] += max(20.0, ev.duration_ms)

        if sum(weights) <= 0.0:
            return "C", 0, False

        best_score = -1e18
        best_pc = 0
        best_minor = False

        for pc in range(12):
            maj_score = sum(weights[(pc + i) % 12] * self.MAJOR_PROFILE[i] for i in range(12))
            if maj_score > best_score:
                best_score = maj_score
                best_pc = pc
                best_minor = False

            min_score = sum(weights[(pc + i) % 12] * self.MINOR_PROFILE[i] for i in range(12))
            if min_score > best_score:
                best_score = min_score
                best_pc = pc
                best_minor = True

        root = self.PC_NAMES_SHARP[best_pc]
        label = f"{root}m" if best_minor else root
        return label, best_pc, best_minor

    def _get_active_key_at_ms(self, ms: float) -> str:
        if not self.key_changes:
            return self.song_key
        active = self.song_key
        for k_ms, k_name in self.key_changes:
            if k_ms <= ms + 5.0:
                active = k_name
            else:
                break
        return active

    def _assign_contextual_accidentals(self):
        """Призначає стандартну індивідуальну альтерацію (бемоль або дієз) для кожної хроматичної ноти."""
        if not self.notes:
            return
        default_flat_by_pc = {1: False, 3: True, 6: False, 8: True, 10: True}
        for ev in self.notes:
            if ev.channel == 9:
                ev.prefer_flat = None
                continue
            pc = ev.note % 12
            ev.prefer_flat = default_flat_by_pc.get(pc, None)

    def _compute_staff_spelling_and_key(self, raw_file_key: str | None):
        """Визначає реальну тональність і оптимальну альтерацію (бемолі чи дієзи) за нотами твору."""
        if not self.notes:
            self.prefer_flats_by_notes = None
            return

        est_label, est_pc, est_minor = self._estimate_key_from_notes()

        weights = [0.0] * 12
        for ev in self.notes:
            if ev.channel == 9:
                continue
            weights[ev.note % 12] += max(20.0, ev.duration_ms)

        sharp_pairs = ((0, 1), (2, 3), (5, 6), (7, 8), (9, 10))
        flat_pairs = ((1, 2), (3, 4), (6, 7), (8, 9), (10, 11))

        sharp_collisions = sum(min(weights[a], weights[b]) for a, b in sharp_pairs)
        flat_collisions = sum(min(weights[a], weights[b]) for a, b in flat_pairs)

        black_weight = weights[1] + weights[3] + weights[6] + weights[8] + weights[10]
        total_weight = max(1.0, sum(weights))
        black_ratio = black_weight / total_weight

        if raw_file_key and raw_file_key in self.KEY_TO_PC_MODE:
            if raw_file_key == "C" and est_label != "C" and black_ratio > 0.14:
                self.song_key = est_label
                self._key_pc = est_pc
                self._key_is_minor = est_minor
                self.song_key_is_estimated = True
            else:
                self.song_key = raw_file_key
                self._key_pc, self._key_is_minor = self.KEY_TO_PC_MODE[raw_file_key]
                self.song_key_is_estimated = False
        else:
            self.song_key = est_label
            self._key_pc = est_pc
            self._key_is_minor = est_minor
            self.song_key_is_estimated = True

        flat_keys = {
            "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb",
            "Dm", "Gm", "Cm", "Fm", "Bbm", "Ebm", "Abm"
        }
        key_prefers_flats = self.song_key in flat_keys

        if abs(sharp_collisions - flat_collisions) > total_weight * 0.03:
            self.prefer_flats_by_notes = (sharp_collisions > flat_collisions)
        else:
            self.prefer_flats_by_notes = key_prefers_flats

        self._assign_contextual_accidentals()

    def _shift_song_key(self, semitones: int):
        if self.song_key == "—":
            return
        self._key_pc = (self._key_pc + semitones) % 12
        root = self.PC_NAMES_SHARP[self._key_pc]
        self.song_key = f"{root}m" if self._key_is_minor else root
        if self.key_changes:
            shifted_changes = []
            for k_ms, k_name in self.key_changes:
                if k_name in self.KEY_TO_PC_MODE:
                    k_pc, k_min = self.KEY_TO_PC_MODE[k_name]
                    nk_pc = (k_pc + semitones) % 12
                    nk_root = self.PC_NAMES_SHARP[nk_pc]
                    shifted_changes.append((k_ms, f"{nk_root}m" if k_min else nk_root))
                else:
                    shifted_changes.append((k_ms, k_name))
            self.key_changes = shifted_changes
        flat_keys = {
            "F", "Bb", "Eb", "Ab", "Db", "Gb", "Cb",
            "Dm", "Gm", "Cm", "Fm", "Bbm", "Ebm", "Abm"
        }
        self.prefer_flats_by_notes = self.song_key in flat_keys

    @classmethod
    def from_file(cls, filepath: str):
        candidate = cls()
        try:
            mid = mido.MidiFile(filepath)
        except mido.KeySignatureError as exc:
            raise ValueError(str(exc)) from exc
        candidate._parse_midi(mid)
        return candidate

    def replace_with(self, candidate: "MidiProject"):
        # The player and all widgets share this object's identity.
        self.__dict__.update(vars(candidate))

    def load_file(self, filepath: str):
        self.replace_with(self.from_file(filepath))

    def _append_control(self, event: ChannelEvent):
        history = self._control_history.setdefault((event.channel, event.kind), [])
        history.append((len(self.channel_events), event.value))
        self.channel_events.append(event)

    def control_position(self, ms: float) -> int:
        """Commands in effect just before the first attack at the seek target."""
        note_idx = bisect.bisect_left(self.notes, ms, key=lambda n: n.start_ms)
        if note_idx < len(self.notes) and self.notes[note_idx].start_ms == ms:
            return self.notes[note_idx].controls_before
        return bisect.bisect_right(self.channel_events, ms, key=lambda e: e.ms)

    def file_settings(self, channel: int, count: int) -> tuple[int, int]:
        """File state after exactly count commands, including partial ticks."""
        def latest(kind: str, default: int) -> int:
            history = self._control_history.get((channel, kind), ())
            pos = bisect.bisect_left(history, (count,))
            return history[pos - 1][1] if pos else default

        return latest("program", 0), latest("volume", self._default_volumes[channel])

    def _parse_midi(self, mid: mido.MidiFile):
        from PyQt6.QtGui import QColor

        tpb = mid.ticks_per_beat
        if mid.type not in (0, 1) or tpb <= 0:
            raise ValueError("Expected MIDI type 0 or 1 with positive ticks per beat")

        if not mid.tracks or (mid.type == 0 and len(mid.tracks) != 1):
            raise ValueError("Invalid MIDI track count")

        raw_note_tracks = set()
        raw_note_channels = set()
        for t_i, tr in enumerate(mid.tracks):
            for msg in tr:
                if msg.type == "note_on" and msg.velocity > 0:
                    raw_note_tracks.add(t_i)
                    raw_note_channels.add(msg.channel)

        split_by_channel = (len(raw_note_tracks) == 1 and len(raw_note_channels) > 1)

        abs_events = []
        track_names: dict[int, str] = {}
        routes: dict[int, list[int]] = {}
        first_attack: dict[tuple[int, int], int] = {}
        channel_velocities: dict[int, list[int]] = {}
        raw_file_key: str | None = None

        for raw_t_idx, track in enumerate(mid.tracks):
            abs_tick = 0
            for msg in track:
                abs_tick += msg.time
                if msg.type == "key_signature":
                    ks_val = getattr(msg, "key", None)
                    if ks_val and raw_file_key is None:
                        raw_file_key = ks_val
                elif msg.type == "track_name" and msg.name.strip() and not split_by_channel:
                    t_raw = msg.name.strip()
                    if all(ord(c) <= 255 for c in t_raw) and any(ord(c) >= 128 for c in t_raw):
                        try:
                            t_raw = t_raw.encode("latin-1").decode("utf-8")
                        except UnicodeDecodeError:
                            t_raw = t_raw.encode("latin-1").decode("cp1251", errors="replace")
                    track_names[raw_t_idx] = t_raw
                abs_events.append((abs_tick, raw_t_idx, msg))

        abs_events.sort(key=lambda x: x[0])

        current_tempo = 500000
        last_tick = 0
        current_ms = 0.0
        first_bpm_set = False

        channel_pitch_raw: dict[int, int] = {ch: 0 for ch in range(16)}
        channel_bend_range: dict[int, float] = {ch: 2.0 for ch in range(16)}
        rpn_msb: dict[int, int] = {ch: 127 for ch in range(16)}
        rpn_lsb: dict[int, int] = {ch: 127 for ch in range(16)}
        data_msb: dict[int, int] = {ch: 2 for ch in range(16)}
        data_lsb: dict[int, int] = {ch: 0 for ch in range(16)}

        active_notes: dict[tuple[int, int, int], list[NoteEvent]] = {}
        raw_lyric_items: list[tuple[float, str, bool]] = []

        tempo_points = [(0, 500000)]
        sig_points = [(0, 4, 4)]

        track_end_ms = [0.0] * len(mid.tracks)
        for tick, source, msg in abs_events:
            delta_ticks = tick - last_tick
            if delta_ticks > 0:
                current_ms += mido.tick2second(delta_ticks, tpb, current_tempo) * 1000.0
                last_tick = tick
            track_end_ms[source] = current_ms

            if msg.type == "program_change":
                self._append_control(ChannelEvent(current_ms, msg.channel, "program", msg.program))
            elif msg.type == "set_tempo":
                if msg.tempo <= 0:
                    raise ValueError("Invalid MIDI tempo")
                current_tempo = msg.tempo
                tempo_points.append((tick, current_tempo))
                if not first_bpm_set:
                    self.bpm = round(mido.tempo2bpm(current_tempo), 1)
                    first_bpm_set = True
            elif msg.type == "time_signature":
                sig_points.append((tick, msg.numerator, msg.denominator))
                if tick == 0 or len(sig_points) == 2:
                    self.time_sig = (msg.numerator, msg.denominator)
            elif msg.type == "key_signature":
                ks_val = getattr(msg, "key", None)
                if ks_val and ks_val in self.KEY_TO_PC_MODE:
                    self.key_changes.append((current_ms, ks_val))
            elif msg.type == "control_change":
                ch = msg.channel
                if msg.control == 7:
                    self._append_control(ChannelEvent(current_ms, ch, "volume", msg.value))
                elif msg.control == 101:
                    rpn_msb[ch] = msg.value
                elif msg.control == 100:
                    rpn_lsb[ch] = msg.value
                elif msg.control == 6 and rpn_msb[ch] == 0 and rpn_lsb[ch] == 0:
                    data_msb[ch] = msg.value
                    channel_bend_range[ch] = float(data_msb[ch]) + float(data_lsb[ch]) / 100.0
                elif msg.control == 38 and rpn_msb[ch] == 0 and rpn_lsb[ch] == 0:
                    data_lsb[ch] = msg.value
                    channel_bend_range[ch] = float(data_msb[ch]) + float(data_lsb[ch]) / 100.0
            elif msg.type == "pitchwheel":
                ch = msg.channel
                raw_val = max(-8192, min(8191, int(msg.pitch)))
                channel_pitch_raw[ch] = raw_val
                self.channel_bends.setdefault(ch, []).append((current_ms, raw_val))
                semi = (raw_val / 8192.0) * channel_bend_range.get(ch, 2.0)
                for (_, a_ch, _), note_stack in active_notes.items():
                    if a_ch == ch:
                        for ev in note_stack:
                            ev.bend_points.append(PitchBendPoint(current_ms - ev.start_ms, semi, raw_val))
            elif msg.type in ("lyrics", "text"):
                txt = getattr(msg, "text", "")
                if txt and not txt.startswith("@"):
                    is_nl = txt.startswith("\n") or txt.startswith("\r") or txt.startswith("/") or txt.startswith("\\")
                    clean = txt.lstrip("\r\n/\\")
                    if clean:
                        raw_lyric_items.append((current_ms, clean, is_nl))
            elif msg.type == "note_on" and msg.velocity > 0:
                key = (source, msg.channel, msg.note)
                t_idx = msg.channel if split_by_channel else source
                channels = routes.setdefault(t_idx, [])
                if msg.channel not in channels:
                    channels.append(msg.channel)
                    first_attack[t_idx, msg.channel] = len(self.channel_events)
                channel_velocities.setdefault(msg.channel, []).append(msg.velocity)
                init_raw = channel_pitch_raw.get(msg.channel, 0)
                init_semi = (init_raw / 8192.0) * channel_bend_range.get(msg.channel, 2.0)
                ev = NoteEvent(t_idx, msg.channel, msg.note, msg.velocity, current_ms, 0.0)
                ev.controls_before = len(self.channel_events)
                if init_raw:
                    ev.bend_points.append(PitchBendPoint(0.0, init_semi, init_raw))
                active_notes.setdefault(key, []).append(ev)
                self.notes.append(ev)
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                key = (source, msg.channel, msg.note)
                if key in active_notes:
                    ev = active_notes[key].pop(0)
                    ev.duration_ms = max(35.0, current_ms - ev.start_ms)
                    if not active_notes[key]:
                        del active_notes[key]

        # A missing release belongs to the source track, even for split UI rows.
        for (source, _, _), pending in active_notes.items():
            for ev in pending:
                remaining = track_end_ms[source] - ev.start_ms
                ev.duration_ms = max(35.0, remaining)
                ev.bend_points = [bp for bp in ev.bend_points if bp.offset_ms <= remaining]

        for ev in self.notes:
            if not any(abs(bp.semitones) >= 0.15 for bp in ev.bend_points):
                ev.bend_points.clear()
        self.lyrics = self._detect_and_decode_lyrics(raw_lyric_items)
        # Only sort chord members by pitch within the same controller boundary.
        self.notes.sort(key=lambda n: (n.start_ms, n.controls_before, n.note))
        last_release = max((n.start_ms + n.duration_ms for n in self.notes), default=0.0)
        self.total_duration_ms = max(current_ms, last_release)

        self._compute_staff_spelling_and_key(raw_file_key)

        self._orig_key_changes = self.key_changes.copy()
        self._orig_song_key = self.song_key
        self._orig_key_pc = self._key_pc
        self._orig_key_is_minor = self._key_is_minor

        opening = self.control_position(0)
        for ch, velocities in channel_velocities.items():
            # Retain D1's velocity estimate only for channels without any CC7.
            self._default_volumes[ch] = (100 if (ch, "volume") in self._control_history
                                         else round(sum(velocities) / len(velocities)))
            self.channel_programs[ch], self.channel_volumes[ch] = self.file_settings(ch, opening)

        for idx, t_idx in enumerate(sorted(routes)):
            channels = tuple(routes[t_idx])
            self.track_routes[t_idx] = channels
            ch = next((c for c in channels if c != 9), 9)
            # Other tracks can already have sounded at tick zero.
            prog, _ = self.file_settings(ch, first_attack[t_idx, ch])
            default_name = "Drums (Ch 10)" if ch == 9 else GM_INSTRUMENTS[prog].split(": ", 1)[-1]
            if split_by_channel:
                default_name = f"Ch {ch + 1}: {default_name}"
            self.tracks_info[t_idx] = track_names.get(t_idx, default_name)
            self.track_channels[t_idx] = ch
            self.track_opacities[t_idx] = 1.0

            color_hex = self.DEFAULT_PALETTE[idx % len(self.DEFAULT_PALETTE)]
            self.track_colors[t_idx] = QColor(color_hex)
            self.visible_tracks.add(t_idx)
            self.audible_tracks.add(t_idx)

        max_tick = max(last_tick + tpb * 8, tpb * 16)
        self._build_measures(tpb, max_tick, tempo_points, sig_points)

    def _build_measures(self, tpb: int, max_tick: int, tempo_points, sig_points):
        def tick_to_ms(target_tick: int) -> float:
            ms = 0.0
            prev_t = 0
            cur_tempo = 500000
            for tp_tick, tp_val in tempo_points:
                if tp_tick >= target_tick:
                    break
                ms += mido.tick2second(tp_tick - prev_t, tpb, cur_tempo) * 1000.0
                prev_t = tp_tick
                cur_tempo = tp_val
            ms += mido.tick2second(target_tick - prev_t, tpb, cur_tempo) * 1000.0
            return ms

        sig_idx = 0
        cur_num, cur_den = sig_points[0][1], sig_points[0][2]
        cur_tick = 0
        bar_num = 1

        while cur_tick <= max_tick:
            is_change = False
            while sig_idx + 1 < len(sig_points) and sig_points[sig_idx + 1][0] <= cur_tick:
                sig_idx += 1
                cur_num, cur_den = sig_points[sig_idx][1], sig_points[sig_idx][2]
                is_change = True

            bar_ms = tick_to_ms(cur_tick)
            self.measures.append(MeasureEvent(bar_num, bar_ms, cur_num, cur_den, is_change or bar_num == 1))
            if bar_ms > self.total_duration_ms + 4000.0 and bar_num > 4:
                break

            ticks_per_bar = int(round(tpb * cur_num * (4.0 / cur_den)))
            cur_tick += max(1, ticks_per_bar)
            bar_num += 1

    def transpose_tracks(self, semitones: int, target_tracks: set[int] | None = None, record_history: bool = True):
        if semitones == 0:
            return
        if record_history:
            # One byte per pitch. Clamping cannot be reversed by subtraction.
            self.transpose_history.append(TransposeState(
                bytes(ev.note for ev in self.notes), self.song_key, self._key_pc,
                self.prefer_flats_by_notes, tuple(self.key_changes),
            ))
        affected = set(target_tracks) if target_tracks is not None else None
        for ev in self.notes:
            if ev.channel == 9:
                continue
            if affected is None or ev.track_idx in affected:
                ev.note = max(21, min(108, ev.note + semitones))
        if affected is None:
            self._shift_song_key(semitones)
        self._assign_contextual_accidentals()

    def undo_transpose(self) -> bool:
        if not self.transpose_history:
            return False
        state = self.transpose_history.pop()
        for ev, pitch in zip(self.notes, state.pitches, strict=True):
            ev.note = pitch
        self.song_key = state.song_key
        self._key_pc = state.key_pc
        self.prefer_flats_by_notes = state.prefer_flats
        self.key_changes = list(state.key_changes)
        self._assign_contextual_accidentals()
        return True

    def reset_transpose(self):
        for ev in self.notes:
            ev.note = ev.original_note
        self.key_changes = self._orig_key_changes.copy()
        self.song_key = self._orig_song_key
        self._key_pc = self._orig_key_pc
        self._key_is_minor = self._orig_key_is_minor
        self._compute_staff_spelling_and_key(None if self.song_key_is_estimated else self._orig_song_key)
        self.transpose_history.clear()


@dataclass
class _Voice:
    """One physical MIDI key can have several logical owners."""
    last_start_ms: float
    owners: dict[int, NoteEvent]


class ReliableAudioEngine:
    """Кросплатформенний MIDI-рушій відтворення (Linux / Windows / macOS) з підтримкою Pitch Bend."""

    def __init__(self, project: MidiProject):
        self.project = project
        self.speed = 1.0
        self.metronome_enabled = False
        self.override_program: int | None = None

        self._playing = False
        self._base_ms = 0.0
        self._start_perf = 0.0
        self._lock = threading.RLock()
        self._wake_event = threading.Event()
        self._stop_flag = False
        self._outport = None
        self._fs = None
        self._fs_available = False
        self._sf_path: str | None = None
        self.output_id = "auto"
        self.output_label = "Auto"
        self._note_starts: list[float] = []
        self._next_note: int | None = None
        self._next_control = project.control_position(0)
        self._seek_ms = 0.0
        self._last_beat_idx = -1
        self._paused_notes: list[NoteEvent] = []
        self._click_timer: threading.Timer | None = None
        self._notes_ref = None
        self._notes_len = -1

        self._voices: dict[tuple[int, int], _Voice] = {}
        self._channel_pitch: dict[int, int] = {}
        self._init_backend()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _find_soundfont(self) -> str | None:
        base_dirs = []
        if getattr(sys, "frozen", False):
            if hasattr(sys, "_MEIPASS"):
                base_dirs.append(sys._MEIPASS)
            base_dirs.append(os.path.dirname(sys.executable))
        base_dirs.append(os.path.dirname(os.path.abspath(__file__)))

        for bdir in base_dirs:
            for sub in ("", "assets", "soundfonts"):
                folder = os.path.join(bdir, sub) if sub else bdir
                if os.path.isdir(folder):
                    for fname in sorted(os.listdir(folder)):
                        if fname.lower().endswith(".sf2"):
                            return os.path.join(folder, fname)

        sf_candidates = [
            "/usr/share/sounds/sf2/FluidR3_GM.sf2",
            "/usr/share/sounds/sf2/default-GM.sf2",
            "/usr/share/soundfonts/FluidR3_GM.sf2",
            "/usr/share/soundfonts/default.sf2",
            "/opt/homebrew/share/sound-font/FluidR3_GM.sf2",
            "/usr/local/share/sound-font/FluidR3_GM.sf2",
            os.path.expanduser("~/soundfonts/FluidR3_GM.sf2"),
            r"C:\soundfonts\FluidR3_GM.sf2",
        ]
        return next((p for p in sf_candidates if os.path.exists(p)), None)

    def _start_fluidsynth(self) -> bool:
        try:
            import fluidsynth
        except (ImportError, OSError):
            return False
        sf_path = self._find_soundfont()
        if not sf_path:
            return False

        if sys.platform.startswith("win"):
            drivers = ("wasapi", "dsound", "winmm")
        elif sys.platform == "darwin":
            drivers = ("coreaudio", "portaudio")
        else:
            drivers = ("pulseaudio", "pipewire", "alsa", "jack")

        for driver in drivers:
            fs = None
            try:
                fs = fluidsynth.Synth()
                fs.setting("audio.period-size", 256)
                fs.setting("audio.periods", 2)
                fs.start(driver=driver)
                # pyFluidSynth may return FLUID_OK even when the driver is null.
                if not fs.audio_driver:
                    continue
                sfid = fs.sfload(sf_path)
                if sfid < 0:
                    return False
                for ch in range(16):
                    fs.program_select(ch, sfid, 128 if ch == 9 else 0, 0)
                self._fs = fs
                self._sf_path = sf_path
                self._fs_available = True
                return True
            except Exception:
                continue
            finally:
                if fs is not None and self._fs is not fs:
                    fs.delete()
        return False

    def _close_outputs(self):
        self._all_notes_off()
        if self._fs:
            try:
                self._fs.delete()
            except Exception:
                pass
            self._fs = None
        self._close_port()

    def _close_port(self):
        port, self._outport = self._outport, None
        if port is not None:
            try:
                port.close()
            except Exception as exc:
                logging.warning("Failed to close MIDI output: %s", exc)

    def _send_port(self, message: mido.Message):
        if self._outport is None:
            return
        try:
            self._outport.send(message)
        except Exception as exc:
            # WinMM, Mido and RtMidi use different exceptions on disconnect.
            logging.warning("MIDI output disconnected: %s", exc)
            self._close_port()
            self.output_id = "none"
            self.output_label = "(No MIDI Output)"

    def _restore_channel_locked(self, ch: int):
        p = self.project
        program, volume = p.file_settings(ch, self._next_control)
        if ch not in p.manual_programs:
            p.channel_programs[ch] = program
        if ch not in p.manual_volumes:
            p.channel_volumes[ch] = volume

    def _consume_controls_locked(self, ms: float, limit: int):
        p = self.project
        while self._next_control < limit:
            event = p.channel_events[self._next_control]
            if event.ms > ms:
                break
            self._next_control += 1
            ch = event.channel
            if ch not in p.channel_programs:
                continue
            if event.kind == "program" and ch not in p.manual_programs:
                p.channel_programs[ch] = event.value
                if self.override_program is None:
                    self._send_program(ch, event.value)
            elif event.kind == "volume" and ch not in p.manual_volumes:
                p.channel_volumes[ch] = event.value
                self._send_cc_volume(ch, event.value)

    def _apply_channel_locked(self, ch: int):
        program = self.override_program
        if program is None:
            program = self.project.channel_programs[ch]
        self._send_program(ch, program)
        self._send_cc_volume(ch, self.project.channel_volumes[ch])

    def _apply_all_tracks_locked(self):
        for ch in sorted({ch for route in self.project.track_routes.values() for ch in route}):
            self._apply_channel_locked(ch)

    def get_available_outputs(self) -> list[tuple[str, str]]:
        outputs: list[tuple[str, str]] = []
        seen_names: set[str] = set()
        if self._fs_available or self._find_soundfont() is not None:
            try:
                import fluidsynth  # noqa: F401
                outputs.append(("fluidsynth", "FluidSynth (Built-in SF2)"))
            except Exception:
                pass

        if sys.platform == "win32":
            for dev_id, pname in _enum_winmm_outputs():
                outputs.append((f"winmm:{dev_id}:{pname}", pname))
                seen_names.add(pname.lower())

        try:
            for pname in mido.get_output_names():
                if pname.lower() not in seen_names:
                    outputs.append((f"port:{pname}", pname))
                    seen_names.add(pname.lower())
        except Exception:
            pass

        if not outputs or self.output_id == "none":
            outputs.append(("none", "(No MIDI Output)"))
        return outputs

    def set_output_device(self, device_id: str) -> bool:
        with self._lock:
            if self._stop_flag:
                return False
            self._close_outputs()
            if device_id in ("auto", "fluidsynth") and self._start_fluidsynth():
                self.output_id = "fluidsynth"
                self.output_label = "FluidSynth (Built-in SF2)"
                self._apply_all_tracks_locked()
                return True

            if device_id.startswith("winmm:") and sys.platform == "win32":
                parts = device_id.split(":", 2)
                try:
                    w_id = int(parts[1])
                    w_name = parts[2] if len(parts) > 2 else f"Windows MIDI {w_id}"
                    self._outport = _WinMMOutput(w_id, w_name)
                    self.output_id = device_id
                    self.output_label = w_name
                    self._apply_all_tracks_locked()
                    return self._outport is not None
                except Exception:
                    self._close_port()

            target_port = device_id[5:] if device_id.startswith("port:") else None
            try:
                ports = mido.get_output_names()
                chosen = None
                if target_port and target_port in ports:
                    chosen = target_port
                elif ports:
                    chosen = ports[0]
                if chosen:
                    self._outport = mido.open_output(chosen)
                    self.output_id = f"port:{chosen}"
                    self.output_label = chosen
                    self._apply_all_tracks_locked()
                    return self._outport is not None
            except Exception:
                self._close_port()

            if sys.platform == "win32":
                for dev_id, pname in _enum_winmm_outputs():
                    try:
                        self._outport = _WinMMOutput(dev_id, pname)
                        self.output_id = f"winmm:{dev_id}:{pname}"
                        self.output_label = pname
                        self._apply_all_tracks_locked()
                        if self._outport is not None:
                            return True
                    except Exception:
                        self._close_port()

            self.output_id = "none"
            self.output_label = "(No MIDI Output)"
            return False

    def _init_backend(self):
        self.set_output_device("auto")

    def _send_note_on(self, ch: int, note: int, vel: int):
        if self._fs:
            self._fs.noteon(ch, note, vel)
        elif self._outport:
            self._send_port(mido.Message("note_on", channel=ch, note=note, velocity=vel))

    def _send_note_off(self, ch: int, note: int):
        if self._fs:
            self._fs.noteoff(ch, note)
        elif self._outport:
            self._send_port(mido.Message("note_off", channel=ch, note=note, velocity=0))

    def _send_pitch_bend(self, ch: int, raw_pitch: int):
        if ch == 9:
            return
        clamped = max(-8192, min(8191, int(raw_pitch)))
        if self._fs:
            self._fs.pitch_bend(ch, clamped)
        elif self._outport:
            self._send_port(mido.Message("pitchwheel", channel=ch, pitch=clamped))

    def _send_program(self, ch: int, prog: int):
        if ch == 9:
            return
        if self._fs:
            self._fs.program_change(ch, prog)
        elif self._outport:
            self._send_port(mido.Message("program_change", channel=ch, program=prog))

    def _send_cc_volume(self, ch: int, vol_0_127: int):
        val = max(0, min(127, int(vol_0_127)))
        if self._fs:
            self._fs.cc(ch, 7, val)
        elif self._outport:
            self._send_port(mido.Message("control_change", channel=ch, control=7, value=val))

    def channel_settings(self, ch: int) -> tuple[int, int, bool, bool]:
        """Read one consistent snapshot for Qt without touching widgets on the worker."""
        with self._lock:
            p = self.project
            return (p.channel_programs[ch], p.channel_volumes[ch],
                    ch in p.manual_programs, ch in p.manual_volumes)

    def set_track_program(self, track_idx: int, program: int):
        with self._lock:
            for ch in self.project.track_routes[track_idx]:
                if ch != 9:
                    self.project.manual_programs.add(ch)
                    self.project.channel_programs[ch] = program
                    if self.override_program is None:
                        self._send_program(ch, program)

    def set_track_volume(self, track_idx: int, volume_127: int):
        volume = max(0, min(127, int(volume_127)))
        with self._lock:
            for ch in self.project.track_routes[track_idx]:
                self.project.manual_volumes.add(ch)
                self.project.channel_volumes[ch] = volume
                self._send_cc_volume(ch, volume)

    def reset_track_settings(self, track_idx: int):
        with self._lock:
            for ch in self.project.track_routes[track_idx]:
                self.project.manual_programs.discard(ch)
                self.project.manual_volumes.discard(ch)
                self._restore_channel_locked(ch)
                self._apply_channel_locked(ch)

    def set_override_program(self, program: int | None):
        with self._lock:
            self.override_program = program
            self._apply_all_tracks_locked()

    def play_metronome_click(self, strong: bool = False):
        """Count-in only. Ignore stale callbacks after a seek or output change."""
        note = 76 if strong else 77

        def finish():
            with self._lock:
                if not self._stop_flag and self._click_timer is timer:
                    self._click_timer = None
                    self._send_note_off(9, note)

        with self._lock:
            if self._stop_flag or self._playing or self._click_timer is not None:
                return
            self._send_note_on(9, note, 110 if strong else 80)
            timer = threading.Timer(0.06, finish)
            self._click_timer = timer
            timer.start()

    def is_playing(self) -> bool:
        with self._lock:
            return self._playing

    def get_current_ms(self) -> float:
        with self._lock:
            if not self._playing:
                return self._base_ms
            elapsed = (time.perf_counter() - self._start_perf) * 1000.0 * self.speed
            return self._base_ms + elapsed

    def set_speed(self, new_speed: float):
        with self._lock:
            if self._playing:
                now = time.perf_counter()
                self._base_ms += (now - self._start_perf) * 1000.0 * self.speed
                self._start_perf = now
            self.speed = max(0.25, min(2.0, new_speed))

    def seek(self, ms: float):
        with self._lock:
            self._all_notes_off()
            self._paused_notes.clear()
            self._next_note = None
            self._seek_ms = self._base_ms = max(0.0, ms)
            self._next_control = self.project.control_position(self._seek_ms)
            for ch in self.project.channel_programs:
                self._restore_channel_locked(ch)
            if self._playing:
                self._apply_all_tracks_locked()
            self._start_perf = time.perf_counter()
            if self._notes_ref is not self.project.notes:
                self._notes_ref = None
                self._note_starts.clear()

    def play(self):
        with self._lock:
            if self._playing or self._stop_flag:
                return
            if self._click_timer is not None:
                self._all_notes_off()
            self._apply_all_tracks_locked()
            self._start_perf = time.perf_counter()
            self._playing = True
            self._wake_event.set()

    def pause(self):
        with self._lock:
            if not self._playing:
                return
            self._base_ms = self.get_current_ms()
            self._playing = False
            # A pause keeps the cursor. An explicit seek discards these tails.
            self._paused_notes.extend(
                ev for voice in self._voices.values() for ev in voice.owners.values()
                if ev.channel != 9 and ev.start_ms + ev.duration_ms > self._base_ms
            )
            self._all_notes_off()

    def _set_pitch_locked(self, ch: int, ms: float):
        if ch == 9:
            return
        points = self.project.channel_bends.get(ch)
        if not points:
            return
        idx = bisect.bisect_right(points, ms, key=itemgetter(0))
        raw = points[idx - 1][1] if idx else 0
        if raw != self._channel_pitch.get(ch, 0):
            self._send_pitch_bend(ch, raw)
            self._channel_pitch[ch] = raw

    def _start_voice_locked(self, ev: NoteEvent, now: float, *, resuming=False):
        key = (ev.channel, ev.note)
        voice = self._voices.get(key)
        if voice is None:
            self._voices[key] = _Voice(ev.start_ms, {ev.track_idx: ev})
        else:
            # Several pitches may collapse onto the same key during transposition.
            previous = voice.owners.get(ev.track_idx)
            if previous is None or ev.start_ms + ev.duration_ms > previous.start_ms + previous.duration_ms:
                voice.owners[ev.track_idx] = ev
            if resuming or voice.last_start_ms == ev.start_ms:
                return
            self._send_note_off(*key)
            voice.last_start_ms = ev.start_ms
        self._set_pitch_locked(ev.channel, now)
        self._send_note_on(*key, ev.velocity)

    def _release_voices_locked(self, *, now: float | None = None, muted: set[int] | None = None):
        sounding = set()
        for key, voice in list(self._voices.items()):
            for row, ev in list(voice.owners.items()):
                if ((now is not None and ev.start_ms + ev.duration_ms <= now)
                        or (muted is not None and row in muted)):
                    del voice.owners[row]
            if voice.owners:
                sounding.add(key[0])
            else:
                del self._voices[key]
                self._send_note_off(*key)
        for ch, raw in self._channel_pitch.items():
            if raw and ch not in sounding:
                self._send_pitch_bend(ch, 0)
                self._channel_pitch[ch] = 0
        if now is not None:
            for ch in sounding:
                self._set_pitch_locked(ch, now)

    def set_tracks_audible(self, tracks: Iterable[int], audible: bool):
        with self._lock:
            if audible:
                self.project.audible_tracks.update(tracks)
            else:
                muted = set(tracks)
                self.project.audible_tracks.difference_update(muted)
                self._release_voices_locked(muted=muted)
                self._paused_notes = [ev for ev in self._paused_notes if ev.track_idx not in muted]

    def mute_track_now(self, track_idx: int):
        self.set_tracks_audible([track_idx], False)

    def _all_notes_off(self):
        if self._click_timer is not None:
            self._click_timer.cancel()
            self._click_timer = None
        self._voices.clear()
        self._channel_pitch.clear()
        for ch in range(16):
            if self._fs:
                self._fs.cc(ch, 123, 0)
                self._fs.pitch_bend(ch, 0)
            elif self._outport:
                self._send_port(mido.Message("control_change", channel=ch, control=123, value=0))
                self._send_port(mido.Message("pitchwheel", channel=ch, pitch=0))

    def _ensure_note_index(self):
        notes = self.project.notes
        if notes is not self._notes_ref or len(notes) != self._notes_len:
            self._next_note = None
            self._notes_ref = notes
            self._notes_len = len(notes)
            self._note_starts = [ev.start_ms for ev in notes]

    def _advance_locked(self, cur_ms: float):
        self._ensure_note_index()
        notes = self.project.notes
        if self._next_note is None:
            self._next_note = bisect.bisect_left(self._note_starts, self._seek_ms)
            self._last_beat_idx = -1
        self._release_voices_locked(now=cur_ms)
        for ev in self._paused_notes:
            if ev.start_ms + ev.duration_ms > cur_ms and ev.track_idx in self.project.audible_tracks:
                self._start_voice_locked(ev, cur_ms, resuming=True)
        self._paused_notes.clear()

        while self._next_note < len(notes):
            ev = notes[self._next_note]
            if ev.start_ms > cur_ms:
                break
            self._next_note += 1
            self._consume_controls_locked(cur_ms, ev.controls_before)
            if ev.track_idx in self.project.audible_tracks:
                # CC7 can rise from zero while this note is held.
                self._start_voice_locked(ev, cur_ms)

        self._consume_controls_locked(cur_ms, len(self.project.channel_events))

        if self.metronome_enabled and self.project.bpm > 0:
            beat_ms = 60000.0 / self.project.bpm
            beat_idx = int(cur_ms / beat_ms)
            if beat_idx != self._last_beat_idx and beat_idx >= 0:
                self._last_beat_idx = beat_idx
                beats_per_bar = max(1, self.project.time_sig[0])
                strong = (beat_idx % beats_per_bar == 0)
                note = 76 if strong else 77
                if (9, note) not in self._voices:
                    click = NoteEvent(-1, 9, note, 105 if strong else 75, cur_ms, 55.0)
                    self._start_voice_locked(click, cur_ms)

    def _loop(self):
        # Keep references to the current song inside a single tick, not across waits.
        while not self._stop_flag:
            with self._lock:
                playing = self._playing
                if playing:
                    self._advance_locked(self.get_current_ms())
                else:
                    self._wake_event.clear()
            if playing:
                time.sleep(0.004)
            elif not self._stop_flag:
                self._wake_event.wait()

    def shutdown(self):
        with self._lock:
            if self._stop_flag:
                return
            self._stop_flag = True
            self._playing = False
            self._wake_event.set()
        # Never join with the transport lock held.
        self._thread.join()
        with self._lock:
            self._paused_notes.clear()
            self._close_outputs()
