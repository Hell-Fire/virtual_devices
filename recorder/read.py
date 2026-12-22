"""Reads everything a device tells about itself: descriptors, reports and a stretch of status."""

import json
import time

from . import Stop
from .bridge import DISPLAY, NAMES, SETTINGS, STATUS
from .usbfs import INPUT

STATUS_SECONDS = 120


def read(source, found, folder, seconds=STATUS_SECONDS):
    """Write the raw recording into `folder`. It holds the real serial number, so it stays private."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "usb-descriptors.bin").write_bytes(source.usb.device + source.usb.configuration)
    for index, data in source.strings.items():
        (folder / f"string{index}.bin").write_bytes(data)
    for name, data in source.platform.items():
        (folder / name).write_bytes(data)
    for number, data in source.hid.items():
        (folder / f"hid-report-descriptor-{number}.bin").write_bytes(data)
    refused = []
    for interface, id_, length in source.features():
        if id_ in (SETTINGS, NAMES, DISPLAY):
            try:
                first, second = (source.report(3, id_, interface, length) for _ in range(2))
            except OSError as error:
                refused.append([id_, error.strerror])
                continue
            if id_ != DISPLAY and first != second:
                raise OSError(f"report {id_} read twice gave two answers; close other programs that use the device")
            (folder / f"feature-{id_:02x}.bin").write_bytes(second)
    lines, start = [], time.monotonic()
    ends = [(endpoint, size) for endpoint, interface, size in source.interrupts()
            if (INPUT, STATUS) in source.map.get(interface, {})]
    if not ends:
        raise Stop(f"{found.name} sends no status report by itself. The recorder cannot record it yet; please say so on the issue.")
    while time.monotonic() < start + seconds:
        data = source.usb.receive(*ends[0])
        if data:
            lines.append([round((time.monotonic() - start) * 1000), data.hex()])
    if not lines:
        raise Stop(f"{found.name} sent no status report. Unplug it from USB for a moment, plug it in and run this again.")
    (folder / "input.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    about = {"name": found.name, "product": found.product, "statuses": len(lines), "refused": refused,
             "reports": {str(number): [[kind, id_, size] for (kind, id_), size in sorted(got.items())]
                         for number, got in source.map.items()}}
    (folder / "read.json").write_text(json.dumps(about, indent=2) + "\n")
    return about
