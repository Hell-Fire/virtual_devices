import contextlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from devices.octo import fixture
from devices.octo.reports import SAVE_REPORT, sealed
from recorder import Stop, __main__ as command, session
from recorder.bridge import Bridge, Source
from recorder.pack import SERIAL, check, pack
from recorder.read import read
from recorder.rehearsal import VirtualUsb
from recorder.session import earlier, offers
from recorder.usbfs import Found, Usb, reports
from recorder.walk import Walker, controls, difference
from virtual_devices import recorded
from virtual_devices.recorded import FIXTURES

OCTO = Found(Path("/nowhere"), 0xF011, "OCTO", Path("/nowhere"))


def setup(request_type, request, value, index, length):
    return struct.pack("<BBHHH", request_type, request, value, index, length)


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.usb = VirtualUsb("octo", 7)
        self.addCleanup(self.usb.close)
        self.bridge = Bridge(Source(self.usb))
        self.addCleanup(self.bridge.close)

    def test_nothing_the_guest_writes_reaches_the_device(self):
        before = self.usb.read(0xA1, 1, 0x303, 1, 1631), self.usb.read(0xA1, 1, 0x308, 1, 1013)
        settings, names = bytearray(before[0]), bytearray(before[1])
        settings[88] ^= 1
        names[10] ^= 1
        for request, data in (
            (setup(0x21, 9, 0x303, 1, 1631), sealed(bytes(settings))),
            (setup(0x21, 9, 0x308, 1, 1013), sealed(bytes(names))),
            (setup(0x21, 9, 0x202, 1, 11), SAVE_REPORT),
            (setup(0x21, 9, 0x302, 1, 11), SAVE_REPORT),
            (setup(0x21, 9, 0x205, 1, 64), bytes(64)),
            (setup(0x21, 10, 0, 1, 0), b""),
            (setup(0x40, 7, 0, 7, 4), b"abcd"),
            (setup(0x00, 9, 1, 0, 0), b""),
        ):
            self.assertEqual(self.bridge.control(request, data).kind, "ok")
        for data in (b"\xc8\x64", b"\x04" + bytes(50), b"\x0a" + bytes(80)):
            self.assertEqual(self.bridge.bulk_out(2, data).kind, "ok")
        self.bridge.reset()
        self.assertEqual(self.usb.written, [])
        self.assertEqual((self.usb.read(0xA1, 1, 0x303, 1, 1631), self.usb.read(0xA1, 1, 0x308, 1, 1013)), before)

    def test_the_guest_reads_its_own_change_until_it_is_forgotten(self):
        ask = setup(0xA1, 1, 0x303, 1, 1631)
        before = self.bridge.control(ask).data
        after = bytearray(before)
        after[88] ^= 1
        after = sealed(bytes(after))
        self.bridge.control(setup(0x21, 9, 0x303, 1, 1631), after)
        self.assertEqual(self.bridge.control(ask).data, after)
        self.assertEqual(self.bridge.events[-1][1:], ("report", 3, after))
        self.bridge.restore()
        self.assertEqual(self.bridge.control(ask).data, before)

    def test_only_descriptors_and_listed_reports_are_read_from_the_device(self):
        asked, read = [], self.usb.read
        self.usb.read = lambda *args, **more: asked.append(args) or read(*args, **more)
        self.assertEqual(self.bridge.control(setup(0xC0, 7, 0, 7, 178)).data[:2], b"\x0a\0")
        for request in (setup(0xC0, 0x40, 0, 7, 8), setup(0xC0, 0x40, 0, 0, 8), setup(0xA1, 9, 0x303, 1, 8), setup(0xA1, 1, 0x377, 1, 8),
                        setup(0xA1, 1, 0x303, 0, 8), setup(0xA2, 1, 0x303, 1, 8), setup(0x80, 11, 0, 0, 1)):
            self.assertEqual(self.bridge.control(request).kind, "stall")
        for value, index, length in ((0x100, 0, 18), (0x200, 0, 9), (0x303, 0x409, 255), (0x2200, 1, 60), (0xF00, 0, 5)):
            self.assertGreater(len(self.bridge.control(setup(0x81 if value == 0x2200 else 0x80, 6, value, index, length)).data), 4)
        for value in (0x377, 0x7F00, 0x201):
            self.assertEqual(self.bridge.control(setup(0x80, 6, value, 0, 9)).kind, "stall")
        self.assertEqual(asked, [])
        self.assertEqual(len(self.bridge.control(setup(0xA1, 1, 0x101, 1, 8)).data), 8)
        self.assertEqual(asked, [(0xA1, 1, 0x101, 1, 327)])

    def test_status_reaches_the_guest_whole(self):
        self.bridge.run()
        for _ in range(60):
            if self.bridge.waiting.get(0x83):
                break
            self.bridge._stop.wait(0.05)
        with self.bridge.lock:
            data = b""
            while (reply := self.bridge.interrupt_in(0x83, 64)) and reply.data:
                data += reply.data
        self.assertEqual((len(data), data[0]), (327, 1))


