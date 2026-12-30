# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Each module on its own, for real, in a machine that is thrown away afterwards: what it says it did is looked at from outside.

python3 tests/more.py dist [piece …]      Only in GitHub Actions, or in a virtual machine with KERNICE_REALLY=1. Without names, every piece.
real.py sees that everything comes back; this one, that every module does its work."""
import contextlib
import email.utils
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quiet  # noqa: E402
from real import BAD, HOME, MAC, SUDO, WIN, asked, gone, inside, install, kernice, newest, opened, sh  # noqa: E402

LINUX = not WIN and not MAC
TMP = Path(tempfile.mkdtemp(prefix="more-")).resolve()
PIECES = {}
HEARD, HEARD_BEFORE = r"C:\Users\Public\kernice-heard" if WIN else tempfile.mkdtemp(prefix="heard-"), set()
# What a machine of the cloud does not have, and Kernice is right to say so.
FAIR = {"err.nodevice", "err.nobattery", "err.nowifi"}

LOOP = r"""
import contextlib, importlib, json, os, sys
sys.path.insert(0, sys.argv[1])
import core
wire = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)
for line in sys.stdin:
    q, said = json.loads(line), []
    try:
        if "do" in q:
            got = {"is": core.perform(q["do"], q["args"], core.Ctx(lambda e: said.append(e) if "k" in e else None))}
        else:
            got = {"is": eval(q["see"], {m: importlib.import_module(m) for m in q["from"]})}
    except core.Refused as e:
        got = {"no": e.key, "a": e.args_}
    except Exception as e:
        import traceback
        got = {"no": "CRASH", "a": traceback.format_exc()[-1500:]}
    wire.write(json.dumps({**got, "said": said}, default=str) + "\n"); wire.flush()
