# SPDX-License-Identifier: MIT
"""Exercise the installer with tiny synthetic files. No disc or compiler required."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
import launch


class Launcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = launch.external(Path(tmp.name))
        self.work = self.home / "Build One"
        for sub in ("data", "input", "build"):
            (self.work / sub).mkdir(parents=True)
        (self.work / "lift.json").write_bytes((launch.ROOT / "baseline.json").read_bytes())
        self.player = self.work / launch.PLAYER
        self.player.write_bytes(b"test player, never executed")
        self.exe = self.work / launch.EXE
        self.exe.write_bytes(b"stub")
        self.data = self.work / "data" / "test.dat"
        self.data.write_bytes(b"data")
        for target, values in [
            (launch.PROFILE, {"size": 4, "sha256": launch.checksum(self.exe)}),
            (launch.stage_disc.FILES, {launch.GAME: {"test.dat": 4}}),
            (launch.stage_disc.EXPECTED, {"test.dat": launch.checksum(self.data)}),
        ]:
            edit = patch.dict(target, values)
            edit.start()
            self.addCleanup(edit.stop)
        self.saved = launch.inspect_build(self.work)
        launch.save_state(self.home, self.saved)

    def test_offline_reuse(self):
        with patch.object(launch, "invoke", side_effect=AssertionError("unexpected setup")):
            self.assertEqual(launch.installed(self.home), self.saved)
            self.assertEqual(launch.installed(self.home, full=True), self.saved)

    def test_changed_player(self):
        self.player.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            launch.installed(self.home)

    def test_changed_exe(self):
        self.exe.write_bytes(b"Stub")
        with self.assertRaises(ValueError):
            launch.installed(self.home)

    def test_verification(self):
        self.data.write_bytes(b"Data")
        # Routine play checks data lengths. Full verification also hashes every archive.
        self.assertEqual(launch.installed(self.home), self.saved)
        with self.assertRaises(ValueError):
            launch.installed(self.home, full=True)
        self.data.write_bytes(b"cut")
        with self.assertRaises(ValueError):
            launch.installed(self.home)

    def test_bad_install(self):
        for record in ([], {"work": "."}, dict(self.saved, game="unrelated"),
                       dict(self.saved, version=0), dict(self.saved, player_sha256="")):
            launch.save_state(self.home, record)
            with self.assertRaises(ValueError):
                launch.installed(self.home)

    def test_failed_replacement_preserves_install(self):
        before = (self.home / "install.json").read_bytes()
        with patch.object(launch.os, "replace", side_effect=OSError("write error")):
            with self.assertRaises(OSError):
                launch.save_state(self.home, {})
        self.assertEqual((self.home / "install.json").read_bytes(), before)
        self.assertFalse(list(self.home.glob("*.tmp")))

    def test_wrong_lift(self):
        (self.work / "lift.json").write_text(json.dumps({"game": "different"}))
        with self.assertRaises(ValueError):
            launch.inspect_build(self.work)

    def test_build_locations(self):
        (self.home / ".git").touch()
        for folder in (launch.ROOT / "game", self.work):
            with self.assertRaises(ValueError):
                launch.external(folder)
        launch.player_path(Path("x" * 180))
        for folder in ("x" * 181, "a%b", "café"):
            with self.assertRaises(ValueError):
                launch.player_path(Path(folder))

    @unittest.skipUnless(os.name == "nt", "Windows session lock")
    def test_second_instance(self):
        with launch.session(self.home):
            with self.assertRaises(ValueError):
                with launch.session(self.home):
                    self.fail("two sessions")
        with launch.session(self.home):
            pass


if __name__ == "__main__":
    unittest.main()
