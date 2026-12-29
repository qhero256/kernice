# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Which part of the PC is failing, with its proofs. It does what a good technician does: reads what the PC wrote down when it failed, measures
each part while it works and tells apart what is known from what is only likely. No part is called broken without something that says so."""
from __future__ import annotations

import ctypes
import hashlib
import mmap
import os
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from core import LINUX, WIN, Refused, action

MB = 1 << 20
DAY = 86400
ORDER = {"bad": 0, "watch": 1, "good": 2, "unknown": 3}
PARTS = ("cpu", "ram", "disk", "gpu", "cooling", "power", "battery", "clock", "net", "system")


# ------------------------------------------------------------------------------------------------------------------------- the memory
def _libc():
    c = ctypes.cdll.msvcrt if WIN else ctypes.CDLL(None)
    c.memcmp.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
    return c


def ram(ctx, share=0.5, rounds=1):
    """Writes known things in the free memory and reads them back: a good memory never changes a letter. {bad, tested, rounds, spots}
    The free memory only: what the open programs use cannot be tested while they are open; that is what the test before the start is for."""
    import memory
    m = memory.usage()
    free = max(0, m["total"] - m["used"])
    size = int(min(free * share, free - 300 * MB) // MB) if free > 400 * MB else 0
    if size < 64:
        raise Refused("err.lowram")
    c, chunks = _libc(), []
    while size > 0:      # by pieces: one single piece may not fit even if there is room
        n = min(size, 512)
        try:
            chunks.append(mmap.mmap(-1, n * MB))
        except (OSError, ValueError, MemoryError):
            break
        size -= n
    total = sum(len(x) for x in chunks) // MB
    if not total:
        raise Refused("err.lowram")
    views = [(ctypes.c_char * len(x)).from_buffer(x) for x in chunks]
    ats = [ctypes.addressof(v) + i * MB for v in views for i in range(len(v) // MB)]
    noise = ctypes.create_string_buffer(secrets.token_bytes(MB) * 2, 2 * MB)
    solid = [ctypes.create_string_buffer(bytes([b]) * MB, MB) for b in (0x00, 0xFF, 0x55, 0xAA)]
    looks = [*solid, None]
    spots, steps, done = [], rounds * len(looks) * 2, 0

    def source(look, i):
        return ctypes.addressof(look) if look is not None else ctypes.addressof(noise) + (i * 4099 * 8) % MB      # each piece different: it catches wires that cross
    try:
        for _ in range(rounds):
            for look in looks:
                for check in (False, True):
                    for i, at in enumerate(ats):
                        if i % 64 == 0:
                            ctx.bar((done + i / len(ats)) / steps)
                            if ctx.stop.is_set():
                                return {"bad": len(spots), "tested": total * MB, "stopped": True, "spots": spots[:8]}
                        if not check:
                            ctypes.memmove(at, source(look, i), MB)
                        elif c.memcmp(at, source(look, i), MB):
                            spots.append(_spot(at, source(look, i)))
                    done += 1
                    if len(spots) > 100:
                        return {"bad": len(spots), "tested": total * MB, "spots": spots[:8]}
        return {"bad": len(spots), "tested": total * MB, "rounds": rounds, "spots": spots[:8]}
    finally:
        del views
        for x in chunks:
            x.close()


def _spot(at, good):
    """Where exactly, and in which place of the memory of the PC, if the system says it."""
    a, b = ctypes.string_at(at, MB), ctypes.string_at(good, MB)
    n = next((i for i in range(MB) if a[i] != b[i]), 0)
    out = {"was": b[n], "is": a[n], "again": ctypes.string_at(at + n, 1)[0] != b[n]}
    if LINUX and not os.geteuid():
        try:
            with open("/proc/self/pagemap", "rb") as f:
                f.seek((at + n) // 4096 * 8)
                v = int.from_bytes(f.read(8), "little")
                if v >> 63:
                    out["at"] = (v & ((1 << 55) - 1)) * 4096 + (at + n) % 4096
        except OSError:
            pass
    return out


# ----------------------------------------------------------------------------------------------------------------------- the processor
def cpu(ctx, seconds=40):
    """All the threads doing sums whose result is known, watching the heat: {bad, top, slowed, stopped_hot}"""
    import sensors
    block = secrets.token_bytes(MB)
    good, end, bad, count = hashlib.sha512(block).digest(), time.time() + seconds, [0], [0]
    stop, before, top, hot = threading.Event(), sensors.live(), 0, False

    def work():
        while not stop.is_set():
            if hashlib.sha512(block).digest() != good:
                bad[0] += 1
            count[0] += 1
    threads = [threading.Thread(target=work, daemon=True) for _ in range(os.cpu_count() or 1)]
    for t in threads:
        t.start()
    try:
        while time.time() < end and not ctx.stop.is_set():
            time.sleep(1)
            ctx.bar(1 - (end - time.time()) / seconds)
            rows = [t for t in sensors.live()["temps"] if t["part"] == "cpu"]
            top = max([top, *(t["c"] for t in rows)])
            if any(t["c"] >= (t.get("max") or 100) - 4 for t in rows):
                hot = True      # there is no need to go further: it is already known
                break
    finally:
        stop.set()
        for t in threads:
            t.join(5)
    now = sensors.live().get("slowed")
    return {"bad": bad[0], "top": top, "hot": hot, "slowed": max(0, (now or 0) - (before.get("slowed") or 0)), "sums": count[0]}


@action("doctor_ram", "user")
def _ram(ctx, _args):
    ctx.say("dr.ram")
    return ram(ctx, 0.6, 2)


@action("doctor_cpu", "user")
def _cpu(ctx, _args):
    ctx.say("dr.cpu")
    return cpu(ctx)


# ------------------------------------------------------------------------------------------------------------------ the whole picture
@action("doctor_look", "user")
def look(ctx, _args):
    """[{part, state, why: [{k, a}], do: [..]}], the worst first."""
    import battery
    import clock
    import disks
    import net
    import repair
    import sensors
    ctx.say("dr.looking")
    with ThreadPoolExecutor(5) as pool:
        jobs = {n: pool.submit(f) for n, f in (("now", sensors.live), ("disks", disks.listing), ("events", lambda: repair.scan(ctx, {})), ("battery", battery.state), ("clock", clock.state), ("net", net.here))}
        got = {}
        for n, j in jobs.items():
            try:
                got[n] = j.result()
            except Exception:      # a sensor that fails does not leave the person without the rest
                got[n] = None
    return {"rows": judge(got), "events": (got["events"] or {}).get("events", [])[:30]}


def judge(got):
    """From what was measured to what it means. Apart, so that it can be tested with PCs that we do not have."""
    parts = {p: {"part": p, "state": "good", "why": [], "do": []} for p in PARTS}

    def say(part, state, key, do=(), **a):
        p = parts[part]
        p["state"] = min(p["state"], state, key=ORDER.get) if p["state"] != "unknown" else state
        p["why"].append({"k": key, "a": a, "level": state})
        p["do"] += [d for d in do if d not in p["do"]]
    now, t0 = got.get("now") or {}, time.time()
    recent = [e for e in (got.get("events") or {}).get("events", []) if t0 - e["when"] < 45 * DAY]

    def many(*families, kinds=()):
        return sum(e["times"] for e in recent if e["family"] in families and (not kinds or e["kind"] in kinds))
    # heat and fans
    hot = [t for t in now.get("temps", []) if t.get("state") in ("hot", "high") or t.get("max") and t["c"] >= t["max"] - 12]
    for t in hot:
        say("cooling", "bad" if t.get("max") and t["c"] >= t["max"] - 5 else "watch", "dr.hot", ("do.heat",), name=t["name"], c=t["c"])
    hours = (now.get("uptime") or 0) / 3600
    if (now.get("slowed") or 0) > 200 and hours and now["slowed"] / hours > 100:
        say("cooling", "bad" if now["slowed"] / hours > 1000 else "watch", "dr.slowed", ("do.heat", "do.paste"), n=now["slowed"], hours=round(hours))
    for f in now.get("fans", []):
        if f.get("rpm") == 0 and any(t["c"] >= 75 for t in now.get("temps", [])):
            say("cooling", "bad", "dr.fan", ("do.fan",), name=f["name"])
    if many("heat"):
        say("cooling", "watch", "dr.heatlog", ("do.heat",), n=many("heat"))
    # processor and memory: only their own errors accuse them
    if many("cpu", kinds=("cpu", "screen", "panic")):
        say("cpu", "bad" if many("cpu", kinds=("cpu", "screen", "panic")) > 2 else "watch", "dr.cpulog", ("do.heat", "do.clock", "test.cpu"), n=many("cpu", kinds=("cpu", "screen", "panic")))
    if many("cpu", kinds=("corrected",)) > 20:
        say("cpu", "watch", "dr.corrected", ("test.cpu", "test.ram"), n=many("cpu", kinds=("corrected",)))
    if many("ram", kinds=("ram",)):
        say("ram", "bad", "dr.ramlog", ("test.ram", "do.ram"), n=many("ram", kinds=("ram",)))
    elif many("ram"):
        say("ram", "watch", "dr.ramscreen", ("test.ram",), n=many("ram"))
    # disks
    for d in got.get("disks") or []:
        for w in d.get("why") or []:
            say("disk", "bad" if d["state"] == "bad" else "watch", "dr.disk", ("do.backup", "go.disks"), name=d["name"], why={"key": w["k"], "a": w.get("a", {})})
    if many("disk"):
        carried = got.get("battery") or {}          # in a laptop there is no cable to change
        say("disk", "watch", "dr.disklog", ("do.backup", "go.disks", *(() if carried.get("there") or carried.get("laptop") else ("do.cable",))), n=many("disk"))
    # graphics
    if many("gpu"):
        say("gpu", "bad" if many("gpu") > 5 else "watch", "dr.gpulog", ("go.drivers", "do.heat"), n=many("gpu"))
    # electricity
    cuts = many("cut", kinds=("cut",))
    if cuts:
        say("power", "bad" if cuts > 4 else "watch", "dr.cuts", ("do.power",) if not hot else ("do.heat", "do.power"), n=cuts)
    if many("cut", kinds=("button",)):
        say("system", "watch", "dr.button", ("go.repair",), n=many("cut", kinds=("button",)))
    b = got.get("battery") or {}
    if not b.get("there") and b.get("laptop"):
        say("battery", "watch", "bt.gone", ("do.refit",))
    elif not b.get("there"):
        parts.pop("battery")
    elif (b.get("health") or 100) < 50:
        say("battery", "bad", "dr.battery", ("do.battery",), n=b["health"])
    elif (b.get("health") or 100) < 75:
        say("battery", "watch", "dr.battery", (), n=b["health"])
    c = got.get("clock") or {}
    for w in c.get("dead") or []:
        say("clock", "bad", w if isinstance(w, str) else w.get("k", "ck.year"), ("do.cell", "go.clock"))
    n = got.get("net")
    if n is not None and not n:
        say("net", "watch", "nt.link", ("go.net",))
    for x in (now.get("net") or {}).get("links", []):
        if (x.get("bad") or 0) > 1000:
            say("net", "watch", "dr.netbad", ("do.netcable",), name=x["name"], n=x["bad"])
        if x.get("kind") == "cable" and x.get("up") and 0 < (x.get("mbps") or 0) < 1000:
            say("net", "watch", "dr.slowcable", ("do.netcable",), n=x["mbps"])
    # the system itself
    if many("driver", kinds=("screen", "panic")):
        say("system", "watch", "dr.driver", ("go.drivers",), n=many("driver", kinds=("screen", "panic")))
    if many("system", "service"):
        say("system", "watch", "dr.system", ("go.repair",), n=many("system", "service"))
    for name, key in (("events", ("cpu", "ram", "gpu", "power", "system")), ("disks", ("disk",)), ("now", ("cooling",)), ("clock", ("clock",))):
        for k in key:
            if got.get(name) is None and not parts[k]["why"]:
                parts[k]["state"] = "unknown"
    if not now.get("temps") and not parts["cooling"]["why"]:
        parts["cooling"]["state"] = "unknown"
    return sorted(parts.values(), key=lambda p: (ORDER[p["state"]], PARTS.index(p["part"])))