class UsbTest(unittest.TestCase):
    def test_the_usb_layer_refuses_to_write(self):
        usb = Usb.__new__(Usb)
        with self.assertRaises(PermissionError):
            usb.read(0x21, 9, 0x303, 1, 0)
        with self.assertRaises(PermissionError):
            usb.receive(0x02, 64)

    def test_report_sizes_come_from_the_descriptor(self):
        self.assertEqual(reports(fixture("hid-report-descriptor-hidraw5.bin")),
                         {(1, 1): 327, (2, 2): 11, (3, 3): 1631, (3, 8): 1013})


class PackTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.raw = self.root / "raw"
        with VirtualUsb("octo", 7) as usb:
            read(Source(usb), OCTO, self.raw, 0.3)

    def test_a_recording_plays_back_without_the_serial(self):
        base = (self.raw / "feature-03.bin").read_bytes()
        old, new = base[88:90].hex(), "0064"
        (self.raw / "walk.json").write_text(json.dumps({
            "software": "X.96", "save_kind": "output", "opening": [], "commands": {}, "corrections": {}, "skipped": [],
            "pages": [{"name": "System", "rows": [["text", "10000-00007", 1, 2, 3, 4]]}], "dialogs": [],
            "controls": [{"page": "Fans", "kind": "number", "section": "Fan setup", "label": "Name of 10000-00007",
                          "steps": [{"to": "100", "bytes": {"3": [[88, old, new]]}}]}]}))
        made = pack(self.raw, self.root / "out")
        self.assertEqual(made.name, "octo-1021")
        self.assertEqual(check(made), {"reports": 2, "writes": 1})
        for path in made.iterdir():
            self.assertNotIn(b"10000-00007", path.read_bytes())
            self.assertNotIn("10000-00007".encode("utf-16-le"), path.read_bytes())
        self.assertTrue(all(status[3:7] == struct.pack(">HH", 10000, 1) for _, status in recorded.statuses(made)))

    def test_a_hidden_name_keeps_the_checksum_valid(self):
        names = bytearray((self.raw / "feature-08.bin").read_bytes())
        names[3:10] = b"My Loop"
        (self.raw / "feature-08.bin").write_bytes(sealed(bytes(names)))
        made = pack(self.raw, self.root / "out", hide=["My Loop"])
        self.assertNotIn(b"My Loop", (made / "feature-08.bin").read_bytes())
        self.assertEqual(check(made)["reports"], 2)

    def test_other_models_are_recorded_and_played_back(self):
        for key in ("d5next", "leakshield", "highflow"):
            with self.subTest(key):
                raw = self.root / key
                with VirtualUsb(key, 7) as usb:
                    read(Source(usb), Found(Path("/nowhere"), usb.model.model["pid"], key, Path("/nowhere")), raw, 0.3)
                made = pack(raw, self.root / "out")
                self.assertEqual(made.name.partition("-")[0], key)
                self.assertGreater(len(recorded.statuses(made)), 0)

    def test_a_hidden_name_leaves_no_part_in_the_recorded_changes(self):
        names = bytearray((self.raw / "feature-08.bin").read_bytes())
        names[3:27] = b"Terence".ljust(24, b"\0")
        (self.raw / "feature-08.bin").write_bytes(sealed(bytes(names)))
        (self.raw / "walk.json").write_text(json.dumps({
            "pages": [{"name": "Fans", "of": "Terence", "rows": [["item", "Terence", 1, 2, 3, 4]]}], "dialogs": [], "controls": [
                {"page": "Fans", "of": "Terence", "kind": "text", "label": "Name", "from": "Terence",
                 "steps": [{"to": "Test", "bytes": {"8": [[5, b"rence".hex(), b"st\0\0\0".hex()]]}}]}]}))
        made = pack(self.raw, self.root / "out", hide=["Terence"])
        self.assertEqual(check(made)["writes"], 1)
        for path in made.iterdir():
            text = path.read_bytes()
            for part in (b"Terence", b"rence"):
                self.assertNotIn(part, text)
                self.assertNotIn(part.hex().encode(), text)

    def test_a_private_name_the_owner_typed_is_not_packed_until_it_is_hidden(self):
        clean = (self.raw / "feature-08.bin").read_bytes()
        for name in ("Ben's loop", "ben@example.org", "Ben".encode("utf-16-le").decode()):
            with self.subTest(name), mock.patch("getpass.getuser", lambda: "ben"):
                names = bytearray(clean)
                names[3:27] = name.encode().ljust(24, b"\0")
                (self.raw / "feature-08.bin").write_bytes(sealed(bytes(names)))
                with self.assertRaises(ValueError) as refused:
                    pack(self.raw, self.root / "out")
                hide = str(refused.exception).split('"')[1]
                self.assertNotIn(hide.encode(), (pack(self.raw, self.root / "out", hide=[hide]) / "feature-08.bin").read_bytes())

    def test_a_private_name_in_a_field_the_walk_did_not_use_is_noticed(self):
        rows = [["text", "Device description", 1, 2, 3, 4, {"value": "Ben's loop", "off": True}]]
        (self.raw / "walk.json").write_text(json.dumps({"pages": [{"name": "System", "rows": rows}], "dialogs": [], "controls": []}))
        with mock.patch("getpass.getuser", lambda: "ben"):
            with self.assertRaisesRegex(ValueError, "--hide"):
                pack(self.raw, self.root / "out")
            made = pack(self.raw, self.root / "out", hide=["Ben"])
        self.assertNotIn("Ben", (made / "pages.jsonl").read_text())


