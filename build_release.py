"""Build a self-contained desktop program using the same inputs locally and in CI."""
import argparse
import hashlib
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parent
WIN_URL = ("https://github.com/FluidSynth/fluidsynth/releases/download/"
           "v2.3.6/fluidsynth-2.3.6-win10-x64.zip")
WIN_SHA256 = "f49ec7fb2900f2c53386ba1f0b9cd0d6c7d4e2dc76b44eb3a5fd9e210af7ebc3"


def soundfonts(assets):
    banks = sorted(p for p in assets.iterdir() if p.suffix.lower() == ".sf2")
    if not banks:
        raise FileNotFoundError("Missing assets/*.sf2. Run git lfs pull.")
    for bank in banks:
        with bank.open("rb") as f:
            header = f.read(12)
        if header[:4] != b"RIFF" or header[8:] != b"sfbk":
            raise ValueError(f"{bank.name} is not a SoundFont. Check git lfs pull.")
    return banks


def windows_dlls(assets, build):
    local = assets / "fluidsynth_bin"
    if list(local.glob("*.dll")):
        folder = local
    else:
        if sys.maxsize <= 2**32:
            raise RuntimeError("The bundled DLLs require Windows x64")
        folder = build / "fluidsynth-2.3.6"
        folder.mkdir(parents=True, exist_ok=True)
        with urlopen(WIN_URL, timeout=90) as response:
            archive = response.read()
        if hashlib.sha256(archive).hexdigest() != WIN_SHA256:
            raise ValueError("Unexpected FluidSynth archive checksum")
        with ZipFile(BytesIO(archive)) as z:
            for name in z.namelist():
                if name.startswith("bin/") and name.endswith(".dll"):
                    (folder / Path(name).name).write_bytes(z.read(name))
    if not list(folder.glob("*fluidsynth*.dll")):
        raise FileNotFoundError(f"Missing FluidSynth DLL in {folder}")
    return sorted(folder.glob("*.dll"))


def native_synth():
    if sys.platform == "darwin":
        prefix = subprocess.check_output(["brew", "--prefix", "fluid-synth"], text=True).strip()
        lib = Path(prefix) / "lib/libfluidsynth.dylib"
        if lib.is_file():
            return lib.resolve()
    else:
        from PyInstaller.depend.bindepend import resolve_library_path
        path = resolve_library_path("libfluidsynth.so.3")
        if path:
            return Path(path)
    raise FileNotFoundError("Install libfluidsynth3 on Linux or brew install fluid-synth on macOS")


def build(dist):
    assets = ROOT / "assets"
    work = ROOT / "build" / "release"
    banks = soundfonts(assets)
    binaries = windows_dlls(assets, work) if sys.platform == "win32" else [native_synth()]
    if sys.platform.startswith("linux"):
        # SDL linked by FluidSynth may depend on Wayland even on an X11 desktop.
        # PyInstaller normally skips these libraries as part of the host display stack.
        from PyInstaller.depend.bindepend import resolve_library_path
        for name in ("libwayland-egl.so.1", "libwayland-cursor.so.0", "libwayland-client.so.0"):
            path = resolve_library_path(name)
            if path:
                binaries.append(Path(path))
    args = [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--noupx",
        "--onedir" if sys.platform == "darwin" else "--onefile",
        "--name", "HarmoTab", "--distpath", str(dist.resolve()), "--workpath", str(work),
        "--specpath", str(work), "--hidden-import", "mido.backends.rtmidi",
        "--runtime-hook", str(ROOT / "release/pyi_fluid.py"), "--exclude-module", "numpy",
    ]
    for bank in banks:
        args.extend(["--add-data", f"{bank}{os.pathsep}assets"])
    for lib in binaries:
        args.extend(["--add-binary", f"{lib}{os.pathsep}."])
    args.append(str(ROOT / "main.py"))
    subprocess.run(args, cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--distpath", type=Path, default=ROOT / "dist")
    build(parser.parse_args().distpath)
