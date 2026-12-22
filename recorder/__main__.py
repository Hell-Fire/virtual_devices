"""One command records your Aqua Computer devices. Run it again after every stop: it goes on where it was.

  python3 -m recorder            do the next steps, until a person is needed or all is done
  python3 -m recorder status     where it stands, in a few lines
  python3 -m recorder look       save the guest's screen as local/recorder/screen.png
  python3 -m recorder click X Y  click there (with the guest running)
  python3 -m recorder pack       write the public files again, with --hide TEXT to mask a name
  python3 -m recorder send       open the pull request with your GitHub login, after you looked at the files
  python3 -m recorder stop       stop the guest

It never writes to a device. Changes made in the Windows software stay in the recorder.
"""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path

from . import LOCAL, ROOT, Stop
from .pack import Mask, check, leaks, pack, serial_of, typed
from .read import read
from .usbfs import Usb, find

UPSTREAM = "sknowledge1/virtual_devices"
STATE = LOCAL / "state.json"
LOG = LOCAL / "log.txt"
TERMS = """Before it starts, please agree to these points. Then run: python3 -m recorder --agree

- It downloads about 8 GB and needs 45 GB of disk space, 6 GB of free memory and one to three hours.
- Windows 11 Enterprise Evaluation comes from Microsoft, and the device software from its maker.
  You accept their terms by using them. Both run only inside a virtual machine.
- The device software registers your devices with its maker online, as on any Windows PC.
- Each device is lent to the virtual machine for a while. Your pump and fans keep their settings,
  but Linux programs cannot reach that device meanwhile. Stop fan programs that need it.
  A fan that follows a software sensor runs at its fallback power until the device is back.
- Nothing is uploaded. You decide about the pull request at the end."""


def say(text):
    line = f"{time.strftime('%H:%M')} {text}"
    print(line, flush=True)
    with LOG.open("a") as log:
        log.write(line + "\n")


def trace():
    with (LOCAL / "errors.txt").open("a") as log:
        traceback.print_exc(file=log)


def load():
    return json.loads(STATE.read_text()) if STATE.is_file() else {}


def keep(state):
    part = STATE.with_suffix(".tmp")
    part.write_text(json.dumps(state, indent=2) + "\n")
    part.replace(STATE)


def folder(found):
    """A device's private folder. It follows the unit and not the USB port, and its name does not show the serial."""
    return LOCAL / f"{found.product:04x}-{hashlib.sha256((found.serial or found.path.name).encode()).hexdigest()[:8]}"


def devices():
    found = find()
    if not found:
        raise Stop("No Aqua Computer device is connected by USB.")
    locked = [str(d.node) for d in found if not d.writable]
    if locked:
        raise Stop("This computer's user may not open the devices yet. Run this once, then run the recorder again:\n\n"
                   f"  sudo chown {os.getuid()} {' '.join(locked)}\n\nIt lasts until a device is replugged or the PC restarts.")
    return found


def twin(found, others):
    """Two devices of one model with the same firmware need only one walk through the pages."""
    from .bridge import FIRMWARE_AT
    def firmware(device):
        path = folder(device) / "input.jsonl"
        line = path.read_text().splitlines()[0] if path.is_file() else '[0, ""]'
        return device.product, bytes.fromhex(json.loads(line)[1])[FIRMWARE_AT:FIRMWARE_AT + 2]
    return next((o for o in others if firmware(o) == firmware(found)), None)


def recorded():
    """The folders of the last run, or of a run that ended early: one per model, a walked one first."""
    if load().get("folders"):
        return [Path(f) for f in load()["folders"]]
    found = {}
    for path in sorted(LOCAL.glob("*/read.json"), key=lambda p: not (p.parent / "walk.json").is_file()):
        found.setdefault(path.parent.name.partition("-")[0], path.parent)
    if not found:
        raise Stop("There is no recording yet. Run: python3 -m recorder")
    return list(found.values())


