# Running a lab

Read [Safety](safety.md). Use an isolated guest with no real USB devices.
Start in the repository root. Keep the simulator running in the first terminal.

```sh
python3 -m virtual_devices serve quadro:1028 quadro:1034 --usbredir 4000 --directory local/pair
```

The version selects a synthetic report variant. It never installs firmware.
Use `python3 -m virtual_devices list` to see the device keys. See
[models and limits](models.md) for which versions have distinct layouts.
Each instance has its own clock, reports, simulated power and faults.

## Reported setups

To try one of the [reported combinations](models.md#reported-setups), choose
a setup in place of the model list. Start one lab at a time.

```sh
python3 -m virtual_devices serve --setup aquabus --usbredir 4000
python3 -m virtual_devices serve --setup dual-pump --usbredir 4000
python3 -m virtual_devices serve --setup vision-loop --usbredir 4000
```

Use one port per device in the order below. Run the Coldplate collector
in the guest. Each setup keeps its own settings and sockets.

| Setup | Devices starting at port 4000 |
|---|---|
| `aquabus` | aquaero 6, QUADRO |
| `dual-pump` | D5 NEXT, D5 NEXT, LEAKSHIELD, high flow NEXT |
| `vision-loop` | high flow NEXT, OCTO 1020, VISION |

## Connecting

Add these arguments to an isolated QEMU guest with a free USB controller slot.

```sh
-device qemu-xhci,id=lab \
-chardev socket,id=first,host=127.0.0.1,port=4000 \
-device usb-redir,chardev=first,bus=lab.0 \
-chardev socket,id=second,host=127.0.0.1,port=4001 \
-device usb-redir,chardev=second,bus=lab.0
```

Use `--usbip 3241` to give each device its own loopback USB/IP server.
Each server exports bus ID `99-1`. Follow the [Linux guest guide](linux-guest.md)
inside the guest. A device can have only one active USB client across both transports.

Port zero assigns free ports. With no transport option the lab uses
`--usbredir 0`. Read the printed JSON or `local/pair/ready.json` for actual ports,
serials and control sockets. The file appears after all listeners start.
Keep a separate directory for each topology. A second lab cannot take over a live directory.

## Faults and power

```sh
python3 -m virtual_devices ctl local/pair/01-quadro.sock state
python3 -m virtual_devices ctl local/pair/01-quadro.sock fault checksum targets=settings count=1
python3 -m virtual_devices ctl local/pair/01-quadro.sock fault silent on
python3 -m virtual_devices ctl local/pair/01-quadro.sock clear
python3 -m virtual_devices ctl local/pair/01-quadro.sock restart off_ms=2000
python3 -m virtual_devices ctl local/pair/01-quadro.sock events
```

`disconnect` drops the USB connection and leaves the device powered.
`restart` cuts virtual power. A setting survives a restart only after the model
has accepted its save command. Synthetic models keep their saved reports in
the lab directory. Keep the same device order and versions to reuse them.
Choose a new directory for a clean start. Ctrl+C or `quit` on any socket
stops the entire lab. See [control and faults](control.md) for command syntax.
The environment controls, plant and detailed flash behaviour belong to OCTO.
Faults require the corresponding report or operation.

## Check a disposable Linux guest

Prepare the [Fedora guest](linux-guest.md) once, including its seed ISO.
Run `python3 -m vm.check_devices` to check the catalogue in groups of seven,
including a duplicate QUADRO. To check a smaller group use
`python3 -m vm.check_devices aquaero5 aquaero6`. The check boots temporary disk
overlays with restricted networking. It compares each USB serial and product ID,
then checks the report ID and size through the guest's hidraw device files.
An identification-only profile prints zero bytes. The overlays are discarded.

## Compare with Coldplate

`python3 -m virtual_devices verify ../Coldplate` reads Coldplate's JSON definitions.
It checks the catalogue and report layouts against independently built frames.
For every OCTO and QUADRO output it writes the declared power limits in memory,
reads the bytes back and cuts simulated power. It also checks a saved restart.
The independent [guest comparison](../vm/comparison/README.md) measures actual
USB requests from both programs.
