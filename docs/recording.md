# Record your device

This page shows how to make a virtual copy of an Aqua Computer device you own, and how to send it here as a pull request.
You need Linux, the device on USB, and one to three hours in which the computer mostly works alone.

## What it does

One command does everything it can by itself and stops when it needs you:

```sh
git clone https://github.com/sknowledge1/virtual_devices
cd virtual_devices
python3 -m recorder
```

Run the same command again after each stop. It goes on where it was.

1. It shows what you agree to.
2. It reads each device for two minutes.
3. It installs Windows in a virtual machine, once.
4. For each device it installs the maker's software in a fresh copy of that Windows, opens every page and uses every control once.
5. It writes `fixtures/<model>-<firmware>/`, plays the files back as a virtual device and compares them.
6. It stops. Nothing is public yet. Look at the files, then `python3 -m recorder send` opens the pull request with your GitHub login.

Two devices of one model with the same firmware count as one.

## Your device is only read

The recorder passes the device's answers to the virtual machine.
It keeps everything the Windows software writes in its own memory and shows it that copy from then on.
So the pages work as usual, while the pump, the fans and every alarm stay as you set them.
`recorder/usbfs.py` has no call that writes to a device, and the bridge asks it only for descriptors and
the reports the device lists. Tests check both.
However the recorder ends, a small helper process gives the device back to Linux.

- The recorder never clicks a firmware update or a factory reset.
- Linux programs cannot reach a device while it is recorded. A pump or fan that follows one of the device's own sensors goes on as before. One that follows a software sensor runs at its fallback power until the device is back.
- A LEAKSHIELD can press keys to shut the computer down. While it is recorded, those keys reach the virtual machine and not your computer. Stay near it.

## What it needs

- An x86-64 computer with virtualization, 6 GB of free memory and 45 GB of disk space
- QEMU with its usb-redir device, UEFI firmware for QEMU, `xorriso` and the `ssh` client

| Distribution | Packages |
|---|---|
| Fedora | `qemu-system-x86 qemu-img qemu-device-usb-redirect edk2-ovmf xorriso` |
| Debian, Ubuntu | `qemu-system-x86 qemu-utils ovmf xorriso openssh-client` |
| Arch | `qemu-system-x86 qemu-img qemu-hw-usb-redirect edk2-ovmf libisoburn openssh` |

Windows comes from Microsoft as a 90-day evaluation. The device software comes from its maker.
Both work only inside the virtual machine. The software registers the device with its maker online, as on any Windows computer.

## What becomes public

Only the files in `fixtures/<model>-<firmware>/`. Each folder has a README that lists them.
Serial numbers become `10000-00001`. Names you gave to sensors or fans stay in unless you hide them:

```sh
python3 -m recorder pack --hide "GPU of my name"
```

`local/recorder/names.txt` lists the names it found. Pictures of the screen, the raw reports and the
virtual machine stay in `local/`, which git ignores.
Delete that folder when the pull request is merged.

`send` needs GitHub's `gh`, logged in. It makes your fork, one commit with only these folders, and the pull request.
Your own branches stay as they are. After another `pack --hide`, run `send` again to replace the commit.
A name that was already public may stay readable on GitHub, so look before the first `send`.

## With an AI assistant

Give it this page. These rules keep it cheap and safe:

- Run `python3 -m recorder` in the background. It ends by itself when it is done or needs a person, and prints about 20 lines in all. If your tool tells you when a command ends, do not look before. Else run `python3 -m recorder status` every 15 minutes at most.
- When it stops, do what it says and run it again. Show the person the points to agree to, and wait for their answer before `--agree`.
- Leave commands with `sudo` to the person.
- Do not read files in `local/` or `fixtures/`. They are large. `status` and the texts it prints are enough.
- `python3 -m recorder look` saves the virtual machine's screen as a picture. Use it only when a step fails twice.
- Do not change the recorder to get past a stop. Report the message on the pull request or the issue, without serial numbers.
- At the end, show the person `local/recorder/names.txt` and ask what to hide. Run `python3 -m recorder send` only after they agree.

## If it stops for good

A device that cannot be finished does not hold up the others.

| What it says | What to do |
|---|---|
| Another program uses the device | Close Coldplate, liquidctl or other fan programs |
| The pages stay locked | The maker's update service for that device may have ended. Say so on the issue. `python3 -m recorder pack` makes the files without the pages, and they are useful too |
| A device sends no status report | The recorder leaves it out. Say so on the issue |
| Pages were left unfinished | Run it once more. It tries only those pages, then goes on without them |

`python3 -m recorder stop` stops the virtual machine. `python3 -m recorder pack` makes the public files from what is there.
