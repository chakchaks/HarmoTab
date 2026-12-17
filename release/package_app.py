"""Archive the native PyInstaller output, keeping Unix modes and macOS symlinks."""
from importlib.metadata import distribution
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"


def copy_notices(folder):
    for name in ("LICENSE", "README.md", "TUNINGS.md", "TEST_PLAN.md"):
        shutil.copy2(ROOT / name, folder)
    notices = folder / "licenses"
    notices.mkdir()
    shutil.copy2(ROOT / "release" / "FluidR3_GM.txt", notices)
    for name in ("mido", "python-rtmidi", "pyfluidsynth", "PyQt6", "PyQt6-Qt6", "PyQt6-sip", "packaging"):
        package = distribution(name)
        for path in package.files or ():
            if ".dist-info/" in str(path) and path.name.upper().startswith(("LICENSE", "COPYING")):
                shutil.copy2(package.locate_file(path), notices / f"{name}-{path.name}")


def archive(folder):
    copy_notices(folder)
    arch = platform.machine().lower()
    if sys.platform == "darwin" and arch == "arm64":
        shutil.copytree(DIST / "HarmoTab.app", folder / "HarmoTab.app", symlinks=True)
        # The Qt frameworks contain symlinks that zipfile would flatten.
        subprocess.run(["ditto", "-c", "-k", str(folder), str(DIST / "HarmoTab-macOS-arm64.zip")],
                       check=True)
    elif sys.platform == "win32" and arch == "amd64":
        shutil.copy2(DIST / "HarmoTab.exe", folder)
        shutil.make_archive(str(DIST / "HarmoTab-Windows-x64"), "zip", folder)
    elif sys.platform.startswith("linux") and arch == "x86_64":
        shutil.copy2(DIST / "HarmoTab", folder)
        shutil.make_archive(str(DIST / "HarmoTab-Linux-x64"), "gztar", folder)
    else:
        raise RuntimeError(f"Unsupported release platform: {sys.platform} {arch}")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        archive(Path(tmp))
