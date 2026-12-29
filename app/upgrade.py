# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""How far this PC can go and what is worth buying for it. The board itself says how many modules it takes and of what kind; what it does
not say, is said that it is not known. It only looks."""
from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import struct
from pathlib import Path

from core import LINUX, MAC, WIN, read, run

GB = 1 << 30
KINDS = {0x18: "DDR3", 0x1A: "DDR4", 0x1B: "LPDDR", 0x1C: "LPDDR2", 0x1D: "LPDDR3", 0x1E: "LPDDR4", 0x22: "DDR5", 0x23: "LPDDR5", 0x13: "DDR2", 0x12: "DDR"}
FORMS = {0x09: "DIMM", 0x0D: "SODIMM", 0x0B: "", 0x10: "", 0x01: "", 0x02: ""}
WELDED = {0x0B, 0x10}       # «row of chips» and «die»: on the board itself
M2 = {0x14, 0x15, 0x16, 0x17}
JUNK = re.compile(r"^(unknown|undefined|not specified|no dimm|none|n/a|0+|to be filled.*|empty|\s*)$", re.I)


def table():
    """The list the board gives to the system, as it comes, or nothing."""
    if WIN:
        import ctypes
        f = ctypes.windll.kernel32.GetSystemFirmwareTable
        n = f(0x52534D42, 0, None, 0)
        buf = ctypes.create_string_buffer(n or 1)
        return buf.raw[8:n] if n and f(0x52534D42, 0, buf, n) else b""
    with contextlib.suppress(OSError):
        return Path("/sys/firmware/dmi/tables/DMI").read_bytes()
    return b""


def pieces(raw):
    """(type, its bytes, its texts) of each thing in the list."""
    at, out = 0, []
    while at + 4 <= len(raw):
        kind, size = raw[at], raw[at + 1]
        if size < 4:
            break
        body, end = raw[at:at + size], raw.find(b"\0\0", at + size)
        if end < 0:
            break
        out.append((kind, body, [s.decode("latin-1").strip() for s in raw[at + size:end].split(b"\0")]))
        if kind == 127:
            break
        at = end + 2
    return out


def _word(b, at, form="<H"):
    return struct.unpack_from(form, b, at)[0] if len(b) >= at + struct.calcsize(form) else 0


def _said(b, at, names):
    n = b[at] if len(b) > at else 0
    s = names[n - 1] if 0 < n <= len(names) else ""
    return "" if JUNK.match(s) else s


def memory(raw):
    """{max, slots, modules…} from the list of the board."""
    top, slots, rows = 0, 0, []
    for kind, b, names in pieces(raw):
        if kind == 16 and len(b) >= 0x0F and b[5] == 3:       # the memory of the system, not the one of the graphics
            size = _word(b, 7, "<I")
            top += _word(b, 0x0F, "<Q") if size == 0x80000000 else size * 1024
            slots += _word(b, 0x0D)
        elif kind == 17 and len(b) >= 0x15:
            size = _word(b, 0x0C)
            size = 0 if size == 0xFFFF else _word(b, 0x1C, "<I") << 20 if size == 0x7FFF else (size & 0x7FFF) << (10 if size & 0x8000 else 20)
            volts = _word(b, 0x26)
            rows.append({"slot": _said(b, 0x10, names), "size": size, "type": KINDS.get(b[0x12], ""), "form": FORMS.get(b[0x0E], ""), "welded": b[0x0E] in WELDED,
                         "speed": _word(b, 0x20) or _word(b, 0x15), "maker": _said(b, 0x17, names), "part": _said(b, 0x1A, names), "low": b[0x12] == 0x18 and volts == 1350})
    return {"max": top, "slots": slots or len(rows), "modules": rows}


def _udev():
    """The same, from what Linux tells anybody."""
    text = run(["udevadm", "info", "/sys/devices/virtual/dmi/id"], 10)[1]
    v = dict(re.findall(r"^E: MEMORY_(\w+)=(.*)$", text, re.M))
    rows = []
    for n in sorted({int(m[1]) for k in v for m in [re.match(r"DEVICE_(\d+)_", k)] if m}):
        g = {k[len(f"DEVICE_{n}_"):]: x for k, x in v.items() if k.startswith(f"DEVICE_{n}_")}

        def said(k, g=g):
            x = g.get(k, "")
            return "" if JUNK.match(x) else x
        form = said("FORM_FACTOR").upper().replace("-", "")
        rows.append({"slot": said("LOCATOR"), "size": int(g.get("SIZE") or 0) if g.get("PRESENT") != "0" else 0, "type": said("TYPE"), "form": form if form in ("DIMM", "SODIMM") else "",
                     "welded": "CHIP" in form or form == "DIE", "speed": int(g.get("CONFIGURED_SPEED_MTS") or g.get("SPEED_MTS") or 0), "maker": said("MANUFACTURER"), "part": said("PART_NUMBER"), "low": g.get("CONFIGURED_VOLTAGE") == "1.35 V"})
    return {"max": int(v.get("ARRAY_MAX_CAPACITY") or 0), "slots": int(v.get("ARRAY_NUM_DEVICES") or len(rows)), "modules": rows}


def _mac():
    rows, slots = [], 0
    with contextlib.suppress(ValueError, KeyError, IndexError):
        data = json.loads(run(["system_profiler", "SPMemoryDataType", "-json"], 30)[1])["SPMemoryDataType"]
        for d in data[0].get("_items", data):
            m = re.match(r"(\d+) (GB|MB)", d.get("dimm_size", d.get("SPMemoryDataType", "")))
            slots += 1
            rows.append({"slot": d.get("_name", ""), "size": int(m[1]) * (GB if m[2] == "GB" else 1 << 20) if m else 0, "type": d.get("dimm_type", ""), "form": "SODIMM", "welded": False,
                         "speed": int((re.search(r"\d+", d.get("dimm_speed", "")) or [0])[0]), "maker": "", "part": "", "low": False})
        if data[0].get("is_memory_upgradeable", "Yes") == "No" or platform.machine() == "arm64":
            for r in rows:
                r["welded"], r["form"] = True, ""
    return {"max": 0, "slots": slots, "modules": rows}


def _uefi():
    if WIN:
        import ctypes
        k = ctypes.c_uint()
        return bool(ctypes.windll.kernel32.GetFirmwareType(ctypes.byref(k))) and k.value == 2
    return MAC or os.path.isdir("/sys/firmware/efi")


def _slots(raw):
    """Places for an M.2 disk: (all, free). A wifi card also uses one of this kind, with another key: those are not counted."""
    got = [b[7] for k, b, _ in pieces(raw) if k == 9 and len(b) >= 8 and b[5] in M2 - {0x14, 0x15}]
    return {"all": len(got), "free": got.count(3)} if got else None


def _ram_advice(ram, have):
    """What to buy: (key, details)."""
    filled = [m for m in ram["modules"] if m["size"]]
    if not filled:
        return ("up.ram.unknown", {})
    one = filled[0]
    kind = " ".join(x for x in (one["type"] + ("L" if one["low"] else ""), one["form"].replace("SODIMM", "SO-DIMM"), f"{one['speed']} MT/s" if one["speed"] else "") if x)
    loose = [m for m in filled if not m["welded"]]
    free = max(0, ram["slots"] - len(filled))
    top = ram["max"] if ram["max"] >= have * 0.9 else 0     # some boards say less than what they already have
    if not loose and not free:
        return ("up.ram.fixed", {})
    want = next((g for g in (8, 16, 32) if have < g * 0.9 * GB), None)
    if top and have >= top * 0.9:
        return ("up.ram.top", {"have": have})
    if not want or want == 32:       # with 16 GB more is only for who edits video or runs virtual machines
        return ("up.ram.fine", {"have": have, "best": top} if top else {"have": have})
    want = min(want * GB, top) if top else want * GB
    each = max(m["size"] for m in filled)
    if free:
        add = max(want - sum(m["size"] for m in filled), 2 * GB)
        add = next((g * GB for g in (2, 4, 8, 16) if g * GB >= add * 0.9), 16 * GB)
        return ("up.ram.add", {"size": max(add, each if each <= 8 * GB else 0), "kind": kind, "n": free})
    n = max(1, len(loose))
    return ("up.ram.swap", {"n": n, "size": max(want // n, 2 * GB), "kind": kind})


def report():
    """All of it: what there is, how far it goes and what to change first."""
    import disks
    import machine
    f, raw = machine.facts(), table() if not MAC else b""
    ram = memory(raw) if raw else _udev() if LINUX else _mac() if MAC else {"max": 0, "slots": 0, "modules": []}
    have, uefi = f["ram"], _uefi()
    used = sum(1 for m in ram["modules"] if m["size"])
    todo = []
    rows = disks.listing()
    for d in rows:
        if d.get("state") == "bad":
            todo.append({"key": "up.disk.bad", "a": {"name": d["name"]}, "level": 3})
    system = next((d for d in rows if d.get("system")), None)
    m2 = _slots(raw)
    if system and system.get("ssd") is False:
        todo.append({"key": "up.ssd.m2" if m2 and m2["free"] else "up.ssd", "a": {"name": system["name"]}, "level": 2})
    if platform.architecture()[0] == "32bit" and not WIN or WIN and "64" not in platform.machine():
        if have > 3 * GB:
            todo.append({"key": "up.bits", "a": {}, "level": 2})
    key, a = _ram_advice(ram, have)
    todo.append({"key": key, "a": a, "level": 2 if key in ("up.ram.add", "up.ram.swap") and have < 7 * GB else 1 if key in ("up.ram.add", "up.ram.swap") else 0})
    if f["battery"]:
        import sensors
        health = (sensors.live().get("battery") or {}).get("health")
        if health and health < 60:
            todo.append({"key": "up.battery", "a": {"n": health}, "level": 2})
    if not uefi:
        todo.append({"key": "up.boot", "a": {}, "level": 0})
    todo.sort(key=lambda t: -t["level"])
    maker = _name(raw)
    return {"pc": maker, "cpu": f["cpu"], "gpus": [g["name"] for g in f["gpus"]], "ram": {"have": have, "max": ram["max"], "slots": ram["slots"], "used": used, "modules": ram["modules"]},
            "disk": {"uefi": uefi, "m2": m2, "sata": len(list(Path("/sys/class/ata_port").glob("*"))) if LINUX else None, "list": [{k: d.get(k) for k in ("name", "size", "ssd", "bus", "state")} for d in rows]}, "todo": todo}


def _name(raw):
    if MAC:
        return run(["sysctl", "-n", "hw.model"], 5)[1].strip()
    if LINUX:
        got = [read(f"/sys/class/dmi/id/{k}") for k in ("sys_vendor", "product_name")]
        if any(JUNK.match(x) or "System" in x for x in got):
            got = [read(f"/sys/class/dmi/id/{k}") for k in ("board_vendor", "board_name")]
    else:
        got = next(([_said(b, 4, n), _said(b, 5, n)] for k, b, n in pieces(raw) if k == 1), ["", ""])
        if not all(got):
            got = next(([_said(b, 4, n), _said(b, 5, n)] for k, b, n in pieces(raw) if k == 2), ["", ""])
    return " ".join(x for x in got if x)
