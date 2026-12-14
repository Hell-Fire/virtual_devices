from devices import aquaero5


def build(firmware=None):
    return aquaero5.aquaero(6, firmware)


def update(status, reports, elapsed_ms):
    aquaero5.update(status, reports, elapsed_ms)
