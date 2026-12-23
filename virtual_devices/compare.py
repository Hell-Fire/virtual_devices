"""Offline review of a recording against the other units. See fixtures/README.md for limits and evidence."""

import re

from devices.octo.reports import FAN_BASES, STATUS_HARDWARE, STATUS_TEMPERATURES, u16
from . import recorded
from .families import DISPLAY


# Decoded as in devices/<model>. Tolerances are review heuristics, not sensor specifications.
# (label, offset, divisor, unit, tolerance in raw counts)
def temperatures(start, count):
    return [(f"Temperature {i + 1}", start + 2 * i, 100, "°C", 50) for i in range(count)]


def speeds(bases):
    return [(f"Output {i + 1}", base + 8, 1, "rpm", 100) for i, base in enumerate(bases)]


FIELDS = {
    "highflow": [("Flow", 0x51, 10, "l/h", 50), ("Water", 0x55, 100, "°C", 50),
                 ("External probe", 0x57, 100, "°C", 50)],
    "octo": temperatures(STATUS_TEMPERATURES, 4) + speeds(FAN_BASES),
    "quadro": temperatures(0x34, 4) + speeds(range(0x70, 0x70 + 4 * 13, 13)),
    "d5next": [("Water", 0x57, 100, "°C", 50), ("Fan", 0x67, 1, "rpm", 100), ("Pump", 0x74, 1, "rpm", 100)],
}
EXTRAS = ("pages.jsonl", "settings.jsonl", "session.json", "reactions.jsonl")


def readings(model, stream):
    result = {}
    if model == "octo" and stream and len(stream[0][1]) >= STATUS_HARDWARE + 2:
        result["Hardware"] = (u16(stream[0][1], STATUS_HARDWARE),)
    for label, offset, divisor, unit, tolerance in FIELDS.get(model, ()):
        words = [int.from_bytes(data[offset:offset + 2], "big", signed=unit == "°C")
                 for _, data in stream if offset + 2 <= len(data)]
        if words:
            present = [v for v in words if v != 0x7fff]
            result[label] = (min(present), max(present), divisor, unit, tolerance) if present else ()
    return result


def show(value):
    if value is None:
        return "unknown"
    if not value:
        return "absent"
    if len(value) == 1:
        return str(value[0])
    low, high, scale, unit, _ = value
    span = f"{low / scale:g}" if low == high else f"{low / scale:g}–{high / scale:g}"
    return f"{span} {unit}"


def extends(old, new):
    if not old or not new or len(new) == 1:
        return old != new
    return new[0] < old[0] - new[4] or new[1] > old[1] + new[4]


class Recording:
    def __init__(self, folder):
        if not re.fullmatch(r"[a-z0-9_-]+", folder.name):
            raise ValueError("invalid recording folder name")
        self.folder = folder
        self.device = d = recorded.described(self.folder)
        self.model, self.firmware, self.unit = recorded.identity(d)
        if type(self.unit) is not int or type(d["status"]["period_ms"]) is not int:
            raise ValueError("expected a numeric unit and period")
        self.files = {p.name: p.read_bytes() for p in self.folder.iterdir() if p.is_file() and p.name != "README.md"}
        features = recorded.features(folder)
        self.settings = features.get(d["settings"])
        stream = list(recorded.inputs(folder))
        self.input_ids = {data[0] for _, _, data in stream}
        self.ranges = readings(self.model, [(at, data) for at, key, data in stream if key is None])
        serial = self.files["usb-descriptors.bin"][16]
        self.descriptors = {k: v for k, v in self.files.items() if k.endswith(".bin")
                            and not k.startswith("feature-") and not (serial and k == f"string{serial}.bin")}
        self.layout = (d["interface"], d["reports"], d["status"]["kind"], d["status"]["id"])
        self.extra = {name: self.files[name] for name in EXTRAS if name in self.files}
        self.other = {i: data for i, data in features.items() if i not in (DISPLAY, d["names"], d["settings"])}

    def duplicate(self, old):
        # Only identical captured files qualify. A similar operating range never blocks a submission.
        return self.layout == old.layout and "status.jsonl" in self.files and all(
            self.files.get(k) == old.files.get(k) for k in self.files.keys() | old.files.keys() if k != "device.json")


