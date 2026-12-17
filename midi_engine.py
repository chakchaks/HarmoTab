import logging
import os
import sys
import time
import threading
import bisect
from array import array
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import accumulate
from operator import attrgetter, itemgetter
from typing import Literal

import mido

import music_keys
from midi_timing import MeasureEvent, PlaybackPosition, RepeatRange, TempoMap, build_measures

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
        self.release_ms = start_ms + duration_ms
        self.prefer_flat: bool | None = None
        self.bend_points: list[PitchBendPoint] = []

    def set_release(self, ms: float):
        # The minimum playback duration must not resurrect a released note
        # when a loop starts a few milliseconds after its MIDI note-off.
        self.release_ms = ms
        self.duration_ms = max(35.0, ms - self.start_ms)


class LyricEvent:
    def __init__(self, ms: float, text: str, is_new_line: bool = False):
        self.ms = ms
        self.text = text
        self.is_new_line = is_new_line


@dataclass(frozen=True)
class TransposeState:
    pitches: bytes
    key_shift: int


class MidiProject:
    DEFAULT_PALETTE = [
        "#2ECC71", "#3498DB", "#E67E22", "#9B59B6", "#1ABC9C",
        "#F1C40F", "#E74C3C", "#E84393", "#00CEC9", "#FF7675",
        "#A29BFE", "#55EFC4", "#FAB1A0", "#74B9FF"
    ]

    MAJOR_PROFILE = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
    MINOR_PROFILE = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]

    KEY_TO_PC_MODE = music_keys.KEY_TO_PC_MODE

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
        self.tempo_map = TempoMap(480)
        self.bpm = 120.0
        self.time_sig = (4, 4)
        self.song_key = "—"
        self.song_key_is_estimated = False
        self.key_changes: list[tuple[float, str]] = []
        self._key_shift = 0
        self._orig_song_key = "—"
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

    def _estimate_key_from_notes(self) -> str:
        # A late signature cannot determine the key of the preceding music.
        end = self.key_changes[0][0] if self.key_changes else float("inf")
        weights = [0.0] * 12
        for ev in self.notes:
            if ev.start_ms >= end:
                break
            if ev.channel != 9:
                weights[ev.note % 12] += min(ev.duration_ms, end - ev.start_ms)

        if not any(weights):
            return "—"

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

        return music_keys.key_name(best_pc, best_minor)

    @property
    def prefer_flats_by_notes(self) -> bool | None:
        return self.song_key in music_keys.FLAT_SONG_KEYS if self.song_key != "—" else None

    def key_info_at_ms(self, ms: float) -> tuple[str, bool]:
        """Return the active key and whether it comes from the opening estimate."""
        i = bisect.bisect_right(self.key_changes, ms, key=itemgetter(0))
        if i:
            return self.key_changes[i - 1][1], False
        return self.song_key, self.song_key_is_estimated

    def _get_active_key_at_ms(self, ms: float) -> str:
        return self.key_info_at_ms(ms)[0]

    def spelling_preference(self, pitch: int, ms: float) -> bool | None:
        """Choose the accidental at the attack without changing MIDI pitch."""
        if pitch % 12 not in (1, 3, 6, 8, 10):
            return None
        key, estimated = self.key_info_at_ms(ms)
        if estimated or key in ("—", "C", "Am"):
            # Preserve mixed C#, Eb, F#, Ab, Bb for music without a signed key.
            return pitch % 12 in (3, 8, 10)
        return key in music_keys.FLAT_SONG_KEYS

    def _assign_contextual_accidentals(self):
        for ev in self.notes:
            ev.prefer_flat = None if ev.channel == 9 else self.spelling_preference(ev.note, ev.start_ms)

    def _compute_staff_spelling_and_key(self):
        if self.key_changes and self.key_changes[0][0] == 0:
            self.song_key = self.key_changes[0][1]
            self.song_key_is_estimated = False
        else:
            self.song_key = self._estimate_key_from_notes()
            self.song_key_is_estimated = self.song_key != "—"
        self._assign_contextual_accidentals()

    def _set_key_shift(self, semitones: int):
        # Derive each modulation from the file so even enharmonic spellings
        # survive a round trip. A partial transpose leaves the score key alone.
        self._key_shift = semitones % 12
        self.song_key = music_keys.transpose_key(self._orig_song_key, self._key_shift)
        self.key_changes = [
            (ms, music_keys.transpose_key(name, self._key_shift))
            for ms, name in self._orig_key_changes
        ]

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

        if not mid.tracks:
            raise ValueError("Invalid MIDI track count")
        if mid.type == 0 and len(mid.tracks) > 1:
            # Some KAR writers (e.g. midiX) append metadata tracks to type 0.
            # Keep their timed lyrics, but require a single MIDI event stream.
            streams = sum(any(not msg.is_meta for msg in track) for track in mid.tracks)
            if streams != 1:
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

        for raw_t_idx, track in enumerate(mid.tracks):
            abs_tick = 0
            for msg in track:
                abs_tick += msg.time
                if msg.type == "track_name" and msg.name.strip() and not split_by_channel:
                    t_raw = msg.name.strip()
                    if all(ord(c) <= 255 for c in t_raw) and any(ord(c) >= 128 for c in t_raw):
                        try:
                            t_raw = t_raw.encode("latin-1").decode("utf-8")
                        except UnicodeDecodeError:
                            t_raw = t_raw.encode("latin-1").decode("cp1251", errors="replace")
                    track_names[raw_t_idx] = t_raw
                abs_events.append((abs_tick, raw_t_idx, msg))

        abs_events.sort(key=lambda x: x[0])

        self.tempo_map = TempoMap(tpb, (
            (tick, msg.tempo) for tick, _, msg in abs_events if msg.type == "set_tempo"
        ))
        self.bpm = round(self.tempo_map.bpm_at_ms(0), 1)
        last_tick = abs_events[-1][0] if abs_events else 0
        current_ms = 0.0

        channel_pitch_raw: dict[int, int] = {ch: 0 for ch in range(16)}
        channel_bend_range: dict[int, float] = {ch: 2.0 for ch in range(16)}
        rpn_msb: dict[int, int] = {ch: 127 for ch in range(16)}
        rpn_lsb: dict[int, int] = {ch: 127 for ch in range(16)}
        data_msb: dict[int, int] = {ch: 2 for ch in range(16)}
        data_lsb: dict[int, int] = {ch: 0 for ch in range(16)}

        active_notes: dict[tuple[int, int, int], list[NoteEvent]] = {}
        raw_lyric_items: list[tuple[float, str, bool]] = []

        signatures = {0: (4, 4)}

        track_end_ms = [0.0] * len(mid.tracks)
        for tick, source, msg in abs_events:
            current_ms = self.tempo_map.tick_to_ms(tick)
            track_end_ms[source] = current_ms

            if msg.type == "program_change":
                self._append_control(ChannelEvent(current_ms, msg.channel, "program", msg.program))
            elif msg.type == "time_signature":
                if msg.numerator <= 0 or msg.denominator <= 0:
                    raise ValueError("Invalid MIDI time signature")
                signatures[tick] = (msg.numerator, msg.denominator)
            elif msg.type == "key_signature":
                ks_val = getattr(msg, "key", None)
                if ks_val and ks_val in self.KEY_TO_PC_MODE:
                    # abs_events is stable in track and message order.
                    if self.key_changes and self.key_changes[-1][0] == current_ms:
                        self.key_changes[-1] = (current_ms, ks_val)
                    else:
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
                    ev.set_release(current_ms)
                    if not active_notes[key]:
                        del active_notes[key]

        # A missing release belongs to the source track, even for split UI rows.
        for (source, _, _), pending in active_notes.items():
            for ev in pending:
                remaining = track_end_ms[source] - ev.start_ms
                ev.set_release(track_end_ms[source])
                ev.bend_points = [bp for bp in ev.bend_points if bp.offset_ms <= remaining]

        for ev in self.notes:
            if not any(abs(bp.semitones) >= 0.15 for bp in ev.bend_points):
                ev.bend_points.clear()
        self.lyrics = self._detect_and_decode_lyrics(raw_lyric_items)
        # Only sort chord members by pitch within the same controller boundary.
        self.notes.sort(key=lambda n: (n.start_ms, n.controls_before, n.note))
        last_release = max((n.start_ms + n.duration_ms for n in self.notes), default=0.0)
        self.total_duration_ms = max(current_ms, last_release)

        self._compute_staff_spelling_and_key()

        self._orig_key_changes = self.key_changes.copy()
        self._orig_song_key = self.song_key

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

        self.time_sig = signatures[0]
        self.measures = build_measures(self.tempo_map, signatures, last_tick, self.total_duration_ms)

    def measure_at_ms(self, ms: float) -> MeasureEvent | None:
        if not self.measures:
            return None
        i = bisect.bisect_right(self.measures, max(0, ms), key=attrgetter("ms"))
        return self.measures[i - 1]

    def signature_at_ms(self, ms: float) -> tuple[int, int]:
        bar = self.measure_at_ms(ms)
        return (bar.numerator, bar.denominator) if bar else self.time_sig

    def count_in_at_ms(self, ms: float) -> tuple[int, float]:
        """Full bar at the destination meter and tempo, in unscaled song time."""
        num, den = self.signature_at_ms(ms)
        return num, self.tempo_map.tempo_at_ms(ms) * 4 / (den * 1000)

    def transpose_tracks(self, semitones: int, target_tracks: set[int] | None = None, record_history: bool = True):
        if semitones == 0 or not any(
            ev.channel != 9 and (target_tracks is None or ev.track_idx in target_tracks)
            for ev in self.notes
        ):
            return
        if record_history:
            # One byte per pitch. Clamping cannot be reversed by subtraction.
            self.transpose_history.append(TransposeState(bytes(ev.note for ev in self.notes), self._key_shift))
        for ev in self.notes:
            if ev.channel != 9 and (target_tracks is None or ev.track_idx in target_tracks):
                ev.note = max(21, min(108, ev.note + semitones))
        if target_tracks is None:
            self._set_key_shift(self._key_shift + semitones)
        self._assign_contextual_accidentals()

    def undo_transpose(self) -> bool:
        if not self.transpose_history:
            return False
        state = self.transpose_history.pop()
        for ev, pitch in zip(self.notes, state.pitches, strict=True):
            ev.note = pitch
        self._set_key_shift(state.key_shift)
        self._assign_contextual_accidentals()
        return True

    def reset_transpose(self):
        for ev in self.notes:
            ev.note = ev.original_note
        self._set_key_shift(0)
        self._assign_contextual_accidentals()
        self.transpose_history.clear()


