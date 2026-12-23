# Recorded devices

Each folder with a `device.json` is a copy of one real unit. [Record your device](../docs/recording.md)
shows how one is made. `octo-1021/` and `golden/` are older and made by hand.

```sh
python3 -m virtual_devices serve octo:1020 vision:1018   # play them, into a virtual machine only
python3 -m virtual_devices check fixtures/octo-1020      # compare every answer with the files
```

A folder is called `<model>-<firmware>`, and `<model>-<firmware>-<unit>` from the second unit on.
`serve octo:1020:2` plays the second one. The player reads model, firmware and unit from
`device.json`, not from the folder's name.

## Coverage catalogue

[Recording coverage](../docs/coverage.md) groups the available evidence by model, firmware and
unit. The wishlist gives priority to first recordings, missing reports, pages and probe states.
Its 50–150 l/h high flow NEXT band is an **assumed** example inside the observed gap.
Run `python3 -m virtual_devices coverage` to preview the document, add `--write` to regenerate
it or `--check` to verify it. Only decoded values and fixed labels appear in the generated text.

## Comparing submissions

```sh
python3 -m virtual_devices compare fixtures/highflow-1017-2
python3 -m virtual_devices compare --base local/base/fixtures --summary
```

The first command compares a folder with its peers in this checkout. The second reviews all
recording changes against the fixtures directory of a separate base checkout. CI uses the PR base
and writes a table of recommendations and a comparison per folder to the Actions summary.
The offline job separately checks that the tracked catalogue matches the public recordings. Run `check` as well to verify playback.

