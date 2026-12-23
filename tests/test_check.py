"""Every recording and setup in the repository plays back, and the check notices what does not belong there."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from devices.octo.reports import sealed
from virtual_devices import reactions, recorded, setups
from virtual_devices.__main__ import main
from virtual_devices.check import check, check_setup
from virtual_devices.recorded import FIXTURES

BY_HAND = {"golden", "octo-1021"}


class Repository(unittest.TestCase):
    def test_every_recording_plays_back(self):
        folders = [path for path in FIXTURES.iterdir() if path.is_dir() and path.name not in BY_HAND]
        self.assertEqual({path.name for path in folders}, {path.name for path in recorded.recordings().values()})
        for folder in folders:
            with self.subTest(folder.name):
                self.assertGreater(check(folder)["status reports"], 0)

    def test_every_setup_names_recorded_devices(self):
        for path in setups.FOLDER.glob("*.json"):
            with self.subTest(path.name):
                check_setup(path)
                setups.specs(path.stem)


class Copy(unittest.TestCase):
    """A copy of the recorded OCTO that each test changes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.folder = self.root / "octo-1020"
        shutil.copytree(FIXTURES / "octo-1020", self.folder)

    def about(self, **new):
        (self.folder / "device.json").write_text(json.dumps(recorded.described(self.folder) | {"format": 2, "made_with": "a test"} | new))

    def test_a_format_2_folder_passes_and_the_command_says_what_it_checked(self):
        self.about()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["check", str(self.folder)]), 0)
        self.assertIn("242 status reports", out.getvalue())

    def test_a_real_serial_number_is_found_wherever_it_shows(self):
        path = self.folder / "status.jsonl"
        lines = path.read_text().splitlines()
        at, what = json.loads(lines[60])
        lines[60] = json.dumps([at, [[5, "0007"], *what]])
        path.write_text("\n".join(lines) + "\n")
        with self.assertRaisesRegex(ValueError, "another serial number"):
            check(self.folder)

    def test_a_file_that_does_not_belong_there_is_named(self):
        (self.folder / "read.json").write_text("{}")
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["check", str(self.folder)]), 1)
        self.assertIn("read.json does not belong in a recording", out.getvalue())

    def test_a_field_that_does_not_count_on_is_no_counter(self):
        self.about(counters=[{"offset": 0x45, "size": 2, "step_ms": 100}])
        with self.assertRaisesRegex(ValueError, "69 does not count on"):
            check(self.folder)

    def steps(self):
        """What a test of the first output would write. The answers are made up, the reports are the recorded ones."""
        settings, status = recorded.features(self.folder)[3], [data for _, data in recorded.statuses(self.folder)]
        changed = bytearray(settings)
        changed[85:87] = (5000).to_bytes(2, "big")
        changed, limited = sealed(changed), bytearray(changed)
        limited[85:87] = (4000).to_bytes(2, "big")
        return [reactions.Step("steps", 1, 0, "feature", changed, "ok", 9, changed, [(310, status[0]), (1320, status[1])]),
                reactions.Step("range", 1, 4000, "feature", changed, "ok", 9, sealed(limited), [(300, status[1])]),
                reactions.Step("feed", 1, 9000, "bulk", sealed(b"\x04" + bytes(50)), "refused", 2, None, []),
                reactions.Step("restore", 1, 12000, "feature", settings, "none", 1000, settings, [(80, status[2])])]

    def test_reactions_are_read_back_as_they_were_written(self):
        steps = self.steps()
        reactions.write(self.folder, steps, "0.6.0", "2026-12-23")
        self.assertEqual(reactions.read(self.folder), ({"reactions": 1, "collector": "0.6.0", "recorded": "2026-12-23"}, steps))
        lines = [json.loads(line) for line in (self.folder / "reactions.jsonl").read_text().splitlines()]
        old = recorded.features(self.folder)[3][85:87].hex()
        self.assertEqual([lines[1]["write"]["runs"], lines[1]["read"], lines[3]["read"]], [[[85, old, "1388"]], "same", "none"])
        self.assertEqual(lines[2]["status"], [[300, []]])
        self.assertEqual(check(self.folder)["reactions"], 4)

    def test_a_reaction_that_does_not_fit_the_folder_is_refused(self):
        reactions.write(self.folder, self.steps(), "0.6.0", "2026-12-23")
        path = self.folder / "reactions.jsonl"
        good = path.read_text()
        old = recorded.features(self.folder)[3][85:87].hex()
        for wrong in (good.replace('"steps"', '"factory-reset"'), good.replace(f'"{old}"', '"ffff"'), good.replace('"refused"', '"maybe"')):
            self.assertNotEqual(wrong, good)
            path.write_text(wrong)
            with self.assertRaisesRegex(ValueError, "reactions.jsonl line"):
                check(self.folder)


class Setup(unittest.TestCase):
    def test_a_persons_run_is_served_together(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "octo-1020+vision-1018.json"
            path.write_text(json.dumps({
                "format": 1, "recorded": "2026-12-23", "collector": "0.6.0", "system": "linux",
                "devices": [{"folder": "octo-1020", "outputs": ["fan", "fan", "empty", "unsure", "fan", "fan", "empty", "pump"]},
                            {"folder": "vision-1018", "said": {"display": "a clock"}}],
                "aquabus": [{"from": 1, "to": 0, "said": "yes"}]}))
            check_setup(path)
            with mock.patch.object(setups.names, "__defaults__", (Path(folder),)), \
                    mock.patch.object(setups.specs, "__defaults__", (Path(folder),)):
                self.assertIn(path.stem, setups.names())
                from virtual_devices.lab import lab
                with lab(Path(folder) / "lab", [], setup=path.stem) as records:
                    self.assertEqual([r["recording"] for r in records], ["octo-1020", "vision-1018"])
            other = path.with_name("vision-1018.json")
            path.rename(other)
            with self.assertRaisesRegex(ValueError, "not named after its folders"):
                check_setup(other)


if __name__ == "__main__":
    unittest.main()
