# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Is this SSD what it says it is, or a box with a memory card inside?

Three proofs, from the cheapest to the surest: what the disk says of itself (its maker's number has to be the one of its brand), how it behaves
(a memory card gives itself away with small pieces in any order) and how much really fits in it (written and read back in the free space).
Everything is done in files of our own, deleted at the end. But in a disk that lies, what is written further on can go on top of what the person
has: that is why, before writing along the free space, it is looked for by only reading (`twice`)."""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import json
import math
import os
import random
import re
import secrets
import shutil
import time
from pathlib import Path

import core
import disks
from core import LINUX, MAC, WIN, Refused, action, checks, psj, read, run

if WIN:
    from ctypes import wintypes as w

    import win

MB = 1 << 20
#         brand            how it is named                       IEEE number of the maker (SATA)    PCI number (NVMe)       USB number
BRANDS = {"Samsung":       (r"samsung|^mz[a-z\d-]{5}",          {"002538", "0024e9", "0000f0"},    {"144d"},                {"04e8"}),
          "Crucial":       (r"crucial|^ct\d+[a-z]|micron",      {"00a075"},                        {"c0a9", "1344"},        {"0634"}),
          "WD / SanDisk":  (r"^wdc?(?![a-z])|^wds\d|western|sandisk", {"0014ee", "001b44", "001e82", "000cca", "0090a9"}, {"15b7", "1b96", "1c58", "101c"}, {"1058", "0781"}),
          "Kingston":      (r"kingston",                        {"0026b7"},                        {"2646"},                {"0951", "13fe"}),
          "Intel":         (r"^intel",                          {"5cd2e4", "001517"},              {"8086", "025e"},        set()),
          "Seagate":       (r"seagate|^st\d{3,}",               {"000c50", "0004cf", "002037", "0014c3"}, {"1bb1"},                {"0bc2"}),
          "SK hynix":      (r"hynix",                           {"ace42e"},                        {"1c5c"},                {"152e"}),
          "Kioxia":        (r"kioxia|toshiba",                  {"8ce38e", "000039", "00080d"},    {"1e0f", "1179", "1b85"},        {"0930", "30de"})}
# chips of card readers and of cheap memories. Not here: Genesys, Super Top and Innostor, that also make honest boxes for disks
READERS = {"058f", "1908", "abcd", "ffff", "048d", "1e3d", "090c", "8644", "aaaa", "1221", "3538", "349c"}
SAYS_SSD = re.compile(r"\bssd|nvme|solid.?state", re.I)
VAGUE = re.compile(r"^(sata ?|usb ?\d?\.?\d? ?|external |portable |generic |mass |nvme |m\.?2 )*(ssd|disk|storage|storage device|flash disk|flash|device|sd/?mmc)?[ \d.tgb]*$", re.I)
FAKE_SERIAL = re.compile(r"^(0*|(.)\2{7,}|0*1?2345678\w*|0123456789ABCDEF\w*|AA0{6,}\w{0,8}|(DD5641988\w+))$", re.I)


# ---------------------------------------------------------------------------------------------------------------- what it says it is
def card(d):
    """The papers of a disk: maker's number, serial, chip that connects it, speed of the cable and whether it knows what an SSD has to know."""
    out = {"oui": "", "pci": "", "usbid": "", "serial": "", "link": 0, "old": False, "trim": None}
    if LINUX:
        base = Path("/sys/block") / d["id"]
        props = dict(x.split("=", 1) for x in run(["udevadm", "info", "-q", "property", "-n", f"/dev/{d['id']}"], 10)[1].splitlines() if "=" in x)
        wwn = (read(base / "wwid") or read(base / "device/wwid") or props.get("ID_WWN", "")).lower()
        out["serial"] = props.get("ID_SERIAL_SHORT", "") or read(base / "device/serial")
        out["trim"] = (disks._num(base / "queue/discard_max_bytes") or 0) > 0
        here = os.path.realpath(base)
        while len(here) > 12:
            if not out["usbid"] and os.path.isfile(f"{here}/idVendor"):
                out["usbid"], out["link"] = read(f"{here}/idVendor").lower(), int(float(read(f"{here}/speed") or 0))
                out["old"] = read(f"{here}/version").strip() in ("1.10", "2.00")      # a fast one plugged into a slow port says 2.10
            if not out["pci"] and d["bus"] == "nvme" and re.fullmatch(r"0x[0-9a-f]{4}", read(f"{here}/vendor")):
                out["pci"] = read(f"{here}/vendor")[2:]
            here = os.path.dirname(here)
    elif WIN:
        r = next(iter(psj("$d=Get-PhysicalDisk | Where-Object DeviceId -eq $env:K_N; $c=Get-CimInstance Win32_DiskDrive -Filter \"Index=$([int]$env:K_N)\""
                          "; $p=$c.PNPDeviceID; $up=@(); for($i=0;$i -lt 4 -and $p;$i++){ $up+=$p; $p=(Get-PnpDeviceProperty -InstanceId $p -KeyName 'DEVPKEY_Device_Parent').Data }"
                          "; [pscustomobject]@{U=$d.UniqueId;S=$d.SerialNumber;P=($up -join '|')}", 60, K_N=d["id"])), {})
        wwn, out["serial"] = str(r.get("U") or "").lower(), str(r.get("S") or "").strip().rstrip(".")
        up = str(r.get("P") or "").lower()
        m, n = re.search(r"usb\\vid_([0-9a-f]{4})", up), re.search(r"pci\\ven_([0-9a-f]{4})", up)
        out["usbid"], out["pci"] = m[1] if m else "", n[1] if n and d["bus"].lower() == "nvme" else ""
        out["trim"] = _windows_trim(d["id"])
    else:
        wwn = ""
        for kind in ("SPSerialATADataType", "SPNVMeDataType", "SPUSBDataType"):
            with contextlib.suppress(ValueError):
                r = _mac_find(json.loads(run(["system_profiler", kind, "-json"], 40)[1] or "{}"), d["id"])
                if r:
                    out["serial"] = str(r.get("device_serial") or r.get("serial_num") or "")
                    out["trim"] = "yes" in str(r.get("spsata_trim_support") or r.get("spnvme_trim_support") or "").lower() or None
                    out["usbid"] = str(r.get("vendor_id") or "")[2:6].lower()
                    out["link"] = {"high_speed": 480, "super_speed": 5000}.get(str(r.get("device_speed")), 0)
    wwn = re.sub(r"^(naa\.|eui\.|0x)", "", wwn)
    if re.fullmatch(r"5?0*", wwn):
        pass      # left empty at the factory: it says nothing
    elif re.fullmatch(r"5[0-9a-f]{15}", wwn):
        out["oui"] = wwn[1:7]
    elif re.fullmatch(r"[0-9a-f]{16}|[0-9a-f]{32}", wwn) and d["bus"].lower() == "nvme":
        out["oui"] = wwn[:6]
    return out


def _mac_find(tree, name, above=None):
    """In what the Mac tells, the thing that holds this disk."""
    if isinstance(tree, dict):
        if tree.get("bsd_name") == name:
            return above if above and "vendor_id" in above else tree
        above = tree if "vendor_id" in tree else above
        tree = list(tree.values())
    for x in tree if isinstance(tree, list) else []:
        got = _mac_find(x, name, above)
        if got:
            return got
    return None


def _windows_trim(n):
    with contextlib.suppress(OSError), win.device(rf"\\.\PhysicalDrive{int(n)}") as ask:
        said = ask(0x2D1400, bytes([8]) + bytes(11), 12)      # StorageDeviceTrimProperty
        return bool(said[8]) if len(said) >= 9 else None


def papers(d, c):
    """What does not fit in what it says it is: (level, key, data). 3 is a proof, 2 a reason to doubt, 1 something to know, 0 a good sign.
    Our list of makers is short: a number that is not in it makes us doubt, and never proves anything by itself."""
    out, name = [], d["name"].strip()
    brand = next((b for b, (how, *_) in BRANDS.items() if re.search(how, name, re.I)), "")
    _, ouis, pcis, usbs = BRANDS.get(brand, ("", set(), set(), set()))
    bus = d["bus"].lower()
    usb = d["usb"] or bus == "usb"
    if brand and bus == "nvme" and c["pci"]:
        out.append((0, "gn.pci.ok", {"name": brand}) if c["pci"] in pcis else (2, "gn.oui.bad", {"name": brand}))
    elif brand and c["oui"] and bus in ("sata", "ata"):
        out.append((0, "gn.oui.ok", {"name": brand}) if c["oui"] in ouis else (2, "gn.oui.bad", {"name": brand}))
    elif brand and bus in ("sata", "ata") and not c["oui"] and not MAC and d["ssd"]:
        out.append((2, "gn.oui.none", {"name": brand}))
    if usb and brand and c["usbid"]:
        out.append((0, "gn.usb.ok", {"name": brand}) if c["usbid"] in usbs else (2, "gn.usb.reader", {"name": brand}) if c["usbid"] in READERS else (1, "gn.usb.box", {"name": brand}))
    elif usb and c["usbid"] in READERS:
        out.append((2, "gn.reader", {}))
    if not name or VAGUE.match(name):
        out.append((1, "gn.noname", {}))
    if c["serial"] and FAKE_SERIAL.match(c["serial"].strip()):
        out.append((1 if usb and c["usbid"] not in READERS else 2, "gn.serial", {"name": c["serial"].strip()[:24]}))      # many honest boxes bring one like that
    if usb and d["size"] >= 9.5e12 and (SAYS_SSD.search(name) or VAGUE.match(name) or c["usbid"] in READERS):
        out.append((2, "gn.toobig", {}))      # nobody sells yet a pocket SSD of 10 TB
    if usb and c["old"] and SAYS_SSD.search(name) and d["size"] >= 400e9:
        out.append((2, "gn.slowlink", {}))
    if bus in ("sata", "ata", "nvme") and c["trim"] is False and d["ssd"]:
        out.append((2, "gn.notrim", {}))
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(tb|gb)\b(?!/s)", name, re.I)
    if m:
        said = float(m[1].replace(",", ".")) * (1e12 if m[2].lower() == "tb" else 1e9)
        if said >= 16e9 and not 0.85 < d["size"] / said < 1.12:      # less than that is the fast part of a mixed disk, or the speed of the cable
            out.append((3, "gn.othersize", {"name": m[0], "size": d["size"]}))
    return brand, out


# ---------------------------------------------------------------------------------------------------------------------- how it behaves
class Both(disks.Raw):
    """A file of ours, written and read without the memory of the system in between."""

    def __init__(self, path, size):
        self.path, self.size = path, size
        self.buf = disks.mmap.mmap(-1, MB)
        if WIN:
            k = win.k32
            k.CreateFileW.restype, k.CreateFileW.argtypes = w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
            k.ReadFile.argtypes = k.WriteFile.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
            k.SetFilePointerEx.argtypes = [w.HANDLE, ctypes.c_longlong, ctypes.c_void_p, w.DWORD]
            k.SetFileValidData.argtypes = [w.HANDLE, ctypes.c_longlong]
            self.h = k.CreateFileW(path, 0xC0000000, 0, None, 1, 0x20000000, None)      # new, only for us, no cache
            if self.h in (None, w.HANDLE(-1).value):
                raise OSError(ctypes.get_last_error(), path)
            self.at = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
            return
        how = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            self.h = os.open(path, how | getattr(os, "O_DIRECT", 0), 0o600)
        except OSError as e:
            if e.errno != 22:
                raise
            with contextlib.suppress(OSError):
                os.unlink(path)
            self.h = os.open(path, how, 0o600)      # a file system that has no «without memory»
        if MAC:
            import fcntl
            fcntl.fcntl(self.h, 48, 1)

    def write(self, pos, data, size=MB):
        self.buf[:size] = data
        t = time.perf_counter()
        if WIN:
            got = w.DWORD()
            if not (win.k32.SetFilePointerEx(self.h, pos, None, 0) and win.k32.WriteFile(self.h, self.at, size, ctypes.byref(got), None)):
                raise OSError(ctypes.get_last_error(), "write")
        else:
            os.lseek(self.h, pos, os.SEEK_SET)
            view = memoryview(self.buf)[:size]
            while view:
                view = view[os.write(self.h, view):]
        return time.perf_counter() - t

    def flush(self):
        if WIN:
            win.k32.FlushFileBuffers(w.HANDLE(self.h))
        else:
            os.fsync(self.h)

    def reserve(self):
        """The whole file at once, without filling it: that way it can be written at the far end without passing through the middle."""
        if WIN:
            k = win.k32
            return bool(win.privilege("SeManageVolumePrivilege") and k.SetFilePointerEx(self.h, self.size, None, 0) and k.SetEndOfFile(w.HANDLE(self.h)) and k.SetFileValidData(self.h, self.size))
        if not LINUX:
            return False
        lib = ctypes.CDLL(None, use_errno=True)      # not posix_fallocate: where it is not supported that one fills the file by hand
        lib.fallocate.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int64, ctypes.c_int64]
        return lib.fallocate(self.h, 0, 0, self.size) == 0


