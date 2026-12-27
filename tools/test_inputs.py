"""Offline guardrail tests. Uses synthetic bytes only."""
from pathlib import Path
import tempfile
import unittest
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_lift
import conformance
import mission


class Inputs(unittest.TestCase):
    def test_marker_sequence(self):
        frame = [0] * (640 * 480)
        self.assertEqual(mission.check_order(frame, 'scene'), [])
        with self.assertRaises(ValueError):
            mission.check_order(frame, 'selected')
        for target, step in ((mission.START, 'selected'), (mission.GOAL, 'moved')):
            frame = [0] * (640 * 480)
            x, y = target
            for row in ((0, 31) if mission.CI else range(5)):
                pos = (y + row)*640 + x
                frame[pos:pos + 32] = [0xffffff if mission.CI else 0x009000] * 32
            self.assertEqual(mission.check_order(frame, step), [target])
            with self.assertRaises(ValueError):
                mission.check_order(frame, 'moved' if step == 'selected' else 'selected')

    def test_work_outside_checkout(self):
        with self.assertRaises(SystemExit):
            run_lift.external(run_lift.ROOT / 'build')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            (path / '.git').touch()
            with self.assertRaises(SystemExit):
                run_lift.external(path / 'generated')

    def test_wrong_executable(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            fake = path / run_lift.PROFILE['exe']
            fake.write_bytes(bytes(run_lift.PROFILE['size']))
            with self.assertRaisesRegex(SystemExit, 'unsupported revision'):
                run_lift.get_input(path, path)

    def test_wrong_toolkit_zip(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            archive = path / 'fake.zip'
            archive.write_bytes(b'fake')
            with self.assertRaisesRegex(SystemExit, 'checksum'):
                run_lift.get_toolkit(path, archive)

    def test_startup(self):
        profile = dict(id='test', entry=1, winmain=3, startup_seeds=[2])
        info = dict(game='test', dispatch=3, entry=1, winmain=3, calls=3)
        lift = dict(imports=5, dispatch=3)
        bind = '[bind] 0x00400000: 2 native, 0 guest, 3 shimmed, 0 unresolved'
        args = (profile, lift, info)
        self.assertEqual(conformance.check_boot(*args, bind, [1, 2, 3])['unique'], 3)
        with self.assertRaises(ValueError):
            conformance.check_boot(*args, bind + '\nICALL: unresolved VA', [1, 2, 3])
        for bad in ([1, 4, 3], [1, 2], [1, 3, 2], [1, 3, 3], [4, 2, 3]):
            with self.assertRaises(ValueError):
                conformance.check_boot(*args, bind, bad)


if __name__ == '__main__':
    unittest.main()
