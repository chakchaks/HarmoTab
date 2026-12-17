"""Exercise the packaged application without playing through a physical device."""
import ctypes
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import traceback

import mido
from PyQt6.QtCore import QSettings, qVersion


def _check_synth(window):
    import fluidsynth

    bank = window.engine._find_soundfont()
    if not bank:
        raise RuntimeError("SoundFont missing")
    if getattr(sys, "frozen", False):
        root = Path(sys._MEIPASS).resolve()
        if sys.platform == "darwin" and root.name == "Frameworks":
            root = root.parent  # The app's SoundFont is symlinked into Resources.
        if not Path(bank).resolve().is_relative_to(root):
            raise RuntimeError("SoundFont resolved outside the bundle")
        if not Path(fluidsynth.lib).resolve().is_relative_to(root):
            raise RuntimeError("FluidSynth resolved outside the bundle")
    synth = fluidsynth.Synth()
    try:
        sfid = synth.sfload(bank)
        if sfid < 0 or synth.program_select(0, sfid, 0, 0) < 0:
            raise RuntimeError("SoundFont could not load the piano preset")
        synth.noteon(0, 60, 90)
        # Render interleaved stereo through the same C API as get_samples.
        # This check doesn't need to ship NumPy with the player.
        samples = (ctypes.c_int16 * 8192)()
        status = fluidsynth.fluid_synth_write_s16(synth.synth, 4096, samples, 0, 2, samples, 1, 2)
        synth.noteoff(0, 60)
        if status or max(map(abs, samples)) < 32:
            raise RuntimeError("Offline synthesis returned silence")
    finally:
        synth.delete()
    return Path(bank).name


def _exercise(app, window, write_pdf, folder):
    # Mido normally resolves this backend by name, outside static imports.
    backend = mido.Backend("mido.backends.rtmidi").module
    song = mido.MidiFile(type=0, ticks_per_beat=480)
    song.add_track().extend([
        mido.Message("note_on", note=60, velocity=90),
        mido.Message("pitchwheel", pitch=-4096, time=240),
        mido.Message("note_off", note=60, time=240),
    ])
    source = folder / "score.mid"
    song.save(str(source))
    window.load_midi_path(str(source))
    if len(window.project.notes) != 1 or not window.project.notes[0].bend_points:
        raise RuntimeError("MIDI import or Pitch Bend failed")
    window.show()
    app.processEvents()
    window.canvas.set_playback_active(True)
    window.canvas.playhead_ms = 250
    if window.canvas.grab().isNull():
        raise RuntimeError("Empty score image")
    window.canvas.set_playback_active(False)
    pdf = folder / "score.pdf"
    error = write_pdf(str(pdf), window.canvas.export_multipage_pdf)
    if error or not pdf.is_file() or not pdf.read_bytes().startswith(b"%PDF-"):
        raise RuntimeError(error or "No PDF produced")
    return dict(ok=True, platform=sys.platform, qt=qVersion(), display=app.platformName(),
                frozen=bool(getattr(sys, "frozen", False)), midi=backend.__name__,
                soundfont=_check_synth(window), pdf_bytes=pdf.stat().st_size)


def run_check(app, window_type, write_pdf, args):
    if len(args) != 1:
        return 2
    # An existing report must never be overwritten or mistaken for this run.
    with Path(args[0]).open("x", encoding="utf-8") as report:
        try:
            with TemporaryDirectory() as tmp:
                folder = Path(tmp)
                settings = QSettings(str(folder / "check.ini"), QSettings.Format.IniFormat)
                window = window_type(settings=settings, start_audio=False)
                try:
                    result = _exercise(app, window, write_pdf, folder)
                finally:
                    window.close()
        except Exception:
            result = dict(ok=False, error=traceback.format_exc())
        json.dump(result, report, indent=2)
        return 0 if result["ok"] else 1
