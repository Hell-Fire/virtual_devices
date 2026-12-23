# Safety

These rules cover every virtual device. The OCTO is one example.

## Why it matters

A real OCTO often drives a pump.
A Coldplate service on your computer drives that real OCTO.
If the virtual OCTO appears on the same computer's USB, the service could take it instead of the real one.
The real OCTO would then lose the software sensors the service feeds it, and a pump that follows them would lose its input.

## The simulator never meets the real device

- Serve virtual devices only to a VM: over QEMU's usbredir, or over USB/IP attached inside the guest.
- Never `usbip attach` it on the computer that runs the simulator.
- Never pass a real device into a VM that also has a virtual one.
- Every server binds 127.0.0.1. A QEMU guest with user networking reaches it as 10.0.2.2.
- Stop only a process you started, by its PID. Never stop one found by its name.

## The real OCTO

These rules match the "Devices" rules in [Coldplate's AGENTS.md](https://github.com/sknowledge1/Coldplate/blob/main/AGENTS.md).

- Write to the real device only when its owner agrees. Before any write, save a baseline; afterwards restore it byte for byte.
- Never set a minimum pump speed in a test. Never test on the output that drives a pump.
- Never run a firmware update or a factory reset, on the real device or the virtual one.
- Decline a firmware update or a factory reset the Windows software offers.
- Alarms only on an output nothing depends on.

Reading is always allowed: status reports, settings reads, passive capture.

## The recorder

`python3 -m recorder` gives one real device to a VM that holds no virtual one.
It only reads the device. Settings and commands from the VM stop in the recorder's memory.
With `--no-vm` there is no VM at all.
A change to the recorder must keep it that way. `tests/test_recorder.py` checks it.

## The bench

`bench/octo_bench.py` writes to a real OCTO.
Its guards keep output 7 and every other channel at the baseline, and read the settings again before each write.
It assumes the pump is on output 7 and output 8 is unused. If your pump or anything you depend on is on output 8, do not run it.
Read [the bench guards](../bench/README.md#guards) and [running it on the real OCTO](../bench/README.md#on-the-real-octo) first.
Run it against the virtual OCTO in a guest first ([against the virtual OCTO](../bench/README.md#against-the-virtual-octo)).

## Serial numbers

The standalone OCTO's default serial number is `10000-00001`.
`fixtures/octo-1021/` is a real dump with the serial replaced.
Bench results and baselines hold the real device's serial. They go to `local/bench/`, which git ignores.
