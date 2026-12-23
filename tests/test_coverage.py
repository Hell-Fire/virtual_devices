"""Catalogue checks using the public meter recordings from #12 and #15 and synthetic edits."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from virtual_devices import coverage, recorded
from virtual_devices.__main__ import main


class Catalogue(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.meter = self.copy("highflow-1017")

    def copy(self, name):
        return shutil.copytree(recorded.FIXTURES / name, self.root / name)

    def test_unseen_models_and_disjoint_ranges(self):
        one = coverage.generate(self.root)
        self.assertIn("First recording", one)
        self.assertIn("external temperature probe", one)
        self.assertNotIn("50 to 150 l/h", one)
        self.copy("highflow-1017-2")
        both = coverage.generate(self.root)
        self.assertIn("50 to 150 l/h", both)
        self.assertIn("178.7–179 l/h", both)
        self.assertIn("32.7–32.8 l/h", both)
        self.assertNotIn("32.7–179", both)
        self.assertIn("-1.40 °C", both)

    def test_filled_gaps_disappear_and_private_text_stays_out(self):
        self.copy("highflow-1017-2")
        frames = recorded.statuses(self.meter)
        with (self.meter / "status.jsonl").open("w") as out:
            for at, frame in frames:
                data = bytearray(frame)
                data[81:83] = (800).to_bytes(2, "big")
                data[87:89] = (2400).to_bytes(2, "big")
                print(json.dumps([at, data.hex()]), file=out)
        (self.meter / "pages.jsonl").write_text('{"page":"Private Label"}\n')
        (self.meter / "settings.jsonl").write_text('{"label":"Private Label"}\n')
        (self.meter / "session.json").write_text('{"comment":"Private Label"}')
        text = coverage.generate(self.root)
        for item in ("Private Label", "10000-00001", "external temperature probe", "50 to 150 l/h",
                     "Windows software pages"):
            self.assertNotIn(item, text)
        self.assertIn("External probe — 24 °C", text)

    def test_manual_dump_separate_and_unknown_fields_open(self):
        self.copy("vision-1018")
        self.assertIn("Readings remain **open**", coverage.generate(self.root))
        self.assertNotIn("Earlier OCTO", coverage.generate(self.root))
        self.copy("octo-1021")
        self.assertIn("Earlier OCTO evidence", coverage.generate(self.root))

    def test_write_verify_and_stale_detection(self):
        path = self.root / "catalogue.md"
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(coverage.run(check=True, path=path), 1)
            self.assertEqual(coverage.run(write=True, path=path), 0)
            self.assertEqual(coverage.run(check=True, path=path), 0)
            path.write_text("old")
            self.assertEqual(coverage.run(check=True, path=path), 1)
        self.assertEqual(path.read_text(), "old")

    def test_command_is_deterministic_and_separates_reactions_from_controls(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["coverage"]), 0)
        self.assertEqual(out.getvalue(), coverage.generate())
        self.assertIn("Only separate reaction files", out.getvalue())
        self.assertNotIn("10000-00001", out.getvalue())
