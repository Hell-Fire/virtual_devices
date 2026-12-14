from struct import pack_into

from devices._reports import model, pulse, start


def build(firmware=None):
    device = model("LEAKSHIELD", 0xF014, 1018, firmware, 820, sensor_len=51)
    return start(device, update)


def update(status, reports, elapsed_ms):
    load = pulse(elapsed_ms)
    feed = reports.get(4)
    if feed:
        status[101:103] = feed[1:3]
        status[111:113] = feed[3:5]
    else:
        pack_into(">H", status, 101, 0x7FFF)
        pack_into(">H", status, 111, 0x7FFF)
    pack_into(">H", status, 265, 2620 + load)
    pack_into(">H", status, 275, 31000 + load * 10)
    pack_into(">HhhhH", status, 279, 31000, 3100 + load, 0, 3100 + load, 2700)
    pack_into(">3H", status, 291, 2800, 3100, 3400)
    pack_into(">2H", status, 311, 280, 400)