def feel(ctx, folder):
    """Writing and reading: long and in small pieces out of order."""
    f, size = folder / f".kernice-{secrets.token_hex(4)}.tmp", 128 * MB
    data, over = os.urandom(MB), core.litter(f)
    r = None
    try:
        r = Both(str(f), size)
        ctx.say("dk.writing")
        wrote = 0
        for n in range(128):
            wrote += r.write(n * MB, data)
            ctx.bar(0.1 + 0.3 * n / 128)
            if ctx.stop.is_set():
                raise Refused("job.stopped")
        r.flush()
        ctx.say("dk.readback")
        took = [r.read(n * MB) or 9 for n in range(128)]
        jumps, puts, end = [], [], time.perf_counter() + 2
        while time.perf_counter() < end:
            jumps.append(r.read(random.randrange(size // 4096) * 4096, 4096) or 1)
        ctx.bar(0.7)
        end = time.perf_counter() + 2
        while time.perf_counter() < end:
            puts.append(r.write(random.randrange(size // 4096) * 4096, data[:4096], 4096))
        ctx.bar(0.95)
    finally:
        if r:
            r.close()
        over()
    return {"write": round(size / max(wrote, 1e-6) / 1e6), "read": round(size / sum(took) / 1e6), "in": round(len(jumps) / sum(jumps)), "out": round(len(puts) / sum(puts))}


def behaviour(f, c, d):
    """What those numbers say. The limits are wide on purpose: a slow but honest SSD is above them, a memory card is not. Even so, being slow
    is a reason to doubt and never a proof: a worn SSD, or a full one, is slow too. A USB stick and a disk
    that turns are not a fraud: only if they say they are an SSD."""
    says = d["ssd"] or bool(SAYS_SSD.search(d["name"]))
    if f["in"] < 450 and not says and c["usbid"] not in READERS:      # an arm that moves: no memory is that slow at reading
        return [(1, "gn.turns", {"n": f["in"]}), (1, "gn.notssd", {})]
    if f["in"] < 1300 and f["out"] < 700:
        if not says:
            return [(2 if d["size"] >= 400e9 or c["usbid"] in READERS else 1, "gn.card", {"n": f["in"], "m": f["out"]}), (1, "gn.notssd", {})]
        return [(2, "gn.card", {"n": f["in"], "m": f["out"]})]
    if c["link"] and c["link"] <= 480:
        return [(1, "gn.cable", {})]
    return [(0, "gn.feels", {"n": f["in"], "m": f["out"]})] if f["in"] > 3000 and f["out"] > 3000 else [(1, "gn.tired", {"n": f["in"], "m": f["out"]})]


def verdict(signs):
    """«Fake» makes somebody claim their money back: it takes a proof, or the wrong maker and something else that does not fit, or the two things
    that a memory card in a box has: the chip of a card reader and the speed of a card."""
    keys, doubts = {s[1] for s in signs}, sum(s[0] == 2 for s in signs)
    if any(s[0] == 3 for s in signs) or doubts > 1 and keys & {"gn.oui.bad", "gn.usb.reader"} or {(2, "gn.reader"), (2, "gn.card")} <= {s[:2] for s in signs}:
        return "fake"
    return "doubt" if doubts else "disk" if "gn.turns" in keys else "fine" if any(s[0] == 0 for s in signs) else "unknown"


@action("genuine_look", "user")
def look(ctx, args):
    """What the disk says and how it behaves: half a minute."""
    d = disks.find(args.get("id"))
    ctx.say("gn.asking", name=d["name"])
    c = card(d)
    brand, signs = papers(d, c)
    if not d["ssd"] and not d["usb"]:
        return {"id": d["id"], "name": d["name"], "verdict": "disk", "signs": []}
    f, where = None, next(((p, disks._writable(p)) for p in sorted(d["parts"], key=lambda p: -(p["free"] or 0)) if disks._writable(p) and (p["free"] or 0) > 512 * MB), None)
    if d["state"] == "bad":
        signs.append((1, "gn.sick", {}))
    elif where:
        try:
            f = feel(ctx, where[1])
            signs += behaviour(f, c, d)
        except OSError as e:
            ctx.raw(e)
    else:
        signs.append((1, "gn.noroom", {}))
    ctx.bar(1)
    signs.sort(key=lambda s: -s[0])
    return {"id": d["id"], "name": d["name"], "brand": brand, "verdict": verdict(signs), "speed": f, "part": where[0]["id"] if where and d["state"] != "bad" else None, "size": d["size"], "signs": [{"level": a, "k": k, "a": x} for a, k, x in signs]}


# ------------------------------------------------------------------------------------------------------------- how much really fits in it
PIECE = 4096


def twice(ctx, r, most=(15, 20)):
    """A disk that lies usually begins again when it ends: the same place answers in several numbers. That is seen by only reading, and before writing
    anything. Gives how much there really is, or None if it does not repeat itself. `most`: seconds for learning what it has, and for looking for it elsewhere."""
    seen, pos, step, end = {}, 0, MB, time.monotonic() + most[0]
    while pos + MB <= r.size and len(seen) < 1 << 17 and time.monotonic() < end and not ctx.stop.is_set():
        fresh = len(seen)
        if r.read(pos) is not None:
            for n in range(0, MB, PIECE):
                b = r.buf[n:n + PIECE]
                if b != b[:1] * PIECE:      # what is empty is the same everywhere
                    seen.setdefault(hash(b), pos + n)
        step = MB if len(seen) > fresh else min(step * 2, max(MB, r.size // 2000 // MB * MB))
        pos += step
        ctx.bar(0.4 * (1 - (end - time.monotonic()) / most[0]))
    room, proofs, good, end = 0, 0, set(), time.monotonic() + most[1]
    while seen and proofs < 4 and time.monotonic() < end and not ctx.stop.is_set():
        for _ in range(500):
            if proofs == 4 or ctx.stop.is_set():      # each one takes some seconds in a slow disk
                break
            at = random.randrange(r.size // PIECE) * PIECE
            key = hash(r.buf[:PIECE]) if r.read(at, PIECE) is not None else None
            far = abs(at - seen[key]) if key in seen else 0
            if far and (far in good or _turns(r, far, seen)):
                good.add(far)
                room, proofs = math.gcd(room, far), proofs + 1      # each one is that size, or several times it
            elif far:
                del seen[key]       # two equal files, no more
        ctx.bar(0.4 + 0.6 * (1 - (end - time.monotonic()) / most[1]))
    for p in (2, 3, 5, 7, 11, 13):      # by chance, all of them could be twice the size, or three times
        while room and room % (p * PIECE) == 0 and _turns(r, room // p, seen):
            room //= p
    return room or None


def _turns(r, far, seen):
    """Is the whole disk the same again that much further on? From its very first piece, and not only a part, as with a copy of a file or of a system."""
    if far > r.size * 0.9:
        return False
    known = [x for x in random.sample(list(seen.values()), min(200, len(seen))) if x + far < r.size]
    odd = full = 0
    for at in [0, *known[:64], *(random.randrange((r.size - far) // PIECE) * PIECE for _ in range(200))]:
        a = r.buf[:PIECE] if r.read(at, PIECE) is not None else None
        b = r.buf[:PIECE] if r.read(at + far, PIECE) is not None else None
        if None not in (a, b) and a != b:
            odd += 1
            if not at or odd > 4:       # some pieces may be changing while they are looked at
                return False
        elif a and b:
            full += a != a[:1] * PIECE
    return full >= 16


def block(seed, n):
    """A megabyte that can only be the number n of this test: 4 KB pieces, each with its own number."""
    h = hashlib.blake2b(seed + n.to_bytes(8, "little"), digest_size=32).digest()
    return hashlib.shake_128(h).digest(4096) * 256


def _same(r, seed, n, pos):
    return r.read(pos) is not None and r.buf[:MB] == block(seed, n)


def spread(ctx, folder, free):
    """Marks all along the free space, written first and read afterwards: a disk that lies runs out of places to keep them. None if this file
    system does not let us reserve the space."""
    size = (free - max(512 * MB, free // 50)) // MB * MB
    f, seed = folder / f".kernice-{secrets.token_hex(4)}.tmp", secrets.token_bytes(16)
    r, over = None, core.litter(f)
    try:
        r = Both(str(f), size)
        if not r.reserve():
            return None
        total = size // MB
        spots = sorted({min(total - 1, total * n // 240) for n in range(241)} | {min(total - 1, 1 << n) for n in range(24)})
        ctx.say("gn.marking")
        for i, n in enumerate(spots):
            r.write(n * MB, block(seed, n))
            ctx.bar(0.5 * i / len(spots))
            if ctx.stop.is_set():
                raise Refused("job.stopped")
        r.flush()
        ctx.say("gn.looking")
        good = []
        for i, n in enumerate(spots):
            good.append(_same(r, seed, n, n * MB))
            ctx.bar(0.5 + 0.5 * i / len(spots))
        return {"checked": size, "lost": good.count(False), "of": len(spots), "holds": round(size * good.count(True) / len(spots))}
    finally:
        if r:
            r.close()
        over()


def fill(ctx, folder, free):
    """All the free space, full and read back. Slow, and the only proof that nobody can argue with. Stopping it is fine: what was checked counts."""
    size = (free - max(512 * MB, free // 50)) // MB
    seed, chunk, made, lost, done, tell = secrets.token_bytes(16), 1024, [], 0, 0, 0
    box = folder / f".kernice-{secrets.token_hex(4)}"
    over = core.litter(box)
    box.mkdir(mode=0o700)

    def back(which):
        nonlocal lost
        f, first, count = made[which]
        r = disks.Raw(str(f), count * MB)
        try:
            step = [first + n for n in (range(count) if final else (0, count // 2, count - 1))]
            for n in step:
                lost += not _same(r, seed, n, (n - first) * MB)
                if final and time.monotonic() - told[0] > 0.7:
                    told[0] = time.monotonic()
                    ctx.bar(0.5 + 0.5 * n / max(1, done))
                if final and ctx.stop.is_set():
                    break
        finally:
            r.close()
    told, final = [time.monotonic()], False
    try:
        ctx.say("gn.filling")
        while done < size and not ctx.stop.is_set() and not lost:
            count = min(chunk, size - done)
            f = box / f"{len(made):06d}"
            r = Both(str(f), count * MB)
            try:
                for n in range(count):
                    r.write(n * MB, block(seed, done + n))
                    if time.monotonic() - tell > 0.7:
                        tell = time.monotonic()
                        ctx.bar(0.5 * (done + n) / size)
                    if ctx.stop.is_set():
                        count = n + 1
                        break
                r.flush()
            except OSError:
                lost += 1
            finally:
                r.close()
            made.append((f, done, count))
            done += count
            for which in {0, len(made) - 1, random.randrange(len(made))}:      # the first ones are where a fake disk writes on top
                back(which)
        if not lost:
            final = True
            ctx.say("gn.looking")
            for which in range(len(made)):
                back(which)
                if ctx.stop.is_set() or lost > 64:
                    break
        return {"checked": done * MB, "lost": lost, "of": done, "holds": None if lost else done * MB}
    finally:
        over()


def _where(args):
    d, p = disks.part(args.get("part"))
    if d["state"] == "bad":
        raise Refused("err.copyfirst")
    folder = Path(p["at"]) if WIN and not args.get("full") else disks._writable(p)
    if folder is None:
        raise Refused("err.nowrite")
    free = shutil.disk_usage(folder).free
    if free < 1 << 30:
        raise Refused("err.space", need=1 << 30, free=free)
    return d, folder, free


def _size(ctx, args):
    d, folder, free = _where(args)
    try:
        got = fill(ctx, folder, free) if args.get("full") else spread(ctx, folder, free)
    except OSError as e:
        raise Refused("err.failed", why=str(e)[:160]) from e
    ctx.bar(1)
    if got is None:
        return {"needfull": True, "free": free}
    return dict(got, verdict="fake" if got["lost"] else "fine", size=d["size"], stopped=ctx.stop.is_set())


@action("genuine_size", "root")
def _size_root(ctx, args):
    """Only an administrator reads the disk itself. In Windows he also leaves the marks: nobody else may take the room without filling it."""
    d = _where(args)[0]
    ctx.say("dk.reading", name=d["name"])
    room = None
    with contextlib.suppress(OSError):
        r = disks.Raw(disks.device(d))
        try:
            room = twice(ctx, r)
        finally:
            r.close()
    if ctx.stop.is_set():
        raise Refused("job.stopped")
    if room:
        return {"checked": room, "lost": 1, "of": 1, "holds": room, "verdict": "fake", "size": d["size"], "stopped": False}
    return _size(ctx, args) if WIN and not args.get("full") else {}


@action("genuine_size", "user")
def _size_user(ctx, args):
    return {} if ctx.got.get("verdict") or WIN and not args.get("full") else _size(ctx, args)


checks("genuine_size", _where)
