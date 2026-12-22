"""Plays a recording from `fixtures/<model>-<firmware>/`, made by `python3 -m recorder`."""

import json
from pathlib import Path

from devices.octo.reports import SAVE_REPORT, checksum_ok
from .descriptors import DEVICE_LEN, GET_DESCRIPTOR, HID, HID_REPORT, INTERFACE, Descriptors, string_descriptor

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
SETTINGS, NAMES = 3, 8


def find(key, firmware, root=FIXTURES):
    """The recording's folder for a model and firmware, or None. Without a firmware, the newest one."""
    folders = sorted((p.parent for p in root.glob(f"{key}-*/device.json")), key=lambda p: int(p.name.rsplit("-", 1)[1]))
    return next((p for p in folders if p.name == f"{key}-{firmware}"), None) if firmware is not None else \
        folders[-1] if folders else None


def recorded():
    return sorted(p.parent.name for p in FIXTURES.glob("*/device.json"))


def patch(data, runs, side):
    """Apply the changes [offset, old, new] to a report. `side` 1 takes the old bytes, 2 the new ones."""
    data = bytearray(data)
    for run in runs:
        new = bytes.fromhex(run[side])
        data[run[0]:run[0] + len(new)] = new
    return bytes(data)


def statuses(folder):
    """The status reports with their times. The file keeps the first whole and then only what changed."""
    found, last = [], b""
    for line in (folder / "status.jsonl").read_text().splitlines():
        at, what = json.loads(line)
        last = bytes.fromhex(what) if isinstance(what, str) else patch(last, [[o, "", new] for o, new in what], 2)
        found.append((at, last))
    return found


class RecordedDescriptors(Descriptors):
    def __init__(self, serial, model):
        folder = model["folder"]
        raw = (folder / "usb-descriptors.bin").read_bytes()
        self.device, self.configuration = raw[:DEVICE_LEN], raw[DEVICE_LEN:]
        self.hid_interface = model["interface"]
        self.passive = {addr for addr, kind, _, iface, _ in self.endpoints()
                        if kind == 3 and addr & 0x80 and iface != self.hid_interface}
        self.hids, number = {}, None
        for part in self._walk():
            number = part[2] if part[1] == INTERFACE else number
            if part[1] == HID:
                self.hids[number] = part, (folder / f"hid-report-descriptor-{number}.bin").read_bytes()
        self.hid, self.report = self.hids[self.hid_interface]
        self.bos, self.msos20 = (path.read_bytes() if path.is_file() else None
                                 for path in (folder / "bos.bin", folder / "msos20.bin"))
        self.strings = {int(p.stem[6:]): p.read_bytes() for p in folder.glob("string*.bin")}
        self.strings[raw[16]] = string_descriptor(serial)
        self.vendor = {7: self.msos20}

    def _get_class_descriptor(self, setup, usb):
        hid, report = self.hids.get(setup.index, (None, None))
        return None if setup.value & 0xFF else {HID: hid, HID_REPORT: report}.get(setup.value >> 8)

    standard_handlers = Descriptors.standard_handlers | {(0x81, GET_DESCRIPTOR): _get_class_descriptor}


def build(folder):
    """The model description `ReportDevice` plays."""
    about = json.loads((folder / "device.json").read_text())
    stream = statuses(folder)
    features = {int(p.stem[-2:], 16): p.read_bytes() for p in folder.glob("feature-*.bin")}
    period = max(1, stream[-1][0] // max(1, len(stream) - 1)) if len(stream) > 1 else 1000

    def update(status, reports, elapsed_ms):
        status[:] = stream[elapsed_ms // period % len(stream)][1]

    model = {
        "name": about["name"], "pid": about["product"], "firmware": about["firmware"], "folder": folder,
        "firmware_offset": about["firmware_offset"], "serial_offset": about["serial_offset"], "byteorder": "big",
        "interface": about["interface"], "status": stream[0][1], "sensor_len": about.get("sensor_len", 0),
        "save": SAVE_REPORT, "save_kind": about["save_kind"], "update": update, "descriptors": RecordedDescriptors,
        "features": {id_: data for id_, data in features.items() if id_ not in (SETTINGS, NAMES)},
        "checksum": "crc16_usb" if all(checksum_ok(features[i]) for i in (SETTINGS, NAMES) if i in features) else "none",
    }
    model.update({name: features[id_] for name, id_ in (("settings", SETTINGS), ("names", NAMES)) if id_ in features})
    return model