def differences(old, new):
    """Describe evidence without printing any names, arbitrary device strings or report contents."""
    lines, novel = [], False
    for label, before, after in (("USB descriptors", old.descriptors, new.descriptors),
                                 ("Report layout", old.layout, new.layout)):
        lines.append(f"{label}: " + ("same" if before == after else "different"))
        novel |= before != after
    a, b = old.settings, new.settings
    if a is not None and b is not None and len(a) == len(b):
        count = sum(x != y for x, y in zip(a, b))
        lines.append(f"Settings: {count}/{len(b)} bytes differ")
    elif a != b:
        lines.append(f"Settings: {len(a or b'')} → {len(b or b'')} bytes")
    else:
        lines.append("Settings: neither recorded")
    novel |= b is not None and a != b
    for report in sorted(old.input_ids ^ new.input_ids):
        added = report in new.input_ids
        lines.append(f"Recorded input 0x{report:02x}: " + ("added" if added else "missing"))
        novel |= added
    for label, before, after in (("Feature", old.other, new.other), ("Evidence", old.extra, new.extra)):
        for key in sorted(before.keys() | after.keys()):
            if before.get(key) != after.get(key):
                change = "added" if key not in before else "missing" if key not in after else "changed"
                name = f"0x{key:02x}" if isinstance(key, int) else key
                lines.append(f"{label} {name}: {change}")
                # Changed page text may just be a different label. Leave it for review.
                novel |= change == "added" or (change == "changed" and label == "Feature")
    for key in sorted(old.ranges.keys() | new.ranges.keys()):
        before, after = old.ranges.get(key), new.ranges.get(key)
        lines.append(f"{key}: {show(before)} → {show(after)}")
        novel |= after is not None and extends(before, after)
    a, b = (r.device["status"]["period_ms"] for r in (old, new))
    lines.append(f"Period: {a} → {b} ms")
    novel |= abs(a - b) > max(5, a * 0.1)
    if not new.ranges:
        lines.append("Sensor ranges: not decoded")
    return lines, novel


def review(new, others):
    same = [old for old in others if old.model == new.model]
    peers = [old for old in same if old.firmware == new.firmware]
    lines = [f"{new.folder.name} ({len(peers)} existing with this firmware)"]
    if not peers:
        lines.append("KEEP — new firmware" if same else "KEEP — new model")
        return lines, False
    duplicate, novel = False, True
    for old in peers:
        details, added = differences(old, new)
        lines.append(f"Against {old.folder.name}")
        lines.extend("  " + item for item in details)
        if new.duplicate(old):
            lines.append("  Identical capture")
            duplicate = True
        novel &= added
    if duplicate:
        lines.append("BLOCK — exact duplicate")
    elif novel:
        lines.append(f"KEEP — unit {new.unit} adds coverage")
    else:
        lines.append("REVIEW — similar coverage or undecoded readings")
    return lines, duplicate


def catalogue(root):
    if not root.is_dir():
        raise ValueError(f"missing fixtures directory {root}")
    return {p.parent.name: Recording(p.parent) for p in sorted(root.glob("*/device.json"))}


def changes(base, root=recorded.FIXTURES):
    """Compare a PR tree to its base, including submissions with several new units."""
    previous, current = catalogue(base), catalogue(root)
    if not previous:
        raise ValueError("no recordings found in the base fixtures directory")
    lines, failed = [], False
    for name, old in previous.items():
        new = current.get(name)
        if new is None:
            lines.append(f"BLOCK — removed {name}")
            failed = True
        elif old.files != new.files:
            replaced = any(new.files.get(k) != v for k, v in old.files.items())
            details, _ = differences(old, new)
            lines.extend([name, *details, "BLOCK — existing files replaced or removed" if replaced
                          else "REVIEW — supplement, confirm it belongs to this recording"])
            failed |= replaced
    for name, new in current.items():
        if name not in previous:
            report, blocked = review(new, previous.values())
            lines.extend(report)
            failed |= blocked
            previous[name] = new
    return lines or ["No recording changes."], failed


def compare(folder=None, base=None):
    if folder is None:
        if base is None:
            raise ValueError("compare needs a recording folder or --base")
        return changes(base)
    existing = catalogue(base or recorded.FIXTURES)
    new = Recording(folder)
    peers = [r for r in existing.values() if r.folder.resolve() != folder.resolve()]
    lines, blocked = review(new, peers)
    if not blocked and any(recorded.identity(r.device) == recorded.identity(new.device) for r in peers):
        lines[-1] = "BLOCK — unit already in use, check for an overwrite"
        blocked = True
    return lines, blocked
