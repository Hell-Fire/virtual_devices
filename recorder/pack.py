"""Turns a private recording into the files a pull request may carry, and checks them.

The device's serial number becomes 10000-00001 everywhere: in the USB strings, the reports,
the page texts and the field values. Checksums are made valid again afterwards.
"""

import getpass
import json
import re
import shutil
import socket
import struct
import time
from pathlib import Path

from devices.octo.reports import SAVE_REPORT, checksum_ok, sealed
from virtual_devices import recorded
from virtual_devices.models import CATALOG, profile
from .usbfs import INTERFACE, parts
from .walk import dump_json

SERIAL = "10000-00001"
HEX = re.compile(r"\b(?:[0-9a-f]{2}){2,}\b")
MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", re.I | re.A)
WIDE = re.compile(rb"([ -~])\0")
MODELS = {profile(key)["pid"]: key for key in CATALOG}


def halves(serial):
    return struct.pack(">HH", *map(int, serial.split("-")))


class Mask:
    """Replaces the serial and any private words, keeping every length."""

    def __init__(self, serial, hide=()):
        self.serial = serial
        self.pairs = [(halves(serial), halves(SERIAL))]
        self.words = {serial: SERIAL, **{word: ("Name" + "x" * len(word))[:len(word)] for word in hide if word}}
        for old, new in self.words.items():
            for code in ("utf-8", "cp1252", "utf-16-le"):
                try:
                    raw = old.encode(code)
                except UnicodeEncodeError:
                    continue
                self.pairs.append((raw, new.encode(code) if code == "utf-16-le" else new.encode().ljust(len(raw), b"x")))

        self.pairs = [(old, new) for old, new in self.pairs if old != new]

    def raw(self, data):
        found = data
        for old, new in self.pairs:
            found = found.replace(old, new)
        return found

    def report(self, data):
        """A report keeps a valid checksum. One without a checksum is only masked."""
        found = self.raw(data)
        return sealed(found) if found != data and checksum_ok(data) else found

    def value(self, item):
        if isinstance(item, str):
            item = HEX.sub(lambda found: self.raw(bytes.fromhex(found[0])).hex(), item)
            for old, new in self.words.items():
                item = item.replace(old, new)
            return item
        if isinstance(item, list):
            return [self.value(i) for i in item]
        if isinstance(item, dict):
            return {self.value(k): self.value(v) for k, v in item.items()}
        return item


def lines(items):
    return "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items)


def runs(old, new):
    """Changed byte runs [offset, new] between two status reports."""
    found, n = [], 0
    while n < len(new):
        if old[n] == new[n]:
            n += 1
            continue
        end = n + 1
        while end < len(new) and old[end:end + 2] != new[end:end + 2]:
            end += 1
        found.append([n, new[n:end].hex()])
        n = end
    return found


def serial_of(raw):
    index = (raw / "usb-descriptors.bin").read_bytes()[16]
    text = (raw / f"string{index}.bin").read_bytes()[2:].decode("utf-16-le")
    if not re.fullmatch(r"\d{5}-\d{5}", text):
        raise ValueError("the USB serial is not in the usual 12345-67890 form; report this without the number")
    return text


def firmware_of(first, walk):
    """The firmware the software shows, else the word where these devices keep it."""
    word = int.from_bytes(first[13:15], "big")
    for page in walk.get("pages", []):
        rows = [r for r in page["rows"] if r[0] == "text"]
        for row in rows:
            if row[1] == "Firmware":
                near = [r for r in rows if abs(r[3] - row[3]) < 10 and r[2] > row[2] and r[1].isdigit()]
                if near:
                    shown = int(min(near, key=lambda r: r[2])[1])
                    return shown, 13 if shown == word else next(
                        (n for n in range(len(first) - 1) if int.from_bytes(first[n:n + 2], "big") == shown), None)
    return word, 13