def run(args):
    from . import guest
    from .bridge import Source
    from .session import record

    state = load()
    if args.agree:
        state["agreed"] = True
        keep(state)
    if not state.get("agreed"):
        raise Stop(TERMS)
    needs = guest.missing()
    if needs:
        raise Stop("Please install or arrange first:\n- " + "\n- ".join(needs))
    found, reasons = [], []
    for device in devices():
        place = folder(device)
        try:
            if not (place / "read.json").is_file():
                say(f"reading {device.name}, two minutes")
                with Usb(device) as usb:
                    read(Source(usb), device, place)
            found.append(device)
        except Stop as reason:
            say(f"going on without it: {reason}")
            reasons.append(str(reason))
    if not found:
        raise Stop("\n\n".join(reasons))
    if guest.free_mb() < guest.MEMORY_MB + 700 and not guest.vm.running():
        raise Stop("Close some programs: the Windows guest needs 6 GB of free memory.")
    if not guest.done("clean"):
        guest.fetch(say)
        guest.install(say)
    first, reasons = [], []
    for device in found:
        same = twin(device, first)
        if same:
            say(f"a second {device.name} with the same firmware needs no walk")
            continue
        first.append(device)
        if not (folder(device) / "walk.done").is_file():
            try:
                record(device, folder(device), say)
            except (Stop, RuntimeError, OSError, subprocess.SubprocessError) as error:
                reason = str(error)
                if not isinstance(error, Stop):
                    trace()
                    reason = "the connection to the Windows guest broke. Run this again."
                say(f"{device.name} is not done: {reason}")
                reasons.append(f"{device.name}: {reason}")
    if reasons:
        raise Stop("\n\n".join(reasons))
    finish([folder(d) for d in first], args.hide)


def finish(folders, hide=()):
    """Write the public files. Names hidden once stay hidden."""
    hide = sorted({*load().get("hide", []), *hide})
    keep(load() | {"hide": hide, "folders": [str(f) for f in folders], "made": []})
    made = []
    for place in folders:
        target = pack(place, ROOT / "fixtures", hide)
        checked = check(target)
        made.append(target)
        say(f"{target.relative_to(ROOT)}: {checked['reports']} reports and {checked['writes']} writes play back")
    about = [json.loads((m / "device.json").read_text()) for m in made]
    title = "Devices: recordings of " + ", ".join(f"{d['name']} {d['firmware']}" for d in about)
    (LOCAL / "pull-request.md").write_text(
        "Recorded from real devices with `python3 -m recorder`. The devices were only read.\n\n"
        + "\n".join(f"- `{m.relative_to(ROOT)}`: see its README" for m in made)
        + "\n\nSerial numbers are replaced. The recorder played every file back before this pull request.\n")
    (LOCAL / "names.txt").write_text("\n".join(sorted({text for m in made for text in typed(m)})) + "\n")
    keep(load() | {"title": title, "made": [str(m.relative_to(ROOT)) for m in made]})
    print(f"""
All done. Nothing is public yet. Look at these first:
  {LOCAL / 'names.txt'}   names and texts from your devices
  {' '.join(str(m.relative_to(ROOT)) for m in made)}

Hide a name:            python3 -m recorder pack --hide "that name"
Open the pull request:  python3 -m recorder send""")


