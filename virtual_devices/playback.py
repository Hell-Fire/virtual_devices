"""Plays a recorded unit: what it said, at the pace it said it."""

from devices.octo.device import BULK_TARGETS, Device
from devices.octo.reports import crc16_usb, is_query
from .descriptors import OK, STALL, Reply
from .families import MISSING, OUTPUT
from .models import ReportDevice


class RecordedDevice(ReportDevice):
    """The recorded status reports follow each other at the recorded pace and start again at the end. Counters count on.
    Settings and names can be written and read back. The status does not react to them."""

    def __init__(self, clock, options, model, path=None):
        options.status_period_ms = model["period_ms"]
        super().__init__(clock, options, model, path)

    def _descriptors(self):
        found = super()._descriptors()
        self.status_endpoint = found.endpoint(3, True)
        self.answer_endpoint, self.packet_endpoint = found.endpoint(2, True), found.endpoint(2, False)
        return found

    def power_on(self):
        with self.lock:
            if not self.powered:
                self.fed = {}
            super().power_on()

    def number(self):
        """How many status reports went before the present one since the power came on."""
        due = (self._next_report_ms - self.memory.since) // self.options.status_period_ms - 1
        return max(0, due if self.model["status_feature"] else due - 1)

    def _read(self, report):
        number, stream = self.number(), self.model["stream"]
        if not stream:
            return
        report[:] = stream[number % len(stream)]
        for counter in self.model["counters"]:
            offset, size = counter["offset"], counter["size"]
            first = int.from_bytes(stream[0][offset:offset + size], self.model["byteorder"])
            value = first + int(number * self.options.status_period_ms // counter["step_ms"])
            report[offset:offset + size] = (value % (1 << 8 * size)).to_bytes(size, self.model["byteorder"])
        for offset, (data, until) in self.fed.items():
            if self.now_ms < until:
                report[offset:offset + len(data)] = data

    def _send_status(self):
        super()._send_status()
        if self.model["stream"]:
            generation = self._generation
            for late, report in self.model["others"].get(self.number() % len(self.model["stream"]), ()):
                self.clock.call_later(late, lambda data=report: self._send_other(data, generation))

    def _send_other(self, report, generation):
        with self.lock:
            if self.powered and generation == self._generation:
                self._offer(report)

    def bulk_out(self, endpoint, data):
        with self.lock:
            if is_query(data):
                return Device.bulk_out(self, endpoint, data)
            refusal = self._endpoint_refusal(endpoint, self.packet_endpoint)
            return refusal or self._take_packet("bulk", bytes(data))

    def _set_report(self, request, data, report_type, target):
        if target is None and report_type == OUTPUT and ("output", request.value & 0xFF) in self.model["packets"]:
            return self._take_packet("output", data)
        return super()._set_report(request, data, report_type, target)

    def _take_packet(self, kind, data):
        if not data or self.model["packets"].get((kind, data[0])) != len(data):
            self.record("refused", f"{kind} packet {data[:8].hex()} of {len(data)} bytes")
            return Reply(STALL)
        target = BULK_TARGETS.get(data[0], "unknown")
        fault = self._write_fault(target)
        if fault is not None:
            return fault
        if not self.faults.take("reject", target):
            self.record(target, f"{kind} packet of {len(data)} bytes")
            self._feed(data)
        return self._latency(Reply(OK, actual=len(data)), target)

    def _feed(self, data):
        """Software sensor values show in the status where the model's fields are known, until they expire."""
        feed = self.model["feeds"].get(data[0])
        covered = 0 if self.model["key"] == "leakshield" else 1
        if not feed or crc16_usb(data[covered:-2]) != int.from_bytes(data[-2:], "big"):
            return
        until, units = self.now_ms + feed.kept_ms, 1 + 2 * len(feed.status)
        for n, offset in enumerate(feed.status):
            value = data[1 + 2 * n:3 + 2 * n]
            if value != MISSING:
                self.fed[offset] = value, until
                if feed.units is not None:
                    self.fed[feed.units + n] = data[units + n:units + n + 1], until
