from devices._reports import identification


def build(firmware=None):
    return identification("VISION", 0xF00C, firmware)


def update(status, reports, elapsed_ms):
    pass