"""


class Inside:
    """The installed Kernice, in one process, as the window has it: what it remembers between two actions stays."""
    p = None

    def ask(self, q, timeout):
        if not self.p or self.p.poll() is not None:
            at, python = inside()
            self.p = subprocess.Popen([python, "-I", "-B", "-X", "utf8", "-c", LOOP, os.path.join(at, "app")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        self.p.stdin.write(json.dumps(q) + "\n")
        self.p.stdin.flush()
        row = []
        t = threading.Thread(target=lambda: row.append(self.p.stdout.readline()), daemon=True)
        t.start()
        t.join(timeout)
        if not row or not row[0]:
            why = "IT DIED" if row else "TOO LONG"      # before stopping it: afterwards it always looks dead
            if not row and sys.platform == "linux":      # what it was waiting for
                print(subprocess.run("ps -eo pid,ppid,etimes,stat,args --forest | grep -v '\\[' | tail -n 45 | cut -c1-220; sudo tail -n 12 /var/log/apt/term.log; sudo ls -l /var/cache/apt/archives/partial | tail -n 5", shell=True, stdout=subprocess.PIPE, text=True).stdout, flush=True)  # noqa: S602
            self.p.kill()
            self.p = None
            return {"no": why, "a": timeout, "said": []}
        return json.loads(row[0])


K = Inside()


def wrong(text):
    print("  WRONG", text, flush=True)
    BAD.append(f"{NOW[0]}: {text}")


NOW = [""]


def act(name, args=None, may=(), timeout=300):
    """An action. What it gives, or None if it refused (`may`: the reasons that are fair here)."""
    t = time.time()
    got = K.ask({"do": name, "args": args or {}}, timeout)
    print(f"  [{time.time() - t:6.1f} s] {name} {json.dumps(args or {}, ensure_ascii=False)[:160]} → {json.dumps(got.get('is', [got.get('no'), got.get('a')]), ensure_ascii=False)[:700]}", flush=True)
    if "no" in got and got["no"] not in may and got["no"] not in FAIR:
        wrong(f"{name} → {got['no']} {str(got['a'])[-900:]}  said {[e['k'] for e in got['said']][-4:]}")
    return got.get("is")


def see(module, code, timeout=120, quiet=False):
    """What a function that only looks gives."""
    t = time.time()
    got = K.ask({"see": code, "from": [module]}, timeout)
    if not quiet:
        print(f"  [{time.time() - t:6.1f} s] {code} → {json.dumps(got.get('is', got.get('no')), ensure_ascii=False)[:700]}", flush=True)
    if "no" in got:
        wrong(f"{code} → {got['no']} {str(got['a'])[-900:]}")
    return got.get("is")


def right(what, fine):
    print(f"  {'ok   ' if fine else 'WRONG'} {what}", flush=True)
    if not fine:
        BAD.append(f"{NOW[0]}: {what}")
    return fine


def piece(*systems):
    def put(f):
        if (("win" if WIN else "mac" if MAC else "linux") in systems) if systems else True:
            PIECES[f.__name__] = f
        return f
    return put


def undo(group):
    """Everything of a group back, as the button of the history does."""
    ids = [i for r in see("auto", "auto.history()", quiet=True) or [] if r["group"] == group for i in r["ids"]]
    if not ids:
        return right(f"there is something written down in «{group}»", False)
    got = act("undo", {"ids": ids}) or {}
    return right(f"«{group}» came back", not got.get("failed"))


def digest(top):
    top = Path(top)
    return {str(f.relative_to(top)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(top.rglob("*")) if f.is_file()}


SOURCE = {"c": r"""#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
int main(int c, char **v) { char *p = malloc(80 << 20); memset(p, 7, 80 << 20); for (int i = c > 1 ? atoi(v[1]) : 25; i > 0; i--) { sleep(1); p[i] = i; if (c > 2) { FILE *f = fopen(v[2], "w"); if (f) { fprintf(f, "%d", i); fclose(f); } } } return p[3] == 9; }
""", "cs": r"""class P { static int Main(string[] v) { var p = new byte[80 << 20]; for (int i = 0; i < p.Length; i++) p[i] = 7; for (int i = v.Length > 0 ? int.Parse(v[0]) : 25; i > 0; i--) { System.Threading.Thread.Sleep(1000); p[i] = (byte)i; if (v.Length > 1) System.IO.File.WriteAllText(v[1], i.ToString()); } return p[3] == 9 ? 1 : 0; } }
"""}


def program(name):
    """A program of our own, that takes 80 MB, lasts what it is told and, if it is given a file, writes there each second how much is left."""
    out = TMP / (name + (".exe" if WIN else ""))
    if not out.exists():
        src = TMP / f"{name}.{'cs' if WIN else 'c'}"
        src.write_text(SOURCE["cs" if WIN else "c"])
        got = sh([str(Path(os.environ["WINDIR"]) / r"Microsoft.NET\Framework64\v4.0.30319\csc.exe"), "/nologo", f"/out:{out}", str(src)] if WIN else ["cc", "-o", str(out), str(src)])
        if got[0]:
            raise OSError(got[1] + got[2])
    return out


def packages():
    """The programs of the system, by name: before and after have to be the same."""
    for cmd in (["dpkg-query", "-W", "-f", "${Package} ${Status}\n"], ["rpm", "-qa", "--qf", "%{NAME}\n"], ["pacman", "-Qq"]):
        if shutil.which(cmd[0]):
            return set(sh(cmd)[1].splitlines())
    return set()


# --------------------------------------------------------------------------------------------------------------------------- looking
@piece()
def pages():
    """What every page of the window asks for when it opens, and how long it takes."""
    names = [n for n in see("server", "list(server.LOOK)") or [] if n not in ("keep", "open", "choose", "add", "forget", "study", "turn", "new")]
    for n in names:
        t = time.time()
        see("server", f"server.LOOK[{n!r}]({{}})", 90)
        if time.time() - t > 20:          # the first PowerShell of a machine that has just started takes half a minute, whoever asks for it
            t = time.time()
            see("server", f"server.LOOK[{n!r}]({{}})", 90, quiet=True)
            took, t = time.time() - t, time.time()
            if took > 10 and WIN:          # and in some machines, all of them do in the first minutes: how long does one take that does nothing?
                sh(["powershell", "-NoProfile", "-Command", "1"])
            if took > 10 and time.time() - t < took / 2:
                wrong(f"the page «{n}» takes {took:.0f} s the second time, and PowerShell alone {time.time() - t:.0f}")


@piece()
def looks():
    """Every search that changes nothing."""
    for name, args in (("scan_repair", {}), ("scan_drivers", {}), ("doctor_look", {}), ("doctor_cpu", {}), ("doctor_ram", {}), ("dumps", {}), ("renew_look", {}), ("dev_look", {}), ("guard_look", {}),
                       ("orphans_look", {}), ("missing_look", {}), ("keep_look", {}), ("net_check", {}), ("lan_look", {}), ("watch", {}), ("offline_seen", {})):
        act(name, args, timeout=600, may=("err.unknown", "err.nonet", "err.novideo", "err.notools"))
    for d in see("disks", "[{'id': d['id']} for d in disks.listing()]", quiet=True) or []:
        act("genuine_look", d, may=("err.nodisk",))        # the disk of a virtual machine is not a disk: it says so


# --------------------------------------------------------------------------------------------------------------------------- the fast part
def goes_on(file):
    """Whether a program does something in 3 seconds. (its threads do not say it: Windows for ARM adds idle ones to a program that is stopped, measured)"""
    said = file.read_text()
    time.sleep(3)
    return file.read_text() != said


@piece()
def sleeping():
    file = TMP / "left.txt"
    p = subprocess.Popen([str(program("zorbtest")), "600", str(file)])
    try:
        time.sleep(4)
        for _ in range(60):          # a Windows that has just started can take its time to open it
            if file.exists():
                break
            time.sleep(1)
        rows = see("memory", "memory.apps(None, 0)", quiet=True) or []
        mine = next((g for g in rows if p.pid in g["pids"]), None)
        if not right("the program is in the list", mine):
            return print("  ", [g["name"] for g in rows][:40])
        print("  ", mine)
        act("sleep", {"names": [mine["name"]], "whole": True})
        time.sleep(1)
        right("it is asleep", not goes_on(file))
        act("wake", {"names": [mine["name"]]})
        time.sleep(1)
        right("it woke up", goes_on(file) and p.poll() is None)
        act("squeeze", {}, may=("err.noswap",))
        act("squeeze", {"deep": True}, may=("err.noswap",))
        right("it is still alive after freeing memory", p.poll() is None)
    finally:
        p.kill()


@piece("mac")
def cut():
    """Freeing memory is cut halfway: the Mac must not go on thinking that it runs short of it."""
    level, during = lambda: sh(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"])[1].strip(), []

    def strike():
        for _ in range(120):
            if not sh(["pgrep", "-x", "memory_pressure"])[0]:
                time.sleep(2)
                during.append(level())
                return sh([*SUDO, "pkill", "-KILL", "-x", "memory_pressure"])
            time.sleep(0.25)
        return None
    before, t = level(), threading.Thread(target=strike)
    t.start()
    act("squeeze")
    t.join()
    time.sleep(2)
    right(f"it was cut ({before} before, {during} when it was cut) and the warning went away: {level()}", during and level() == "1")


@piece()
def playing():
    game = see("server", f"server.LOOK['add']({{'path': {str(program('zorbgame'))!r}}})")
    if game:
        got = act("play", {"id": game["id"], "boost": True}, timeout=200)
        right("the game was seen, and it ended", got is not None)
        see("server", f"server.LOOK['forget']({{'id': {game['id']!r}}})")
        right("nothing of the game mode stays on", not see("server", "server.LOOK['hello']({})['playing']"))


@piece()
def keeping():
    """What an update of the system undoes is seen, and done again."""
    ids = [t["id"] for t in see("tweaks", "tweaks.listing()", quiet=True) or [] if t.get("level") != 3]
    act("boost", {"ids": ids}, timeout=600)
    right("nothing has changed yet", not (act("keep_look") or {}).get("changed"))
    state = Path(os.environ.get("ProgramFiles", "")) / "Kernice/state/undo.json" if WIN else Path("/Library/Application Support/Kernice/state/undo.json" if MAC else "/var/lib/kernice/undo.json")
    rows = json.loads(state.read_text("utf-8") if WIN else sh([*SUDO, "cat", str(state)])[1] or "[]")
    rows = rows if isinstance(rows, list) else rows.get("rows", [])
    done = None
    if WIN:
        done = next((r for r in rows if r["kind"] == "reg" and r["group"] == "boost" and r["data"].get("kind", 4) == 4 and isinstance(r["data"].get("new"), int)), None)
        if done:
            d = done["data"]
            sh(["reg", "add", d["path"], "/v", d["name"], "/t", "REG_DWORD", "/d", str(d["new"] + 1), "/f"])
    elif LINUX:
        done = next((r for r in rows if r["kind"] == "file" and r["group"] == "boost" and r["data"].get("made")), None)
        if done:
            sh([*SUDO, "sh", "-c", 'echo "# changed by an update" > "$1"', "sh", done["data"]["at"]])
    if done:
        print("   changed behind its back:", done["data"].get("path") or done["data"]["at"], done["data"].get("name", ""))
        seen = [c["id"] for c in (act("keep_look") or {}).get("changed", [])]
        if right("the change is seen", seen):
            act("keep", {"again": seen})
            right("it is as Kernice left it", not (act("keep_look") or {}).get("changed"))
    elif not MAC:
        wrong("there was nothing to change behind its back")
    act("pause")
    right("paused", see("optimize", "optimize.paused()"))
    act("resume")
    right("not paused any more", not see("optimize", "optimize.paused()"))
    undo("boost")


# --------------------------------------------------------------------------------------------------------------------------- the disk
@piece()
def disk():
    rows = see("disks", "disks.listing()") or []
    d, p = next(((d, p) for d in rows for p in d["parts"] if p["at"] in ("/", "C:\\", "C:", "/System/Volumes/Data")), (None, None))
    if not right("the disk of the system is in the list", d):
        return
    fair = ("err.nomoving", "err.cannot", "err.unknown", "err.notools", "err.nofs", "err.inuse", "err.untold")
    act("disk_speed", {"part": p["id"]}, may=fair)
    act("disk_check", {"part": p["id"]}, may=fair, timeout=900)
    act("disk_tidy", {"part": p["id"]}, may=(*fair, "dk.itself"), timeout=900)
    act("disk_scan", {"id": d["id"]}, may=fair, timeout=600)
    before = shutil.disk_usage(p["at"]).free if p["at"] else 0
    if d["ssd"] or before < 40 * 10**9:        # the disk of the Mac there is not an SSD and has 110 GB free: half an hour of writing
        act("shred_free", {"part": p["id"]}, may=(*fair, "err.nowrite", "err.notrim"), timeout=1500)
        right("what it filled is free again", shutil.disk_usage(p["at"]).free > before - 3 * 10**9)
    act("genuine_size", {"part": p["id"]}, may=fair, timeout=600)


@contextlib.contextmanager
def plugged(mb=300):
    """A disk to break that the system takes for one more of its own (a file is not one, and Kernice does not offer it). Gives its name, or None."""
    sh([*SUDO, "sh", "-c", "apt-get update -q; apt-get install -y -q linux-modules-extra-$(uname -r); apt-get install -y -q qemu-utils exfatprogs dosfstools"], timeout=900)
    before, img = set(os.listdir("/sys/block")), TMP / "plugged.img"
    sh([*SUDO, "sh", "-c", f"modprobe scsi_debug dev_size_mb={mb}; udevadm settle; sleep 2"])
    new = [n for n in set(os.listdir("/sys/block")) - before if n.startswith("sd")]
    if not new:
        sh(["truncate", "-s", f"{mb}M", str(img)])
        sh([*SUDO, "sh", "-c", f"modprobe nbd max_part=8; qemu-nbd -f raw -c /dev/nbd0 {img}; udevadm settle; sleep 2"])
        new = ["nbd0"] if Path("/sys/block/nbd0/size").exists() and Path("/sys/block/nbd0/size").read_text().strip() != "0" else []
    print("   plugged:", new, flush=True)
    try:
        yield new[0] if new else None
    finally:
        sh([*SUDO, "sh", "-c", "qemu-nbd -d /dev/nbd0; modprobe -r scsi_debug; true"])


def formatted(name, how):
    """The only part of that disk, made again: its name."""
    one = f"{name}p1" if name[-1].isdigit() else f"{name}1"
    got = sh([*SUDO, "sh", "-c", f"echo ',,{'c' if 'fat' in how else 'L'}' | sfdisk -q --wipe always /dev/{name}; partprobe /dev/{name}; udevadm settle; {how} /dev/{one}; udevadm settle; sleep 1"])
    if got[0]:
        print("   ", got[1][-300:], got[2][-300:])
    return one


@piece("linux")
def ill():
    """A disk of our own, broken on purpose: it is found, repaired, and what was inside is there."""
    at = Path("/mnt/ill")
    with plugged() as name:
        if not right("there is a disk to break", name):
            return
        for how, wound in (("mkfs.ext4 -q -F", "debugfs -w -R 'clri <2>' /dev/{0}"),          # the first folder, wiped out
                           ("mkfs.vfat -F 32", "dd if=/dev/zero of=/dev/{0} bs=512 seek=32 count=1 conv=notrunc")):      # the first of its two maps of what is where
            one = formatted(name, how)
            own = f"-o uid={os.getuid()}" if "fat" in how else ""
            sh([*SUDO, "sh", "-c", f"mkdir -p {at}; mount {own} /dev/{one} {at}; {'true' if own else f'chmod 777 {at}'}"])
            (at / "note.txt").write_text("this has to be here afterwards\n" * 9999)
            sh([*SUDO, "umount", str(at)])
            sh([*SUDO, "sh", "-c", wound.format(one)])
            got = act("disk_check", {"part": one}) or {}
            right(f"{how}: it is seen that it is broken", got.get("clean") is False)
            got = act("disk_repair", {"part": one, "copied": True}, timeout=600) or {}
            right(f"{how}: it is repaired now, without restarting", got.get("fixed") and not got.get("boot"))
            right(f"{how}: and it is well", (act("disk_check", {"part": one}) or {}).get("clean") is True)
            sh([*SUDO, "mount", f"/dev/{one}", str(at)])
            kept = sh([*SUDO, "sh", "-c", f"find {at} -type f -size +100k | head -1 | xargs -r -d '\\n' cat | sort -u"])[1]
            right(f"{how}: the file is whole", kept == "this has to be here afterwards\n")
            sh([*SUDO, "umount", str(at)])


def saved(part, at, settle):
    """Ten files deleted in that part come back in another disk as they were, and never in the same one."""
    box, to = Path(at) / "Trip", TMP / f"saved-{part}"
    box.mkdir()
    to.mkdir()
    for n in range(10):
        (box / f"letter {n}.txt").write_text(f"This is the letter number {n}. " * 3000)
    was = digest(box)
    settle()
    for f in box.iterdir():
        f.unlink()
    settle()
    got = act("undelete_look", {"part": part}, timeout=600) or {}
    ids = [r["id"] for r in got.get("rows", []) if r["path"].endswith("Trip")]
    act("undelete", {"scan": got.get("scan"), "ids": ids, "to": str(at)}, may=("err.samedisk",))
    right("nothing was written in the disk they come from", not list(Path(at).rglob("letter*")))
    out = act("undelete", {"scan": got.get("scan"), "ids": ids, "to": str(to)}, timeout=600) or {}
    back = sorted(x for x in digest(to).values() if x in was.values())
    right(f"{len(back)} of 10 came back as they were, and it says how many", len(back) >= 7 and out.get("n", 0) >= len(back))


@piece("linux", "win")
def deleted():
    """What was deleted from a USB memory, back."""
    if WIN:
        orders, disk = TMP / "orders.txt", TMP / "usb.vhd"
        for kind in ("ntfs", "exfat"):
            orders.write_text(f'create vdisk file="{disk}" maximum=128 type=fixed\nattach vdisk\ncreate partition primary\nformat fs={kind} quick\nassign letter=Q\n')
            sh(["diskpart", "/s", str(orders)])
            try:
                saved("Q", "Q:\\", lambda: sh(["powershell", "-NoProfile", "-Command", "Write-VolumeCache Q"]))
            finally:
                orders.write_text(f'select vdisk file="{disk}"\ndetach vdisk\n')
                sh(["diskpart", "/s", str(orders)])
                disk.unlink()
                shutil.rmtree(TMP / "saved-Q", ignore_errors=True)
        return
    at = Path("/mnt/usb")
    with plugged() as name:
        if not right("there is a disk", name):
            return
        for how in ("mkfs.ext4 -q -F", "mkfs.vfat -F 32", "mkfs.exfat"):
            one = formatted(name, how)
            own = "" if "ext4" in how else f"-o uid={os.getuid()}"
            got = sh([*SUDO, "sh", "-c", f"mkdir -p {at}; mount {own} /dev/{one} {at} && ({'true' if own else f'chmod 777 {at}'})"])
            if got[0]:
                print("   not here:", how, got[2][-200:])      # this kernel does not know that kind of disk
                continue
            try:
                saved(one, at, lambda: sh(["sync"]))
            finally:
                sh([*SUDO, "umount", str(at)])
                shutil.rmtree(TMP / f"saved-{one}", ignore_errors=True)


@piece()
def mending():
    """Broken files: which ones, a copy that opens, and the broken one as it was."""
    import struct
    import wave
    import zipfile
    import zlib
    top = TMP / "broken files"
    top.mkdir()
    papers, sheet, sound, fine = top / "papers.zip", top / "photo.png", top / "voice.wav", top / "fine.txt"
    with zipfile.ZipFile(papers, "w", zipfile.ZIP_DEFLATED) as z:
        for n in range(5):
            z.writestr(f"paper {n}.txt", f"paper number {n} " * 500)
    papers.write_bytes(papers.read_bytes()[:-120])          # the download was cut short
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    pixels = zlib.compress(b"".join(b"\0" + bytes((x * 3 + y) % 256 for x in range(64 * 3)) for y in range(64)))
    whole = b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 2, 0, 0, 0)) + part(b"IDAT", pixels) + part(b"IEND", b"")
    sheet.write_bytes(b"\0\0\0\0" + whole[4:])
    with wave.open(str(sound), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(bytes(range(256)) * 60)
    data = sound.read_bytes()
    sound.write_bytes(data[:4] + b"\0\0\0\0" + data[8:40] + b"\0\0\0\0" + data[44:])        # the recorder was switched off before writing how long it is
    fine.write_text("nothing wrong here\n")
    was, paths = digest(top), [str(f) for f in (papers, sheet, sound, fine)]
    rows = (act("mend_look", {"paths": paths}) or {}).get("rows", [])
    right("it knows which are broken", [r["state"] == "broken" for r in rows] == [True, True, True, False])
    rows = (act("mend", {"paths": paths[:3]}) or {}).get("rows", [])
    outs = [r.get("out") for r in rows]
    if right("there is a copy of each", len(outs) == 3 and all(outs)):
        with zipfile.ZipFile(outs[0]) as z:
            right("the papers open", z.testzip() is None and len([n for n in z.namelist() if z.read(n).startswith(b"paper number")]) == 5)
        right("the photo is the one it was", Path(outs[1]).read_bytes() == whole)
        with wave.open(outs[2]) as w:
            right("the voice is whole", w.readframes(w.getnframes()) == bytes(range(256)) * 60)
    right("the broken ones are as they were", {k: v for k, v in digest(top).items() if k in was} == was)


@piece()
def hour():
    """The clock of the PC, seven minutes slow: it is put right with what the internet says."""
    # What is right is told by somebody else: a Mac of the cloud came forty seconds slow. Some answer with a page they had kept, and its hour: the latest one is good.
    said = []
    for who in ("www.google.com", "www.cloudflare.com", "www.microsoft.com"):
        found = re.search(r"(?im)^date: *(.+?)\s*$", sh(["curl", "-sI", "-m", "20", f"https://{who}"])[1])
        said += [email.utils.parsedate_to_datetime(found[1]).timestamp() - time.monotonic()] if found else []
    zero = max(said, default=time.time() - time.monotonic())
    now = lambda: zero + time.monotonic()  # noqa: E731
    print("   it came off by", round(time.time() - now()), "" if said else "(nobody told the hour)", flush=True)
    if LINUX:
        sh([*SUDO, "sh", "-c", "timedatectl set-ntp false; systemctl stop chrony systemd-timesyncd; date -s @$(($(date +%s) - 420))"])
    elif MAC:
        sh([*SUDO, "systemsetup", "-setusingnetworktime", "off"])
        sh([*SUDO, "date", "-u", time.strftime("%m%d%H%M%Y.%S", time.gmtime(now() - 420))])
    else:
        sh(["powershell", "-NoProfile", "-Command", "Stop-Service w32time; Set-Date (Get-Date).AddSeconds(-420)"])
    try:
        print("   off by", round(time.time() - now()), flush=True)
        if right("it is slow", time.time() - now() < -300):
            act("clock", timeout=200)
            right(f"it is right again: {time.time() - now():.1f} s", abs(time.time() - now()) < 5)
    finally:
        if abs(time.time() - now()) > 60:
            sh([*SUDO, "date", "-u", time.strftime("%m%d%H%M%Y.%S", time.gmtime(now()))] if not WIN else ["powershell", "-NoProfile", "-Command", "Set-Date (Get-Date).AddSeconds(420)"])
        if LINUX:
            sh([*SUDO, "sh", "-c", "timedatectl set-ntp true; systemctl start chrony"])
        elif MAC:
            sh([*SUDO, "systemsetup", "-setusingnetworktime", "on"])


@piece()
def helped():
    """The keyboard on the screen, the mouse with the keys, the big pointer: on, and off as they were."""
    fair = ("hd.failed", "hd.install", "hd.close", "err.unknown")
    was = see("hands", "hands.state()") or {}
    for what, now in was.items():
        if now.get("can") == "switch" and now.get("on") is False and act("hands", {"what": what, "on": True}, may=fair):
            right(f"«{what}» is on", (see("hands", "hands.state()", quiet=True) or {}).get(what, {}).get("on"))
            act("hands", {"what": what, "on": False}, may=fair)
    right("all as it was", {k: v.get("on") for k, v in (see("hands", "hands.state()", quiet=True) or {}).items()} == {k: v.get("on") for k, v in was.items()})


@piece()
def taken_back():
    """What was left programmed and is not wanted any more."""
    if act("power", {"what": "off", "when": {"in": 300}}, may=("pw.cannot", "pw.allow", "pw.notalive")):
        right("the PC is going to be turned off", see("power", "power.state()").get("on"))
        right("there was something to cancel", (act("power_cancel") or {}).get("cancelled"))
        right("nothing is going to happen", not see("power", "power.state()").get("on"))
    if MAC:
        return
    part = next((p["id"] for d in see("disks", "disks.listing()", quiet=True) or [] for p in d["parts"] if p["at"] in ("/", "C:\\", "C:")), None)
    was = Path("/etc/fstab").read_text() if LINUX else ""
    if act("disk_repair", {"part": part, "copied": True}, may=("err.nofs", "err.cannot"), timeout=900):
        right("the disk waits for the next start", part in (see("disks", "disks.pending()") or []))
        right("it can be taken back", not (act("disk_cancel") or {"failed": 1}).get("failed"))
        right("it does not wait any more", not see("disks", "disks.pending()") and was == (Path("/etc/fstab").read_text() if LINUX else ""))


@piece()
def shredding():
    a = TMP / "secret folder"
    a.mkdir()
    (a / "one.txt").write_bytes(b"secret " * 400000)
    (a / "two").write_bytes(b"")
    twin = TMP / "twin.txt"
    os.link(a / "one.txt", twin)
    act("shred_look", {"paths": [str(a)]})
    act("shred", {"paths": [str(a)]}, may=("err.notsure",))
    right("without being sure, nothing goes", (a / "one.txt").exists())
    act("shred", {"paths": [str(a)], "sure": True})
    right("it is gone, and its twin is whole", not (a / "two").exists() and twin.read_bytes()[:7] == b"secret ")


@piece()
def shrinking():
    """The same files, in less room, and open as ever."""
    top, img = TMP / "books", TMP / "b.img"
    if LINUX:
        if not shutil.which("mkfs.btrfs"):
            sh([*SUDO, "apt-get", "install", "-qy", "btrfs-progs"])
        top = Path("/mnt/books")
        sh(["truncate", "-s", "400M", str(img)])
        sh([*SUDO, "sh", "-c", f"mkfs.btrfs -q {img}; mkdir -p {top}; mount -o loop {img} {top}; chmod 777 {top}"])
        top = top / "shelf"
    top.mkdir(exist_ok=True)
    text = Path(__file__).read_bytes() * 40
    for n in range(12):
        (top / f"book {n} ñ.txt").write_bytes(b"%d" % n + text)
    (top / "noise.bin").write_bytes(os.urandom(3 << 20))
    before = digest(top)
    act("pack_look", {"paths": [str(top)]})
    got = act("shrink", {"path": str(top)}, may=("err.nofs",))
    if got:
        right("it takes less", got.get("freed", 0) > 1 << 20)
        right("every file is the same", digest(top) == before)
        undo("pack")
        right("and the same after putting it back", digest(top) == before)


@piece()
def packing():
    top = TMP / "to pack"
    (top / "in side").mkdir(parents=True)
    (top / "in side" / "año 日本.txt").write_bytes(b"0123456789" * 90000)
    (top / "b.bin").write_bytes(os.urandom(300000))
    before = digest(top)
    seven = shutil.which("7z") or shutil.which("7zz")
    tar = str(Path(os.environ["WINDIR"]) / "System32/tar.exe") if WIN else "/usr/bin/bsdtar"
    for name, cmd in (("a.7z", [seven, "a", "-bd", str(TMP / "a.7z"), "."] if seven else [tar, "--format=7zip", "-cf", str(TMP / "a.7z"), "."]), ("a.zip", None)):
        if cmd:
            p = subprocess.run(cmd, cwd=top, capture_output=True, text=True, errors="replace")
            if p.returncode:
                print("  ", (p.stdout + p.stderr)[-300:])
                continue
        else:
            shutil.make_archive(str(TMP / "a"), "zip", top)
        got = act("unpack", {"path": str(TMP / name), "to": str(TMP / ("out " + name))}, may=("err.no7z",))
        if got:
            if not right(f"{name}: the same as before", digest(got["to"]) == before):
                print("   before:", before, "\n   now:", digest(got["to"]))
    got = act("pack", {"paths": [str(top)], "power": "best"})
    if got:
        back = act("unpack", {"path": got["to"], "to": str(TMP / "back")}) or {}
        found = digest(back["to"]) if back else {}
        right("packed and unpacked: the same", sorted(found.values()) == sorted(before.values()))


@piece()
def impossible():
    """Files that do not let anyone delete them."""
    top = TMP / "stuck"
    top.mkdir()
    f, held = top / "stuck.txt", None
    f.write_text("x" * 5000)
    if WIN:
        held = f.open("rb")             # somebody has it open
    else:
        sh(["chflags", "uchg", str(f)] if MAC else [*SUDO, "chattr", "+i", str(f)])
    try:
        right("nobody can delete it", sh(["cmd", "/c", "del", str(f)] if WIN else ["rm", "-f", str(f)])[0] or f.exists())
        act("stuck_look", {"paths": [str(f)]})
        got = act("stuck_go", {"paths": [str(f)]}) or {}
        if WIN:
            waits = sh(["reg", "query", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager", "/v", "PendingFileRenameOperations"])[1]
            right("it goes at the next start", got.get("boot") and "stuck.txt" in waits)
        else:
            right("it is out", got.get("gone") and not f.exists())
    finally:
        held and held.close()
    undo("stuck")
    if WIN:
        waits = sh(["reg", "query", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager", "/v", "PendingFileRenameOperations"])[1]
        right("nothing waits for the next start", "stuck.txt" not in waits)
        odd = "\\\\?\\" + str(top / "name with a point.")
        Path(odd).write_text("x")
        act("stuck_look", {"paths": [str(top / "name with a point.")]})
        got = act("stuck_go", {"paths": [str(top / "name with a point.")]}) or {}
        right("a name that Windows cannot delete is out", got.get("gone") and not os.path.lexists(odd))
    right("the file is back, whole", f.exists() and len(f.read_text() if WIN or MAC else sh([*SUDO, "cat", str(f)])[1]) == 5000)


# --------------------------------------------------------------------------------------------------------------------------- programs
@piece()
def one_by_one():
    """Every setting on its own, with its button: on, and off again as it was."""
    def now():
        return {t["id"]: t["on"] for t in see("tweaks", "tweaks.listing()", quiet=True) or []}
    was = now()
    for one in [t for t, on in was.items() if not on]:
        got = act("boost", {"ids": [one]}, timeout=600) or {}
        if got.get("failed") or one not in got.get("done", []):      # it was already like that in this machine, or its owner does not let
            print("   not here:", one, json.dumps(got)[:200], flush=True)
        else:
            right(f"«{one}» is on", now().get(one))
        off = act("unboost", {"ids": [one]}, timeout=600) or {}
        right(f"«{one}» is off", not off.get("failed") and not now().get(one))
    right("all of them are as they were", now() == was)


@piece("linux")
def renewing():
    """Two broken pieces of the system: the one the shop has comes back as it was, and nothing is said of the other but the truth."""
    if not shutil.which("dpkg"):
        return
    own = TMP / "zorbpack"
    (own / "DEBIAN").mkdir(parents=True)
    (own / "usr/lib/zorbpack").mkdir(parents=True)
    (own / "DEBIAN/control").write_text("Package: zorbpack\nVersion: 1.0\nArchitecture: all\nMaintainer: Nobody <nobody@example.com>\nDescription: a piece that is in no shop\n")
    (own / "usr/lib/zorbpack/piece").write_text("as it came\n")
    sh(["sh", "-c", f"dpkg-deb --root-owner-group -b {own} {TMP}/zorbpack.deb && sudo dpkg -i {TMP}/zorbpack.deb && sudo apt-get install -y zip"])
    there, mine = Path("/usr/bin/zipnote"), Path("/usr/lib/zorbpack/piece")
    was = there.read_bytes()
    sh(["sh", "-c", f"echo broken | sudo tee {there} {mine}"])
    right("both are broken", there.read_text() == mine.read_text() == "broken\n")
    try:
        got = act("renew", {"id": "pieces"}, timeout=3000) or {}
        right("the one of the shop is as it came", there.read_bytes() == was and got.get("pieces", 0) >= 1 and "zip" not in got.get("left", []))
        right("the other is still broken, and it says so", mine.read_text() == "broken\n" and "zorbpack" in got.get("left", []))
    finally:
        sh(["sudo", "dpkg", "--purge", "zorbpack"])


@piece("linux")
def libraries():
    """A program that lacks a piece: which one, its official package, and that package out again."""
    if not shutil.which("apt-get"):
        return
    sh(["sh", "-c", f"cd {TMP} && sudo apt-get update -q; apt-get download mpg123 && dpkg -x mpg123_*.deb mp"])
    exe = next((TMP / "mp").rglob("mpg123.bin"), None) or next((TMP / "mp").rglob("mpg123"), None)
    before = packages()
    rows = (act("missing_look", {"path": str(exe)}) or {}).get("libs", [])
    if right("the missing piece has a name", any("libmpg123" in r["name"] for r in rows)):
        act("missing_fix", {"ids": [r["id"] for r in rows]}, timeout=600)
        right("it does not lack anything now", not (act("missing_look", {"path": str(exe)}) or {}).get("libs"))
        print("   came:", sorted(packages() - before))
        undo("repair")
        right("the packages are the ones there were", packages() == before)


@piece("linux")
def scraps():
    """What a removed program leaves: found, gone, and back if it is asked for."""
    if not shutil.which("apt-get"):
        return
    sh([*SUDO, "sh", "-c", "apt-get install -qy --no-install-recommends dict >/dev/null; echo '# mine' >> /etc/dictd/dict.conf; apt-get remove -qy dict"])
    f = Path("/etc/dictd/dict.conf")
    was = f.read_text()
    rows = [r for r in (act("orphans_look", timeout=300) or {}).get("rows", []) if "dict" in r["id"]]
    if right("it is found", rows):
        act("orphans_clean", {"ids": [r["id"] for r in rows]})
        right("it is gone", not f.exists() and "dict deinstall" not in " ".join(packages()))
        undo("remove")
        right("the settings are back, with what I wrote", f.exists() and f.read_text() == was)


@piece("mac", "win")
def scraps_of_others():
    if MAC:
        f = HOME / "Library/LaunchAgents/com.gone.app.helper.plist"
        f.parent.mkdir(exist_ok=True)
        f.write_text('<?xml version="1.0"?><plist version="1.0"><dict><key>Label</key><string>com.gone.app.helper</string><key>ProgramArguments</key><array><string>/Applications/Gone.app/Contents/MacOS/Gone</string></array><key>RunAtLoad</key><true/></dict></plist>')

        def there():
            return f.exists()
    else:
        key = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run"
        sh(["reg", "add", key, "/v", "GoneApp", "/t", "REG_SZ", "/d", r'"C:\Program Files\Gone App\gone.exe" -start', "/f"])

        def there():
            return sh(["reg", "query", key, "/v", "GoneApp"])[0] == 0
    rows = [r for r in (act("orphans_look", timeout=300) or {}).get("rows", []) if "gone" in r["id"].lower()]
    if right("it is found", rows):
        act("orphans_clean", {"ids": [r["id"] for r in rows]})
        right("it is gone", not there())
        undo("remove")
        right("it is back", there())


@piece()
def removing():
    """A program in, its settings, and out with Kernice: as if it had never been there."""
    before = packages()
    if WIN:
        top, data = Path(r"C:\Program Files\Zorbling Studio"), Path(os.environ["APPDATA"]) / "Zorbling Studio"
        top.mkdir()
        data.mkdir()
        shutil.copy(program("zorbling"), top / "zorbling.exe")
        (top / "extra.dll").write_bytes(b"MZ" + bytes(9000))
        (data / "settings.ini").write_text("a=1")
        # its uninstaller, as so many: it takes its program and its line of the list, and forgets everything else
        (top / "uninstall.cmd").write_text('@echo off\r\ndel "C:\\Program Files\\Zorbling Studio\\zorbling.exe"\r\nreg delete "HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Zorbling" /f\r\n')
        k = r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Zorbling"
        for n, v in {"DisplayName": "Zorbling Studio", "Publisher": "Zorbling", "DisplayVersion": "3.1", "InstallLocation": str(top), "UninstallString": f'"{top}\\uninstall.cmd"'}.items():
            sh(["reg", "add", k, "/v", n, "/d", v, "/f"])
        sh(["reg", "add", r"HKCU\Software\Zorbling Studio", "/v", "path", "/d", str(top), "/f"])
        keep, name = [top, data], "Zorbling"
    elif MAC:
        app = Path("/Applications/Zorbling Studio.app")
        (app / "Contents/MacOS").mkdir(parents=True)
        shutil.copy(program("zorbling"), app / "Contents/MacOS/zorbling")
        (app / "Contents/Info.plist").write_text('<?xml version="1.0"?><plist version="1.0"><dict><key>CFBundleIdentifier</key><string>com.zorbling.studio</string><key>CFBundleName</key><string>Zorbling Studio</string><key>CFBundleExecutable</key><string>zorbling</string><key>CFBundleShortVersionString</key><string>3.1</string></dict></plist>')
        keep = [HOME / "Library/Application Support/com.zorbling.studio", HOME / "Library/Caches/com.zorbling.studio", HOME / "Library/Application Support/Zorbling Studio"]
        for f in keep:
            f.mkdir(parents=True)
            (f / "data").write_text("x" * 100)
        sh(["defaults", "write", "com.zorbling.studio", "a", "1"])
        keep += [app, HOME / "Library/Preferences/com.zorbling.studio.plist"]
        name = "Zorbling"
    else:
        cmd = next(c for t, c in (("apt-get", "apt-get install -qy --no-install-recommends xterm"), ("dnf", "dnf -qy install xterm"), ("zypper", "zypper -qn install --no-recommends xterm"), ("pacman", "pacman -S --noconfirm --needed xterm")) if shutil.which(t))
        got = sh([*SUDO, "sh", "-c", cmd], 900)
        print("  ", cmd, got[0], (got[1] + got[2])[-200:].replace("\n", " · "))
        print("   came:", sorted(packages() - before))
        keep = [HOME / ".config/xterm", HOME / ".cache/xterm"]
        for f in keep:
            f.mkdir(parents=True)
            (f / "data").write_text("x" * 100)
        name = "xterm"
    rows = [a for a in see("remove", "[{k: a.get(k) for k in ('id', 'name', 'side', 'needed')} for a in remove.apps()]", quiet=True) or [] if name.lower() in f"{a['name']} {a['id']}".lower()]
    if not right("it is in the list", rows):
        return
    aid = next((r["id"] for r in rows if "uxterm" not in r["id"].lower()), rows[0]["id"])
    was = {str(f): digest(f) if f.is_dir() else f.exists() for f in keep}
    plan = act("remove_plan", {"id": aid}, timeout=300)
    if plan is None:
        return
    act("leftovers", {"id": aid}, timeout=300)       # as the window does: what it is called and where it is, while it is still there
    act("remove", {"id": aid, "with": plan["with"], "orphans": plan["orphans"]}, timeout=600)
    left = act("leftovers", {"id": aid}, timeout=300) or {}
    act("sweep", {"name": name, "items": [i for i in left.get("items", []) if i["sure"]]}, timeout=300)
    stay = [str(f) for f in keep if f.exists()]
    right(f"nothing of it stays {stay}", not stay)
    if WIN:
        right("not in the registry either", sh(["reg", "query", r"HKCU\Software\Zorbling Studio"])[0] != 0)
    if LINUX:
        now = packages()
        right(f"the packages are the ones there were: −{sorted(before - now)} +{sorted(now - before)}", now == before)
    undo("remove")
    now = {str(f): digest(f) if f.is_dir() else f.exists() for f in keep if LINUX or f.name != "Zorbling Studio.app"}
    lost = [f for f, v in now.items() if v != was[f] and not (WIN and f == str(keep[0]))]
    right(f"its settings are back if it is asked for {lost}", not lost)


# --------------------------------------------------------------------------------------------------------------------------- the net and the walls
def out_with(exe):
    return sh([exe, "-s", "-m", "20", "-o", os.devnull, "-w", "%{http_code}", "https://github.com"], 40)[1].strip()


@piece("linux", "win")
def closing():
    """A program without internet, checked from outside."""
    exe, other = "/usr/bin/curl", None
    if WIN:
        other, exe = r"C:\Windows\System32\curl.exe", str(TMP / "Zorb out" / "curl.exe")
        os.makedirs(os.path.dirname(exe), exist_ok=True)
        shutil.copy(other, exe)
    see("wall", "wall.listing()")
    if LINUX and not see("wall", "wall._armor()"):
        return print("   here there is no AppArmor")
    right(f"it goes out before: {out_with(exe)}", out_with(exe) == "200")
    aid = ("exe:" if WIN else "bin:") + exe
    if act("wall", {"id": aid, "on": False, "name": "curl"}):
        right("it does not go out", out_with(exe) in ("000", ""))
        right("another program does", not other or out_with(other) == "200")
        act("wall", {"id": aid, "on": True, "name": "curl"})
        right("it goes out again", out_with(exe) == "200")


@piece()
def net():
    act("net_better", timeout=400, may=("err.nothing", "err.nonet"))
    right("there is internet after improving it", out_with("curl") == "200")
    act("net_back", may=("err.nothing",))
    right("there is internet after putting it back", out_with("curl") == "200")
    act("net_speed", timeout=300)
    act("lan_watch", {"net": ""})
    got = act("lan_look", timeout=200, may=("err.nonet",)) or {}
    one = next((r for r in got.get("rows", []) if r.get("mac") and not r.get("me")), None)
    print("   devices:", len(got.get("rows", [])))
    if one:
        act("lan_name", {"net": got["net"], "mac": one["mac"], "name": "The router"})
        again = next((r for r in (act("lan_look", timeout=200) or {}).get("rows", []) if r.get("mac") == one["mac"]), {})
        right("it has the name it was given", again.get("name") == "The router")


@piece()
def odd():
    """Something that smells bad and does nothing: a copy of a program of our own, with the name of a photo, that starts by itself."""
    top = HOME / "odd-test"
    top.mkdir()
    exe = top / ("photo.jpg.exe" if WIN else "photo.jpg.com")
    shutil.copy(program("zorbtest"), exe)
    if WIN:
        import winreg
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            winreg.SetValueEx(k, "Photo", 0, winreg.REG_SZ, f'"{exe}" 600')
    else:
        start = HOME / ("Library/LaunchAgents/test.photo.plist" if MAC else ".config/autostart/photo.desktop")
        start.parent.mkdir(parents=True, exist_ok=True)
        start.write_text(f"[Desktop Entry]\nType=Application\nName=Photo\nExec={exe} 600\n" if LINUX else f'<?xml version="1.0"?><plist version="1.0"><dict><key>Label</key><string>test.photo</string><key>ProgramArguments</key><array><string>{exe}</string><string>600</string></array></dict></plist>')

    def starts():
        if not WIN:
            return start.exists()
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k, contextlib.suppress(FileNotFoundError):
            return bool(winreg.QueryValueEx(k, "Photo"))
        return False
    here = lambda: [r for r in (act("guard_look", timeout=300) or {}).get("odd", []) if os.path.normcase(str(exe)) in os.path.normcase(f"{r['exe']} {r['cmd']}")]  # noqa: E731
    p = subprocess.Popen([str(exe), "600"])
    try:
        time.sleep(2)
        rows = here()
        right("what smells bad is found", rows and all(r["points"] >= 3 for r in rows))
        got = act("guard_stop", {"ids": [r["id"] for r in rows][:1]}) or {}
        right("it says it is done", got.get("done") and not got.get("failed"))
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.wait(10)
        right("it is closed, it does not start any more and its file is asleep", p.poll() is not None and not starts() and not exe.exists() and len(list(top.iterdir())) == 1)
        right("it is not in the list any more", not here())
        undo("shield")
        right("it is back as it was", starts() and exe.read_bytes() == program("zorbtest").read_bytes())
    finally:
        p.kill()
        if WIN:
            sh(["reg", "delete", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run", "/v", "Photo", "/f"])
        else:
            start.unlink()
        shutil.rmtree(top, ignore_errors=True)


@piece()
def virus():
    """The test every antivirus knows (EICAR), which does no harm."""
    rows = (act("guard_look", timeout=300) or {}).get("rows", [])
    fix = [r["id"] for r in rows if r.get("fix")]
    if fix and not MAC:
        act("guard_fix", {"ids": fix}, timeout=1500)
    top = TMP / "mail"
    top.mkdir()
    (top / "letter.txt").write_text("hello")
    fair = ("err.noengine", "err.otherengine", "err.lowram")
    got = act("guard_scan", {"how": "path", "path": str(top)}, may=fair, timeout=1500)
    if got is None:
        return
    if WIN:           # these machines come with their whole disks out of the reach of Defender
        out = "$p = Get-MpPreference; @($p.ExclusionPath) + @($p.ExclusionExtension) -join '|'"
        before = sh(["powershell", "-NoProfile", "-Command", out])[1].strip()
        print("   left out:", before)
        right("it says what the antivirus does not look at", bool(got.get("blind")) == any(re.fullmatch(r"\w:\\?", x) for x in before.split("|")))
        if got.get("blind"):
            act("guard_fix", {"ids": ["blind"]}, timeout=300)
            after = sh(["powershell", "-NoProfile", "-Command", out])[1].strip().split("|")
            right("the antivirus looks everywhere again", not set(got["blind"]) & set(after))
        sh(["powershell", "-NoProfile", "-Command", "Set-MpPreference -DisableRealtimeMonitoring $false"])
        time.sleep(5)
    right("a clean folder is clean", got.get("clean"))
    with contextlib.suppress(OSError):
        (top / "invoice.com").write_bytes(b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*")
    got = act("guard_scan", {"how": "path", "path": str(top)}, may=fair, timeout=1500) or {}
    right("the test virus is found", got.get("found") or not (top / "invoice.com").exists())


@piece("linux", "mac")
def zone():
    """Something dangerous, in the safe zone: what it does stays inside."""
    before = packages()
    if LINUX:
        act("box_on", timeout=600)
        print("   came:", sorted(packages() - before))
    f, secret = TMP / "bad.sh", HOME / "secret.txt"
    secret.write_text("my secret")
    f.write_text(f'#!/bin/sh\necho "read: $(cat "{secret}" 2>&1)"\necho bad > "{HOME}/written.txt" && echo wrote\ncurl -s -m 8 https://github.com >/dev/null && echo out\nrm -rf "{HOME}"/* 2>/dev/null\necho "a letter" > "$HOME/letter.txt"\necho end\n')
    f.chmod(0o755)
    act("box_look", {"path": str(f)})
    got = act("box_run", {"path": str(f), "net": False, "screen": False}, timeout=200) or {}
    said = str(got.get("said"))
    right("it ran", "end" in said)
    right("it did not read the secret", "my secret" not in said)
    right("it did not go out to the internet", "\nout" not in said and "'out'" not in said)
    right("my things are whole", secret.read_text() == "my secret" and not (HOME / "written.txt").exists())
    if got.get("id"):
        to = TMP / "from the box"
        to.mkdir()
        names = [x["name"] for x in got.get("left", [])]
        act("box_keep", {"id": got["id"], "names": [n for n in names if n.endswith("letter.txt")] + ["../../../secret.txt"], "to": str(to)})
        right("only the letter came out of it", [(x.name, x.read_text()) for x in to.iterdir()] == [("letter.txt", "a letter\n")])
        act("box_burn", {"id": got["id"]})
    if LINUX and packages() != before:
        undo("box")
        right("the packages are the ones there were", packages() == before)


@piece("linux", "win")
def at_the_start():
    """What is left ready for the next start, and taken back."""
    offers = see("offline", "offline.offers()") or []
    for o in offers[:3]:
        if o["name"] in ("virus", "menu"):
            continue
        act("offline_want", {"names": [o["name"]], "part": o.get("part", "")}, may=("err.nogrub",))
        right("it waits", see("offline", "offline.waits()"))
        act("offline_cancel")
        right("it does not wait any more", not see("offline", "offline.waits()"))


# --------------------------------------------------------------------------------------------------------------------------- repairing, at the end: it is what takes longest
@piece()
def devices():
    rows = (act("dev_look", timeout=300) or {}).get("rows", [])
    for r in rows:
        right(f"it could look at {r['id']}", not any(w["k"] == "dv.unread" for w in r["why"]))
        if r["state"] in ("fix", "ok") and r["id"] in ("sound", "printer", "bluetooth", "usb", "camera", "net", "screen") or r["state"] == "fix":
            act("dev_fix", {"id": r["id"]}, may=("err.nothing", "err.unknown"), timeout=300)


def fetch(*names):
    """Packages of Ubuntu that the test needs and the machine does not have: whether they are there now. They are downloaded apart, and again if it
    takes too long (one day the server needed 25 minutes): what had already come is kept, and nothing is cut while it is being installed."""
    def apt(limit, *order):
        code, text, why = sh([*SUDO, "env", "DEBIAN_FRONTEND=noninteractive", "timeout", "-k", "9", str(limit), "apt-get", "-o", "Acquire::Retries=3", *order], limit + 60)
        if code:
            print("   apt-get", order[0], code, f"{text}\n{why}"[-900:], flush=True)
        return not code
    get = ("install", "-qy", "--no-install-recommends", *names)
    apt(200, "update", "-qq")
    any(apt(300, *get, "--download-only") for _ in range(4))
    return apt(900, *get)


def ails(kind):
    return {w["k"][3:]: w["a"] for r in (act("dev_look", {"ids": [kind]}) or {}).get("rows", []) for w in r["why"]}


def session(**more):
    """The person of this machine with their own session, as if they had come in: the sound and the settings live in it."""
    me = os.getuid()
    sh([*SUDO, "loginctl", "enable-linger", str(me)])
    os.environ.update(XDG_RUNTIME_DIR=f"/run/user/{me}", DBUS_SESSION_BUS_ADDRESS=f"unix:path=/run/user/{me}/bus", **more)
    for _ in range(30):
        if os.path.exists(f"/run/user/{me}/bus"):
            break
        time.sleep(1)
    if K.p:      # the one that was open did not know any of this
        K.p.kill()
        K.p = None
    sh(["systemctl", "--user", "daemon-reload"], 30)


def ears():
    """The sound of a desktop, in a machine that has no card."""
    fetch("pipewire", "pipewire-pulse", "wireplumber", "pulseaudio-utils")
    session()
    print("  ", sh(["systemctl", "--user", "restart", "pipewire", "pipewire-pulse", "wireplumber"], 60)[:2], flush=True)
    time.sleep(3)


@piece()
def sound():
    """What always fails, broken on purpose: Kernice has to say what it is and leave it sounding."""
    if WIN:
        sh(["powershell", "-NoProfile", "-Command", "Stop-Service Audiosrv -Force"], 90)
        right("it says that the sound is stopped", "stopped" in ails("sound"))
        act("dev_fix", {"id": "sound"})
        right("the sound is on again", "RUNNING" in sh(["sc", "query", "Audiosrv"], 30)[1])
        right("and Kernice sees it", "stopped" not in ails("sound"))
        return
    if MAC:
        level = lambda: (sh(["osascript", "-e", "get volume settings"], 30)[1] or "").strip()  # noqa: E731
        print("   levels:", level(), flush=True)
        if "output volume:missing" in level():
            return print("   this machine has nothing that sounds", flush=True)
        for order, what in (("set volume with output muted", "mute"), ("set volume output volume 3 without output muted", "low")):
            sh(["osascript", "-e", order], 30)
            print("  ", level(), flush=True)
            right(f"it says that the sound is {what}", what in ails("sound"))
            act("dev_fix", {"id": "sound"})
            now = level()
            right(f"it sounds: {now}", "output muted:false" in now and int(now.split("output volume:")[1].split(",")[0]) >= 10)
        return None
    ears()
    for order in (["sink_name=speakers"], ["media.class=Audio/Source/Virtual", "sink_name=voice"]):
        print("  ", sh(["pactl", "load-module", "module-null-sink", *order], 30)[:2], flush=True)
    time.sleep(2)
    print("  ", sh(["pactl", "info"], 30)[1][-300:], flush=True)
    for kind, one, name in (("sound", "sink", "speakers"), ("mic", "source", "voice")):
        sh(["pactl", f"set-default-{one}", name], 30)
        right(f"{kind}: nothing wrong at first", not ails(kind))
        for order, what in ((["mute", name, "1"], "mute"), (["volume", name, "3%"], "low")):
            sh(["pactl", f"set-{one}-{order[0]}", *order[1:]], 30)
            right(f"{kind}: it says that it is {what}", what in ails(kind))
            act("dev_fix", {"id": kind})
            right(f"{kind}: it works again", sh(["pactl", f"get-{one}-mute", name], 30)[1].strip().endswith("no") and " 3%" not in sh(["pactl", f"get-{one}-volume", name], 30)[1])
    print("  ", sh(["systemctl", "--user", "stop", "pipewire-pulse.socket", "pipewire-pulse.service", "pipewire.socket", "pipewire.service", "wireplumber.service"], 60)[:2], flush=True)
    right("it says that the sound is stopped", "stopped" in ails("sound"))
    act("dev_fix", {"id": "sound"})
    right("the sound is on again", sh(["pactl", "info"], 30)[0] == 0)


PRINTER = r"""$ErrorActionPreference = 'Stop'; Start-Service Spooler; Add-PrinterPort -Name K9100 -PrinterHostAddress 192.0.2.1
foreach ($d in @('Generic / Text Only') + @(Get-PrinterDriver | % Name)) {      # Windows on ARM does not bring the first one
  try { Add-PrinterDriver -Name $d; Add-Printer -Name Kernice-test -DriverName $d -PortName K9100; "driver: $d"; break } catch { "not with $d" } }