def send():
    """Open the pull request from the person's own GitHub account."""
    state = load()
    if not state.get("made"):
        raise Stop("There is nothing to send yet. Run: python3 -m recorder")
    if not shutil.which("gh") or subprocess.run(["gh", "auth", "status"], capture_output=True).returncode:
        raise Stop("Install GitHub's `gh` and log in with `gh auth login`. Then run this again.")
    for raw, made in zip(state["folders"], state["made"], strict=True):
        leaks(ROOT / made, Mask(serial_of(Path(raw)), state["hide"]))
        check(ROOT / made)
    branch = "devices/" + "-".join(Path(m).name for m in state["made"])

    def do(*command, **more):
        done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, env=os.environ | more)
        if done.returncode:
            raise Stop(f"{' '.join(command[:3])} failed:\n{done.stderr.strip() or done.stdout.strip()}")
        return done.stdout.strip()

    user = json.loads(do("gh", "api", "user"))
    login, own = user["login"], {"GIT_INDEX_FILE": str(LOCAL / "index")}
    for who in ("AUTHOR", "COMMITTER"):
        own |= {f"GIT_{who}_NAME": login, f"GIT_{who}_EMAIL": f"{user['id']}+{login}@users.noreply.github.com"}
    do("git", "read-tree", "HEAD", **own)
    do("git", "add", "--", *state["made"], **own)
    commit = do("git", "commit-tree", do("git", "write-tree", **own), "-p", "HEAD", "-m", state["title"], **own)
    do("gh", "repo", "fork", UPSTREAM, "--clone=false")
    do("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential", "push", "--force",
       f"https://github.com/{login}/{UPSTREAM.partition('/')[2]}.git", f"{commit}:refs/heads/{branch}")
    open_ = json.loads(do("gh", "pr", "list", "--repo", UPSTREAM, "--head", branch, "--author", login, "--json", "url"))
    print(open_[0]["url"] if open_ else
          do("gh", "pr", "create", "--repo", UPSTREAM, "--head", f"{login}:{branch}", "--title", state["title"],
             "--body-file", str(LOCAL / "pull-request.md")))


def status(_):
    state = load()
    lines = LOG.read_text().splitlines()[-4:] if LOG.is_file() else ["not started"]
    print("\n".join(lines))
    if state.get("stopped"):
        print("\nWaiting for a person:\n" + state["stopped"])


def taken(lock):
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def stop():
    """Let a running recorder unplug the device and shut Windows down, or stop a guest left over."""
    from .guest import left_over
    with (LOCAL / ".lock").open("a+") as lock:
        if not taken(lock):
            lock.seek(0)
            os.kill(int(lock.read()), signal.SIGTERM)
            print("stopping, up to four minutes")
            fcntl.flock(lock, fcntl.LOCK_EX)
        if vm := left_over():
            vm.stop(None)
    print("stopped; run the recorder again to go on")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m recorder", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agree", action="store_true", help="agree to the points it lists at the first run")
    parser.add_argument("--hide", action="append", default=[], metavar="TEXT", help="mask a name in the public files")
    commands = parser.add_subparsers(dest="command")
    for name in ("status", "look", "stop", "send"):
        commands.add_parser(name)
    commands.add_parser("pack").add_argument("--hide", action="append", default=[], metavar="TEXT")
    clicks = commands.add_parser("click")
    clicks.add_argument("x", type=int)
    clicks.add_argument("y", type=int)
    args = parser.parse_args(argv)
    os.umask(0o077)
    LOCAL.mkdir(parents=True, exist_ok=True)
    if args.command == "status":
        return status(args)
    if args.command == "stop":
        return stop()
    if args.command in ("look", "click"):
        from .guest import vm
        if args.command == "look":
            vm.shot_file(LOCAL / "screen.png")
            print(LOCAL / "screen.png")
        else:
            vm.click(argparse.Namespace(x=args.x, y=args.y, right=False, double=False))
        return None
    with (LOCAL / ".lock").open("a+") as lock:
        if not taken(lock):
            print("The recorder is already running. See: python3 -m recorder status")
            return 1
        lock.truncate(0)
        print(os.getpid(), file=lock, flush=True)
        for name in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(name, lambda *_: sys.exit(130))
        keep(load() | {"stopped": ""})
        try:
            if args.command == "send":
                send()
            elif args.command == "pack":
                finish(recorded(), args.hide)
            else:
                run(args)
        except (Stop, OSError, ValueError, SystemExit, subprocess.SubprocessError) as reason:
            if isinstance(reason, SystemExit) and not isinstance(reason.code, str):
                raise
            if not isinstance(reason, Stop):
                trace()
            keep(load() | {"stopped": str(reason)})
            print(f"\n{reason}")
            return 3
        except KeyboardInterrupt:
            print("stopped; run it again to go on")
            return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