class SendTest(unittest.TestCase):
    def test_a_pull_request_holds_one_commit_with_only_the_recording(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        work, local, fork = root / "work", root / "work/local", root / "fork.git"

        def git(*args, at=work):
            return subprocess.run(["git", "-C", at, *args], check=True, capture_output=True, text=True).stdout.strip()

        (root / "gh").write_text(f"""#!/bin/sh
case "$1 $2" in
  "api user") echo '{{"login": "someone", "id": 5}}' ;;
  "pr list") echo "$([ -f {root}/pr ] && echo '[{{"url": "the pull request"}}]' || echo '[]')" ;;
  "pr create") echo "$@" > {root}/pr; echo "the pull request" ;;
esac
""")
        (root / "gh").chmod(0o755)
        raw, other = local / "f011-1", local / "f011-2"
        for number, place in ((7, raw), (8, other)):
            with VirtualUsb("octo", number) as usb:
                read(Source(usb), OCTO, place, 0.3)
        (raw / "walk.json").write_text(json.dumps({"pages": [], "dialogs": [], "controls": []}))
        names = bytearray((raw / "feature-08.bin").read_bytes())
        names[3:13] = "Jos\u00e9s PC".encode().ljust(10, b"\0")
        (raw / "feature-08.bin").write_bytes(sealed(bytes(names)))
        (work / "notes.txt").write_text("private")
        subprocess.run(["git", "init", "-q", "--bare", fork], check=True)
        git("init", "-q")
        git("-c", "user.name=a", "-c", "user.email=a@b", "commit", "-q", "--allow-empty", "-m", "start")
        base = git("rev-parse", "HEAD")
        more = {"PATH": f"{root}:{os.environ['PATH']}", "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{fork}.insteadOf",
                "GIT_CONFIG_VALUE_0": "https://github.com/someone/virtual_devices.git"}
        with mock.patch.dict(os.environ, more), mock.patch.multiple(
                command, ROOT=work, LOCAL=local, STATE=local / "state.json", LOG=local / "log.txt"), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            command.finish(command.recorded())
            command.send()
            command.finish(command.recorded(), ["Jos\u00e9s PC"])
            command.finish(command.recorded())
            command.send()
            page = work / "fixtures/octo-1021/README.md"
            page.write_text(page.read_text() + "10000-00007")
            self.assertRaisesRegex(ValueError, "private value", command.send)
        self.assertEqual(out.getvalue().count("the pull request\n"), 2)
        branch = "devices/octo-1021"
        self.assertEqual(git("log", "--format=%an <%ae> %s", f"{base}..{branch}", at=fork),
                         "someone <5+someone@users.noreply.github.com> Devices: recordings of OCTO 1021")
        self.assertEqual({Path(p).parent.as_posix() for p in git("ls-tree", "-r", "--name-only", branch, at=fork).splitlines()},
                         {"fixtures/octo-1021"})
        self.assertIn("settings.jsonl", git("ls-tree", "-r", "--name-only", branch, at=fork))
        self.assertNotIn("Jos".encode(), subprocess.run(["git", "-C", fork, "show", f"{branch}:fixtures/octo-1021/feature-08.bin"],
                                                       check=True, capture_output=True).stdout)
        self.assertEqual(git("rev-parse", "HEAD"), base)
        self.assertEqual(git("diff", "--cached", "--name-only"), "")


class StopTest(unittest.TestCase):
    def test_stop_ends_a_running_recorder_in_order(self):
        with tempfile.TemporaryDirectory() as folder:
            code = ("import signal, sys, time; from pathlib import Path; from recorder import __main__ as r\n"
                    f"r.LOCAL = Path({folder!r}); r.STATE = r.LOCAL / 'state.json'\n"
                    "def run(args):\n try: print('runs', flush=True); time.sleep(60)\n finally: print('unplugged', flush=True)\n"
                    "r.run = run; r.main([])")
            process = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, cwd=command.ROOT)
            self.assertEqual(process.stdout.readline(), "runs\n")
            with mock.patch.object(command, "LOCAL", Path(folder)), contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch("recorder.guest.left_over", lambda: None):
                command.main(["stop"])
            self.assertEqual(process.communicate(timeout=10)[0], "unplugged\n")