if (!(Get-Printer | ? Name -eq Kernice-test)) { 'no driver'; exit }
'a page' | Out-Printer -Name Kernice-test; 'one just sent' | Out-Printer -Name Kernice-test
foreach ($i in 1..60) { Start-Sleep 3; $j = @(Get-CimInstance Win32_PrintJob); if ($j | ? { $_.StatusMask -band 1634 }) { break } }
$j | Select-Object JobId, StatusMask, JobStatus | Out-String"""
LEFT = "'jobs:' + (@(Get-CimInstance Win32_PrintJob | Sort-Object JobId | % JobId) -join ',') + ' printer:' + @(Get-Printer -Name Kernice-test).Count + ' files:' + @(Get-ChildItem $env:windir\\System32\\spool\\PRINTERS -File).Count"


@piece()
def papers():
    """A printer that nobody answers for, with a paper that has been waiting for 40 minutes: Kernice says so and takes it out. The one just sent stays."""
    name, paper = "Kernice-test", TMP / "page.txt"
    paper.write_text("a page\n")
    if WIN:
        got = sh(["powershell", "-NoProfile", "-Command", PRINTER], 400)[:3]
        print("  ", got, flush=True)
        if "no driver" in got[1].splitlines():
            return      # this Windows cannot have a printer that does not exist
        left = lambda: (sh(["powershell", "-NoProfile", "-Command", LEFT], 120)[1] or "").strip()  # noqa: E731
        queue = lambda t: (lambda m: (m[1].split(","), int(m[2])) if m else ([], 0))(re.fullmatch(r"jobs:([\d,]*) printer:1 files:(\d+)", t))  # noqa: E731
    else:
        if LINUX:
            fetch("cups", "cups-client", "cups-bsd")
        else:
            sh([*SUDO, "systemsetup", "-setusingnetworktime", "off"])
        model = ["-m", "raw"] if LINUX else ["-P", "/System/Library/Frameworks/ApplicationServices.framework/Versions/A/Frameworks/PrintCore.framework/Versions/A/Resources/Generic.ppd"]
        print("  ", sh([*SUDO, "lpadmin", "-p", name, "-E", "-v", "socket://192.0.2.1:9100", *model])[:3], sh([*SUDO, "cupsdisable", name])[:3], flush=True)
        t, m = time.time(), time.monotonic()
        put = lambda by: sh([*SUDO, "date", "-u", time.strftime("%m%d%H%M%Y.%S", time.gmtime(t + time.monotonic() - m + by))])  # noqa: E731
        try:
            put(-2400)
            print("  ", sh(["lp", "-d", name, str(paper)])[:3], flush=True)
        finally:
            put(0)
            if MAC:
                sh([*SUDO, "systemsetup", "-setusingnetworktime", "on"])
        sh(["lp", "-d", name, str(paper)])
        left = lambda: (sh(["lpstat", "-o"])[1] or "").strip() + " · " + (sh(["lpstat", "-p", name])[1] or "").strip()  # noqa: E731
    was = left()
    print("   before:", was, flush=True)
    try:
        right("it says that a paper is stuck", ails("printer").get("queue", {}).get("n") == 1)
        act("dev_fix", {"id": "printer"})
        now = left()
        print("   after:", now, flush=True)
        right("the paper is gone and the printer is there", queue(now) == (queue(was)[0][1:], queue(was)[1] - 2) and len(queue(was)[0]) == 2 if WIN else now.split(" · ")[0].count(f"{name}-") == 1 and now.startswith(f"{name}-2 ") and f"printer {name} " in now and "disabled" not in now)
    finally:
        if WIN:
            sh(["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_PrintJob | Remove-CimInstance; Remove-Printer Kernice-test; Start-Sleep 3; Remove-PrinterPort K9100"], 120)
        else:
            sh([*SUDO, "lpadmin", "-x", name])


@piece()
def repairs():
    """Every repair, one by one, in a system that works: it has to go on working."""
    for k in see("repair", "list(repair.REPAIRS)") or []:
        got = act("repair", {"ids": [k]}, timeout=2400)
        for f in (got or {}).get("failed", []):
            wrong(f"repair {k}: {f}")
    right("there is internet", out_with("curl") == "200")
    if LINUX:
        print("  ", sh(["systemctl", "--failed", "--no-legend"])[1][:600])


# ------------------------------------------------------------------------------------------------------------------ somebody else
WORD = "Kx9!vbTq72mm"       # of a person who only exists in this machine, which is thrown away
AS = r'''$c = New-Object System.Management.Automation.PSCredential("$env:COMPUTERNAME\ana", (ConvertTo-SecureString $env:K_WORD -AsPlainText -Force))
$p = Start-Process -FilePath $env:K_EXE -ArgumentList $env:K_ARGS -Credential $c -LoadUserProfile -WorkingDirectory C:\Windows -PassThru -RedirectStandardOutput $env:K_OUT -RedirectStandardError "$env:K_OUT.err"
$null = $p.Handle; $p.WaitForExit(); exit $p.ExitCode'''
LOOK = r'''"run " + (Get-ItemProperty HKCU:\Software\Microsoft\Windows\CurrentVersion\Run | Out-String)
$home_, $local = [Environment]::GetFolderPath('UserProfile'), [Environment]::GetFolderPath('LocalApplicationData')      # the variables are those of who asks
Get-ChildItem $home_ -Recurse -File -Force -ErrorAction SilentlyContinue | ? { $_.FullName -notlike '*\AppData\*' -and $_.Name -notlike 'NTUSER*' } | % FullName
Get-ChildItem $local -Directory | ? Name -match kernice | % { Get-ChildItem $_.FullName -Recurse -File } | % FullName'''


def ana(*cmd):
    """Something done by Ana, who also uses this machine and is no administrator."""
    if not WIN:
        return sh([*SUDO, "-u", "ana", "-H", *cmd])
    out = Path(r"C:\Users\Public\ana.txt")
    got = sh(["powershell", "-NoProfile", "-Command", AS], env={"K_WORD": WORD, "K_EXE": cmd[0], "K_ARGS": subprocess.list2cmdline(cmd[1:]), "K_OUT": str(out)})
    text = [f.read_text("utf-8", "replace") if f.exists() else "" for f in (out, out.with_suffix(".txt.err"))]
    return got[0], text[0], text[1] + got[2]


def hers():
    """Everything there is in her folder, with what each file says."""
    if WIN:
        f = Path(r"C:\Users\Public\look.ps1")        # an order for somebody else cannot have more than 1024 letters
        f.write_text(LOOK, "utf-8")
        got = ana(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f))
        right("her folder can be seen", got[1].startswith("run "))
        return got[1].splitlines()
    return ana("sh", "-c", 'cd; find . -type f -exec cksum {} + | sort -k3; find . -type d | sort')[1].splitlines()


def her_kernice(name, args):
    at, python = inside()
    code, out, err = ana(python, "-I", "-B", "-X", "utf8", os.path.join(at, "app", "kernice.py"), "do", name, json.dumps(args), "--yes", "--json")
    print(f"  ana: {name} {json.dumps(args)[:120]} → {code} {out.strip()[-300:]} {err.strip()[-300:] if code else ''}", flush=True)
    right(f"Ana can use {name}", code == 0)


def people(folder):
    """Kernice leaves, and what somebody else changed with it, without being an administrator, goes back too."""
    if WIN:
        print("  ", sh(["net", "user", "ana", WORD, "/add", "/passwordchg:no"]))
    elif MAC:
        print("  ", sh([*SUDO, "sysadminctl", "-addUser", "ana", "-password", WORD])[0], sh([*SUDO, "createhomedir", "-c", "-u", "ana"])[0])
    else:
        print("  ", sh([*SUDO, "useradd", "-m", "ana"]))
        print("  ", ana("sh", "-c", "mkdir -p ~/.config/autostart; printf '[Desktop Entry]\\nType=Application\\nName=Zorb\\nExec=/usr/bin/true\\n' > ~/.config/autostart/zorb.desktop"))
    hers()          # the first time Windows makes her folder
    before = hers()
    for way in ("kernice", "package", "broken") if not MAC else ("kernice", "broken"):
        print(f"  --- taken away by {way}", flush=True)
        if way != "kernice":
            install(newest(folder))
        her_kernice("startup_add", {"path": r"C:\Windows\System32\notepad.exe" if WIN else "/System/Applications/Calculator.app" if MAC else "/usr/bin/env"})
        her_kernice("guard_decoys", {"on": True})
        if LINUX:
            her_kernice("startup", {"id": "zorb.desktop", "on": False})
        now = hers()
        right("she changed things", len(set(now) - set(before)) > 2)
        if K.p:
            K.p.stdin.close()
            K.p.wait(20)
            K.p = None
        if way == "kernice":
            kernice("uninstall", data=False)
        elif way == "broken":       # it does not even open: the line of the README that takes it away has to do it all the same
            sh([*SUDO, sys.executable, "-c", "import os, sys; os.remove(sys.argv[1])", os.path.join(inside()[0], "app", "core.py")])
            top = Path(__file__).resolve().parent.parent
            cmd = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(top / "uninstall.ps1")] if WIN else ["sh", str(top / "uninstall.sh")]
            got = sh(cmd, 900, env={"KERNICE_FROM": str(newest(folder).parent)})
            print("  ", cmd, "→", got[0], (got[1] + got[2])[-1500:], flush=True)
            right("it said that it was broken", "does not open" in got[1] + got[2])
        else:
            cmd = [str(next(Path(inside()[0]).glob("unins*.exe"))), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"] if WIN else [*SUDO, *(
                ("apt-get", "purge", "-y") if shutil.which("apt-get") else ("dnf", "remove", "-y") if shutil.which("dnf") else ("zypper", "-n", "remove")), "kernice"]
            if LINUX and newest(folder).name.endswith(".tar.gz"):       # there is no package here: install.sh does it
                cmd = ["sh", str(Path(__file__).resolve().parent.parent / "install.sh"), "--remove"]
            got = sh(cmd)
            print("  ", cmd, "→", got[0], (got[1] + got[2])[-900:], flush=True)
        gone()
        after = hers()
        for x in sorted(set(before) ^ set(after)):
            if MAC and re.search(r"/Library/(Preferences/com\.apple\.|Keychains\b)", x):      # the Mac makes these on its own, whenever it wants
                continue
            wrong(f"{way}: {'left' if x in after else 'lost'} in her folder: {x[:200]}")
        right("nothing of Kernice stays in the machine", not os.path.exists(os.path.join(inside()[0], "app")))
        if WIN:
            right("nothing stays in the list of tasks", "Kernice" not in sh(["schtasks", "/query", "/fo", "csv"])[1])


def go(name, f, *args):
    NOW[0], t, bad = name, time.time(), len(BAD)
    print(f"\n===== {name}", flush=True)
    try:
        f(*args)
    except Exception:
        wrong("the test itself broke: " + traceback.format_exc()[-1200:])
    for text in sorted(quiet.collect(HEARD) - HEARD_BEFORE):
        HEARD_BEFORE.add(text)
        wrong(f"a mistake of the program that nobody was told about · {text}")
    print(f"PIECE {name}: {'fine' if len(BAD) == bad else 'WRONG'} in {time.time() - t:.0f} s", flush=True)


def back():
    for f in (act("restore", {"remove": True}, timeout=900) or {}).get("failed", []):
        wrong(f"restore: {f}")


def updating(folder):
    """Another version on top, with the window open and things changed: what was written down stays, and the old window does not mix the two."""
    for t in see("tweaks", "tweaks.listing()", quiet=True):
        if t["level"] == 1 and not t["on"] and (act("boost", {"ids": [t["id"]]}) or {}).get("done"):      # some are already like that in this machine
            break
    was = see("auto", "[(r['group'], r['key']) for r in auto.history()]")
    K.p.kill()
    K.p.wait()
    K.p = None
    url, key, window = opened()
    right("the window answers", "version" in asked(url, "hello", {}, key))
    install(newest(folder))
    try:
        said = asked(url, "hello", {}, key).get("error")
    except OSError:
        said = "closed"
    right(f"the window of before: {said}", said in ("err.updated", "closed"))
    window.kill()
    right("what was changed is still written down", was and see("auto", "[(r['group'], r['key']) for r in auto.history()]") == was)
    url, key, window = opened()
    right("the new window answers", "version" in asked(url, "hello", {}, key))
    window.kill()
    undo("boost")


def main(folder, *names):
    print(f"MORE · {sys.platform} · {TMP}", flush=True)
    install(newest(folder))
    if not names or "updating" in names:
        go("updating", updating, folder)
    at, python = inside()
    ears = quiet.place(python, os.path.join(at, "app"), HEARD, SUDO)
    print("listening from", ears, flush=True)
    for n, f in PIECES.items():
        if not names or n in names:
            go(n, f)
    go("back", back)
    if ears:
        sh([*SUDO, python, "-I", "-c", "import os, sys; os.remove(sys.argv[1])", ears])
    if not names or "people" in names:      # the last one: it takes Kernice away
        go("people", people, folder)
    print("\n===== " + ("ALL WELL" if not BAD else "WRONG"))
    for b in BAD:
        print("  !", b)
    return 1 if BAD else 0


if __name__ == "__main__":
    if not (os.environ.get("GITHUB_ACTIONS") or os.environ.get("KERNICE_REALLY")):
        sys.exit("This changes the whole system: only in a machine that is thrown away.")
    sys.exit(main(*(sys.argv[1:] or ["dist"])))
