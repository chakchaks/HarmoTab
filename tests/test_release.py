"""Build input checks that don't require PyInstaller or a physical device."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import build_release


class BuildInputTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.assets = Path(tmp.name)

    def test_missing_or_unresolved_lfs_bank_stops_the_build(self):
        with self.assertRaisesRegex(FileNotFoundError, "git lfs"):
            build_release.soundfonts(self.assets)
        bank = self.assets / "FluidR3_GM.sf2"
        bank.write_bytes(b"version https://git-lfs.github.com/spec/v1\n")
        with self.assertRaisesRegex(ValueError, "git lfs"):
            build_release.soundfonts(self.assets)
        bank.write_bytes(b"RIFF\0\0\0\0sfbk")
        self.assertEqual(build_release.soundfonts(self.assets), [bank])

    def test_local_windows_dependencies_do_not_trigger_a_download(self):
        dlls = self.assets / "fluidsynth_bin"
        dlls.mkdir()
        (dlls / "helper.dll").touch()
        with patch("build_release.urlopen") as fetch:
            with self.assertRaises(FileNotFoundError):
                build_release.windows_dlls(self.assets, self.assets)
            (dlls / "libfluidsynth-3.dll").touch()
            self.assertEqual(build_release.windows_dlls(self.assets, self.assets), sorted(dlls.iterdir()))
            fetch.assert_not_called()

    def test_windows_archive_is_checked_before_extraction(self):
        with patch("build_release.urlopen") as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = b"not the pinned archive"
            with self.assertRaisesRegex(ValueError, "checksum"):
                build_release.windows_dlls(self.assets, self.assets)
        self.assertFalse(list(self.assets.rglob("*.dll")))
