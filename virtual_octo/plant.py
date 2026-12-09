import math
from dataclasses import dataclass
from typing import Sequence

KINDS = ("fan", "pump", "empty")
FULL_RPM = (1680, 1450, 1380, 1335, 1465, 1360, 2780, 1500)
FULL_MA = (82, 20, 20, 25, 25, 22, 0, 0)
STARTS, STOPS = 1000, 500
SIGNAL_AFTER_START_MS, READING_HELD_MS = 2000, 3000
STALLED_MA = 7
SPEED_KEPT_PER_S = 0.7
WATER_START, WATER_PULL, WATER_NOISE = 33.5, 0.01, 0.06
WATER_LIMITS = (20.0, 45.0)
SUPPLY = 1216
METER_PULSES = 169
TEMPERATURE_LIMITS = (-327.67, 327.66)


@dataclass
class Header:
    kind: str = "fan"
    full_rpm: int = 1500
    full_ma: int = 20


@dataclass(frozen=True)
class FanReading:
    rpm: int
    voltage: int
    current: int
    electrical: int
    torque: int
    speed_signal: bool
    current_halves: int = 0


@dataclass(frozen=True)
class Readings:
    temperatures: tuple[int | None, ...]
    flow_pulses_per_hour: int | None
    supply: int
    fans: tuple[FanReading, ...]


class Noise:
    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF or 1

    def next(self) -> float:
        x = self.state
        x ^= (x << 13) & 0xFFFFFFFF
        x ^= x >> 17
        x ^= (x << 5) & 0xFFFFFFFF
        self.state = x
        return (x >> 8) / 16777216 - 0.5


class Spin:
    def __init__(self):
        self.stop()

    def stop(self) -> None:
        self.turns = False
        self.since_ms = READING_HELD_MS + 1
        self.speed = 0.0
        self.reading = 0

    def signal(self) -> bool:
        return self.since_ms >= SIGNAL_AFTER_START_MS if self.turns else self.reading > 0


def default_headers() -> list[Header]:
    kinds = ["fan"] * 6 + ["pump", "empty"]
    return [Header(kind, rpm, ma) for kind, rpm, ma in zip(kinds, FULL_RPM, FULL_MA)]


def parse_header(text: str, keep: Header) -> Header:
    kind, _, rpm = str(text).partition(":")
    if kind not in KINDS:
        raise ValueError(f"header kind {kind!r} is not one of {', '.join(KINDS)}")
    full_ma = (keep.full_ma or Header().full_ma) if kind == "fan" else keep.full_ma
    return Header(kind, int(rpm) if rpm else keep.full_rpm, full_ma)