@dataclass
class _Voice:
    """One physical MIDI key can have several logical owners."""
    last_start_ms: float
    owners: dict[int, NoteEvent]


class ReliableAudioEngine:
    """Кросплатформенний MIDI-рушій відтворення (Linux / Windows / macOS) з підтримкою Pitch Bend."""

    def __init__(self, project: MidiProject, *, start_audio=True):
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
        self.output_id = "auto"
        self.output_label = "Auto"
        self._note_starts: list[float] = []
        self._latest_releases = array("d")
        self._next_note: int | None = None
        self._next_control = project.control_position(0)
        self._seek_ms = 0.0
        self._repeat: RepeatRange | None = None
        self._origin_ms = 0.0
        self._speed_changes: tuple[tuple[float, float], ...] = ()
        self._last_advance_ms: float | None = None
        self._paused_notes: list[NoteEvent] = []
        self._click_timer: threading.Timer | None = None
        self._click_note = 0
        self._notes_ref = None
        self._notes_len = -1

        self._voices: dict[tuple[int, int], _Voice] = {}
        self._channel_pitch: dict[int, int] = {}
        if start_audio:
            self._init_backend()
        else:
            self.output_id = "none"
            self.output_label = "(No MIDI Output)"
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
                return True
            except Exception:
                continue
            finally:
                if fs is not None and self._fs is not fs:
                    self._delete_synth(fs)
        return False

    @staticmethod
    def _delete_synth(fs):
        try:
            fs.delete()
        except Exception as exc:
            logging.warning("Failed to release FluidSynth: %s", exc)

    def _close_outputs(self):
        self._all_notes_off()
        if self._fs is not None:
            self._delete_synth(self._fs)
            self._fs = None
        self._close_port()
        self.output_id = "none"
        self.output_label = "(No MIDI Output)"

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

    @staticmethod
    def _midi_outputs() -> list[tuple[str, str]]:
        """Keep both drivers as candidates even if their display names match."""
        outputs = []
        try:
            outputs.extend((f"winmm:{idx}:{name}", name) for idx, name in _enum_winmm_outputs())
        except OSError as exc:
            logging.warning("Cannot list WinMM outputs: %s", exc)
        try:
            outputs.extend((f"port:{name}", name) for name in mido.get_output_names())
        except Exception as exc:
            logging.debug("Cannot list MIDI outputs: %s", exc)
        return outputs

    def get_available_outputs(self) -> list[tuple[str, str]]:
        outputs: list[tuple[str, str]] = []
        if self._fs is not None or self._find_soundfont() is not None:
            try:
                import fluidsynth  # noqa: F401
                outputs.append(("fluidsynth", "FluidSynth (Built-in SF2)"))
            except Exception:
                pass

        with self._lock:
            current = (self.output_id, self.output_label)
        ports = self._midi_outputs()
        # Exclusive drivers can hide a port while this process has it open.
        if current[0].startswith(("port:", "winmm:")) and current not in ports:
            ports.append(current)
        seen = set()
        for device_id, name in ports:
            if device_id.startswith("port:") and name.lower() in seen and device_id != current[0]:
                continue
            outputs.append((device_id, name))
            seen.add(name.lower())
        if not outputs or current[0] == "none":
            outputs.append(("none", "(No MIDI Output)"))
        return outputs

    def set_output_device(self, device_id: str) -> bool:
        with self._lock:
            if self._stop_flag:
                return False
            if self._playing:
                self._capture_held_notes_locked()
            try:
                return self._switch_output_locked(device_id)
            finally:
                # Driver startup and SoundFont loading are not part of song time.
                if self._playing:
                    self._start_perf = time.perf_counter()

    def _switch_output_locked(self, device_id: str) -> bool:
        self._close_outputs()
        if device_id in ("auto", "fluidsynth") and self._start_fluidsynth():
            self.output_id = "fluidsynth"
            self.output_label = "FluidSynth (Built-in SF2)"
            self._apply_all_tracks_locked()
            return True

        if device_id == "none":
            return False

        # A Windows port number can be reassigned when a device is unplugged.
        saved_name = device_id.split(":", 2)[-1] if device_id.startswith("winmm:") else None

        def priority(port):
            candidate, name = port
            if candidate == device_id:
                return 0
            if candidate.startswith("winmm:") and name == saved_name:
                return 1
            return 2 if candidate.startswith("port:") else 3

        for candidate, name in sorted(self._midi_outputs(), key=priority):
            try:
                if candidate.startswith("winmm:"):
                    self._outport = _WinMMOutput(int(candidate.split(":", 2)[1]), name)
                else:
                    self._outport = mido.open_output(name)
            except Exception as exc:
                logging.warning("Cannot open MIDI output %s: %s", name, exc)
                continue
            self._apply_all_tracks_locked()
            # A device can disconnect during the first program or volume command.
            if self._outport is not None:
                self.output_id = candidate
                self.output_label = name
                return True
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
            if self._stop_flag or self._playing:
                return
            if self._click_timer is not None:
                # A short subdivision can arrive before the 60 ms release timer.
                self._click_timer.cancel()
                self._send_note_off(9, self._click_note)
            self._click_note = note
            self._send_note_on(9, note, 110 if strong else 80)
            timer = threading.Timer(0.06, finish)
            self._click_timer = timer
            timer.start()

    def is_playing(self) -> bool:
        with self._lock:
            return self._playing

    def _clock_ms_locked(self) -> float:
        if not self._playing:
            return self._base_ms
        elapsed = (time.perf_counter() - self._start_perf) * 1000.0 * self.speed
        return self._base_ms + elapsed

    def get_current_ms(self) -> float:
        with self._lock:
            ms = self._clock_ms_locked()
            if self._playing and self._repeat and ms >= self._repeat.end_ms:
                return self._repeat.wrap(ms)
            return ms

    def playback_position(self) -> PlaybackPosition:
        with self._lock:
            return PlaybackPosition(self._clock_ms_locked(), self.speed, self._origin_ms,
                                    self._repeat, self._speed_changes)

    def _transport_position_locked(self) -> float:
        """Commit pending wraps before dispatch, pause or a transport change."""
        if not self._repeat or not self._playing:
            return self.get_current_ms()
        ms = self._clock_ms_locked()
        if ms < self._repeat.end_ms:
            return ms
        position = self._repeat.wrap(ms)
        # Keep the clock running through MIDI cleanup, even after a late poll.
        shift = ms - position
        self._base_ms -= shift
        # Keep the previous pass accessible to a delayed cursor.
        self._origin_ms -= shift
        self._speed_changes = tuple((at - shift, rate) for at, rate in self._speed_changes)
        self._reset_events_locked(self._repeat.start_ms)
        return position

    def set_repeat(self, repeat: RepeatRange | None):
        with self._lock:
            if repeat == self._repeat:
                return
            ms = self._transport_position_locked()
            self._repeat = repeat
            self._origin_ms = min(ms, max(self._origin_ms, repeat.start_ms if repeat else 0.0))
            if self._playing and repeat and not repeat.contains(ms):
                self.seek(repeat.start_ms)

    def set_speed(self, new_speed: float):
        with self._lock:
            new_speed = max(0.25, min(2.0, new_speed))
            if self.speed == new_speed:
                return
            if self._playing:
                now = time.perf_counter()
                self._base_ms += (now - self._start_perf) * 1000.0 * self.speed
                self._start_perf = now
            # The maximum 600 ms delay spans at most 1200 ms of song time.
            changes = tuple((at, rate) for at, rate in self._speed_changes if at > self._base_ms - 1200)
            if not changes or changes[-1][0] != self._base_ms:
                changes += ((self._base_ms, self.speed),)
            self._speed_changes = changes
            self.speed = new_speed

    def _reset_events_locked(self, ms: float):
        self._all_notes_off()
        self._paused_notes.clear()
        self._next_note = None
        self._seek_ms = ms
        self._next_control = self.project.control_position(ms)
        for ch in self.project.channel_programs:
            self._restore_channel_locked(ch)
        if self._playing:
            self._apply_all_tracks_locked()
        if self._notes_ref is not self.project.notes:
            self._notes_ref = None
            self._note_starts.clear()
            self._latest_releases = array("d")

    def seek(self, ms: float, *, selection: RepeatRange | None = None) -> float:
        with self._lock:
            # Releasing the ruler while playing must install the boundaries
            # before the worker can dispatch the first tick after this seek.
            if selection is not None:
                self._repeat = selection
            ms = max(0.0, ms)
            if self._playing and self._repeat and not self._repeat.contains(ms):
                ms = self._repeat.start_ms
            self._reset_events_locked(ms)
            self._base_ms = ms
            self._origin_ms = ms
            self._speed_changes = ()
            self._start_perf = time.perf_counter()
            return ms

    def play(self):
        with self._lock:
            if self._playing or self._stop_flag:
                return
            if self._repeat and not self._repeat.contains(self._base_ms):
                self.seek(self._repeat.start_ms)
            if self._click_timer is not None:
                self._all_notes_off()
            self._apply_all_tracks_locked()
            self._start_perf = time.perf_counter()
            self._playing = True
            self._wake_event.set()

    def _capture_held_notes_locked(self):
        """Keep the event cursor and melodic tails across a pause or output change."""
        self._base_ms = self._transport_position_locked()
        self._paused_notes.extend(
            ev for voice in self._voices.values() for ev in voice.owners.values()
            if ev.channel != 9 and self._voice_end(ev) > self._base_ms
        )

    def pause(self):
        with self._lock:
            if not self._playing:
                return
            self._capture_held_notes_locked()
            self._playing = False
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

    def _voice_end(self, ev: NoteEvent) -> float:
        return ev.release_ms if ev.start_ms < self._seek_ms else ev.start_ms + ev.duration_ms

    def _start_voice_locked(self, ev: NoteEvent, now: float, *, resuming=False):
        key = (ev.channel, ev.note)
        voice = self._voices.get(key)
        if voice is None:
            self._voices[key] = _Voice(ev.start_ms, {ev.track_idx: ev})
        else:
            # Several pitches may collapse onto the same key during transposition.
            previous = voice.owners.get(ev.track_idx)
            if previous is None or self._voice_end(ev) > self._voice_end(previous):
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
                if ((now is not None and self._voice_end(ev) <= now)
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
            self._send_note_off(9, self._click_note)
        # Release each physical key even on devices that ignore All Notes Off.
        for ch, note in self._voices:
            self._send_note_off(ch, note)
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
            # Chords end out of order. A running maximum lets each wrap skip
            # the prefix in which every key has already been released.
            self._latest_releases = array("d", accumulate((ev.release_ms for ev in notes), max))

    def _advance_locked(self, cur_ms: float):
        self._ensure_note_index()
        notes = self.project.notes
        restore_before = 0
        if self._next_note is None:
            self._next_note = bisect.bisect_left(self._note_starts, self._seek_ms)
            if self._repeat and self._seek_ms == self._repeat.start_ms:
                restore_before = self._next_note
            self._last_advance_ms = None
        self._release_voices_locked(now=cur_ms)
        for ev in self._paused_notes:
            if self._voice_end(ev) > cur_ms and ev.track_idx in self.project.audible_tracks:
                self._start_voice_locked(ev, cur_ms, resuming=True)
        self._paused_notes.clear()

        while self._next_note < len(notes):
            ev = notes[self._next_note]
            if ev.start_ms > cur_ms:
                break
            self._next_note += 1
            self._consume_controls_locked(cur_ms, ev.controls_before)
            # A delayed poll must not play a burst of notes that have already ended.
            if ev.start_ms + ev.duration_ms > cur_ms and ev.track_idx in self.project.audible_tracks:
                # CC7 can rise from zero while this note is held.
                self._start_voice_locked(ev, cur_ms)

        self._consume_controls_locked(cur_ms, len(self.project.channel_events))

        # Dispatch real attacks first. A sustained unison then joins its
        # existing voice without replacing the attack velocity or retriggering.
        if restore_before:
            first = bisect.bisect_right(self._latest_releases, cur_ms, hi=restore_before)
            for i in range(first, restore_before):
                ev = notes[i]
                if ev.channel != 9 and ev.release_ms > cur_ms and ev.track_idx in self.project.audible_tracks:
                    self._start_voice_locked(ev, cur_ms, resuming=True)

        previous_ms = self._last_advance_ms
        self._last_advance_ms = cur_ms
        if self.metronome_enabled and cur_ms < self.project.total_duration_ms:
            self._advance_metronome_locked(cur_ms, previous_ms)

    def _advance_metronome_locked(self, cur_ms: float, previous_ms: float | None):
        # Emit at most the latest crossed beat, even if the worker woke up late.
        bar = self.project.measure_at_ms(cur_ms)
        if bar is None:
            return
        i = bisect.bisect_right(bar.beat_ms, cur_ms) - 1
        beat_ms = bar.beat_ms[i]
        if beat_ms < self._seek_ms or (previous_ms is not None and beat_ms <= previous_ms):
            return
        strong = i == 0
        note = 76 if strong else 77
        voice = self._voices.get((9, note))
        if voice is None or voice.owners.keys() == {-1}:
            click = NoteEvent(-1, 9, note, 105 if strong else 75, cur_ms, 55.0)
            self._start_voice_locked(click, cur_ms)

    def _loop(self):
        # Keep references to the current song inside a single tick, not across waits.
        while not self._stop_flag:
            with self._lock:
                playing = self._playing
                if playing:
                    self._advance_locked(self._transport_position_locked())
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