class DevicesTest(unittest.TestCase):
    def test_a_device_that_cannot_be_finished_does_not_hold_up_the_others(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        local, walked = Path(folder.name), []
        names = "VISION", "D5 NEXT", "LEAKSHIELD"
        owned = [Found(Path(name), n, name, Path("/nowhere"), name) for n, name in enumerate(names)]

        def reads(source, device, place):
            if device.name == "VISION":
                raise Stop("no status report")
            place.mkdir()
            (place / "read.json").write_text("{}")

        def records(device, place, say):
            walked.append(device.name)
            if device.name == "D5 NEXT":
                raise Stop("the pages stay locked")
            raise ConnectionError("the desktop helper closed the connection")

        with mock.patch.multiple(command, LOCAL=local, STATE=local / "state.json", LOG=local / "log.txt", read=reads,
                                 devices=lambda: owned, Usb=mock.MagicMock()), \
                mock.patch.multiple("recorder.guest", missing=list, free_mb=lambda: 10**6, done=lambda name: True), \
                mock.patch("recorder.bridge.Source"), mock.patch.object(session, "record", records), \
                contextlib.redirect_stdout(io.StringIO()) as shown, self.assertRaisesRegex(Stop, "^D5 NEXT: the pages stay locked\n\nLEAKSHIELD: the connection to the Windows guest broke"):
            command.run(mock.Mock(agree=True, hide=[]))
        self.assertEqual(walked, ["D5 NEXT", "LEAKSHIELD"])
        self.assertIn("no status report", shown.getvalue())


class RecordingsTest(unittest.TestCase):
    def test_every_recording_plays_back(self):
        for path in FIXTURES.glob("*/device.json"):
            with self.subTest(path.parent.name):
                check(path.parent)
                self.assertGreater(len(recorded.statuses(path.parent)), 0)
                serial = recorded.RecordedDescriptors(SERIAL, recorded.build(path.parent)).strings
                raw = (path.parent / "usb-descriptors.bin").read_bytes()
                self.assertEqual((path.parent / f"string{raw[16]}.bin").read_bytes(), serial[raw[16]])


class WalkTest(unittest.TestCase):
    def row(self, depth, kind, cls, name="", box=None, id_="", **more):
        return dict(d=depth, w=0, type=kind, id=id_, name=name, on=True, off=False, box=box, **{"class": cls}, **more)

    def test_a_field_gets_the_label_next_to_it(self):
        rows = [self.row(0, "Custom", "ContentTitle", box=[313, 868, 930, 30]),
                self.row(1, "Text", "TextBlock", "Fan setup", [328, 873, 65, 20]),
                self.row(0, "Text", "TextBlock", "Minimum power in %", [328, 1062, 115, 15]),
                self.row(0, "Custom", "NumericBox", box=[453, 1056, 55, 25]),
                self.row(1, "Edit", "TextBox", box=[455, 1058, 36, 21], value="3"),
                self.row(0, "Custom", "NumericBox", box=[1026, 1056, 55, 25]),
                self.row(1, "Edit", "TextBox", box=[1028, 1058, 36, 21], value="100"),
                self.row(0, "Text", "TextBlock", "Maximum power", [1091, 1062, 90, 15])]
        self.assertEqual([(c.section, c.kind, c.label, c.value) for c in controls(rows)],
                         [("Fan setup", "number", "Minimum power in %", "3"), ("Fan setup", "number", "Maximum power", "100")])

    def test_a_field_below_its_label_gets_the_nearest_one(self):
        rows = [self.row(0, "Text", "TextBlock", "Temperature", [364, 386, 68, 15]),
                self.row(0, "Custom", "NumericBox", box=[361, 401, 70, 25]),
                self.row(0, "Text", "TextBlock", "Controller output in %", [440, 386, 119, 15]),
                self.row(0, "Custom", "NumericBox", box=[437, 401, 70, 25]),
                self.row(0, "Text", "TextBlock", "Startup temperature", [569, 386, 107, 15]),
                self.row(0, "Custom", "NumericBox", box=[566, 401, 70, 25])]
        self.assertEqual([c.label for c in controls(rows)], ["Temperature", "Controller output in %", "Startup temperature"])

    def test_a_tree_has_folders_and_entries(self):
        rows = [self.row(0, "TreeItem", "TreeViewItem", box=[791, 137, 478, 80], expand="Expanded", selected=False),
                self.row(1, "Button", "ToggleButton", box=[791, 139, 16, 16], toggle="On"),
                self.row(1, "Text", "TextBlock", "Service", [831, 139, 413, 15]),
                self.row(1, "TreeItem", "TreeViewItem", box=[807, 157, 462, 20], expand="Collapsed", selected=False),
                self.row(2, "Button", "ToggleButton", box=[807, 159, 16, 16], toggle="Off"),
                self.row(2, "Text", "TextBlock", "Time", [847, 159, 397, 15]),
                self.row(1, "TreeItem", "TreeViewItem", box=[807, 177, 462, 20], expand="LeafNode", selected=False),
                self.row(2, "Button", "ToggleButton", toggle="Off"),
                self.row(2, "Text", "TextBlock", "Minutes", [847, 179, 397, 15])]
        self.assertEqual([(c.kind, c.label, c.value) for c in controls(rows)],
                         [("folder", "Service", True), ("folder", "Time", False), ("item", "Minutes", False)])

    def test_a_strip_opens_and_its_controllers_can_be_chosen(self):
        rows = [self.row(0, "Custom", "LedTimeline", box=[313, 77, 1591, 325]),
                self.row(1, "Group", "Expander", box=[313, 77, 1591, 235], expand="Expanded"),
                self.row(2, "Button", "Button", box=[313, 77, 1591, 35], id_="HeaderSite", toggle="On"),
                self.row(2, "Custom", "LedTimelineItem", box=[323, 122, 1170, 20]),
                self.row(3, "Text", "TextBlock", "LED Controller 1", [375, 125, 85, 15]),
                self.row(3, "Thumb", "Thumb", box=[314, 122, 10, 20]),
                self.row(3, "Thumb", "Thumb", box=[324, 122, 188, 20]),
                self.row(2, "Button", "Button", box=[792, 279, 26, 26], id_="btnAdd") | {"on": False}]
        self.assertEqual([(c.kind, c.label, c.box, c.on) for c in controls(rows)], [
            ("strip", "", [313, 77, 1591, 35], True), ("item", "LED Controller 1", [324, 122, 188, 20], True),
            ("button", "btnAdd", [792, 279, 26, 26], False)])

    def test_the_same_label_in_another_view_is_another_control(self):
        def page(view):
            return [self.row(0, "Custom", view, box=[328, 422, 1561, 367]), self.row(1, "Text", "TextBlock", "Speed", [748, 554, 62, 15]),
                    self.row(1, "Slider", "Slider", box=[820, 551, 1059, 21], range=[0, 50, 100, 0.1])]

        first, other = controls(page("ViewRainbow"))[0], controls(page("ViewWave"))[0]
        self.assertEqual(first.plain, other.plain)
        self.assertNotEqual(first.key, other.key)

    def test_a_hidden_field_is_not_used(self):
        walker = Walker(None, None)
        rows = [self.row(0, "Window", "Window", box=[0, 0, 1280, 820], id_="myPage"),
                self.row(1, "Pane", "ScrollViewer", box=[298, 31, 981, 788], id_="contentScroll"),
                self.row(2, "Custom", "NumericBox", "shown", [586, 700, 70, 25]),
                self.row(2, "Custom", "NumericBox", "under the edge of a short page", [586, 773, 70, 25]) | {"off": True},
                self.row(2, "Custom", "NumericBox", "below the page's end", [586, 876, 70, 25]) | {"off": True}]
        walker.screen = mock.Mock(dump=lambda: rows)
        walker.look()
        self.assertEqual([r["name"] for r in walker.content(rows)], ["shown"])
        walker.extent = 144
        self.assertEqual([r["name"] for r in walker.content(rows)], ["shown", "below the page's end"])

    def test_a_step_waits_for_the_change_and_not_for_the_save_of_the_one_before(self):
        usb = VirtualUsb("octo", 7)
        self.addCleanup(usb.close)
        bridge = Bridge(Source(usb))
        changed = bytearray(bridge.original[3])
        changed[18] ^= 1

        def software():
            time.sleep(0.2)
            bridge.control(setup(0x21, 9, 0x202, 1, 11), SAVE_REPORT)
            time.sleep(0.4)
            bridge.control(setup(0x21, 9, 0x303, 1, 1631), sealed(bytes(changed)))

        thread = threading.Thread(target=software)
        step = Walker(None, bridge).act(thread.start, "On")
        thread.join()
        self.assertEqual([run[0] for run in step["bytes"]["3"]], [18])
        self.assertNotIn("sent", step)

    def test_an_interrupted_walk_keeps_the_finished_pages(self):
        result = {"done": ["Sensors"], "pages": [{"name": "Sensors"}, {"name": "Fans"}], "corrections": {"3": []},
                  "controls": [{"page": "Sensors"}, {"page": "Fans"}], "skipped": [["Fans", "", "", "icon", "Reset", "off"]],
                  "dialogs": [{"name": "Sensors: Data source"}, {"name": "Fans: Mode: Source"}]}
        self.assertEqual(earlier(result), {
            "done": ["Sensors"], "pages": [{"name": "Sensors"}], "corrections": {"3": []}, "controls": [{"page": "Sensors"}],
            "skipped": [], "dialogs": [{"name": "Sensors: Data source"}]})

    def test_a_page_that_works_in_the_second_run_is_not_called_unfinished(self):
        fails = [3]

        class Failing(Walker):
            def walk(self, page, again=False):
                fails[0] -= 1
                if fails[0] >= 0:
                    raise ConnectionError("gone")
                return 1

        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(session, Walker=Failing, recover=lambda walker: None):
            def walk():
                session.walk(mock.Mock(dump=lambda: []), mock.Mock(errors=[], events=[], asked=[]), Path(folder), ["Fans"], lambda text: None)

            self.assertRaisesRegex(Stop, "unfinished: Fans", walk)
            walk()
            result = json.loads((Path(folder) / "walk.json").read_text())
            self.assertEqual((result["done"], result["failed"]), (["Fans"], []))

    def test_a_page_that_fails_is_tried_in_a_second_run_before_the_walk_counts_as_whole(self):
        class Failing(Walker):
            def walk(self, page, again=False):
                if page == "Fans":
                    raise ConnectionError("gone")
                return 1

        bridge = mock.Mock(errors=[], events=[], asked=[])
        with tempfile.TemporaryDirectory() as folder, mock.patch.multiple(session, Walker=Failing, recover=lambda walker: None):
            def walk():
                session.walk(mock.Mock(dump=lambda: []), bridge, Path(folder), ["Sensors", "Fans"], lambda text: None)

            self.assertRaisesRegex(Stop, "unfinished: Fans", walk)
            self.assertFalse((Path(folder) / "walk.done").exists())
            self.assertEqual(json.loads((Path(folder) / "walk.json").read_text())["done"], ["Sensors"])
            walk()
            self.assertTrue((Path(folder) / "walk.done").exists())
            (Path(folder) / "walk.done").unlink()
            bridge.errors.append("the device stopped answering")
            self.assertRaisesRegex(Stop, "stopped answering", walk)
            self.assertFalse((Path(folder) / "walk.done").exists())

    def test_a_difference_leaves_the_checksum_out(self):
        self.assertEqual(difference(b"\3\0\1\7\xe8\0\0\xaa\xbb", b"\3\0\1\0\x64\0\0\xcc\xdd"), [[3, "07e8", "0064"]])


class SetupTest(unittest.TestCase):
    def test_every_page_of_the_makers_wizard_goes_on(self):
        def window(name, *buttons):
            return [{"d": 0, "w": 0, "type": "Window", "class": "#32770", "id": "", "name": name, "on": True}] + [
                {"d": 1, "w": 0, "type": "Button", "class": "Button", "id": id_, "name": "", "on": True, "box": [at, 0, 10, 10]} for at, id_ in buttons]

        pages = [window("aquasuite X Setup", (10, "1"), (20, "2")), window("aquasuite X Setup ", (30, "3"), (40, "1")),
                 window("aquasuite X Setup : Installing", (50, "2")), window("Another program", (60, "1"))]
        clicks = []

        def dump(_):
            if not pages:
                raise ConnectionError("Windows restarts")
            return pages.pop(0)

        screen = mock.Mock(dump=dump, click=lambda x, y: clicks.append(x))
        screen.open.side_effect = [subprocess.CalledProcessError(255, "ssh"), screen]
        with tempfile.TemporaryDirectory() as folder, mock.patch("time.sleep"), \
                mock.patch.multiple(session.vm, guest=mock.Mock(return_value=mock.Mock(returncode=0)), wait_ssh=lambda s: True):
            session.set_up(screen, Path(folder), lambda text: None)
        self.assertEqual(clicks, [15, 45])
        self.assertEqual(screen.open.call_count, 2)

    def test_the_newest_version_the_device_may_use_is_offered(self):
        def text(name):
            return dict(d=1, w=0, type="Text", id="", name=name, on=True, box=[1, 1, 9, 9], **{"class": "TextBlock"})

        def button(x):
            return dict(d=1, w=0, type="Button", id="", name="Install", on=True, box=[x, 1, 9, 9], **{"class": "Button"})

        rows = [text("You will receive all updates until the release date:"), text("6/16/2026"),
                text("X.96"), text("10/21/2026"), button(1), text("X.90"), text("5/2/2026"), button(2),
                text("X.80"), text("1/2/2026"), button(3)]
        self.assertEqual([box[0] for _, box in offers(rows)], [2, 3])


if __name__ == "__main__":
    unittest.main()
