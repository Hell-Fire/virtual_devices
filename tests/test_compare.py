"""Review the two high flow NEXT recordings from #12 and #15, and altered copies of the first."""

import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from virtual_devices import compare, recorded
from virtual_devices.__main__ import main

FIRST = recorded.FIXTURES / "highflow-1017"
SECOND = recorded.FIXTURES / "highflow-1017-2"


class Compare(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / "base"
        self.current = self.root / "current"
        self.first = shutil.copytree(FIRST, self.base / FIRST.name)
        shutil.copytree(self.base, self.current)

    def copy(self, unit=2, firmware=1017):
        new = shutil.copytree(FIRST, self.current / recorded.folder_name("highflow", firmware, unit))
        info = recorded.described(new) | {"format": 2, "unit": unit, "firmware": firmware, "made_with": "test"}
        (new / "device.json").write_text(json.dumps(info))
        return new

    def report(self, blocked=False):
        lines, failed = compare.changes(self.base, self.current)
        self.assertEqual(failed, blocked, lines)
        return "\n".join(lines)

    def test_two_meters_and_command(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["compare", str(SECOND), "--base", str(self.base)]), 0)
        report = out.getvalue()
        for expected in ("1 existing", "USB descriptors: same", "Report layout: same", "217/682",
                         "178.7–179 l/h → 32.7–32.8 l/h", "1011 → 1009 ms", "KEEP"):
            self.assertIn(expected, report)

    def test_duplicate_even_with_another_unit_and_readme(self):
        new = self.copy()
        (new / "README.md").write_text("another unit")
        self.assertIn("exact duplicate", self.report(True))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["compare", str(new), "--base", str(self.base)]), 1)

    def test_compares_new_units_to_each_other(self):
        self.copy(1, 1018)
        self.assertIn("new firmware", self.report())
        self.copy(2, 1018)
        self.assertIn("exact duplicate", self.report(True))

    def test_overwrite_deletion_and_supplement(self):
        old = self.current / FIRST.name
        self.assertIn("No recording changes", self.report())
        (old / "pages.jsonl").write_text('{"page":"example"}\n')
        self.assertIn("supplement", self.report())
        (old / "status.jsonl").write_bytes((SECOND / "status.jsonl").read_bytes())
        self.assertIn("replaced", self.report(True))
        shutil.rmtree(old)
        self.assertIn("removed", self.report(True))

    def test_private_fields_counters_and_small_variations_do_not_add_coverage(self):
        new = self.copy()
        for name in ("feature-08.bin", "feature-0c.bin", "string3.bin"):
            (new / name).write_bytes(b"private")
        path = new / "status.jsonl"
        lines = path.read_text().splitlines()
        at, whole = json.loads(lines[0])
        data = bytearray.fromhex(whole)
        data[0x14] ^= 1
        data[0x52] += 1
        lines[0] = json.dumps([at + 1, data.hex()])
        path.write_text("\n".join(lines))
        report = self.report()
        self.assertIn("REVIEW", report)
        self.assertNotIn("private", report)
        (new / "reactions.jsonl").write_text("private")
        self.assertIn("KEEP", self.report())
        self.assertIn("reactions.jsonl: added", self.report())

    def test_sensor_appears(self):
        new = self.copy()
        path = new / "status.jsonl"
        lines = path.read_text().splitlines()
        at, whole = json.loads(lines[0])
        data = bytearray.fromhex(whole)
        data[0x57:0x59] = (2300).to_bytes(2, "big")
        lines[0] = json.dumps([at, data.hex()])
        path.write_text("\n".join(lines))
        self.assertIn("External probe: absent → 23 °C", self.report())
        self.assertIn("KEEP", self.report())

    def test_new_model_and_unknown_readings(self):
        vision = recorded.FIXTURES / "vision-1018"
        shutil.copytree(vision, self.current / vision.name)
        self.assertIn("new model", self.report())
        other = shutil.copytree(vision, self.current / "vision-1018-2")
        info = recorded.described(other) | {"format": 2, "unit": 2, "made_with": "test"}
        (other / "device.json").write_text(json.dumps(info))
        (other / "status.jsonl").write_text((vision / "status.jsonl").read_text().rstrip())
        self.assertIn("not decoded", self.report())
        self.assertIn("REVIEW", self.report())

    def test_original_submission_would_have_blocked(self):
        old = self.current / FIRST.name
        (old / "feature-03.bin").write_bytes((SECOND / "feature-03.bin").read_bytes())
        self.assertIn("BLOCK", self.report(True))
        lines, failed = compare.compare(old, self.base)
        self.assertTrue(failed)
        self.assertIn("overwrite", lines[-1])

    def test_different_descriptor_and_period(self):
        new = self.copy()
        (new / "bos.bin").write_bytes(b"changed")
        info = recorded.about(new)
        info["status"]["period_ms"] = 500
        (new / "device.json").write_text(json.dumps(info))
        report = self.report()
        self.assertIn("USB descriptors: different", report)
        self.assertIn("1011 → 500 ms", report)
        self.assertIn("KEEP", report)
