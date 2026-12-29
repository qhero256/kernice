# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What Kernice does before the system starts, in a PC that really restarts (K20, K21). Only inside a virtual machine that is thrown away.

At each start of that machine it does its next step: it breaks things and asks Kernice to mend them before the next start; it looks at what
came of it, and leaves the next one ready to die at the worst moment; and it looks at whether the PC started as always even so."""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

NOTES, STATE = Path("/root/before.json"), Path("/var/lib/kernice")
DOORS = ("/system-update", "/etc/system-update")
PAGE, OFFLINE = "/srv/old/page", Path("/opt/kernice/app/offline.py")
BAD = []


def say(*a):
    print("SMALL", *a, flush=True)


def sh(*cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=False)
    return r.returncode, r.stdout + r.stderr


def must(*cmd):
    code, text = sh(*cmd)
    if code:
        say("WRONG", cmd, code, text[-600:])
        sys.exit(1)
    return text


def do(name, args):
    code, text = sh("kernice", "do", name, json.dumps(args), "--yes", "--json")
    say(name, code, text[-900:])
    if code:
        BAD.append(f"{name}: {text[-300:]}")


def right(what, well):
    say("  ", "well " if well else "WRONG", what)
    if not well:
        BAD.append(what)


def system():
    return os.path.basename(os.path.realpath(must("findmnt", "-no", "SOURCE", "/").strip()))


def spare():
    """The disk of 1 GB: which name it gets depends on the machine."""
    rows = json.loads(must("lsblk", "-bJo", "NAME,SIZE,TYPE"))["blockdevices"]
    return next(d["name"] for d in rows if d["type"] == "disk" and int(d["size"]) == 1 << 30)


def checked(part):
    return re.search(r"^Last checked:\s+(.*)", must("dumpe2fs", "-h", f"/dev/{part}"), re.M)[1]


def breaking():
    """A program half installed, a disk with faults, a file in a place where nothing can be touched, and the disk of the system that has to be checked."""
    os.chdir("/root")
    Path("/etc/default/locale").write_text("LANG=es_ES.UTF-8\n")
    must("apt-get", "update", "-q")
    must("apt-get", "download", "-q", "hello")
    must("dpkg", "--unpack", *map(str, Path("/root").glob("hello_*.deb")))
    right("a program is half installed", "hello" in sh("dpkg", "--audit")[1])
    disk = spare()
    must("mkfs.ext4", "-q", "-F", f"/dev/{disk}")
    os.makedirs("/data")
    must("mount", f"/dev/{disk}", "/data")
    for n in range(20):
        Path(f"/data/{n}.txt").write_text(f"paper {n}\n" * 500)
    node = os.stat("/data/7.txt").st_ino
    must("umount", "/data")
    must("debugfs", "-w", "-R", f"freei <{node}>", f"/dev/{disk}")
    right("the disk has faults", sh("e2fsck", "-fn", f"/dev/{disk}")[0] != 0)
    with open("/etc/fstab", "a") as f:
        f.write(f"/dev/{disk} /data ext4 defaults,nofail 0 0\n")
    must("mount", "/data")
    old = os.path.dirname(PAGE)
    os.makedirs(old)
    Path(PAGE).write_text("nobody can take me out\n")
    must("mount", "--bind", old, old)
    must("mount", "-o", "remount,ro,bind", old)      # until the next start nothing can go out of there, whoever asks
    was = checked(system())
    do("stuck_go", {"paths": [PAGE]})
    right("the file is still there: nothing can be touched where it is", os.path.exists(PAGE))
    do("offline_want", {"names": ["packages", "memory", "disk"], "part": disk})
    do("disk_repair", {"part": system()})
    right("the order is there", any(os.path.islink(d) for d in DOORS))
    return {"disk": disk, "was": was}


def looking(notes):
    report = json.loads((STATE / "offline-report.json").read_text()) if (STATE / "offline-report.json").exists() else {}
    say("REPORT", json.dumps(report)[:3000])
    jobs = {j["name"]: j for j in report.get("jobs", [])}
    right("the four things were done", {n for n, j in jobs.items() if j["ok"]} == {"stuck", "packages", "memory", "disk"})
    right("the program is whole", not sh("dpkg", "--audit")[1].strip() and sh("hello")[0] == 0)
    right("the file is gone", not os.path.exists(PAGE))
    right("everything in the disk is still there", all(Path(f"/data/{n}.txt").read_text() == f"paper {n}\n" * 500 for n in range(20)))
    must("umount", "/data")
    right("the disk is well", sh("e2fsck", "-fn", f"/dev/{notes['disk']}")[0] == 0)
    must("mount", "/data")
    right(f"the disk of the system was checked: {notes['was']} → {checked(system())}", checked(system()) != notes["was"])
    free()
    code = "import json,sys; sys.path.insert(0, '/opt/kernice/app'); import offline; print(json.dumps([offline.report(), offline.waits()]))"
    say("SEEN", must("/usr/bin/python3", "-I", "-B", "-c", code)[:1500])
    do("offline_seen", {})
    # The worst moment: the next one dies before it does anything at all, not even taking the order away.
    do("offline_want", {"names": ["memory"]})
    text = OFFLINE.read_text()
    OFFLINE.write_text(text.replace("def main():\n", "def main():\n    os.kill(os.getpid(), 9)\n", 1))
    right("the order is there", any(os.path.islink(d) for d in DOORS))
    return {**notes, "text": text, "t": time.time()}


def free():
    right("no order is left: the next start is a normal one", not any(os.path.lexists(d) for d in DOORS))


def main():
    if os.geteuid() or not NOTES.parent.is_dir() or subprocess.run(["systemd-detect-virt", "-q"], check=False).returncode:
        sys.exit("only in a virtual machine")
    notes = json.loads(NOTES.read_text()) if NOTES.exists() else {"step": 0}
    step = notes["step"]
    NOTES.write_text(json.dumps({**notes, "step": step + 1}))
    say("START", step, must("uptime", "-s").strip())
    time.sleep(20)
    try:
        if step == 0:
            notes = breaking()
        elif step == 1:
            notes = looking(notes)
        else:
            free()
            after = time.time() - float(Path("/proc/uptime").read_text().split()[0]) - notes["t"]
            right(f"Kernice restarted the PC at its hour: {after:.0f} s later", 55 < after < 200)
            said = sh("journalctl", "-u", "kernice-offline.service", "--no-pager", "-o", "cat")[1]
            right("it did die", "KILL" in said or "killed" in said)
            OFFLINE.write_text(notes["text"])
    except Exception as e:      # noqa: BLE001 — whatever it is, it has to be read outside
        BAD.append(f"{type(e).__name__}: {e}")
    if BAD or step > 1:
        say(sh("journalctl", "-u", "kernice-offline.service", "--no-pager")[1][-3000:])
        say("ALL WELL" if not BAD else f"WRONG {BAD}")
        subprocess.run(["systemctl", "poweroff"], check=False)
        return
    if step == 1:      # this time it is Kernice who restarts the PC, a minute later and by itself
        notes["t"] = time.time()
        do("power", {"what": "restart", "when": {"in": 1}})
    NOTES.write_text(json.dumps({**notes, "step": step + 1}))
    if step == 1:
        time.sleep(300)
        say(f"WRONG {[*BAD, 'Kernice does not restart the PC']}")
        subprocess.run(["systemctl", "poweroff"], check=False)
        return
    subprocess.run(["systemctl", "reboot"], check=False)


if __name__ == "__main__":
    main()
