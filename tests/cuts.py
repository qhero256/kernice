# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What cannot be done to a real PC without breaking it: the light goes out in the middle of something, the battery of the board dies, and a disk
says it is dying (K22, K68).      sh tests/small.sh dist 1024 cuts        Only in a virtual machine that is thrown away.

Outside (with a folder as argument) it is the hand on the plug: it starts the machine for each step with the clock of the board, the internet and the
disk that step needs, and pulls the plug when it is told «SMALL CUT». It also carries the hour: in there ten hours go by in a second.
Inside (without arguments) it does the step whose name comes written in the serial number of the machine."""
import calendar
import json
import os
import re
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

H = 3600
YEAR = calendar.timegm((2001, 1, 1, 0, 0, 0))
# after: seconds that go by with the PC off. board: what its clock says (off: seconds of difference). near: how much the hour can be wrong at the end.
PLAN = [
    {"step": "ready"}, {"step": "first"},
    {"step": "speed", "cut": True}, {"step": "speed_after"},
    {"step": "game", "cut": True}, {"step": "game_after"},
    {"step": "boost 1", "cut": True}, {"step": "boost_after"},
    {"step": "boost 6", "cut": True}, {"step": "boost_after"},
    {"step": "boost 18", "cut": True}, {"step": "boost_after"},
    {"step": "back 3", "cut": True}, {"step": "boost_after"},
    {"step": "back 8", "cut": True}, {"step": "boost_after"},
    {"step": "names", "cut": True}, {"step": "names_after"},
    {"step": "nvme", "nvme": 4}, {"step": "nvme_hot", "nvme": 2},
    {"step": "hour_first", "near": 3},
    {"step": "hour_night", "after": 9 * H, "near": 3},
    {"step": "hour_zone", "after": H, "off": -5 * H, "near": 3},              # another system on the same PC wrote the hour of the place in the board
    {"step": "hour_dead", "after": 10 * H, "dead": True, "near": 3},
    {"step": "hour_alone", "after": 9 * H, "dead": True, "net": False, "near": 2 * H},
    {"step": "hour_dead_again", "after": 9 * H, "dead": True, "near": 3},
    {"step": "hour_alone_saved", "after": 10 * H, "dead": True, "net": False, "near": 2 * H},      # and the system keeps the last hour it saw, as Debian and Ubuntu do
    {"step": "end", "after": H},
]


# ------------------------------------------------------------------------------------------------------------------------------ outside
class World:
    """The hour that it is in there. It is also what its internet says."""
    shift = 0.0

    def now(self):
        return time.time() + self.shift

    def serve(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 123))
        while True:
            d, who = s.recvfrom(256)
            t = self.now() + 2208988800
            stamp = struct.pack("!II", int(t) & 0xFFFFFFFF, int(t % 1 * 2**32))
            s.sendto(b"\x24\x02\x06\xec" + bytes(8) + b"WRLD" + stamp + d[40:48] + stamp + stamp, who)


def outside(at):
    subprocess.run(["sudo", "sysctl", "-q", "net.ipv4.ip_unprivileged_port_start=0"], check=True)
    world, bad = World(), []
    threading.Thread(target=world.serve, daemon=True).start()
    dying = Path(at, "dying.img")
    with open(dying, "wb") as f:
        f.truncate(1 << 30)
    for n, p in enumerate(PLAN):
        world.shift += p.get("after", 0)
        board = YEAR if p.get("dead") else world.now() + p.get("off", 0)
        said = Path(at, f"said{n}")
        cmd = ["qemu-system-x86_64", "-enable-kvm", "-cpu", "host", "-smp", "2", "-m", "1024M", "-display", "none", "-serial", f"file:{at}/serial{n}", "-serial", f"file:{said}",
               "-nic", "user,model=virtio" + ("" if p.get("net", True) else ",restrict=on"), "-smbios", f"type=1,serial={p['step']}", "-rtc", "base=" + time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(board)),
               "-drive", f"file={at}/disk.qcow2,if=virtio,cache=unsafe", "-drive", f"file={at}/seed.img,if=virtio,format=raw", "-cdrom", f"{at}/cd.iso", "-drive", f"file={at}/spare.qcow2,if=virtio,cache=unsafe"]
        if p.get("nvme"):
            cmd += ["-drive", f"file={dying},if=none,id=n,format=raw", "-device", f"nvme,serial=K1,drive=n,smart_critical_warning={p['nvme']}"]
        t, seen, cut = time.time(), "", False
        vm = subprocess.Popen(cmd)
        print(f"\n===== {p['step']} · there it is {time.strftime('%d-%m %H:%M', time.gmtime(world.now()))}, the board says {time.strftime('%d-%m-%Y %H:%M', time.gmtime(board))}", flush=True)
        while vm.poll() is None and time.time() - t < 900:
            time.sleep(0.05)
            text = said.read_text(errors="replace") if said.exists() else ""
            new, seen = text[len(seen):], text
            for h in re.findall(r"^SMALL HOUR ([\d.]+)\n", new, re.M):
                off = float(h) - world.now()
                print(f"[the hour of that PC is {off:+.1f} s from the good one]", flush=True)
                if abs(off) > p.get("near", 1e9):
                    bad.append(f"{p['step']}: the hour is {off:+.0f} s wrong")
            if p.get("cut") and "SMALL CUT\n" in text:
                vm.terminate()      # it does not tell the system in there, and what the disk had been told to keep is not lost by the file that plays the disk
                cut = True
                break
        if vm.poll() is None and not cut:
            bad.append(f"{p['step']}: it did not end")
            vm.kill()
        vm.wait()
        text = said.read_text(errors="replace") if said.exists() else ""
        print(f"{text}[{time.time() - t:.0f} s{', the light went out' if cut else ''}]", flush=True)
        if p.get("cut") and not cut:
            bad.append(f"{p['step']}: it never came to the moment")
        if "SMALL START" not in text:
            bad.append(f"{p['step']}: the PC did not start")
            print(Path(at, f"serial{n}").read_text(errors="replace")[-3000:])
            break
        bad += [f"{p['step']}: {x}" for x in re.findall(r"^SMALL\s+WRONG (.*)", text, re.M)]
    print("\nSMALL ALL WELL" if not bad else "\nSMALL WRONG\n  " + "\n  ".join(bad), flush=True)
    return bool(bad)


# ------------------------------------------------------------------------------------------------------------------------------- inside
ROOT, STATE, APP = Path("/root"), Path("/var/lib/kernice"), "/opt/kernice/app"
UNDO = STATE / "undo.json"


def say(*a):
    print("SMALL", *a, flush=True)


def right(what, well):
    say("  ", "well " if well else "WRONG", what)


def sh(*cmd, timeout=600):
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", check=False, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def must(*cmd):
    code, text = sh(*cmd)
    if code:
        raise OSError(f"{cmd} {code} {text[-600:]}")
    return text


def do(name, args=None, no=""):
    """An order of Kernice. `no`: it has to refuse, saying this."""
    code, text = sh("kernice", "do", name, json.dumps(args or {}), "--yes", "--json")
    no = no and json.loads(Path(APP, "../ui/lang/en.json").read_text("utf-8"))[no].partition("{")[0]
    say(name, code, text[-700:].strip())
    right(f"{name}: {'it refuses' if no else 'done'}", no in text and code == 1 if no else code == 0)
    return text


def ask(code):
    """Some Python with what Kernice knows. It has to end giving something in `out`."""
    return json.loads(must("/usr/bin/python3", "-I", "-B", "-c", f"import json, sys; sys.path.insert(0, {APP!r})\n{code}\nprint(json.dumps(out))").splitlines()[-1])


def cut():
    say("CUT")
    time.sleep(120)


def written():
    try:
        return json.loads(UNDO.read_text())
    except (OSError, ValueError):
        return []


def picture():
    import real
    os.chdir(ROOT)
    return real.picture()


def again(k, a, b):
    """What the system works out again in each start: a secret of its own, and what depends on the memory it finds, which changes in some pages."""
    if not k.startswith("sysctl|"):
        return False
    a, b = str(a).split(), str(b).split()
    return "tcp_fastopen_key" in k or len(a) == len(b) and all(x.isdigit() and y.isdigit() and abs(int(x) - int(y)) <= int(x) / 100 for x, y in zip(a, b))


def compared(name):
    import real
    was, now = json.loads((ROOT / "was.json").read_text()), picture()
    odd = sorted(k for k in real.differ(was, now) if not real.noise(k) and not real.own(k, now) and not again(k, was.get(k), now.get(k)))
    for k in odd[:40]:
        say("   ", k[:150], str(was.get(k))[:60], "|", str(now.get(k))[:60])
    right(f"{name}: everything is as it was ({len(now)} things)", not odd)


def ready():
    must("apt-get", "install", "-qy", "udisks2", "libblockdev-nvme3", "btrfs-progs")
    must("timedatectl", "set-timezone", "America/Bogota")
    with open("/etc/hosts", "a") as f:      # its internet is the one outside
        for n in ("time.cloudflare.com", "time.google.com", "pool.ntp.org", "time.windows.com", "time.apple.com", *(f"{i}.debian.pool.ntp.org" for i in range(4))):
            f.write(f"10.0.2.2 {n}\n")
    must("systemctl", "disable", "--now", "systemd-timesyncd")
    say(sh("systemctl", "start", "apt-listchanges.service"))      # Debian does it one day by itself, and turns itself off for ever


def first():
    """In a start of its own: the first one of a new system is not like the others."""
    picture()
    (ROOT / "was.json").write_text(json.dumps(picture()))


def speed():
    """The big file of the test of the disk is there, and the light goes out."""
    pid = subprocess.Popen(["kernice", "do", "disk_speed", json.dumps({"part": main_part()}), "--yes", "--json"])
    for _ in range(3000):
        if any(p.stat().st_size > 1 << 20 for p in big()):
            os.sync()       # it did get to the disk: that is the case that matters
            say(big())
            return cut()
        time.sleep(0.01)
    right(f"the file was never seen ({pid.poll()})", False)
    return None


def main_part():
    return os.path.basename(os.path.realpath(must("findmnt", "-no", "SOURCE", "/").strip()))


def big():
    return [p for d in ("/", "/root", "/var/tmp", "/home", "/tmp") for p in Path(d).glob(".kernice-*")]


def speed_after():
    say("left there:", [(str(p), p.stat().st_size) for p in big()], [p.name for p in (STATE / "litter").glob("*")])
    right("the light did leave a file", bool(big()))
    do("clock")
    right("with the next order, the file is gone", not big() and not list((STATE / "litter").glob("*")))


GAME = ("/proc/sys/kernel/split_lock_mitigate", "/proc/sys/vm/compaction_proactiveness")


def game():
    lease = ROOT / "lease"
    lease.write_text("1")
    say("before", [Path(p).read_text().strip() for p in GAME if os.path.exists(p)])
    subprocess.Popen(["/usr/bin/python3", "-I", "-B", "-c", f"import sys; sys.path.insert(0, {APP!r})\nimport core, games\ngames._mode(core.Ctx(print), {{'lease': {str(lease)!r}}})"])
    for _ in range(100):
        time.sleep(0.2)
        os.utime(lease)
        if (STATE / "game.on").exists() and any(r["group"] == "game" for r in written()):
            time.sleep(1)
            say("in the game", [Path(p).read_text().strip() for p in GAME if os.path.exists(p)], [r["data"].get("at") for r in written()])
            return cut()
    right("the game never came", False)
    return None


def game_after():
    say("left there:", (STATE / "game.on").exists(), [r["group"] for r in written()])
    right("the light left the game on", (STATE / "game.on").exists() and any(r["group"] == "game" for r in written()))
    do("clock")
    right("with the next order, nothing of the game is left", not (STATE / "game.on").exists() and not any(r["group"] == "game" for r in written()))
    compared("after a game that was cut")


def boost(rows):
    """Everything on, and the light goes out with so many changes written."""
    args = ask("import optimize, tweaks, auto\np = optimize.plan(True)\nout = {'boost': [t['id'] for t in tweaks.listing()], 'clean': p['clean'], 'startup': [s['id'] for s in p['startup']], 'auto': auto.turn(True), 'deep': True}")
    return dies(["kernice", "do", "optimize", json.dumps(args), "--yes", "--json"], lambda n: n >= int(rows))


def back(rows):
    """Everything on, and the light goes out while it is being put back."""
    args = ask("import optimize, tweaks, auto\np = optimize.plan(True)\nout = {'boost': [t['id'] for t in tweaks.listing()], 'clean': [], 'startup': [], 'auto': auto.turn(True), 'deep': False}")
    do("optimize", args)
    many = len(written())
    say(many, "changes")
    return dies(["kernice", "do", "restore", "{}", "--yes", "--json"], lambda n: n <= max(1, many - int(rows)))


def dies(cmd, enough):
    p = subprocess.Popen(cmd)
    while p.poll() is None:
        n = len(written())
        if n and enough(n):
            say(f"{n} changes written")
            return cut()
        time.sleep(0.005)
    right(f"it ended before ({p.returncode}, {len(written())} changes)", False)
    return None


def boost_after():
    say("what it had written:", [r["key"] for r in written()])
    right("its notes can be read", bool(written()))
    do("restore")
    right("no change is left written", not written())
    compared("after the light went out")


def names():
    """A disk of the kind of Fedora: is what is done after writing the note ever kept without the note?"""
    disk = next(d["name"] for d in json.loads(must("lsblk", "-bJo", "NAME,SIZE,TYPE"))["blockdevices"] if d["type"] == "disk" and int(d["size"]) == 1 << 30)
    must("mkfs.btrfs", "-q", "-f", f"/dev/{disk}")
    os.makedirs("/data", exist_ok=True)
    must("mount", f"/dev/{disk}", "/data")
    (ROOT / "disk").write_text(disk)
    os.makedirs("/data/back")
    for d in ("new", "old"):
        os.makedirs(f"/data/{d}")
        Path(f"/data/{d}/undo.json").write_text("[]")
    for f in ("back_new", "back_old"):
        Path(f"/data/{f}").write_text("changed")
    must("sync")
    ask("""import os, core
