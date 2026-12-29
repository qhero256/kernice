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
import time
from pathlib import Path

from core import HOME, LINUX, MAC, STATE, WIN, Refused, action, journal, load, many, needs_root, ok, ps, psj, read, run, save, tool, undoes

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
    if d.get("temp") and d["temp"] >= 60:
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
                row = {"said": True, "failing": bool(val(nvme, "SmartCriticalWarning", [])), "hours": int(val(nvme, "SmartPowerOnHours")), "temp": round(val(nvme, "SmartTemperature") - 273.15) if val(nvme, "SmartTemperature") else None}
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


def _windows_disks():
    out, system = [], os.environ.get("SystemDrive", "C:")[0].upper()
    for d in psj(WIN_DISKS, 90):
        parts = [{"id": v["L"], "at": v["L"] + ":\\", "label": v.get("Label") or "", "fs": str(v.get("Fs") or ""), "size": int(v.get("Size") or 0), "free": int(v.get("Free") or 0), "dirty": v.get("Health") not in ("Healthy", "", None)} for v in many(d.get("V"))]
        out.append(judge({"id": str(d["Id"]), "name": str(d["Name"] or "").strip(), "bus": d.get("Bus") or "", "size": int(d.get("Size") or 0), "ssd": d.get("Kind") == 4, "usb": d.get("Bus") == "USB", "system": any(p["id"] == system for p in parts), "parts": parts,
                          "said": d.get("Health") is not None, "failing": d.get("Health") == 2, "wear": d.get("Wear"), "temp": d.get("Heat") or None, "hours": d.get("Hours"), "media": d.get("Bad") if d.get("Kind") != 4 else None}))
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
    waiting = load(STATE / "disk-boot.json", [])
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
    cells, bad, slow, times = [0] * CELLS, [], 0, []
    began = told = time.monotonic()
    try:
        for n, b in enumerate(spots):
            took = r.read(b * MB)
            cell = b * CELLS // blocks
            if took is None:
                cells[cell] = 3
                for piece in range(256):      # the exact places, each one tried once: insisting is what finishes a disk off
                    if ctx.stop.is_set() or len(bad) >= 256:
                        break
                    if r.read(b * MB + piece * 4096, 4096) is None:
                        bad.append(b * MB + piece * 4096)
                if len({x // MB for x in bad}) >= 40:
                    ctx.say("dk.enough")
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
    return {"map": cells, "bad": len(bad), "where": bad[:64], "slow": slow, "files": owners(d, bad[:24]), "mbs": round(len(times) * MB / sum(times) / 1e6) if times else 0, "whole": whole and not ctx.stop.is_set(), "took": round(time.monotonic() - began), "read": len(times)}


def owners(d, spots):
    """Which files live on the damaged places: it tells what has to be recovered from a copy."""
    out = set()
    if not spots:
        return []
    if WIN:
        rows = psj("Get-Partition -DiskNumber $env:K_N | Where-Object DriveLetter | Select-Object DriveLetter,Offset,Size", 30, K_N=d["id"])
        for s in spots:
            for p in rows:
                if p["Offset"] <= s < p["Offset"] + p["Size"]:
                    cluster = (s - p["Offset"]) // 4096
                    out |= {m.strip() for m in re.findall(r"\s(\\[^\r\n]+)$", run(["fsutil", "volume", "querycluster", f"{p['DriveLetter']}:", str(cluster)], 60)[1], re.M)}
    elif LINUX and tool("debugfs"):
        for p in d["parts"]:
            start = _num(f"/sys/class/block/{p['id']}/start")
            if start is None or p["fs"] not in ("ext2", "ext3", "ext4"):
                continue
            mine = [(s - start * 512) // 4096 for s in spots if start * 512 <= s < start * 512 + p["size"]]
            if mine:
                got = run(["debugfs", "-R", "icheck " + " ".join(map(str, mine)), f"/dev/{p['id']}"], 300)[1]
                inodes = sorted(set(re.findall(r"^\d+\s+(\d+)$", got, re.M)))
                if inodes:
                    got = run(["debugfs", "-R", "ncheck " + " ".join(inodes), f"/dev/{p['id']}"], 600)[1]
                    out |= {(p["at"] or "").rstrip("/") + m for m in re.findall(r"^\d+\s+(/.+)$", got, re.M)}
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
    data = os.urandom(MB)      # with zeros, many disks cheat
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
        with contextlib.suppress(OSError):
            f.unlink()
    ctx.bar(1)
    iops = round(len(jumps) / max(1e-6, sum(jumps)))
    good = (300, 3000) if d["ssd"] else (60, 60)
    return {"write": round(wrote), "read": round(seq), "iops": iops, "verdict": "slow" if seq < good[0] / 2 or iops < good[1] / 2 else "fine", "usb": d["usb"]}


# -------------------------------------------------------------------------------------------------------------- the file system: repair
def _fits(d, args):
    if d["state"] == "bad" and not args.get("copied"):
        raise Refused("err.copyfirst")


@action("disk_check", "root")
def check(ctx, args):
    """Looks for errors with the disk in use. What it finds is written down; repairing is another order."""
    d, p = part(args.get("part"))
    _fits(d, args)
    ctx.say("dk.checking", name=p["label"] or p["at"] or p["id"])
    fs = p["fs"].lower()
    if WIN:
        text = ps("(Repair-Volume -DriveLetter $env:K_L -Scan -ErrorAction Stop).ToString()", 7200, K_L=p["id"])[1].strip()
        if text not in ("NoErrorsFound", "ErrorsFound", "ErrorsFixed", "ScanFailed", "SpotFixNeeded", "FullRepairNeeded"):
            raise Refused("err.failed", why=text[-160:])
        return {"clean": text in ("NoErrorsFound", "ErrorsFixed"), "said": text}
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
        return {"clean": not errors and "error" not in (state[1] if state else ""), "said": errors[0] if errors else (state[1] if state else "")}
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
            if old != now:
                journal().add("hi.check", "chkdsk", {"at": f"chkdsk {p['id']}", "old": old, "new": now}, "disk")
            _waits(p["id"])
            return {"boot": True}
        if code == 0:
            return {"boot": False, "fixed": True}
        raise Refused("err.failed", why=f"Chkdsk {code}")
    if MAC:
        if p["at"] == "/":
            code, text = run(["diskutil", "verifyVolume", "/"], 7200, line=ctx.line)
            return {"boot": False, "fixed": code == 0, "recovery": code != 0, "said": text[-300:]}
        code, text = run(["diskutil", "repairVolume", p["id"]], 7200, line=ctx.line)
        if code:
            raise Refused("err.failed", why=text[-160:])
        return {"boot": False, "fixed": True}
    if how == "boot":
        if not ok(["tune2fs", "-E", "force_fsck", f"/dev/{p['id']}"], 30):
            c = re.search(r"Mount count:\s+(\d+)", run(["dumpe2fs", "-h", f"/dev/{p['id']}"], 30)[1])      # an old e2fsprogs: «it is due»
            old = re.search(r"Maximum mount count:\s+(-?\d+)", run(["dumpe2fs", "-h", f"/dev/{p['id']}"], 30)[1])
            if not c or not old:
                raise Refused("err.failed", why="tune2fs")
            journal().add("hi.check", "cmd", {"at": f"fsck {p['id']}", "back": ["tune2fs", "-c", old[1], f"/dev/{p['id']}"]}, "disk")
            if not ok(["tune2fs", "-c", "1", "-C", "2", f"/dev/{p['id']}"], 30):
                raise Refused("err.failed", why="tune2fs")
        _waits(p["id"])
        return {"boot": True}
    if fs == "btrfs":
        code, text = run(["btrfs", "scrub", "start", "-B", p["at"]], 36000, line=ctx.line)      # it repairs from the good copy, if there is one
        return {"boot": False, "fixed": code == 0, "said": text[-300:]}
    if p["at"] or how != "live":
        raise Refused("err.nofs", name=p["fs"])
    tools = {"ext": ["e2fsck", "-fy", *(["-c"] if deep else [])], "vfat": ["fsck.fat", "-a"], "exfat": ["fsck.exfat", "-p"], "xfs": ["xfs_repair"], "f2fs": ["fsck.f2fs", "-f"]}
    cmd = tools["ext" if fs.startswith("ext") else fs]
    if not tool(cmd[0]):
        raise Refused("err.nofs", name=p["fs"])
    code, text = run([*cmd, f"/dev/{p['id']}"], 36000, line=ctx.line)
    if code not in (0, 1, 2):
        raise Refused("err.failed", why=text[-160:])
    return {"boot": False, "fixed": True}


BOOT = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager"


def _waits(pid):
    save(STATE / "disk-boot.json", sorted({*load(STATE / "disk-boot.json", []), pid}))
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


@undoes("chkdsk")
def _unchkdsk(d):
    """Only if it is still waiting: after a start Windows itself has taken it out of the list."""
    if win.get(BOOT, "BootExecute") == d["new"]:
        win.put(BOOT, "BootExecute", d["old"], win.winreg.REG_MULTI_SZ)


@action("disk_cancel", "root")
def cancel(_ctx, _args):
    done, failed = journal().undo("disk")
    for n in ("disk-boot.json", "disk-boot-at.json"):
        with contextlib.suppress(OSError):
            (STATE / n).unlink()
    return {"undone": len(done), "failed": failed}


def after_start():
    """What the repair of the last start said, once: None if nothing was waiting or the PC has not been restarted yet."""
    note = load(STATE / "disk-boot-at.json", {})
    if not note or note.get("boot") == boot_id():
        return None
    if WIN:
        rows = psj("Get-WinEvent -FilterHashtable @{LogName='Application';ProviderName='Microsoft-Windows-Wininit','Chkdsk';Id=1001,26226,26214,26212;StartTime=[DateTimeOffset]::FromUnixTimeSeconds([long]$env:K_T).LocalDateTime} -MaxEvents 3"
                   " | ForEach-Object { [pscustomobject]@{M=$_.Message} }", 40, K_T=str(int(note["t"])))
        said = "\n".join(r["M"] or "" for r in rows)
    elif LINUX:
        said = run(["journalctl", "-b", "--no-pager", "-o", "cat", "-t", "systemd-fsck", "-n", "40"], 20)[1] + "\n" + read("/run/initramfs/fsck.log")
    else:
        said = ""
    return {"parts": load(STATE / "disk-boot.json", []), "said": said.strip()[-3000:]}


@action("disk_seen", "root")
def _seen(_ctx, _args):
    return cancel(_ctx, _args)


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
        code, text = run(["defrag", f"{p['id']}:", "/L" if d["ssd"] else "/D", "/U"], 36000, line=ctx.line)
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
