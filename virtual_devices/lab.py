import fcntl
import json
import threading
from contextlib import ExitStack, contextmanager

from .clock import RealClock
from .control import ControlServer, Simulator
from .models import create
from .usbip import UsbipServer
from .usbredir import UsbredirServer


SETUPS = {
    "aquabus": ("aquaero6", "quadro"),
    "dual-pump": ("d5next", "d5next", "leakshield", "highflow"),
    "vision-loop": ("highflow", "octo:1020", "vision"),
}


def port_at(first, index):
    if first == 0:
        return 0
    if not 1 <= first <= first + index <= 65535:
        raise ValueError("ports must be 0 or in the range 1 to 65535")
    return first + index


@contextmanager
def lab(directory, specs, usbredir=0, usbip=None, stopping=None, setup=None):
    if setup:
        if specs or setup not in SETUPS:
            raise ValueError("choose either a setup or individual models")
        specs = SETUPS[setup]
    if not specs or (usbredir is None and usbip is None):
        raise ValueError("choose devices and at least one transport")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    ready = directory / "ready.json"
    stopping = stopping or threading.Event()
    with ExitStack() as stack:
        lock = stack.enter_context((directory / ".lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ready.unlink(missing_ok=True)
        records = []
        for index, spec in enumerate(specs):
            key, sep, version = spec.partition(":")
            firmware = int(version) if sep else None
            stem = f"{index + 1:02}-{key}"
            if setup:
                stem = f"{setup}-{stem}"
            clock = RealClock()
            device = create(clock, key, index + 1, firmware, directory / f"{stem}.json", setup)
            stack.callback(device.close)
            clock.start()
            stack.callback(clock.stop)
            sim = Simulator(device, clock, stopping=stopping)
            sock = directory / f"{stem}.sock"
            record = {"model": key, "serial": device.options.serial, "firmware": device.options.firmware,
                      "control": str(sock)}
            for transport, base in ((UsbredirServer, usbredir), (UsbipServer, usbip)):
                if base is not None:
                    server = transport(device, clock, port_at(base, index))
                    server.start()
                    stack.callback(server.stop)
                    sim.transports.append(server)
                    record[server.name] = server.port
            control = ControlServer(sim, sock)
            control.start()
            stack.callback(control.stop)
            records.append(record)
        temp = ready.with_suffix(".tmp")
        temp.write_text(json.dumps(records, indent=2) + "\n")
        temp.replace(ready)
        stack.callback(ready.unlink, missing_ok=True)
        yield records