def pack(raw, target_root, hide=(), today=None):
    """Write `fixtures/<model>-<firmware>/` from one private folder and return its path.

    The files are made and checked in the private folder first. Only a sound set replaces the public one."""
    about = json.loads((raw / "read.json").read_text())
    walk = json.loads((raw / "walk.json").read_text()) if (raw / "walk.json").is_file() else {}
    mask = Mask(serial_of(raw), hide)
    stream = [(at, bytes.fromhex(data)) for at, data in map(json.loads, (raw / "input.jsonl").read_text().splitlines())]
    if not stream:
        raise ValueError("no status report was recorded")
    firmware, firmware_at = firmware_of(stream[0][1], walk)
    serial_at = stream[0][1].find(halves(mask.serial))
    key = MODELS.get(about["product"]) or re.sub(r"\W+", "_", about["name"].lower())
    target = target_root / f"{key}-{firmware}"
    if (target / "probe.txt").is_file():
        raise ValueError(f"{target} holds a hand-made recording")
    folder = raw / "public" / target.name
    shutil.rmtree(raw / "public", ignore_errors=True)
    folder.mkdir(parents=True)

    stream = [(at, mask.report(data)) for at, data in stream]
    out, last = [[stream[0][0], stream[0][1].hex()]], stream[0][1]
    for at, data in stream[1:]:
        out.append([at, runs(last, data) if len(data) == len(last) else data.hex()])
        last = data
    (folder / "status.jsonl").write_text(lines(out))
    for path in sorted(raw.glob("*.bin")):
        (folder / path.name).write_bytes(mask.report(path.read_bytes()) if path.name.startswith("feature") else mask.raw(path.read_bytes()))

    maps = {int(n): {(k, i): size for k, i, size in got} for n, got in about["reports"].items()}
    interface = next(n for n, got in maps.items() if (1, 1) in got)
    device = {
        "name": about["name"], "product": about["product"], "firmware": firmware, "interface": interface,
        "reports": about["reports"], "firmware_offset": firmware_at, "serial_offset": serial_at if serial_at >= 0 else None,
        "save_kind": walk.get("save_kind") or ("output" if (2, 2) in maps[interface] else "feature"),
        "software": walk.get("software", ""), "recorded": today or time.strftime("%Y-%m-%d"), "statuses": len(stream),
    }
    (folder / "device.json").write_text(dump_json(device))
    if walk:
        cover(walk, raw, folder)
        write_walk(folder, mask.value(walk))
    (folder / "README.md").write_text(readme(device, mask.value(walk)))
    leaks(folder, mask)
    check(folder)
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(folder, target)
    return target


def cover(walk, raw, folder):
    """Changed bytes may hold a part of a hidden name. Take the device's own bytes from the masked reports."""
    own = {}
    for path in raw.glob("feature-*.bin"):
        own[str(int(path.stem[-2:], 16))] = path.read_bytes(), (folder / path.name).read_bytes()
    controls = walk["controls"] + [c for d in walk["dialogs"] for c in d["controls"]]
    for changes in [s.get("bytes", {}) for c in controls for s in c.get("steps", [])] + [walk.get("corrections") or {}]:
        for id_, runs_ in changes.items():
            real, masked = own.get(id_, (b"", b""))
            for run in runs_:
                for side in (1, 2):
                    end = run[0] + len(run[side]) // 2
                    if real[run[0]:end].hex() == run[side]:
                        run[side] = masked[run[0]:end].hex()


def write_walk(folder, walk):
    pages = [({"page": p["name"], "of": p.get("of"), "after": p.get("after")}, p["rows"]) for p in walk["pages"]] + \
            [({"dialog": d["name"]}, d["outline"]) for d in walk["dialogs"]]
    (folder / "pages.jsonl").write_text(lines(line for head, rows in pages for line in
                                              ({k: v for k, v in head.items() if v}, *rows)))
    rows = walk["controls"] + [{"page": "dialog " + d["name"], **c} for d in walk["dialogs"] for c in d["controls"]]
    (folder / "settings.jsonl").write_text(lines(rows))
    (folder / "session.json").write_text(dump_json({k: walk.get(k) for k in ("opening", "commands", "corrections", "skipped")}))


def readme(device, walk):
    controls = len(walk.get("controls", []))
    wrote = sum(any(s.get("bytes") for s in c.get("steps", [])) for c in walk.get("controls", []))
    failed = [c for c in walk.get("controls", []) if c.get("failed")]
    left = ", ".join(walk.get("failed", [])) or "none"
    shown = ", ".join(dict.fromkeys(p["name"] for p in walk.get("pages", []))) or "none"
    return f"""# {device['name']}, firmware {device['firmware']}

**Seen** on a real device on {device['recorded']}, recorded with `python3 -m recorder`.
The serial number is replaced by `{SERIAL}`.

| File | What it holds |
|---|---|
| `device.json` | Product ID, firmware, report sizes |
| `usb-descriptors.bin`, `hid-report-descriptor-*.bin`, `string*.bin`, `bos.bin`, `msos20.bin` | What the device told the USB host |
| `feature-*.bin` | Its settings, names and display reports, as read |
| `status.jsonl` | {device['statuses']} status reports: the first whole, then the bytes that changed |
| `pages.jsonl` | The Windows software's pages and dialogs. A line `{{"page": …}}` starts a layout: `of` is the entry chosen in its list, `after` the button pressed before. Then one line per thing: kind, text, x, y, width, height, state |
| `settings.jsonl` | What each control does: the bytes it changed, its limits, what it shows or hides |
| `session.json` | What the software asked when it opened the device, commands it sent, controls left alone |

Pages: {shown}. Controls used: {controls}, of which {wrote} changed the settings or names. Failed: {len(failed)}.
Pages left unfinished: {left}.
Windows software: {device['software'] or 'not run'}.

The writes in `settings.jsonl` went to a copy in the recorder. How the device reacts to them is **open**.
"""


