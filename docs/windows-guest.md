# The virtual OCTO under Windows

Run on 12 December 2026: Windows 11 Enterprise evaluation, build 26300,
in `vm/windows_guest.py`, with the Windows software version X.96. The
virtual OCTO came over usbredir with QEMU's `pcap=`. The first four sections cover the
simulator. The [paired runs](#physical-and-virtual-octo) compare it with
the installed OCTO.

## Enumeration

- Windows read, in this order: device descriptor (64, then 18 bytes),
  configuration (255), BOS (255), the MS OS 2.0 set (vendor request 7,
  index 7, 178 bytes), strings 3, 0 and 2, the device qualifier,
  SET_CONFIGURATION 1, strings 2 and 5 (each 4 bytes first, then whole),
  GET_STATUS, SET_IDLE 0 on interface 1, and the HID report descriptor
  with wLength 124.
- It asked for no string `0xEE`: with an MS OS 2.0 set in the BOS,
  Windows skips the MS OS 1.0 request.
- The device qualifier stalled, as on the real OCTO. Windows carried on.
- Interface 0 got `winusb.inf` through the compatible ID
  `USB\MS_COMP_WINUSB`, with `DeviceInterfaceGUIDs`
  `{99c4bbb0-e925-4397-afee-981cd0702166}`. Interface 1 got the HID class
  driver, as "HID-compliant vendor-defined device". The composite device's
  instance ID is the serial, `10000-00001`.
- After a reboot of the guest the same sequence came again, with a short
  first read of the BOS (5, then 33 bytes) during the boot.

QEMU logs every failed transfer, a stall too, as -121 and leaves the old
buffer in its data.

## The Windows software

- Its installer needs a connected device. It found the virtual OCTO and
  showed it with its serial. It needs the .NET 10 desktop runtime and the
  Visual C++ 2015-2022 runtime; without the second the window opens a
  browser to download it.
- Installing, starting its service and rebooting wrote nothing to the
  device: settings and names stayed equal to the dump, byte for byte.
- Its service only read the status reports, once a second. It sent no
  bulk packet in 18 minutes: no software sensors (none were set up), no
  overrides, no query `C8 64`.
- Opening the window read settings and names once each. It asked for the
  names report (`0x08`, 1013 bytes) with wLength 1631.
- The window showed the dump's values: water 33.4 °C, fans 1, 3 and 5,
  the pump at about 880 rpm, sensors 2 to 4 and the flow as not
  connected. Fan 1 showed "Use settings of Fan 3", as in the dump.

## Its writes

Fan 8 set from 0 to 37 % in the window gave one settings write and,
3.85 s later, the save report `02 00 00 00 02 00 00 00 00 34 C6`. The
write changed more than fan 8:

| Offset | Before | After | What |
|---|---|---|---|
| `0x2AE` | `00 00` | `0E 74` | fan 8 preset, 37.00 % |
| `0x19`, `0x22`, `0x34`, `0x3D`, `0x46` | `07 D0` | `05 78` | chart speed of fans 1, 2, 4, 5 and 6: 2000 to 1400 rpm |
| `0x14F` | `0E EF` | `0E EE` | fan 3 curve point 12 power: 38.23 to 38.22 % |
| `0x155` | `1F 8A` | `1F 89` | fan 3 curve point 15 power: 80.74 to 80.73 % |
| `0x65D` | | | checksum |

- Fans 1, 2, 4, 5 and 6 follow fan 3, whose chart speed is 1400 rpm. The
  window shows a follower with its leader's chart speed and writes it back
  with any change.
- The two fan 3 points fell by 0.01 percentage points in this write.
  A floating-point round trip could explain the change (`wire.md` 6.3).
  Whether successive edits lower them further is open.
- Renaming fan 8 to "Lüfter 8" wrote the names report with `ü` as the
  single byte `FC` (Latin-1). No save report followed the names write.

## Faults

The capture contains 143 completed writes. Three succeeded, the settings
report, save and names report above. The other 140 failed during the
stall test. All 143 submitted reports have valid checksums. A valid
checksum does not tell us whether the device accepted the write.

| Fault | What the Windows software did |
|---|---|
| Every write stalls | Sent the settings write 97 times about 11 ms apart, then the save 43 times. Showed no error. The field kept the new value while the device kept the old. When the device took writes again, it did not resend. |
| No status reports for 25 s | Kept the last values on screen, showed no warning, and went on when reports came back. |

## Physical and virtual OCTO

On 12 December 2026 the same Windows image ran in separate disposable
guests, one device at a time. A USB bridge passed descriptor reads,
SET_IDLE, HID reads and interrupt traffic to firmware 1021. It handled
bus resets and configuration locally. During the edit it allowed only
one exact names report. It blocked all other writes. No unapproved
write was attempted. The physical editor needed online activation.

| Action | Matching completed control transfers | HID traffic |
|---|---:|---|
| Attach and open the window | 30 | Read settings and names |
| Disconnect and reconnect in the guest | 31 | Read settings and names, then names again |
| Open Fans and rename Fan 8 to Air 8 | 31 | Read both reports and write the same 1013 name bytes |

The **measured** physical and virtual results agree on setup packets,
completion status, lengths and payloads after checking the serial against
each device's status and masking the serial string. Some string requests
came in a different order. The HID sequence agreed. Both stalled the
device qualifier. Settings took about 55 ms and names about 35 ms to read.
Both returned 1013 name bytes for a request of 1631.

The physical name was read back, restored and saved. Both settings and
names matched the original bytes after the host regained control.
The guest sent no save for the name. A Windows settings edit can also
change other outputs, so the settings edit above ran on the simulator only.

QEMU kept the first 256 bytes of each 327-byte interrupt report. The
comparison covers identity, saved checksum, unused sensors, software
values and units, flow and output 8. It does not compare the missing tail
or require identical clocks, temperatures or electrical readings.
The separate physical controller recordings use complete reports.
See [offline replay](../bench/README.md#offline-replay).

Physical bus resets, power loss, suspend, automatic profile rewrites,
lighting and fault behaviour remain open.

## Sound bars on the virtual OCTO

The Windows guest played 48 kHz stereo PCM into a virtual sound device.
Each tone lasted three seconds, first on the left, then on the right
at 125, 500, 2000 and 8000 Hz. Both channels then played 1000 Hz,
followed by silence. The host speakers were disconnected from the guest.

With only left volume selected, 96 of 192 packets contained a signal.
Only byte 1 changed. With sources on controllers 1–5 and 7, 840 of 974
packets contained a signal. All 1166 packets passed the CRC check.
During playback the median interval in the second run was 32.1 ms.
The first byte after the selector is byte 1.

| Tone | Byte 1 | 5 | 9 | 13 | 17 | 25 |
|---|---|---|---|---|---|---|
| 125 Hz left | E1 | 00 | D6 | 00 | 00 | BF |
| 125 Hz right | 00 | E1 | D6 | 00 | 00 | BF |
| 1000 Hz stereo | E1 | E1 | 00 | EC | EC | E1 |
| Silence | 00 | 00 | 00 | 00 | 00 | 00 |

These are the most frequent values in each interval. The other 42
payload bytes stayed zero. Byte 25 tracked combined volume on the first
controller of strip 2. This measures the Windows sender only. The
simulator exposes the last valid payload as `last-sound` in `ctl state`.
The physical response is **open**.

## Independent sound inputs

On 13 December 2026 a Windows guest played 125 Hz, 600 Hz and 2.5 kHz
tones with three controllers active. Sound flash followed left volume,
right volume, Low and High. Sound slider followed the reverse order.
Sound shift followed right and left. For a steady left tone the first
twelve data bytes were `ff000000 000000ff 0000ffe1` (**seen**, W).

A second run used mixed volume, Low, Mid and High on Flash, the reverse
on Slider and Low and Mid on Shift. Every one of 889 packets had the
second group of four bytes in reverse order. Shift's trigger bytes
matched Flash's Low and Mid throughout. A band triggered briefly at tone
edges. With a steady low tone the trigger cleared while the level stayed
at 214. Volume triggers changed with gain.

After a change from Flash to Shift the panel showed sources 1 and 3.
The hidden sources kept sending until a new choice replaced them.
Source choices sent no settings writes. The simulator keeps all 48 bytes.

## Screen lighting on the virtual OCTO

On 12 December 2026 the Windows guest showed full-screen test colours at
1920 × 1080. AMBIENTpx ran on LED controller records 0 and 1, with 15
LEDs each, and on record 6, with 24. A log of the simulator's bulk OUT
calls kept every packet whole. In 1 h 48 min it held 444,721 screen
packets of 364 bytes and one override packet. `wire.md` 9.5 gives the
layout and timing.

QEMU's capture kept the first 256 bytes of each packet, and logged no
completion for 26 of them. `vm/usbpcap.py` pairs the other 444,695 with
their payloads. It cannot export a whole screen packet from such a
capture.

Fed to the simulator in order, all 444,722 packets were acknowledged.
It counted 444,721 as `screen` and refused none. The simulator exposes
the last valid packet of each record as `last-screen` in `ctl state`.
What a physical strip shows is **open**.
