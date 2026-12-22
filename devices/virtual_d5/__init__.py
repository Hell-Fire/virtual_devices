"""The EK-Loop D5 G3 PWM pump on the owner's OCTO, measured on output 7 (docs/fidelity.md, R:e1 to R:e4).

The pump has its own supply. Without a PWM signal, at 0 % on the OCTO, it runs at full speed.
"""

from devices._curve import between

CURVE = ((1, 798), (2000, 800), (3000, 800), (3200, 881), (3400, 968), (3500, 1014), (3700, 1109), (4000, 1254),
         (4500, 1499), (5000, 1756), (5500, 2027), (6000, 2320), (6500, 2606), (7000, 2914), (7500, 3244),
         (8000, 3597), (8500, 3962), (9000, 4355), (9500, 4771), (10000, 4813))
POWERS, RPM = zip(*CURVE)
FULL = RPM[-1]


class VirtualD5:
    SETTLES_S, RPM_PER_S = 0.4, 1100
    current_halves = 0

    def __init__(self):
        self.stop()

    def stop(self) -> None:
        self.speed = 0.0

    def step(self, dt_ms: int, power: int) -> None:
        gap = (between(POWERS, RPM, power) if power else FULL) - self.speed
        rate = max(-self.RPM_PER_S, min(self.RPM_PER_S, gap / self.SETTLES_S))
        self.speed += rate * dt_ms / 1000