- **KEEP** recommends keeping a new model, firmware or unit that adds coverage. The second
  high flow NEXT in [#15](https://github.com/sknowledge1/virtual_devices/pull/15) covers 32.7–32.8 l/h.
  The first in [#12](https://github.com/sknowledge1/virtual_devices/pull/12) covers 178.7–179.0 l/h.
- **KEEP + INVESTIGATE** highlights new USB descriptors, report layouts or conflicting answers
  and read-backs for the same test, step and write. Conditions may differ between recordings.
- **SUPPLEMENT** proposes adding missing evidence to an unchanged recording. Verify that the
  contributor used the same retained recording before accepting it. No unit identity is inferred.
- **SKIP** means the other recordings together cover the decoded observations. Retain just a
  reference to the public submission if a reviewer confirms independent evidence. For that case
  only, pass `--independent` with a single folder to recommend **CORROBORATE**.
- **REVIEW** means the readings or changed feature reports need interpretation.
- **BLOCK** fails the comparison for an exact duplicate or an overwrite. CI protects existing files
  including `device.json`, apart from the README. Adding missing files is allowed. An exact duplicate
  has the same model, firmware, report layout and byte-identical captured files including status,
  irrespective of the README, unit number or recording date. All other recommendations are advisory.

The comparison uses **seen** descriptors, settings, report IDs, page layouts and control counts.
It skips USB serial strings, name reports, display pictures and marked private settings bytes for
coverage. The raw byte count includes checksums. Valid dependent checksums, changes to labels,
timestamps and cumulative counters alone add no coverage. Reactions compare answers and read-backs.
Whether two devices respond differently over time remains **open**.

[Model layouts](../docs/models.md) supply the **decoded** fields. Known lengths cover high flow NEXT
flow, temperatures and quality, D5 NEXT flow, temperature and speeds, OCTO and QUADRO temperatures
and speeds and LEAKSHIELD pressure, volume and feeds. Hardware words are available for OCTO and
aquaero 5 and 6. Controller modes and power limits follow the same layouts as the simulator.
A stopped output may have a fan connected. Physical wiring and undecoded fields remain **open**.

The thresholds are **assumed** for review. A sample adds coverage if it is further from every
existing sample than 5 l/h, 0.5 °C, 100 rpm, 1 percentage point, 5 mbar or 10 ml respectively.
This preserves gaps between observed ranges. Changes in sensor availability and stopped outputs
count separately. A period must differ by more than both 10% and 5 ms.

## Files

| File | What it holds |
|---|---|
| `device.json` | What the player needs to know, and what was replaced or left out |
| `usb-descriptors.bin` | The device descriptor, then the configuration |
| `string<n>.bin`, `bos.bin`, `msos20.bin`, `hid-report-descriptor-<n>.bin` | The other descriptors, if the device has them |
| `feature-<id>.bin` | A feature report as read, the ID in hex |
| `status.jsonl` | The reports the device sent, or its answers when asked for the status |
| `reactions.jsonl` | What it did after test writes. No folder has one yet |
| `pages.jsonl`, `settings.jsonl`, `session.json` | What the Windows software showed and wrote |

Every offset counts from the report ID.

## device.json

Format 1 has only the keys marked 1. The player works the others out from the model and the
recorded reports. New folders are format 2 and have all of them.

| Key | Format | Meaning |
|---|---|---|
| `name`, `product` | 1 | USB product name and product ID |
| `firmware`, `firmware_offset` | 1 | The number, and where the status carries it. Null if unknown |
| `interface`, `reports` | 1 | The interface with the device's own reports. For each interface `[kind, id, length]`, kind 1 input, 2 output, 3 feature |
| `serial_offset` | 1 | Where the status carries the serial number |
| `save_kind`, `software`, `recorded`, `statuses` | 1 | `output` or `feature`, version of the Windows software, date, number of status reports |
| `format`, `model`, `unit` | 2 | `2`, a key from `python3 -m virtual_devices list`, and the unit from 1 |
| `serial_size`, `byteorder` | 2 | Two or four bytes, `big` or `little` |
| `status` | 2 | `kind` is `input` if it comes by itself, `feature` if it must be asked for. `id`. `period_ms` is the median time between two |
| `settings`, `names` | 2 | Their feature report IDs, or null |
| `save` | 2 | `kind` and `data` of the save command, or null |
| `checksum` | 2 | `crc16_usb` if the recorded settings have a valid one, else `none` |
| `counters` | 2 | Fields that count on by themselves: `offset`, `size`, and the `step_ms` of one step |
| `packets` | 2 | Packets the model is known to accept: `kind` is `bulk` or `output`, `id`, `length` |
| `changed` | 2 | Each place that was replaced or blanked. `why` is `serial`, `key`, `name`, `picture` or `unexplained` |
| `missing` | 2 | What was not read or left out, and why |
| `made_with` | 2 | The program that made the folder |

## status.jsonl

One line for each report: `[ms, what]`, or `[ms, what, id]` for a report other than the status.
`what` is the whole report as hex, or the runs `[[offset, hex], …]` that changed since the last
line with the same ID.

## reactions.jsonl

The first line is `{"reactions": 1, "collector": "<version>", "recorded": "<date>"}`. Then comes one line
for each write, in the order they were sent. `virtual_devices/reactions.py` reads and writes the
file, and `check` proves its form. The player does not answer from it yet.

| Key | Meaning |
|---|---|
| `test`, `step`, `at` | Name of the test, step, and ms since the first write |
| `write` | A feature report as `{"kind": "feature", "id", "runs": [[offset, old, new], …]}` against `feature-<id>.bin`, without the checksum. Anything else whole, as `{"kind": "bulk" or "output", "id", "data"}` |
| `answer`, `took` | `ok`, `refused` or `none`, and the ms until it came |
| `read` | `same`, `none` if it was not read back, or `[[offset, written, read], …]` where the device kept something else |
| `status` | `[ms since the write, what]` as in `status.jsonl`. Only the first one of the file is whole |

## Setups

A file `setups/<folder>+<folder>.json` names the devices of one person, so that
`serve --setup <name>` starts them together. The player reads only the folders. The rest is what
the person said.

| Key | Meaning |
|---|---|
| `format`, `recorded`, `collector`, `system` | `1`, date, version, `linux` or `windows` |
| `devices` | For each device `folder`, and if answered `outputs` (`fan`, `pump`, `empty` or `unsure` for each) and `said` (`display`, `light`, `sensors`, `flow`, `strips`, `signal`) |
| `aquabus` | `{"from", "to", "said"}`, counting `devices` from 0 |

## Private data

No real serial number or device key is in a folder. Serial numbers are `10000-00001`,
`10000-00002` and so on, or `10000`, `10001` for a device with one word.
In format 2 the names of fans, sensors and profiles are replaced and pictures left out. The three
folders of format 1 still have the names and pictures of their owner's devices.
[The test vectors](../tests/vectors/mask.json) state the rules.
