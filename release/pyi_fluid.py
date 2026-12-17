"""Make the bundled synth discoverable without ldconfig, a compiler or Homebrew."""
import ctypes.util
from pathlib import Path
import sys


def _use_bundled_synth():
    root = Path(sys._MEIPASS)
    original = ctypes.util.find_library
    patterns = {"win32": "*fluidsynth*.dll", "darwin": "libfluidsynth*.dylib"}
    library = next(root.glob(patterns.get(sys.platform, "libfluidsynth.so*")), None)
    if library is None:
        return

    def find_library(name):
        if name == "fluidsynth":
            return str(library)
        return original(name)

    ctypes.util.find_library = find_library


_use_bundled_synth()
