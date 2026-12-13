# virtual_OCTO

A software Aqua Computer OCTO fan controller (USB `0c70:f011`, firmware
1021). A VM sees it as the real device: the same descriptors and reports,
byte for byte, and the same control behaviour. It belongs with Coldplate,
independent Linux fan and pump control for compatible Aqua Computer
hardware.

## Why

Coldplate needs an OCTO to test against. The real one drives a pump, so
tests must not change it. The virtual OCTO takes any write. It runs the
firmware's control rules on a modelled set of fans, a pump and a water
temperature. It reaches a VM over QEMU's usbredir, or over USB/IP attached
inside the guest. Hosts in the VM need no change: the Linux kernel driver
`aquacomputer_d5next`, `coldplatectl` and the Windows software.

`docs/fidelity.md` lists each behaviour and the evidence behind it.

## Safety

- Serve it only to a VM. Never `usbip attach` it on this computer. A
  Coldplate service here drives the real OCTO; it could take the virtual
  one instead.
- Never pass the real OCTO into a VM that also has the virtual one.
- Every server binds 127.0.0.1. A QEMU guest with user networking reaches
  it as 10.0.2.2.
- Stop only processes you started, by their PID.
- Decline a firmware update or a factory reset the Windows software
  offers.
- The serial number is `10000-00001`. `fixtures/octo-1021/` is a real dump
  with the serial replaced.

## Run it

Python 3.11 or newer, standard library only.

```sh
python3 -m virtual_octo serve --usbredir 4000 --usbip 3300 \
    --control local/octo.sock --state local/octo-flash.json
```

| Option | Does |
|---|---|
| `--usbredir PORT` | usbredir server for QEMU (0: any free port) |
| `--usbip PORT` | USB/IP server; bus ID `99-1`. Without either option: USB/IP on 3241 |
| `--control PATH` | Unix socket for `ctl` |
| `--state FILE` | flash file: settings, names, start count. Read at the start if it exists; stored at each save and at exit |
| `--settings FILE`, `--names FILE` | reports to start from instead of the dump |
| `--fault NAME[=VALUE]` | a fault from the start (see below) |
| `--serial AAAAA-BBBBB`, `--firmware N` | identity it reports |
| `--interval SECONDS` | seconds between reports, default 1.010 |
| `--unpaced` | skip normal USB and HID reply delays for synthetic tests |
| `--ready FILE` | gets the ports once every server listens |

Missing folders for `--control` and `--state` are made. A bad option or
fault value stops the start with a message.

Only one host has the device at a time, as with a real OCTO. While a
usbredir guest has it, USB/IP lists nothing and refuses an import; while a
USB/IP importer has it, a usbredir guest waits and plugs in when the
importer detaches.

Stop it with SIGINT or SIGTERM, or with `ctl quit`. Either counts as a
power cut: unsaved settings are lost, as on the device.

### ctl

```sh
python3 -m virtual_octo ctl --control local/octo.sock state
python3 -m virtual_octo ctl --control local/octo.sock events
python3 -m virtual_octo ctl --control local/octo.sock env water=38.5 flow=120 sensor2=41 fan8=fan:1500
python3 -m virtual_octo ctl --control local/octo.sock fault stall on targets=write-settings count=1
python3 -m virtual_octo ctl --control local/octo.sock restart off_ms=2000
```

| Command | Does |
|---|---|
| `state` | settings, names, drive per fan, sensors, alarms, last valid sound payload (`last-sound`), last valid screen packet per LED controller record (`last-screen`), counters, faults, transports |
| `events` | the last 400 events |
| `env` | `water=°C` (`null` lets it drift), `drift=false`, `flow=l/h`, `sensorN=°C` or `none`, `fanN=fan:RPM`, `pump:RPM`, `spare` or `empty`, `supply=V`, `pulses=N` |
| `fault NAME on\|off` | with `targets=a,b`, `count=N`, `value=X`; a bad value or count is refused |
| `clear` | every fault off |
| `restart` | power cut, then power on after `off_ms` |
| `disconnect` | unplug from every transport; usbredir plugs back in |
| `quit` | stop the simulator |

`ctl` prints the reply and exits 0 when it is `ok`, 1 when the simulator
refused the command, and 2 when it cannot reach the simulator. A refused
`env` changes nothing.

Faults: `garbage`, `slow`, `checksum`, `stall`, `hang`, `disconnect`,
`firmware`, `silent`, `reject`, `short`, `long`, `serial`, `stale`,
`old-settings`, `factory-names`, `eproto`, `halt`, `latency`, `busy`,
`wedge`. Targets: `status`, `settings`, `names`, `query`,
`write-settings`, `write-names`, `save`, `sensors`, `overrides`, `sound`,
`screen`, `unknown`, `usb`, and the groups `reads` and `writes`.