def typed(folder):
    """Texts typed by the owner: the names report, and every text field in the software."""
    found, names = set(), folder / "feature-08.bin"
    if names.is_file():
        for run in re.findall(rb"[^\0-\x1f\x7f]{2,}", names.read_bytes()[3:-2]):
            try:
                found.add(run.decode())
            except UnicodeDecodeError:
                found.add(run.decode("latin-1"))
    for name in ("settings.jsonl", "pages.jsonl"):
        for line in (folder / name).read_text().splitlines() if (folder / name).is_file() else ():
            entry = json.loads(line)
            if isinstance(entry, dict):
                found.add(entry.get("kind") == "text" and entry.get("from"))
            elif entry[0] == "text" and isinstance(entry[-1], dict):
                found.add(entry[-1].get("value"))
    return sorted(filter(None, found))


def leaks(folder, mask):
    """Refuse to go on if the real serial, a hidden word, an email address or this computer's names are still in a file.

    The software's own texts come from the guest, so this computer's names are looked for in the device's bytes and in
    what its owner typed."""
    own = [re.escape(name) for name in (getpass.getuser(), socket.gethostname().partition(".")[0]) if len(name) > 2]
    own = re.compile(rf"(?<!\w)(?:{'|'.join(own + [re.escape(str(Path.home()))])})(?!\w)", re.I)

    def refuse(where, pattern, text):
        if found := pattern.search(text):
            raise ValueError(f'{where} holds "{found[0]}". Hide it: python3 -m recorder pack --hide "{found[0]}"')

    for path in folder.iterdir():
        data = path.read_bytes()
        parts_ = [data] + [bytes.fromhex(found) for found in HEX.findall(data.decode("latin-1"))]
        for part in parts_:
            if any(old in part for old, _ in mask.pairs):
                raise ValueError(f"a private value is still in {path.name}; report this without the value")
            for plain in (part, WIDE.sub(rb"\1", part)):
                refuse(path.name, MAIL, plain.decode("latin-1"))
                if path.suffix == ".bin":
                    refuse(path.name, own, plain.decode("latin-1"))
    refuse("a text field", own, "\n".join(typed(folder)))


def check(folder):
    """Play the recording and compare every answer with the files. Returns what was checked."""
    from virtual_devices.clock import ManualClock
    from virtual_devices.models import ReportDevice
    from devices.octo.device import Options

    model = dict(recorded.build(folder), key=folder.name.rsplit("-", 1)[0])
    device = ReportDevice(ManualClock(), Options(firmware=model["firmware"], serial=SERIAL), model, None)
    count = {"reports": 0, "writes": 0}
    try:
        def ask(kind, id_, length, data=None):
            head = (0x21, 9) if data else (0xA1, 1)
            return device.control(struct.pack("<BBHHH", *head, kind << 8 | id_, model["interface"], length), data or b"")

        for path in sorted(folder.glob("feature-*.bin")):
            want = path.read_bytes()
            if ask(3, int(path.stem[-2:], 16), len(want)).data != want:
                raise ValueError(f"the virtual device does not answer {path.name}")
            count["reports"] += 1
        if (folder / "settings.jsonl").is_file():
            for line in (folder / "settings.jsonl").read_text().splitlines():
                for step in json.loads(line).get("steps", []):
                    for id_, changed in step.get("bytes", {}).items():
                        base = (folder / f"feature-{int(id_):02x}.bin").read_bytes()
                        if max(at + len(new) // 2 for at, _, new in changed) > len(base) - 2:
                            raise ValueError(f"a change lies outside report {id_}")
                        data = recorded.patch(base, changed, 2)
                        data = sealed(data) if checksum_ok(base) else data
                        if ask(3, int(id_), len(data), data).kind != "ok" or ask(3, int(id_), len(data)).data != data:
                            raise ValueError(f"the virtual device refuses a recorded write to report {id_}")
                        count["writes"] += 1
        if (folder / "feature-03.bin").is_file():
            save = ask(2 if model["save_kind"] == "output" else 3, 2, len(SAVE_REPORT), SAVE_REPORT)
            if save.kind != "ok":
                raise ValueError("the virtual device refuses the save command")
        if sum(1 for p in parts(device.descriptors.configuration) if p[1] == INTERFACE) != device.descriptors.configuration[4]:
            raise ValueError("the USB descriptors are not whole")
    finally:
        device.close()
    return count
