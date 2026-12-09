# Fidelity

Each behaviour the virtual OCTO reproduces, with its evidence and where the
specs give it. Marks as in `docs/spec/behaviour.md`: **seen**, **measured**,
**reported**, **decoded**, **assumed**, **open**. Codes B, P, A, F, D, S, X
are the sources named there. "Run" means the end-to-end runs in a Fedora
guest on 2026-12-09 (kernel 7.3.8, `coldplatectl` 0.5.0); their transcripts
stay in `local/e2e/`.

## USB identity and descriptors (`descriptors.py`)

| Behaviour | Mark | Source |
|---|---|---|
| Full speed; device descriptor, 65-byte configuration set, HID descriptor, endpoints `0x81`, `0x02`, `0x83` as dumped | seen | wire.md 1.1–1.3; X `usb-descriptors.bin`, `lsusb-v.txt`. Run: guest `lsusb -v` equals `lsusb-v.txt` but for the bus and device numbers, over usbredir and USB/IP |
| HID report descriptor, 60 bytes | seen | wire.md 2; X `hid-report-descriptor-hidraw5.bin` |
| Strings 0–5 as dumped; the serial string is `10000-00001` | seen; serial made up | wire.md 1.4; descriptors README |
| Strings answer whatever the language ID; string `0xEE` (`MSFT100`, vendor code 7) | seen at the IDs read; other IDs assumed (one language) | descriptors README; wire.md 1.4 |
| Missing string indexes stall | assumed | USB 2.0 |
| BOS of 33 bytes with the MS OS 2.0 platform capability only, as read | seen | `descriptors/bos.bin`; wire.md 1.5. The fixture README also names a USB 2.0 extension, which is not in the bytes nor in the real `lsusb -v` |
| MS OS 2.0 set (178 bytes, WinUSB on interface 0) on vendor request 7, index 7 | seen | `descriptors/msos20.bin`; wire.md 1.5 |
| MS OS 1.0 index 4 and 5 answer zeros (40 and 146 bytes), cut to wLength; `C0` and `C1` both taken | seen (`C1` for index 5 only) | descriptors README |
| Other vendor requests stall | assumed | hosts.md 5.4 |
| Device qualifier and other-speed configuration stall | seen | descriptors README |
| Debug, interface, endpoint and IAD descriptor requests stall; so do other configuration and BOS indexes | assumed | USB 2.0 |
| GET_STATUS device `00 00`; GET_CONFIGURATION answers the value | seen | `status-device.bin`, `configuration.bin` |
| GET_STATUS interface `00 00`; endpoint `01 00` while halted | assumed | design.md "Choices" |
| SET_CONFIGURATION 0 or 1, SET_INTERFACE alt 0, CLEAR/SET_FEATURE endpoint halt; requests to interfaces and endpoints stall in configuration 0 | assumed | USB 2.0; wire.md 1.3 |
| SET_IDLE and SET_PROTOCOL acknowledged; GET_IDLE and GET_PROTOCOL answer the stored value | assumed | wire.md 3; design.md "Choices" |
| SET_ADDRESS acknowledged | assumed | hosts.md 2: it never reaches the device |
| Remote wakeup and test mode stall | assumed | bmAttributes has no remote-wakeup bit, wire.md 1.3 |

## Reports and their pipes (`reports.py`, `device.py`)