`busy` stalls a settings or names read within `value` ms (5) of the reply
to an accepted settings write. `wedge` counts gaps of at most `value` ms (100) between
settings writes. The write after the first short gap succeeds. The one
after the second hangs without changing RAM. Later feature requests and
saves stall until a USB reset, detach, power cut or fault removal. Status
reports continue. These are models of a single incident (R:b6 in
`docs/spec/open-questions.md`). Its cause is open.

## Checking against recordings

Output 8 starts empty. To attach the fan model measured on firmware
1021, use `env fan8=spare`. It has its own speed and current curves.
Use `env fan8=empty` to remove it. Both commands affect the simulator only.

`python3 -m bench.replay` checks 734 recorded observations offline.
[Bench replay](bench/README.md#offline-replay) also compares Windows captures.
See [the paired Windows runs](docs/windows-guest.md#physical-and-virtual-octo)
for the scope of the comparison.

## A Linux guest

[Run the Coldplate window](docs/linux-window.md) against the service in
a disposable guest. Check real GUI edits and compare Windows recordings.

`vm/linux_guest.py` runs a throwaway Fedora guest as the user, without root
or libvirt. Its files live in `local/vm/`.

```sh
python3 vm/linux_guest.py prepare             # once
python3 vm/linux_guest.py start --redir 4000  # the guest gets the OCTO over usbredir
python3 vm/linux_guest.py ssh -- lsusb -v -d 0c70:f011
python3 vm/linux_guest.py ssh -- /opt/coldplate/coldplatectl status
python3 vm/linux_guest.py stop
```

Over USB/IP, start the guest with `--usbip` and attach inside it:

```sh
python3 vm/linux_guest.py ssh -- usbip --tcp-port 3300 attach -r 10.0.2.2 -b 99-1
python3 vm/linux_guest.py ssh -- usbip detach -p 0
```

## A Windows guest

`vm/windows_guest.py` installs Windows 11 unattended and runs it as the
user, without root or libvirt, with a software TPM and Secure Boot. Its
files live in `local/win/`: Microsoft's evaluation ISO, and in `payload/`
`OpenSSH-Win64.msi`, `dotnet10-desktop.exe`, `vc_redist.x64.exe` and the
Windows software's installer. Setup also installs `dotnet7-desktop.exe`
and `dotnet8-desktop.exe` when supplied. The unattended setup files contain
the guest password. Keep the directory private.

```sh
python3 vm/windows_guest.py prepare --wait        # once, about 15 minutes
python3 vm/windows_guest.py start
python3 vm/windows_guest.py attach --port 4000 --pcap local/win/run.pcap
python3 vm/windows_guest.py shot local/win/screen.png
python3 vm/windows_guest.py click 103 391
python3 vm/windows_guest.py ssh -- 'Get-PnpDevice -PresentOnly'
python3 vm/windows_guest.py stop                  # unplugs the OCTO first
```

`job` runs a script on the desktop. `ssh` runs in a background session.
`detach` releases the connection. The next `attach` uses the last port
unless given a new one. `snapshot` and `revert` keep the stopped guest's
disk, TPM and UEFI state together. `vm/usbpcap.py` can summarise a capture
(`summary`), list transfers (`list`) or extract submitted reports and bulk
writes with their completion status (`writes`). See `docs/windows-guest.md`.

## A Windows VM under libvirt

Give the VM a USB 3 controller and a redirected device that connects to
the usbredir port:

```xml
<controller type='usb' model='qemu-xhci'/>
<redirdev bus='usb' type='tcp'>
  <source mode='connect' host='127.0.0.1' service='4000'>
    <reconnect enabled='yes' timeout='1'/>
  </source>
</redirdev>
```

Windows binds WinUSB to interface 0 from the device's MS OS 2.0
descriptors, and its HID driver to interface 1. With `<reconnect>`, QEMU
tries the port every second. So the simulator may start before or after
the VM and may restart; the guest sees a new device each time. Without it,
QEMU connects once: the VM does not start while nothing listens, and a
restarted simulator stays unseen until the VM restarts.
`docs/spec/usbredir.md` ("libvirt XML") has the details.

## Tests

```sh
python3 -m unittest
```

The device runs on an injectable clock, so tests step time instead of
sleeping. `tests/test_integration.py` runs a whole host session through
each transport. Large or private files, such as VM images and
transcripts, go in `local/`, which git ignores.
