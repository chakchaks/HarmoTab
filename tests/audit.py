"""Print observations for the open roadmap items. No audio device required."""
from collections import defaultdict
from unittest.mock import patch

import mido

from harmonica_models import HarmonicaMapper
from midi_engine import MidiProject, ReliableAudioEngine


def main():
    mid = mido.MidiFile(type=1, ticks_per_beat=480)
    conductor = mid.add_track()
    conductor.extend([
        mido.MetaMessage("set_tempo", tempo=500000),
        mido.MetaMessage("key_signature", key="D"),
        mido.MetaMessage("set_tempo", tempo=1000000, time=960),
        mido.MetaMessage("key_signature", key="Db"),
        mido.MetaMessage("time_signature", numerator=3, denominator=4),
    ])
    for channels in [(0, 9, 0, 0), (1,)]:
        track = mid.add_track()
        for ch in channels:
            track.append(mido.Message("note_on", note=61, channel=ch))
            track.append(mido.Message("note_off", note=61, channel=ch, time=480))
    p = MidiProject()
    p._parse_midi(mid)
    print("BPM, signature, measures:", p.bpm, p.time_sig, [m.ms for m in p.measures[:3]])
    print("start, input channel, row channels, flat preference:")
    for n in p.notes:
        print(n.start_ms, n.channel, p.track_routes[n.track_idx], n.prefer_flat)

    for model in HarmonicaMapper.HARP_TYPES:
        labels = defaultdict(list)
        for pitch in range(128):
            tab = HarmonicaMapper.get_tab(pitch, model, "C")
            if tab["playable"]:
                labels[tab["label"]].append(pitch)
        print(model, {k: v for k, v in labels.items() if len(v) > 1})

    # Exercise one tick at a time without changing the process-wide clock.
    with patch.object(ReliableAudioEngine, "_init_backend"), patch("midi_engine.threading.Thread"):
        engine = ReliableAudioEngine(p)
    engine.metronome_enabled = True
    sent = []
    engine._send_note_on = lambda ch, note, vel: sent.append((now, ch, note))
    with engine._lock:
        for now in (0, 1, 500, 1000, 1500, 2000):
            engine._advance_locked(now)
    print("time, output channel, pitch:", sent)


if __name__ == "__main__":
    main()
