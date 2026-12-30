# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The disks: what they are, how they are, how fast, and whether they have a damaged place.

The order is always the same: first look at the health, then read the surface (only reading), and only then repair the file system. A disk that is
dying is not repaired: working it hard is what finishes it off. There, the first and only advice is to copy what matters."""
from __future__ import annotations

import contextlib
import json
import mmap
import os
import plistlib
import random
import re
import secrets
import shutil
import stat
import struct
import sys
import time
from pathlib import Path

import core
from core import HOME, LINUX, MAC, STATE, WIN, Refused, action, journal, load, many, needs_root, ps, psj, raw, read, run, save, set_file, tool, undoes, unescaped

if WIN:
    import ctypes
    from ctypes import wintypes as w

    import win

MB = 1 << 20
CELLS = 240          # squares in the map of the surface


# -------------------------------------------------------------------------------------------------------------------- what there is
def judge(d):
    """The state of a disk from what it says of itself, with the reasons: never a colour without a why."""
    d = {"said": False, "failing": False, "sectors": 0, **d}
    why = []

    def put(level, key, **a):
        why.append({"level": level, "k": key, "a": a})
    if d.get("failing"):
        put(3, "dk.failing")
    if (d.get("sectors") or 0) > 0:
        put(3 if d["sectors"] >= 500 else 2, "dk.sectors", n=d["sectors"])
    if (d.get("pending") or 0) > 0:
        put(3, "dk.pending", n=d["pending"])
    if (d.get("media") or 0) > 0:
        put(2, "dk.media", n=d["media"])
    if d.get("wear") is not None and d["wear"] >= 80:
        put(3 if d["wear"] >= 100 else 2, "dk.wear", n=d["wear"])
    if d.get("temp") and d["temp"] >= (75 if d.get("bus") == "nvme" or d.get("ssd") else 60):      # an SSD works well at 65 °C, a disk that turns does not
        put(2, "dk.hot", n=d["temp"])
    if (d.get("hours") or 0) > 40000 and not d.get("ssd"):
        put(1, "dk.old", n=round(d["hours"] / 8760))
    level = max([x["level"] for x in why] or [0])
    d["why"] = why
    d["state"] = "bad" if level == 3 else "warn" if level == 2 else "ok" if d.get("said") else "unknown"
    return d


def _udisks():
    """What the disks say of themselves, through the service of the system that already asks them: no administrator needed."""
    out = {}
    text = run(["busctl", "--json=short", "call", "org.freedesktop.UDisks2", "/org/freedesktop/UDisks2", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"], 15)[1] if tool("busctl") else ""
    with contextlib.suppress(ValueError, KeyError, IndexError, TypeError):
        objects = json.loads(text)["data"][0]
        drives = {}
        for path, o in objects.items():
            drive, ata, nvme = (o.get("org.freedesktop.UDisks2." + n) for n in ("Drive", "Drive.Ata", "NVMe.Controller"))
            if not drive:
                continue
            val = lambda t, k, bad=0: (t or {}).get(k, {}).get("data", bad)     # noqa: E731
            row = {"said": False}
            if ata and val(ata, "SmartUpdated"):
                row = {"said": True, "failing": bool(val(ata, "SmartFailing")), "sectors": max(0, int(val(ata, "SmartNumBadSectors"))), "hours": int(val(ata, "SmartPowerOnSeconds")) // 3600, "temp": round(val(ata, "SmartTemperature") - 273.15) if val(ata, "SmartTemperature") else None}
            elif nvme and val(nvme, "SmartUpdated"):
                row = {"said": True, "failing": bool({*val(nvme, "SmartCriticalWarning", [])} - {"temperature"}), "hours": int(val(nvme, "SmartPowerOnHours")), "temp": round(val(nvme, "SmartTemperature") - 273.15) if val(nvme, "SmartTemperature") else None}
            drives[path] = row
        for o in objects.values():
            b = o.get("org.freedesktop.UDisks2.Block")
            if b and "org.freedesktop.UDisks2.PartitionTable" in o or b and "org.freedesktop.UDisks2.Partition" not in o:
                name = bytes(b["Device"]["data"]).rstrip(b"\0").decode("utf-8", "replace") if isinstance(b["Device"]["data"], list) else str(b["Device"]["data"]).rstrip("\0")
                if b["Drive"]["data"] in drives:
                    out[os.path.basename(name)] = drives[b["Drive"]["data"]]
    return out


def _linux_disks():
    try:
        tree = json.loads(run(["lsblk", "-J", "-b", "-o", "NAME,KNAME,MODEL,SIZE,ROTA,TRAN,TYPE,FSTYPE,MOUNTPOINT,LABEL,RM,RO"], 20)[1])["blockdevices"]
    except (ValueError, KeyError):
        return []
    said, out = _udisks(), []
    for d in tree:
        if d["type"] != "disk" or re.match(r"(zram|loop|ram|fd)", d["name"]) or not int(d["size"] or 0):
            continue
        parts = []

        def walk(x, disk=d["name"], parts=parts):
            if x.get("fstype") and all(x["kname"] != p["id"] for p in parts) and x["fstype"] not in ("crypto_LUKS", "LVM2_member", "swap", "linux_raid_member"):
                at = x.get("mountpoint") or ""
                row = {"id": x["kname"], "at": at, "label": x.get("label") or "", "fs": x["fstype"], "size": int(x["size"] or 0), "free": None}
                if at:
                    with contextlib.suppress(OSError):
                        row["free"] = shutil.disk_usage(at).free
                parts.append(row)
            for c in x.get("children", []):
                walk(c)
        walk(d)
        ssd = str(d["rota"]).lower() in ("0", "false")
        out.append(judge({"id": d["name"], "name": (d.get("model") or d["name"]).strip().replace("_", " "), "bus": d.get("tran") or "", "size": int(d["size"]), "ssd": ssd, "usb": str(d["rm"]).lower() in ("1", "true") or d.get("tran") == "usb",
                          "system": any(p["at"] == "/" for p in parts), "parts": parts, **said.get(d["name"], {})}))
    return out


WIN_DISKS = """$parts=Get-Partition; Get-PhysicalDisk | ForEach-Object { $d=$_; $r=$d | Get-StorageReliabilityCounter
$v=@($parts | Where-Object { "$($_.DiskNumber)" -eq $d.DeviceId -and $_.DriveLetter } | ForEach-Object { $x=Get-Volume -Partition $_; [pscustomobject]@{L="$($_.DriveLetter)";Label=$x.FileSystemLabel;Fs=$x.FileSystemType;Size=$x.Size;Free=$x.SizeRemaining;Health="$($x.HealthStatus)"} })
[pscustomobject]@{Id=$d.DeviceId;Name=$d.FriendlyName;Size=$d.Size;Kind=$d.CimInstanceProperties['MediaType'].Value;Bus="$($d.BusType)";Health=$d.CimInstanceProperties['HealthStatus'].Value;Wear=$r.Wear;Heat=$r.Temperature;Hours=$r.PowerOnHours;Bad=$r.ReadErrorsUncorrected;V=$v} }"""


def nvme(page):
    """What an NVMe disk says of itself in its page of health: the first byte is what worries it, and the heat (2) is not that it is dying."""
    if len(page) < 512:
        return {}
    heat = int.from_bytes(page[1:3], "little") - 273
    return {"failing": bool(page[0] & 0x3D), "Wear": page[5], "Heat": heat if 0 < heat < 150 else None, "Hours": int.from_bytes(page[128:136], "little")}


def told(rows):
    """Windows goes on calling an NVMe disk healthy while the disk warns that it is dying: each one is asked directly."""
    out = []
    for d in rows:
        said = {}
        for prop in (50, 49) if d.get("Bus") in ("NVMe", "RAID") else ():       # its own page of health (2) by the property of the disk, or by the one of its controller
            with contextlib.suppress(OSError, ValueError, TypeError), win.device(rf"\\.\PhysicalDrive{int(d['Id'])}") as ask:
                said = said or nvme(ask(0x2D1400, struct.pack("<12I", prop, 0, 3, 2, 2, 0, 40, 512, 0, 0, 0, 0) + bytes(512), 560)[48:])
        out.append({**d, **{k: v for k, v in said.items() if v is not None}, "Health": 2 if said.get("failing") else d.get("Health")})
    return out


def _windows_disks():
    out, system = [], os.environ.get("SystemDrive", "C:")[0].upper()
    for d in told(psj(WIN_DISKS, 90)):
        parts = [{"id": v["L"], "at": v["L"] + ":\\", "label": v.get("Label") or "", "fs": str(v.get("Fs") or ""), "size": int(v.get("Size") or 0), "free": int(v.get("Free") or 0), "dirty": v.get("Health") not in ("Healthy", "", None)} for v in many(d.get("V"))]
        out.append(judge({"id": str(d["Id"]), "name": str(d["Name"] or "").strip(), "bus": d.get("Bus") or "", "size": int(d.get("Size") or 0), "ssd": d.get("Kind") == 4, "sure": d.get("Kind") in (3, 4), "usb": d.get("Bus") == "USB", "system": any(p["id"] == system for p in parts), "parts": parts,
                          "said": d.get("Health") in (0, 1, 2), "failing": d.get("Health") in (1, 2), "wear": d.get("Wear"), "temp": d.get("Heat") or None, "hours": d.get("Hours"), "media": d.get("Bad") if d.get("Kind") != 4 else None}))
    return out


def _plist(cmd, timeout=30):
    try:
        return plistlib.loads(run(cmd, timeout)[1].encode())
    except Exception:     # nothing useful came
        return {}


def _mac_disks():
    out, all_ = [], _plist(["diskutil", "list", "-plist", "physical"])
    boot = _plist(["diskutil", "info", "-plist", "/"])
    for d in all_.get("AllDisksAndPartitions", []):
        i = _plist(["diskutil", "info", "-plist", d["DeviceIdentifier"]])
        mine = boot.get("ParentWholeDisk") == d["DeviceIdentifier"] or any(d["DeviceIdentifier"] in str(s.get("APFSPhysicalStore")) for s in boot.get("APFSPhysicalStores", []))
        parts = [{"id": p["DeviceIdentifier"], "at": p.get("MountPoint", ""), "label": p.get("VolumeName", ""), "fs": p.get("Content", ""), "size": p.get("Size", 0), "free": None} for p in d.get("Partitions", []) if p.get("VolumeName")]
        if mine:
            parts.insert(0, {"id": boot.get("DeviceIdentifier", "/"), "at": "/", "label": boot.get("VolumeName", ""), "fs": "APFS", "size": boot.get("TotalSize", 0), "free": boot.get("APFSContainerFree") or boot.get("FreeSpace")})
        said = i.get("SMARTStatus", "")
        out.append(judge({"id": d["DeviceIdentifier"], "name": i.get("MediaName", ""), "bus": i.get("BusProtocol", ""), "size": d.get("Size", 0), "ssd": bool(i.get("SolidState")), "usb": not i.get("Internal", True), "system": mine, "parts": parts,
                          "said": said in ("Verified", "Failing"), "failing": said == "Failing"}))
    return out


def listing():
    rows = _windows_disks() if WIN else _mac_disks() if MAC else _linux_disks()
    waiting = pending()
    for d in rows:
        for p in d["parts"]:
            p["how"] = method(d, p)
            p["waits"] = p["id"] in waiting
    return sorted(rows, key=lambda d: (not d["system"], d["usb"], d["name"]))


def method(_d, p):
    """How this file system can be repaired: now, at the next start, or not from here."""
    fs = p["fs"].lower()
    if WIN:
        return "boot" if fs in ("ntfs", "fat32", "exfat", "fat", "refs") else ""
    if MAC:
        return "live"
    if fs in ("ext2", "ext3", "ext4"):
        return "boot" if p["at"] else "live"
    if fs == "btrfs":
        return "live" if p["at"] else ""
    if fs in ("vfat", "exfat", "xfs", "f2fs"):
        return "" if p["at"] else "live"
    return "windows" if fs in ("ntfs", "ntfs3") else ""      # what Linux has for NTFS is not enough to call it a repair


def find(did):
    d = next((d for d in listing() if d["id"] == str(did)), None)
    if not d:
        raise Refused("err.nodisk")
    return d


def part(pid):
    for d in listing():
        for p in d["parts"]:
            if p["id"] == str(pid):
                return d, p
    raise Refused("err.nodisk")


# ------------------------------------------------------------------------------------------------------------------ reading for real
class Raw:
    """Reads a disk or a file without the memory of the system in between: what is measured is the disk, not the RAM."""

    def __init__(self, path, size=0):
        self.path, self.buf = path, mmap.mmap(-1, MB)
        if WIN:
            k = win.k32
            k.CreateFileW.restype, k.CreateFileW.argtypes = w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
            k.ReadFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
            k.SetFilePointerEx.argtypes = [w.HANDLE, ctypes.c_longlong, ctypes.c_void_p, w.DWORD]
            self.h = k.CreateFileW(path, 0x80000000, 7, None, 3, 0x20000000, None)     # only reading, everybody may keep using it, no cache
            if self.h in (None, w.HANDLE(-1).value):
                raise OSError(ctypes.get_last_error(), path)
            self.at = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
        else:
            self.h = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECT", 0))
            if MAC:
                import fcntl
                fcntl.fcntl(self.h, 48, 1)      # F_NOCACHE
        self.size = size or self._size()

    def _size(self):
        if WIN:
            n = ctypes.c_longlong()
            if win.k32.DeviceIoControl(w.HANDLE(self.h), 0x7405C, None, 0, ctypes.byref(n), 8, ctypes.byref(w.DWORD()), None):    # IOCTL_DISK_GET_LENGTH_INFO
                return n.value
            win.k32.GetFileSizeEx(w.HANDLE(self.h), ctypes.byref(n))
            return n.value
        if MAC and stat.S_ISCHR(os.fstat(self.h).st_mode):       # a Mac does not give the size of a disk at its end: it is asked for
            import fcntl
            one, many = bytearray(4), bytearray(8)
            fcntl.ioctl(self.h, 0x40046418, one)         # DKIOCGETBLOCKSIZE
            fcntl.ioctl(self.h, 0x40086419, many)        # DKIOCGETBLOCKCOUNT
            return int.from_bytes(one, sys.byteorder) * int.from_bytes(many, sys.byteorder)
        return os.lseek(self.h, 0, os.SEEK_END)

    def read(self, pos, size=MB):
        """Seconds it took, or None if the disk could not."""
        t = time.perf_counter()
        if WIN:
            got = w.DWORD()
            good = win.k32.SetFilePointerEx(self.h, pos, None, 0) and win.k32.ReadFile(self.h, self.at, size, ctypes.byref(got), None)
            return time.perf_counter() - t if good else None
        try:
            os.preadv(self.h, [memoryview(self.buf)[:size]], pos)
        except (OSError, AttributeError) as e:
            if isinstance(e, OSError):
                return None
            os.lseek(self.h, pos, os.SEEK_SET)      # a Mac with an old Python
            try:
                os.readv(self.h, [memoryview(self.buf)[:size]])
            except OSError:
                return None
        return time.perf_counter() - t

    def close(self):
        if WIN:
            win.k32.CloseHandle(self.h)
        else:
            os.close(self.h)


def device(d):
    return rf"\\.\PhysicalDrive{int(d['id'])}" if WIN else f"/dev/r{d['id']}" if MAC else f"/dev/{d['id']}"


@action("disk_scan", "root")
def scan(ctx, args):
    """Reads the disk from end to end (or 1500 places of it) and draws where it is slow or cannot be read. It writes nothing."""
    d = find(args.get("id"))
    whole = bool(args.get("whole"))
    if whole and d["state"] == "bad" and not args.get("copied"):
        raise Refused("err.copyfirst")
    ctx.say("dk.reading", name=d["name"])
    try:
        r = Raw(device(d))
    except OSError as e:
        raise Refused("err.failed", why=str(e)) from e
    blocks = r.size // MB
    if not blocks:
        raise Refused("err.nodisk")
    spots = range(blocks) if whole else sorted({blocks * n // 1500 for n in range(1500)})
    cells, bad, lost, slow, times = [0] * CELLS, [], 0, 0, []      # lost: places of 1 MB that could not be read
    began = told = time.monotonic()
    try:
        for n, b in enumerate(spots):
            took = r.read(b * MB)
            cell = b * CELLS // blocks
            if took is None:
                cells[cell] = 3
                lost += 1
                for piece in range(256):      # the exact places, each one tried once: insisting is what finishes a disk off
                    if ctx.stop.is_set() or len(bad) >= 256:
                        break
                    if r.read(b * MB + piece * 4096, 4096) is None:
                        bad.append(b * MB + piece * 4096)
                if lost >= 40:
                    ctx.say("dk.enough")
                    whole = False
                    break
            else:
                times.append(took)
                if took > (0.15 if d["ssd"] else 0.6):
                    slow += 1
                    cells[cell] = max(cells[cell], 2)
                else:
                    cells[cell] = max(cells[cell], 1)
            now = time.monotonic()
            if now - told > 0.7:
                told = now
                ctx.bar((n + 1) / len(spots))
                ctx.sink({"map": cells})
            if ctx.stop.is_set():
                break
    finally:
        r.close()
    times.sort()
    return {"map": cells, "bad": max(len(bad), lost), "where": bad[:64], "slow": slow, "files": owners(d, bad[:24]), "mbs": round(len(times) * MB / sum(times) / 1e6) if times else 0, "whole": whole and not ctx.stop.is_set(), "took": round(time.monotonic() - began), "read": len(times)}


def owners(d, spots):
    """Which files live on the damaged places: it tells what has to be recovered from a copy."""
    out = set()
    if not spots:
        return []
    if WIN:
        rows = psj("Get-Partition -DiskNumber $env:K_N | Where-Object DriveLetter | Select-Object DriveLetter,Offset,Size,@{n='Unit';e={($_ | Get-Volume).AllocationUnitSize}}", 40, K_N=d["id"])
        for s in spots:
            for p in rows:
                if p["Offset"] <= s < p["Offset"] + p["Size"]:
                    cluster = (s - p["Offset"]) // (p.get("Unit") or 4096)
                    out |= {m.strip() for m in re.findall(r"\s(\\[^\r\n]+)$", run(["fsutil", "volume", "querycluster", f"{p['DriveLetter']}:", str(cluster)], 60)[1], re.M)}
    elif LINUX and tool("debugfs"):
        for p in d["parts"]:
            start = _num(f"/sys/class/block/{p['id']}/start")
            if start is None or p["fs"] not in ("ext2", "ext3", "ext4"):
                continue
            unit = re.search(r"^Block size:\s+(\d+)", run(["dumpe2fs", "-h", f"/dev/{p['id']}"], 60)[1], re.M)
            mine = [(s - start * 512) // int(unit[1] if unit else 4096) for s in spots if start * 512 <= s < start * 512 + p["size"]]
            if mine:
                got = run(["debugfs", "-R", "icheck " + " ".join(map(str, mine)), f"/dev/{p['id']}"], 300)[1]
                inodes = sorted(set(re.findall(r"^\d+\s+(\d+)$", got, re.M)))
                if inodes:
                    got = run(["debugfs", "-R", "ncheck " + " ".join(inodes), f"/dev/{p['id']}"], 600)[1]
                    out |= {(p["at"] or "").rstrip("/") + "/" + m for m in re.findall(r"^\d+\s+/+(.+)$", got, re.M)}
    return sorted(out)[:40]


def _num(path):
    t = read(path)
    return int(t) if t.isdigit() else None


# --------------------------------------------------------------------------------------------------------------------------- speed
def _writable(p):
    """Where a file of ours fits in this partition: its root, or the folder of the user if it lives there."""
    if not p["at"]:
        return None
    with contextlib.suppress(OSError):
        if not WIN and os.stat(HOME).st_dev == os.stat(p["at"]).st_dev or HOME.drive and HOME.drive.upper() == p["at"][:2].upper():
            return HOME
    return Path(p["at"]) if os.access(p["at"], os.W_OK) else None


@action("disk_speed", "user")
def speed(ctx, args):
    """How fast it writes, reads and jumps, with a file of its own that is deleted at the end."""
    d, p = part(args.get("part"))
    if d["state"] == "bad":
        raise Refused("err.copyfirst")
    folder = _writable(p)
    if folder is None:
        raise Refused("err.nowrite")
    free = shutil.disk_usage(folder).free
    size = 256 * MB if free > 4 << 30 else 64 * MB
    if free < 512 * MB:
        raise Refused("err.space", need=512 * MB, free=free)
    f = folder / f".kernice-{secrets.token_hex(4)}.tmp"
    data, over = os.urandom(MB), core.litter(f)      # with zeros, many disks cheat
    try:
        ctx.say("dk.writing")
        t = time.perf_counter()
        with open(f, "wb", buffering=0) as h:
            for n in range(size // MB):
                h.write(data)
                if ctx.stop.is_set():
                    return {}
                ctx.bar(0.4 * n * MB / size)
            os.fsync(h.fileno())
        wrote = size / (time.perf_counter() - t) / 1e6
        ctx.say("dk.readback")
        r = Raw(str(f), size)
        try:
            took = [r.read(n * MB) for n in range(size // MB)]
            ctx.bar(0.7)
            if None in took:
                raise Refused("err.unreadable")
            seq = size / sum(took) / 1e6
            jumps, end = [], time.perf_counter() + 2.5
            while time.perf_counter() < end and not ctx.stop.is_set():
                jumps.append(r.read(random.randrange(size // 4096) * 4096, 4096) or 0)
        finally:
            r.close()
    except OSError as e:
        raise Refused("err.failed", why=str(e)) from e
    finally:
        over()
    ctx.bar(1)
    iops = round(len(jumps) / max(1e-6, sum(jumps)))
    good = (300, 3000) if d["ssd"] else (60, 60)
    return {"write": round(wrote), "read": round(seq), "iops": iops, "verdict": "slow" if seq < good[0] / 2 or iops < good[1] / 2 else "fine", "usb": d["usb"]}


# -------------------------------------------------------------------------------------------------------------- the file system: repair
def _fits(d, args):
    if d["state"] == "bad" and not args.get("copied"):
        raise Refused("err.copyfirst")


FINE = ("NoErrorsFound", "ErrorsFixed")


def glance(letter):
    """What Windows says of a disk, looking at it in use."""
    code, text = ps("(Repair-Volume -DriveLetter $env:K_L -Scan -ErrorAction Stop).ToString(); if(!$?){exit 1}", 7200, K_L=letter)
    text = text.strip()
    if code or text not in (*FINE, "ErrorsFound", "SpotFixNeeded", "FullRepairNeeded"):
        raise Refused("err.failed", why=text[-160:])
    return text


@action("disk_check", "root")
def check(ctx, args):
    """Looks for errors with the disk in use. What it finds is written down; repairing is another order."""
    d, p = part(args.get("part"))
    _fits(d, args)
    ctx.say("dk.checking", name=p["label"] or p["at"] or p["id"])
    fs = p["fs"].lower()
    if WIN:
        text = glance(p["id"])
        return {"clean": text in FINE, "said": text}
    if MAC:
        code, text = run(["diskutil", "verifyVolume", p["at"] or p["id"]], 7200, line=ctx.line)
        return {"clean": code == 0, "said": text[-300:]}
    if fs == "btrfs" and p["at"]:
        code, text = run(["btrfs", "scrub", "start", "-B", p["at"]], 36000, line=ctx.line)
        return {"clean": code == 0 and not re.search(r"(uncorrectable|unverified)\D+[1-9]", text), "said": text[-300:]}
    if p["at"]:      # looking inside while it changes gives false alarms: what the system itself saw is what counts
        text = run(["dumpe2fs", "-h", f"/dev/{p['id']}"], 60)[1] if fs.startswith("ext") else ""
        errors = re.search(r"FS Error count:\s+([1-9]\d*)", text)
        state = re.search(r"Filesystem state:\s+(.+)", text)
        if not state:      # nobody has looked: that is not «all in order»
            raise Refused("err.nofs" if fs.startswith("ext") else "err.inuse", name=p["fs"] if fs.startswith("ext") else p["label"] or p["at"])
        return {"clean": not errors and "error" not in state[1], "said": errors[0] if errors else state[1]}
    tools = {"ext2": ["e2fsck", "-fn"], "ext3": ["e2fsck", "-fn"], "ext4": ["e2fsck", "-fn"], "vfat": ["fsck.fat", "-n"], "exfat": ["fsck.exfat", "-n"], "xfs": ["xfs_repair", "-n"], "f2fs": ["fsck.f2fs", "--dry-run"]}
    if fs not in tools or not tool(tools[fs][0]):
        raise Refused("err.nofs", name=p["fs"])
    code, text = run([*tools[fs], f"/dev/{p['id']}"], 7200, line=ctx.line)
    return {"clean": code == 0, "said": text[-300:]}


@action("disk_repair", "root")
def repair(ctx, args):
    """Repairs it now if nothing is using it, or leaves it ready for the next start, before anything opens it."""
    d, p = part(args.get("part"))
    _fits(d, args)
    deep = bool(args.get("deep"))      # also reads all of it, to put aside what is damaged: hours
    name = p["label"] or p["at"] or p["id"]
    ctx.say("dk.mending", name=name)
    how, fs = method(d, p), p["fs"].lower()
    if WIN:
        old = win.get(BOOT, "BootExecute")
        got = psj("Get-CimInstance Win32_Volume -Filter \"DriveLetter='$($env:K_L):'\" | Invoke-CimMethod -MethodName Chkdsk -Arguments @{FixErrors=$true;VigorousIndexCheck=$true;SkipFolderCycle=$false;ForceDismount=$false;RecoverBadSectors=($env:K_DEEP -eq '1');OkToRunAtBootUp=$true}"
                  " | Select-Object ReturnValue", 36000, K_L=p["id"], K_DEEP="1" if deep else "0")
        code = got[0].get("ReturnValue") if got else None
        if code == 1:
            now = win.get(BOOT, "BootExecute")
            _asked(p["id"], old or [], now or [])
            _waits(p["id"])
            return {"boot": True}
        if code == 0:
            return {"boot": False, "fixed": True}
        raise Refused("err.failed", why=f"Chkdsk {code}")
    if MAC:
        if p["at"] == "/":
            code, text = run(["diskutil", "verifyVolume", "/"], 7200, line=ctx.line)
            if code:
                raise Refused("err.macdisk")      # the disk it has started from can only be repaired from outside
            return {"boot": False, "fixed": False, "said": text[-300:]}
        code, text = run(["diskutil", "repairVolume", p["id"]], 7200, line=ctx.line)
        if code:
            raise Refused("err.failed", why=text[-160:])
        return {"boot": False, "fixed": True}
    if how == "boot":
        # «It is due»: the mark of a disk with faults is lost when it is let go of in order, and it cannot be taken back; this lasts, can be taken back,
        # and the count starts again after the check, so the start after that one is a normal one
        text = run(["dumpe2fs", "-h", f"/dev/{p['id']}"], 30)[1]
        c, old = re.search(r"^Mount count:\s+(\d+)", text, re.M), re.search(r"^Maximum mount count:\s+(-?\d+)", text, re.M)
        if not c or not old:
            raise Refused("err.failed", why="dumpe2fs")
        top = int(old[1]) if int(old[1]) > 0 else 30
        rid = journal().add("hi.check", "cmd", {"at": f"fsck {p['id']}", "back": ["tune2fs", "-c", old[1], "-C", c[1], lasting(p["id"])]}, "disk")
        code, text = run(["tune2fs", "-c", str(top), "-C", str(top * 2), f"/dev/{p['id']}"], 30)      # twice: with less than that, a laptop on battery leaves it for another day
        if code:
            journal().undo(ids=[rid] if rid else [])
            raise Refused("err.failed", why=text[-160:])
        now = raw("/etc/fstab") if os.path.isfile("/etc/fstab") else ""
        if now:
            set_file("hi.check", "/etc/fstab", looked_at(now, p["at"]), "disk")
        _waits(p["id"])
        return {"boot": True}
    if fs == "btrfs":
        code, text = run(["btrfs", "scrub", "start", "-B", p["at"]], 36000, line=ctx.line)      # it repairs from the good copy, if there is one
        if code or re.search(r"(uncorrectable|unverified)\D+[1-9]", text):
            raise Refused("err.failed", why=text.strip()[-160:])
        return {"boot": False, "fixed": True, "said": text[-300:]}
    if p["at"] or how != "live":
        raise Refused("err.nofs", name=p["fs"])
    tools = {"ext": ["e2fsck", "-fy", *(["-c"] if deep else [])], "vfat": ["fsck.fat", "-a"], "exfat": ["fsck.exfat", "-p"], "xfs": ["xfs_repair"], "f2fs": ["fsck.f2fs", "-f"]}
    cmd = tools["ext" if fs.startswith("ext") else fs]
    if not tool(cmd[0]):
        raise Refused("err.nofs", name=p["fs"])
    code, text = run([*cmd, f"/dev/{p['id']}"], 36000, line=ctx.line)
    if fs == "xfs" and code == 2:
        raise Refused("err.halfway")
    if code not in {"vfat": (0, 1), "xfs": (0,), "f2fs": (0,)}.get(fs, (0, 1, 2)):
        raise Refused("err.failed", why=text[-160:])
    return {"boot": False, "fixed": True}


def lasting(pid):
    """The name of a part that is still its own when another disk is plugged in and the letters change."""
    for f in Path("/dev/disk/by-uuid").glob("*"):
        if os.path.realpath(f) == f"/dev/{pid}":
            return str(f)
    return f"/dev/{pid}"


BOOT = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager"


def looked_at(text, at):
    """The list of disks with that one to be checked at the start: with a 0 at the end of its line, the system never looks at it."""
    lines = text.split("\n")
    for n, line in enumerate(lines):
        f = line.split()
        if len(f) < 4 or f[0].startswith("#") or unescaped(f[1]) != at or any(x.startswith("#") for x in f[4:6]):
            continue
        turn = "1" if at == "/" else "2"
        if len(f) < 6:
            lines[n] = line.rstrip() + (" 0" if len(f) == 4 else "") + f" {turn}"
        else:
            lines[n] = re.sub(r"^(\s*(?:\S+\s+){5})0(?=\s|$)", rf"\g<1>{turn}", line)
    return "\n".join(lines)


def pending():
    """The parts that are waiting for the next start to be checked."""
    return load(STATE / "disk-boot.json", []) if (STATE / "disk-boot.json").exists() and settled() else []


def _waits(pid):
    save(STATE / "disk-boot.json", sorted({*pending(), pid}))
    save(STATE / "disk-boot-at.json", {"t": time.time(), "boot": boot_id()})


def boot_id():
    """Which start of the PC this is."""
    if LINUX:
        return read("/proc/sys/kernel/random/boot_id")
    if WIN:
        n = win.get(r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management\PrefetchParameters", "BootId")
        if n is not None:
            return str(n)
        ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        return str(round((time.time() - ctypes.windll.kernel32.GetTickCount64() / 1000) / 120))
    return run(["sysctl", "-n", "kern.bootsessionuuid"], 5)[1].strip()


def _asked(pid, old, new):
    """Writes down what Windows has put in its list of the start. Asked twice, the second time only adds to the same note."""
    if old == new:
        return
    at = f"chkdsk {pid}"
    row = next((r for r in journal().rows() if r["kind"] == "chkdsk" and r["data"]["at"] == at), None)
    mine = row["data"]["add"] if row else []
    data = {"at": at, "add": mine + [x for x in new if x not in old and x not in mine], "gone": (row["data"]["gone"] if row else []) + [x for x in old if x not in new and x not in mine]}
    if row:
        journal().change(row["id"], data)
    else:
        journal().add("hi.check", "chkdsk", data, "disk")


@undoes("chkdsk")
def _unchkdsk(d):
    """Only if it is still waiting: after a start Windows itself has taken it out of the list."""
    now = win.get(BOOT, "BootExecute") or []
    if any(x in now for x in d["add"]):
        left = [x for x in now if x not in d["add"]]
        win.put(BOOT, "BootExecute", [x for x in d["gone"] if x not in left] + left, win.winreg.REG_MULTI_SZ)


@action("disk_cancel", "root")
def cancel(_ctx, _args):
    done, failed = journal().undo("disk")
    for n in ("disk-boot.json", "disk-boot-at.json", "disk-said.json"):
        with contextlib.suppress(OSError):
            (STATE / n).unlink()
    return {"undone": len(done), "failed": failed}


def _well(letter):
    """Is this disk well? The «health» that Windows shows says yes even with a broken one, so the disk itself is looked at."""
    try:
        return glance(letter) in FINE
    except Refused:         # it is not NTFS
        return run(["chkdsk", f"{letter}:"], 7200)[0] == 0      # without orders to repair, it only looks: 0, nothing; 3, there are errors


def after_start(look=False):
    """What came of the check of the last start, disk by disk: None if there was none or if the PC has not been restarted yet. «done» is that the system took it and
    nobody has seen how the disk is; only an administrator can («look»), and then it is «well» or «ill». «undone» is that it was not even done."""
    if settled():
        return load(STATE / "disk-said.json", {}) or None
    note, parts = load(STATE / "disk-boot-at.json", {}), load(STATE / "disk-boot.json", [])
    if WIN:         # Windows 10 and 11 do it and leave no report of it: what tells is that they have crossed it off their list, and the disk itself
        left = "\n".join(win.get(BOOT, "BootExecute") or [])
        how = {p: "undone" if re.search(rf"/p\b.*\\{re.escape(p)}:", left, re.I) else "done" if not look else "well" if _well(p) else "ill" for p in parts}
    else:
        said = run(["journalctl", "-b", "--no-pager", "-o", "cat", "-t", "systemd-fsck", "-n", "40"], 20)[1] + "\n" + read("/run/initramfs/fsck.log")
        units = run(["systemctl", "show", "systemd-fsck-root.service", "systemd-fsck@*.service", "-p", "Result"], 20)[1]
        ill = re.search(r"UNEXPECTED INCONSISTENCY|RUN fsck MANUALLY|fsck failed|exit (?:code|status) (?:[4-9]|\d\d)", said, re.I) or re.search(r"Result=(?!success)\w", units)
        how = dict.fromkeys(parts, "ill" if ill else "done" if not look else "well" if said.strip() else "undone")
    return {"t": note["t"], "how": how}


def settled():
    """Nothing is left from the check of another start."""
    return load(STATE / "disk-boot-at.json", {}).get("boot", boot_id()) == boot_id()


def settle(ctx=None):
    """Once the check is done, the disk goes back to being looked at only when its system says so. How each one is, is kept."""
    if not settled():
        if ctx:
            ctx.say("dk.checking", name=", ".join(load(STATE / "disk-boot.json", [])))
        out = after_start(look=True)
        cancel(None, {})
        save(STATE / "disk-said.json", out)


@action("disk_tidy", "root")
def tidy(ctx, args):
    """Puts the disk in order. One that turns: the pieces of each file, together. One without moving parts: it is only told what is free, because
    moving files there wears it out and wins nothing. One that is failing is not touched: moving everything would finish it off."""
    d, p = part(args.get("part"))
    if d["failing"] or d["sectors"] or d["state"] == "bad":
        raise Refused("err.nomoving")
    name, fs = p["label"] or p["at"] or p["id"], p["fs"].lower()
    ctx.say("dk.tidying" if not d["ssd"] else "dk.trimming", name=name)
    if WIN:
        code, text = run(["defrag", f"{p['id']}:", "/O" if not d.get("sure") else "/L" if d["ssd"] else "/D", "/U"], 36000, line=ctx.line)
        if code:
            raise Refused("err.failed", why=text[-160:])
        return {"ssd": bool(d["ssd"])}
    if MAC or not p["at"]:      # macOS keeps it in order by itself
        raise Refused("dk.itself" if MAC else "err.nofs", name=p["fs"])
    if d["ssd"]:
        code, text = run(["fstrim", "-v", p["at"]], 3600)
        if code:
            raise Refused("dk.itself" if re.search(r"not supported|not permitted", text) else "err.failed", why=text[-160:])
        told = re.search(r"\((\d+) bytes\)", text)
        return {"ssd": True, "size": int(told[1]) if told else 0}
    if fs == "ext4" and tool("e4defrag"):
        score = re.search(r"Fragmentation score\s+(\d+)", run(["e4defrag", "-c", p["at"]], 7200)[1])
        if score and int(score[1]) <= 30:       # the tool itself says that up to here it is not worth it
            return {"ssd": False, "fine": True, "score": int(score[1])}
        run(["e4defrag", p["at"]], 36000, line=ctx.line)
        return {"ssd": False, "score": int(score[1]) if score else None}
    if fs == "xfs" and tool("xfs_fsr"):
        code, text = run(["xfs_fsr", "-t", "3600", p["at"]], 4000, line=ctx.line)
        if code:
            raise Refused("err.failed", why=text[-160:])
        return {"ssd": False}
    raise Refused("dk.itself" if fs in ("ext2", "ext3", "ext4", "btrfs", "f2fs", "xfs") else "err.nofs", name=p["fs"])


needs_root("disk_scan", lambda _a: True)