from pathlib import Path
def change(p):
    with open(p, 'w') as f:
        f.write('changed'); f.flush(); os.fsync(f.fileno())
j = core.Journal(Path('/data/back/undo.json'))
j.add('y', 'file', {'at': '/data/back_new', 'old': None, 'new': core.summary('changed')})
j.undo()
core.Journal(Path('/data/new/undo.json')).add('x', 'cmd', {'at': 'x'})
change('/data/change_new')
core.save(Path('/data/old/undo.json'), [{'id': '1'}])
change('/data/change_old')
os.unlink('/data/back_old')
core.save(Path('/data/back/old.json'), [])
out = 1""")
    return cut()


def names_after():
    must("mount", f"/dev/{(ROOT / 'disk').read_text()}", "/data")
    for d in ("old", "new"):
        say(f"NAMES {d}: the change {os.path.exists(f'/data/change_{d}')}, the note {Path(f'/data/{d}/undo.json').read_text() != '[]'}")
    say(f"NAMES back: what was made is still there: {os.path.exists('/data/back_new')}, without waiting for the disk: {os.path.exists('/data/back_old')}")
    right("what went back is there when its note goes", not os.path.exists("/data/back_new") and Path("/data/back/undo.json").read_text() == "[]")
    right("the change is there, and its note too", os.path.exists("/data/change_new") and Path("/data/new/undo.json").read_text() != "[]")


def nvme(hot=False):
    disk = "nvme0n1"
    if not hot:
        subprocess.run(["sfdisk", "-q", f"/dev/{disk}"], input=",,L\n", text=True, check=True)
        must("udevadm", "settle")
        must("mkfs.ext4", "-q", f"/dev/{disk}p1")
    must("systemctl", "restart", "udisks2")
    time.sleep(3)
    d = next(x for x in ask("import disks\nout = disks.listing()") if x["id"] == disk)
    say(json.dumps({k: v for k, v in d.items() if k != "parts"}), "\n", sh("busctl", "--json=short", "get-property", "org.freedesktop.UDisks2", "/org/freedesktop/UDisks2/drives/" + os.path.basename(
        next(iter(re.findall(r"/org/freedesktop/UDisks2/drives/\S*K1", sh("busctl", "tree", "--list", "org.freedesktop.UDisks2")[1])), "none")), "org.freedesktop.UDisks2.NVMe.Controller", "SmartCriticalWarning")[1])
    look = json.loads(do("scan_repair"))["disks"]
    say(look)
    if hot:
        right("being hot is not being about to die", d["state"] != "bad" and not any(x["bad"] for x in look))
        return
    right("Kernice says that disk is dying", d["state"] == "bad" and [w["k"] for w in d["why"]][:1] == ["dk.failing"])
    right("and «Repair» says it too", any(x["bad"] for x in look))
    part = d["parts"][0]["id"]
    for name, args in (("disk_repair", {"part": part}), ("disk_repair", {"part": part, "deep": True}), ("disk_scan", {"id": disk, "whole": True}), ("disk_speed", {"part": part})):
        do(name, args, "err.copyfirst")
    do("disk_scan", {"id": disk, "whole": True, "copied": True})


def hour(auto=False, saved=False):
    """`auto`: Kernice puts it right by itself. `saved`: for the next start, the system itself also looks after the hour."""
    say("it woke up at", time.strftime("%Y-%m-%d %H:%M:%S %z"), "|", sh("journalctl", "-kb", "-o", "cat", "-g", "setting system clock")[1].strip())
    if auto:
        for _ in range(60):
            if json.loads((STATE / "clock.json").read_text()).get("boot") == Path("/proc/sys/kernel/random/boot_id").read_text().strip():
                break
            time.sleep(5)
        right(f"by itself, {Path('/proc/uptime').read_text().split()[0]} s after starting", _ < 59)
    else:
        code, text = sh("systemctl", "start", "kernice-root.service")
        right(f"the automatic look ran {text[-200:].strip()}", code == 0)
    say("HOUR", time.time())
    got = ask("import clock, core\nout = [clock.state(), core.load(clock.FILE, {})]")
    say(json.dumps(got))
    must("systemctl", "enable" if saved else "disable", "--now", "systemd-timesyncd")
    if saved:
        time.sleep(20)
        say("the system keeps", time.strftime("%Y-%m-%d %H:%M:%S %z", time.localtime(os.stat("/var/lib/systemd/timesync/clock").st_mtime)))
    return got


def hour_first():
    args = ask("import auto\nout = auto.turn(True)")
    do("auto", args)
    got = hour()
    right("the battery is fine", not got[0]["dead"])


def hour_night():
    got = hour()
    right("the battery is fine", not got[0]["dead"] and not got[1].get("backs"))
    right("it learns how long this PC is usually off", 8.5 * H < got[1]["gaps"][-1] < 10 * H)


def hour_zone():
    got = hour()
    right("it is not the battery: it is another system on the same PC", not got[0]["dead"] and not got[1].get("backs"))


def hour_dead():
    got = hour(auto=True)
    right("it says the battery of the board is spent", "ck.year" in got[0]["dead"])


def hour_alone():
    got = hour()
    right("without internet it works it out", got[1]["fixed"][-1]["how"] == "sum" and not got[0]["net"])


def hour_dead_again():
    got = hour(saved=True)
    right("it says the battery of the board is spent", {"ck.year", "ck.jumps"} <= {*got[0]["dead"]})


def hour_alone_saved():
    got = hour()
    right("without internet it works it out", got[1]["fixed"][-1]["how"] == "sum")


def end():
    do("restore")
    compared("at the end")


def inside():
    if os.geteuid() or subprocess.run(["systemd-detect-virt", "-q"], check=False).returncode:
        sys.exit("only in a virtual machine")
    step, *more = Path("/sys/class/dmi/id/product_serial").read_text().split()
    say("START", step, *more)
    time.sleep(12)
    try:
        if step == "nvme_hot":
            nvme(True)
        else:
            globals()[step](*more)
    except Exception as e:      # noqa: BLE001 — whatever it is, it has to be read outside
        right(f"{type(e).__name__}: {e}", False)
    subprocess.run(["systemctl", "poweroff"], check=False)


if __name__ == "__main__":
    sys.exit(outside(sys.argv[1]) if len(sys.argv) > 1 else inside())