| Behaviour | Mark | Source |
|---|---|---|
| Status `0x01`, 327 bytes on interrupt IN `0x83`, five pieces of 64 and one of 7 | seen | wire.md 3; usbredir.md run 2 |
| About one status report a second | seen | P:45; X probe "3 in 3 s". Run: probe saw 3 in 3 s |
| First report one period after power-on | assumed | open-questions a12; design.md "Choices" |
| A waiting report no host has started is replaced by the newest; a started one finishes first | assumed | open-questions a13 |
| GET_REPORT input 1 answers a freshly built status | assumed | open-questions a8; wire.md 3 |
| GET_REPORT answers `min(wLength, length)` bytes | assumed | open-questions a9; wire.md 3 |
| Settings `0x03` (1631) and names `0x08` (1013) read and write on EP0; read back as written | seen | wire.md 3, 6, 8. Run: `coldplatectl dump` equals the fixtures; set and name read back |
| Save: output report 2, the 11 recorded bytes | seen | wire.md 7; P:99-100 |
| Feature report 2 taken as a save (the kernel driver's form) | reported, taken by assumption | wire.md 3; P:105; open-questions b2 |
| GET_REPORT or SET_REPORT of an undeclared ID stalls | assumed | hosts.md 5.4 |
| A refused settings or names write (wrong ID, length, CRC, structure word) is acknowledged and changes nothing | assumed | open-questions b3, b4 |
| Bulk `0x04`, `0x0C`, `0x0A` with a bad CRC or length are acknowledged and ignored | assumed | open-questions b7 |
| An unknown bulk selector is acknowledged | assumed | wire.md 9 |
| CRC-16/USB over bytes 1..n−3, big-endian at the end | seen | wire.md 4 |
| Status fields: serial, hardware 1000, firmware 1021, `0x0F`, uptime, starts, operating seconds, temperatures, software sensors, supply, totals, flow, fan records, controller records, alarm words | seen | wire.md 5, 5.1–5.3, 10 |
| Status words `0x21` + 2n: fan n's current in 0.5 mA, 0 when the fan draws nothing; the current field is the word / 2, floored | decoded hint (30 of 32 slots in four reports) | wire.md 5.4 |
| Status bytes of unknown meaning (`0x20`, `0x31..0x3C` and others) copied from the dumped report. `0x20`, `0x31..0x32`, `0x39..0x3A` change on the device; here they stay still | seen bytes, meaning open, not modelled | wire.md 5.4, 11; X `input-01.bin` |
| Fan flags byte written whole from the firmware; other bits 0 | seen | wire.md 5.1 |
| Totals `0x77`, `0x79` = sums of fan currents and powers | seen | wire.md 5.1; behaviour.md "Output to speed" (X exact) |
| Status fan power word = output, 100 % while boosting | seen | wire.md 5.1 flag `0x04`; behaviour.md "Start boost" |
| Query `C8 64` on bulk OUT; 12-byte answer on bulk IN `0x81` with the profile at byte 9 | seen | wire.md 9.4; hosts.md 1. Run: `coldplatectl info` |
| Answers queue in order; a read shorter than 12 bytes overflows with the cut answer | assumed | open-questions a22 |
| Profile byte read from the settings in force | assumed | behaviour.md "Profiles" (model D:329-331) |
| Query bytes 10–11 are `00 00` | seen; byte 9 position assumed | wire.md 9.4 |
| Serial halves 5 digits each, at most 65535 | decoded | wire.md 1.4, 10; hosts.md "Contradictions" |
| A software sensor or override shows from the next status report | seen | P:399; wire.md 9.1 |
| A request between ticks acts at the last tick's time; a software sensor packet is the exception and counts its 15 s from its arrival | assumed; the 15 s seen | design.md "Clock"; behaviour.md "Software sensors" |
| USB reset or SET_CONFIGURATION keeps settings, overrides and software sensors; clears the interrupt buffer and bulk answers | assumed | open-questions b21 |
| A latency fault delays a whole status report, every piece by the same time; pieces never overtake | simulator choice | design.md "Faults" |
| Endpoints answer whatever the configuration value | assumed | none |

## Settings in force, save and power (`memory.py`)

| Behaviour | Mark | Source |
|---|---|---|
| Factory flash from the dump: settings, names, starts 4222, operating seconds 53169021 | seen | X `feature-03.bin`, `feature-08.bin`, `input-01.bin` |
| A settings or names write takes effect at once | seen | P:94-95, 314-315 |
| A save copies settings and names to flash | seen | P:99-115 |
| Power cut: unsaved settings and overrides gone; saved ones back | seen | P:112; behaviour.md "Settings in force" |
| Names written with no save fall back to factory names at the next power-on; names earlier saves covered are lost too | seen; factory names partly assumed | P:333-334 |
| Factory names: `Fan 5 `..`Fan 8 ` with a trailing space, `Sensor 1`, a space in slot 25 | seen | wire.md 8; P:333 |
| Factory names: `Fan 1 `..`Fan 4 `, LED controllers, sensors 2–4, flow, software sensors | assumed | taken from the dump's texts |
| Status `0x0F` after a save: the new checksum from 500 ms after it | seen (0.02 to 1.04 s), 500 ms assumed | P:58; wire.md 5.5 |
| Status `0x0F` after an unsaved write: the checksum of the settings in force before it | seen, exact rule open | P:58; open-questions b1 |
| A names write leaves `0x0F` alone | assumed | open-questions b1 |
| After a power-on `0x0F` shows the settings served | seen | golden.md |
| Start count +1 per power-on; uptime from 0 in 0.1 s steps | seen | P:59-60 |
| Operating seconds +1200 each time the uptime passes a multiple of 1200 s | seen | P:61 |
| Operating seconds +1 per start | decoded | behaviour.md "Operating seconds" |
| The part of 1200 s left at a power cut is lost | open, chosen | open-questions a17 |
| `old-settings` fault serves an older saved copy in RAM | seen twice, cause open | B:200-207 |
| A profile switch is a settings write plus a save; without the save it is lost at a power cut | seen | P:465-467, 112 |

## Control (`firmware.py`)

| Behaviour | Mark | Source |
|---|---|---|
| Power preset: output = preset exactly, no fitting, no fallback | measured | behaviour.md "Power preset" (B:12-14, 157-158). Run: fan 8 preset 37 % gave 37.00 % in `status`, sysfs and the simulator |
| Curve: 16 points, straight lines, ends held | measured | behaviour.md "Curve controller" (B:17-19) |
| Curve interpolation floors | decoded (rising); falling assumed | behaviour.md "Rounding" |
| Curve stops at 0 % and starts at the startup temperature (`>=`); hysteresis has no effect | measured | B:20-25, 274 |
| Running state: above 0 % the second before, in any mode; hold minimum does not count | measured | B:27-29 |
| Running at power-on; target-to-curve switch runs if the target output was above 0; a follower's running not updated | assumed (model) | B:439-440; F:84-92, 195-207; open-questions d4 |
| Target controller: P, I, D, reset time, hysteresis dead band, signed 32-bit wrapping, I sum 0..100 % | measured | behaviour.md "Target temperature controller" (B:43-120) |
| Target loop every 25 ms, standing still without a source value or outside target mode | measured | B:45, 62-65 |
| Curve, fallback, follow and boost evaluated every 25 ms tick on live readings | assumed | behaviour.md "Timing"; open-questions b16 |
| Fitting: min + floor(c × (max − min) / 10000) | measured and decoded | behaviour.md "Rounding" (B:35; X) |
| Fitting with minimum above maximum uses the formula as is | open, chosen | behaviour.md "Minimum, maximum" |
| Fallback exact, not fitted; 0 % switches off | measured | B:154-158 |
| Follow: mode 3..10 takes fan 1..8's controller output and output; own limits ignored; own boost acts | measured | behaviour.md "Follow another fan" (B:122-125); X |
| Follow loops and modes above 10 keep the last controller and output | assumed (model) | F:176-193; open-questions b14 |
| Start boost: 100 % until a speed signal; flag `0x04` | measured | behaviour.md "Start boost" (B:137-149) |
| 3 % boost cycle about 5 s (measured about 6 s) | measured, model close | B:150 |
| No-speed flag `0x08` 5 s after output above 0 with no speed signal; cleared at output 0 or a speed signal | seen and measured | P:71; B:228-232 |
| Speed alarm on the no-speed flag; switching it on during a standstill raises it at once | measured; the "at once" assumed | B:220 |
| Temperature alarm after 2 s strictly above the limit; a missing sensor after 2 s | measured; strict assumed | B:217-218; F:312 |
| Flow alarm strictly below the limit after 2 s | assumed | F:319; B:219, 435 |
| `0x137` alarms now; `0x13B` alarms seen until the switch goes off | seen and measured | P:89-90; B:222-224 |
| No alarm changes an output | measured | B:225-226 |
| Signal output: 0 and 3 on while no alarm, 2 on while one is, 1 a 1 s pulse per new alarm | assumed | behaviour.md "Alarms"; B:432; open-questions d8 |
| Sources 0..3 sensors, 4 flow, 5..20 software sensors, `0xFFFF` none | seen; 4 reported; 7..20 assumed | behaviour.md "Controller sources" |
| Software sensors: dropped at the first 25 ms tick 15 s or more after the last real value arrived (15.000 to 15.024 s); `0x7FFF` neither renews nor clears; unit byte ignored | seen and measured (15.0 to 15.1 s); unit open | P:400-402; B:163 |
| A controller reads a software sensor as 0.01 °C whatever its unit | assumed | P:390-392 |
| `0x8000` and `0x7FFE` are values | assumed | P:402 |
| Temperature offsets added to the reported value and the controller input | assumed | open-questions d9; P:125 |
| Flow = floor(pulses per hour × 10 × (10000 + correction) / (pulses × 10000)); no meter gives 0 and a fallback | assumed; 0 without meter seen | open-questions d7; P:67 |
| A controller reads the flow in 0.1 l/h as 0.01 °C | assumed | P:175-178 |
| Overrides: (controller + offsets) × scale / 1000 floored, clamped 0..10000; preset takes the input offset as percent | measured cases; rounding assumed | behaviour.md "Controller override" (B:175-182); open-questions b9 |
| No override during a fallback; a follower's own override ignored | model; measured | F:238-246; B:123-124 |
| Overrides neutral at power-on | assumed | B:185-187; open-questions d1 |
| Status echoes the override per fan, and the controller output before fitting | seen | P:73-82 |
| Strip channels 8 and 9 echo the override and output 10000 | assumed | P:83; X |
| No software sensor value at power-on | seen and measured | X; B:196-198 |

## Fans, pump and water (`plant.py`)

| Behaviour | Mark | Source |
|---|---|---|
| Headers 1–6 fans, 7 the pump, 8 empty; full speeds 1680, 1450, 1380, 1335, 1465, 1360, 2780 rpm | assumed (demo) | D:256-303 |
| Fans start at 10 % and stop at 5 % | measured (fan 1) | B:151 |
| Speed nears full × output, 0.7 of the gap left per second; reading + 6 × noise | assumed (demo) | D:856-910 |
| Speed signal 2 s after a start; reading held 3 s after a stop | assumed (demo) | D:856-910 |
| Empty header: 0 rpm, supply voltage above 0 % | seen and measured | B:433-434; X fan 8 |
| Voltage = supply (12.16 V) above 0 %, 0 V at 0 % | decoded | behaviour.md "Output to speed" (X) |
| Current full_ma × output^1.6 (82, 20, 20, 25, 25, 22 mA), kept in 0.5 mA; gives the dump's currents and its words at `0x21` at 32.87 % | assumed fit | X; wire.md 5.4 |
| Stalled fan draws 7 mA (word 14 at `0x21` + 2n) | measured; the word decoded | B:152; wire.md 5.4 |
| Pump draws 0 mA | seen, why open | X; open-questions a19 |
| Power = floor(V × I / 1000) | decoded | X |
| Torque from the power and speed words, 0 at 1 rpm or below | seen formula; the words differ from the device's finer readings | P:70; open-questions a18 |
| Water starts at 33.5 °C and drifts within 20..45 °C; sensors 2–4 not connected | assumed (demo); sensors seen | D; X |

## Transports

| Behaviour | Mark | Source |
|---|---|---|
| usbredir: hello with caps `0xFE`, then interface_info, ep_info, device_connect after the peer's hello | decoded, bytes seen | usbredir.md "Connection order", rows 1-5 |
| usbredir: 64-bit ids when both sides set cap 5 | decoded | usbredir.md "Header" |
| usbredir: endpoint 0 in ep_info with max packet 0, as usbredirhost sends it | decoded; seen working in the guest check of 2026-12-09 | usbredir.md "ep_info"; host.c 470-487 |
| usbredir: interrupt pieces with ids from 0 per stream, 64 × 5 + 7 | seen | usbredir.md run 2 |
| usbredir: status codes, cancels, resets, set_configuration and alt settings as usbredirhost answers them | decoded | usbredir.md; host.c |
| usbredir: a control packet left hanging times out after 5000 ms | decoded | usbredirhost control timeout |
| usbredir: a reset with no transfer since the last does nothing | decoded | host.c 1656-1680 |
| usbredir: after a reset the device stays in configuration 1 with its alt settings; halts, idle rate and protocol clear | decoded | usbredir.md "reset received"; host.c 803-818, 1693-1696, 1729-1740 |
| usbredir: the answer to `C8 64` goes out after the bulk OUT that carried it completes | assumed | usbredir.md "Bulk transfers" |
| usbredir: interrupt pieces go out in order, a late one holding back those after it | decoded | redirect.c 834-916 |
| usbredir: the `halt` fault on status sends `interrupt_receiving_status` stall, as QEMU usb-host passthrough would show it; usbredirhost would clear the halt itself and resubmit | simulator choice | host.c 1316-1337, 1621-1623 |
| USB/IP: protocol 1.1.1, bus ID `99-1`, full speed, the device record from the descriptors | seen for speed; ID made up | existing-fake.md "Operations"; wire.md 1.1 |
| USB/IP: RET_SUBMIT carries devid, direction and ep 0 | decoded | Linux usbip-host |
| USB/IP: refusals ST_NODEV and ST_DEV_BUSY | decoded | usbipd |
| USB/IP: stall as EPIPE, error EPROTO, short read EOVERFLOW | decoded for EPIPE; rest assumed | hosts.md 2 |
| USB/IP: unlink answers ECONNRESET for a waiting URB, 0 after completion | decoded | existing-fake.md |
| USB/IP: URBs on one IN or bulk endpoint complete in order; a bulk IN answer waits for the bulk OUT that asked for it | assumed | USB 2.0 pipes |
| One host at a time: while a usbredir guest or a USB/IP importer has the device, the other transport lists nothing, refuses an import (ST_DEV_BUSY) or waits to plug in | assumed | a real OCTO is on one bus |
| No zero-length packet after a multiple of 64 bytes | assumed | design.md "Choices" |
| Linux enumerates, binds `aquacomputer_d5next` and `hid-generic`, reads hwmon values equal to the simulator's state | run | hosts.md 3. Run: `sensors`, `coldplatectl probe` match the real probe but for live values |

## Faults (simulator only)

The faults stand in for host-side troubles; none claims device behaviour
except where marked. A fault's `value` and `count` are checked when it is
set: a value that is not a number, not finite or out of range is refused.

| Fault | Mark | Source |
|---|---|---|
| `garbage`, `slow`, `checksum`, `stall`, `hang`, `disconnect`, `firmware`, `silent`, `reject` | kept from the old fake | existing-fake.md "Faults" |
| `short`, `long`, `serial`, `stale`, `halt`, `latency` | added for host tests | existing-fake.md "Faults to add" |
| `old-settings` | seen twice | B:200-207 |
| `factory-names` | seen | P:333-334 |
| `eproto`: feature 3 and 8 fail after a bulk packet | reported | open-aqua, P:432-441; open-questions a11 |

## Modelled, not measured

These run on a model because nothing was measured on the device:

- The fan and pump speeds, their smoothing and noise, the currents and the
  water temperature (demo model and a fit to one dump).
- The evaluation rate of the curve, fallback, follow and boost.
- The signal output in every mode.
- The flow from pulses, the flow alarm's delay, and the flow as a source.
- Temperature offsets in reports and controller input.
- Override rounding, and overrides during a fallback.
- Running state at power-on and after mode switches.
- The 500 ms of the `0x0F` change after a save, and `0x0F` after a names
  write.
- Factory names other than those seen.
- Answers to malformed writes, undeclared report IDs, class requests and
  most standard requests.
- Torque from the reported words, where the device uses finer readings.
- Whether a status report waits for a slow host.

## Not simulated

- RGBpx: the LED settings are stored and read back, but nothing lights.
- Sound packets are checked and dropped.
- Firmware update and factory reset.
- The aquabus and any device behind it.
- Electrical limits (25 W per output, 100 W in all).
- USB suspend, resume and remote wakeup; low or high speed.
- Isochronous transfers and bulk streams.
- Why the device twice started with old settings: the fault only replays
  it.
- The physical signal output: its state is in `ctl state` only.