class Plant:
    def __init__(self, seed: int = 0x2F6E2B1D, headers: Sequence[Header] | None = None):
        self.noise = Noise(seed)
        self.headers = list(headers) if headers is not None else default_headers()
        if len(self.headers) != 8:
            raise ValueError("the OCTO has 8 fan headers")
        self.spins = [Spin() for _ in self.headers]
        self.water = WATER_START
        self.water_ms = 0
        self.drift = True
        self.fixed_water: float | None = None
        self.sensors: dict[int, float | None] = {}
        self.flow: float | None = None
        self.meter_pulses = METER_PULSES
        self.supply = SUPPLY
        self.powers = [0] * 8
        self._readings = self._read()

    def step(self, dt_ms: int, powers: Sequence[int]) -> None:
        self.powers = [max(0, min(10000, int(p))) for p in powers]
        self.water_ms += dt_ms
        while self.water_ms >= 1000:
            self.water_ms -= 1000
            if self.drift:
                self.water += self.noise.next() * WATER_NOISE + (WATER_START - self.water) * WATER_PULL
                self.water = min(max(self.water, WATER_LIMITS[0]), WATER_LIMITS[1])
        kept = SPEED_KEPT_PER_S ** (dt_ms / 1000)
        for header, spin, power in zip(self.headers, self.spins, self.powers):
            if header.kind == "empty":
                spin.stop()
                continue
            if spin.turns and power <= STOPS:
                spin.turns, spin.since_ms = False, 0
            elif not spin.turns and power >= STARTS:
                spin.turns, spin.since_ms = True, 0
            spin.since_ms += dt_ms
            target = header.full_rpm * power / 10000 if spin.turns else 0.0
            spin.speed = target + (spin.speed - target) * kept
            if spin.turns:
                spin.reading = max(0, int(spin.speed + self.noise.next() * 6))
            elif spin.since_ms > READING_HELD_MS:
                spin.reading = 0
        self._readings = self._read()

    def _fan(self, header: Header, spin: Spin, power: int) -> FanReading:
        voltage = self.supply if power > 0 else 0
        if power <= 0 or header.kind != "fan":
            halves = 0
        elif spin.turns:
            halves = int(2 * header.full_ma * (power / 10000) ** 1.6)
        else:
            halves = 2 * STALLED_MA
        current = halves // 2
        electrical = voltage * current // 1000
        rpm = spin.reading
        torque = int(electrical / (rpm * 2 * math.pi / 60) * 100) if rpm > 1 else 0
        return FanReading(rpm, voltage, current, electrical, torque, spin.signal(), halves)

    def _temperature(self, n: int) -> int | None:
        if n in self.sensors:
            value = self.sensors[n]
        elif n == 0:
            value = self.fixed_water if self.fixed_water is not None else self.water
        else:
            value = None
        return None if value is None else round(value * 100)

    def _read(self) -> Readings:
        return Readings(
            tuple(self._temperature(n) for n in range(4)),
            None if self.flow is None else round(self.flow * self.meter_pulses),
            self.supply,
            tuple(self._fan(h, s, p) for h, s, p in zip(self.headers, self.spins, self.powers)),
        )

    def readings(self) -> Readings:
        return self._readings

    def power_cut(self) -> None:
        for spin in self.spins:
            spin.stop()
        self.powers = [0] * 8
        self._readings = self._read()

    def environment(self) -> dict:
        return {
            "water": self.fixed_water,
            "drift": self.drift,
            "flow": self.flow,
            "sensors": {str(n + 1): "none" if v is None else v for n, v in sorted(self.sensors.items())},
            "headers": {str(n + 1): f"{h.kind}:{h.full_rpm}" for n, h in enumerate(self.headers)},
            "supply": self.supply / 100,
            "pulses": self.meter_pulses,
        }

    def set_environment(self, changes: dict) -> dict:
        unknown = set(changes) - {"water", "drift", "flow", "sensors", "headers", "supply", "pulses"}
        if unknown:
            raise ValueError(f"unknown environment keys: {', '.join(sorted(unknown))}")
        fixed_water, drift, flow = self.fixed_water, self.drift, self.flow
        pulses, supply = self.meter_pulses, self.supply
        sensors, headers = dict(self.sensors), list(self.headers)
        if "water" in changes:
            fixed_water = None if changes["water"] is None else temperature("water", changes["water"])
        if "drift" in changes:
            drift = bool(changes["drift"])
        if "flow" in changes:
            flow = None if changes["flow"] is None else max(0.0, finite("flow", changes["flow"]))
        if "pulses" in changes:
            pulses = int(finite("pulses", changes["pulses"]))
            if not 0 < pulses <= 0xFFFF:
                raise ValueError("pulses per litre must be within 1..65535")
        if "supply" in changes:
            supply = round(finite("supply", changes["supply"]) * 100)
            if not 0 <= supply <= 0xFFFF:
                raise ValueError("supply must be within 0..655.35 V")
        for key, value in dict(changes.get("sensors") or {}).items():
            n = index("sensor", key, 4)
            if value is None or value == "drop":
                sensors.pop(n, None)
            else:
                sensors[n] = None if value == "none" else temperature(f"sensor{key}", value)
        for key, value in dict(changes.get("headers") or {}).items():
            n = index("header", key, 8)
            headers[n] = parse_header(value, headers[n])
        self.fixed_water, self.drift, self.flow = fixed_water, drift, flow
        self.meter_pulses, self.supply, self.sensors = pulses, supply, sensors
        for n, header in enumerate(headers):
            if header is not self.headers[n] and header.kind == "empty":
                self.spins[n].stop()
        self.headers = headers
        self._readings = self._read()
        return self.environment()


def finite(name: str, value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: {value!r} is not a number") from None
    if not math.isfinite(number):
        raise ValueError(f"{name}: {value!r} is not a finite number")
    return number


def temperature(name: str, value) -> float:
    number = finite(name, value)
    if not TEMPERATURE_LIMITS[0] <= number <= TEMPERATURE_LIMITS[1]:
        raise ValueError(f"{name}: {number} °C is outside {TEMPERATURE_LIMITS[0]}..{TEMPERATURE_LIMITS[1]}")
    return number


def index(name: str, key, count: int) -> int:
    try:
        n = int(key) - 1
    except (TypeError, ValueError):
        raise ValueError(f"{name} {key!r} is not a number") from None
    if not 0 <= n < count:
        raise ValueError(f"{name} {key} is not 1..{count}")
    return n
