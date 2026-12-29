#!/usr/bin/env python3
# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Walks through the whole window in a real browser and presses everything. Nothing is ever done to the PC: the server is
the real one, but every answer is invented here, and a look or an action without an invented answer is a failure.
python tests/pages.py [--lang en,es] [--width 1180,400] [--world full] [--os windows] [--page fix/disks] [--shots folder]
--all presses everything in more worlds; --only look,colours,press,around,middle does just that; KERNICE_SLOW=1 says how long each walk takes.
Worlds: full, empty, trouble (things fail halfway), refuse (every action says no), error (nothing can be looked at).
Needs Playwright (only this test does); the browser is its own or the one in KERNICE_CHROME."""
import argparse
import copy
import json
import os
import re
import secrets
import shutil
import signal
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

ROOT = Path(os.environ.get("KERNICE_DIR") or Path(__file__).resolve().parents[1])
STATE = tempfile.mkdtemp(prefix="kernice-pages-")
os.environ["KERNICE_STATE"] = STATE
sys.path.insert(0, str(ROOT / "app"))
import core  # noqa: E402
import server  # noqa: E402

EN = json.loads((ROOT / "ui/lang/en.json").read_text("utf-8"))
MB, GB, TB, NOW, DAY = 1 << 20, 1 << 30, 1 << 40, int(time.time()), 86400
EVIL, LONG, ARAB = "<b class=\"evil\">Bold</b> & \"two\" 'one'", "Extraordinarilylongname" * 5, "محرر الصور العربي"
ODD = [EVIL, LONG, ARAB]
SYSTEMS = ("windows", "linux", "mac")


# ---------------------------------------------------------------------------------------------------------- the invented answers
class No:
    """An action or a look that refuses, with the reason that the real one would give."""
    def __init__(self, key, **a):
        self.key, self.a = key, a


def whys(start):
    return [k[len(start):] for k in EN if k.startswith(start) and f"{k}.why" in EN]


def names(n, more=("LibreOffice", "Steam", "Visual Studio Code", "Mozilla Firefox")):
    return (ODD + [*more, *(f"Program {i}" for i in range(n))])[:n]


def looks(kind, system):
    """What can be looked at, with the same shape as the real one (LOOK in app/server.py)."""
    win, lin, mac, none, bad = system == "windows", system == "linux", system == "mac", kind == "empty", kind == "trouble"
    def of(full, empty, trouble=None):
        return empty if none else trouble if bad and trouble is not None else full
    def os_(w, x, m):
        return w if win else x if lin else m
    path = os_("C:\\Users\\Ana\\" + LONG, "/home/ana/" + LONG, "/Users/ana/" + LONG)
    disk, part, at = os_(("0", "C", "C:\\"), ("sda", "sda1", "/"), ("disk0", "disk3s1", "/"))
    mem = {"total": 16 * GB, "used": of(11 * GB, 0, int(15.8 * GB)), "swap": of(2 * GB, 0), "swap_total": of(8 * GB, 0)}
    if lin:
        mem.update(zram=of(GB, 0), zram_takes=of(300 * MB, 0))
    memory = {"mem": mem, "apps": of([{"name": n, "mem": max(5 * MB, 2 * GB - i * 90 * MB), "swap": 0, "asleep": i in (2, 5), "can": i != 4} for i, n in enumerate(names(60))], [])}
    about = [{"kind": k, "say": s, "said": x} for k, s, x in (("unknown", "can", EVIL), ("unknown", "can", ""), ("driver", "keep", LONG), ("game", "go", ""), ("browser", "can", ARAB), ("trial", "go", ""))]
    start = os_("HKCU|Run|{}", "{}.desktop", "user|{}")
    startup = of([{"id": start.format(n), "name": n, "on": i % 3 != 2, "ram": 0 if i % 4 == 1 else 300 * MB, "root": i % 2 == 0, "said": about[i % 6]["said"], "needed": i in (3, 9), "about": None if i == 7 else about[i % 6]} for i, n in enumerate(names(30))], [])
    apps = of([{"id": f"app{i}", "name": n, "version": None if i == 1 else "1.2.3" + "4" * (i % 3 * 9), "maker": None if i % 5 == 1 else n, "size": None if i % 7 == 2 else i * 97 * MB, "date": None if i % 5 == 2 else f"2026-11-0{1 + i % 9}", "side": "user", "needed": False,
                "said": "", "sorts": [], "about": None if i == 6 else about[i % 6]} for i, n in enumerate(names(80))], [])
    games = of([{"id": f"steam:{i}", "name": n, "shop": ("steam", "epic", "own", "app")[i % 4], "size": None if i % 5 == 1 else i * 9 * GB} for i, n in enumerate(names(14))], [])
    def study(a):
        n = int(str(a.get("id", ":0")).split(":")[-1])
        verdict = "unknown" if none else ("below", "fine", "great", "unknown")[n % 4]
        need = [] if verdict == "unknown" else ["CPU: Intel Core i5-8400", LONG, EVIL, "RAM: 16 GB"]
        return {"game": {"id": a.get("id"), "name": names(14)[n], "shop": "steam", "size": GB}, "verdict": verdict, "checks": [{"k": "ram", "need": 0 if n % 4 == 3 else 16 * GB, "best": 0 if n % 4 == 1 else 32 * GB, "have": 16 * GB, "ok": n % 2 == 0}, {"k": "vram", "need": 8 * GB, "best": 0, "have": 0, "ok": False}],
                "advice": [{"k": "ga.sleep", "a": {"n": 12, "size": 3 * GB}}, {"k": "ga.fits", "a": {}}, {"k": "ga.battery", "a": {}}, {"k": "ga.disk", "a": {"size": 90 * GB}}, {"k": "ga.gpus", "a": {}}, {"k": "ga.lowram", "a": {}}] if n % 2 == 0 and not none else [], "need": {"minimum": need, "recommended": need if n % 2 else []},
                "pc": {"cpu": "Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz", "gpus": [{"name": LONG, "vram": 0}, {"name": "NVIDIA GeForce GTX 1650", "vram": 4 * GB}], "ram": 16 * GB}, "free": 40 * GB, "sleep": [] if n == 3 or none else [{"name": x, "mem": 300 * MB, "pick": i % 2 == 0} for i, x in enumerate(names(12))]}
    state = of("ok", "unknown", "bad")
    whyd = [{"level": 3, "k": "dk.failing", "a": {}}, {"level": 3, "k": "dk.sectors", "a": {"n": 1288}}, {"level": 2, "k": "dk.pending", "a": {"n": 8}}, {"level": 2, "k": "dk.wear", "a": {"n": 91}}, {"level": 2, "k": "dk.hot", "a": {"n": 61}}, {"level": 1, "k": "dk.old", "a": {"n": 41000}}]
    fs = os_("NTFS", "ext4", "APFS")
    drives = [] if none else [
        {"id": disk, "name": "KINGSTON SA400S37240G", "bus": "sata", "size": 240 * 10**9, "ssd": True, "usb": False, "system": True, "said": "", "failing": bad, "sectors": 1288 if bad else 0, "hours": 21000, "temp": 41, "state": state, "why": whyd if bad else [],
         "parts": [{"id": part, "at": at, "label": "", "fs": fs, "size": 200 * GB, "free": 12 * GB, "how": "boot", "waits": bad}, {"id": part + "9", "at": "", "label": LONG, "fs": "", "size": 500 * MB, "free": None, "how": "", "waits": False}]},
        {"id": "1" if win else "sdb" if lin else "disk4", "name": EVIL, "bus": "usb", "size": 2 * TB, "ssd": False, "usb": True, "system": False, "said": "", "failing": False, "sectors": 0, "hours": 0, "temp": None, "state": "warn", "why": whyd[2:4],
         "parts": [{"id": "D" if win else "sdb1", "at": "D:\\" if win else "/media/ana/" + LONG, "label": EVIL, "fs": "exFAT" if win else "ntfs", "size": 2 * TB, "free": 0, "how": "live" if win else "windows", "waits": False}]},
        {"id": "2" if win else "sdc" if lin else "disk5", "name": LONG, "bus": "", "size": 0, "ssd": False, "usb": False, "system": False, "said": "", "failing": False, "sectors": 0, "hours": 0, "temp": None, "state": "unknown", "why": [], "parts": []}]
    live = {"temps": of([{"part": p, "name": n, "c": c, "max": 100 if p != "disk" else 0, "state": s} for p, n, c, s in (("cpu", "Package", 97.5, "hot"), ("gpu", LONG, 71, "warm"), ("board", "acpitz", 40, "ok"), ("disk", EVIL, 38, "ok"), ("battery", "BAT0", 30, "ok"))], []),
            "fans": of([{"name": "CPU", "rpm": 4312}, {"name": "", "rpm": 0}], []), "disks": [{"id": d["id"], "read": 1.5e6, "write": None if i else 2e8, "busy": None if i else 100} for i, d in enumerate(drives)],
            "net": {"links": of([{"name": "wlan0", "kind": "wifi", "up": True, "mbps": 433, "signal": 62, "bad": 0}, {"name": "enp3s0", "kind": "cable", "up": True, "mbps": 100, "signal": None, "bad": 900}, {"name": LONG, "kind": "cable", "up": False, "mbps": 0, "signal": None, "bad": 0}], []), "down": of(5.4e7, None), "up": of(0, None)},
            "battery": of({"pct": 9 if bad else 80, "charging": not bad, "health": 88, "cycles": 312, "watts": 12.5, "temp": 47 if bad else 31}, None), "cpu": of(97.4, None), "mhz": of(3900, 0), "slowed": of(0, 0, 250), "uptime": of(20 * DAY + 4000, 0), "mem": mem}
    battery = of({"there": True, "away": False, "pct": 80, "charging": False, "health": 88, "cycles": 312, "watts": 3.1, "limit": os_(None, 80, None), "steps": os_([60, 80, 100], [], [80, 100]), "can": os_("maybe", "yes", "mac"), "app": "", "habit": 93, "advice": "bt.kept" if lin else "bt.always", "once": False, "tell": True}, {"there": False, "laptop": lin},
                 {"there": True, "away": True, "pct": 0, "charging": False, "health": None, "cycles": None, "watts": None, "temp": 47, "limit": None, "steps": [80, 100], "can": os_("app", "no", "no"), "app": os_("MyASUS", "", ""), "habit": None, "advice": "bt.hot", "once": False, "tell": False})
    clock = of({"now": NOW, "off": 0.4, "net": True, "dead": [], "zone": "-0500", "fixed": [{"t": NOW - 5000, "by": 3 * 365 * DAY, "how": "net"}, {"t": NOW - 9000, "by": -3700, "how": "sum"}], "laptop": True, "kept": True}, {"now": NOW, "off": None, "net": False, "dead": [], "zone": "", "fixed": [], "laptop": False, "kept": False},
               {"now": NOW, "off": 94608000.2, "net": True, "dead": ["ck.year", "ck.jumps"], "zone": "+0530", "fixed": [], "laptop": False, "kept": False})
    module = {"slot": "DIMM_A1", "size": 8 * GB, "type": "DDR4", "form": "SODIMM", "welded": False, "speed": 2667, "maker": "Samsung", "part": "M471A1K43CB1-CTD", "low": False}
    upgrade = {"pc": of(EVIL, ""), "cpu": of("Intel(R) Core(TM) i7-9750H CPU @ 2.60GHz", ""), "gpus": of(["NVIDIA GeForce GTX 1650", LONG], []), "ram": {"have": 16 * GB, "max": of(64 * GB, 0), "slots": of(4, 0), "used": of(2, 0), "modules": of([module, {**module, "slot": LONG, "welded": True}, {**module, "slot": "DIMM_B1", "low": True, "maker": "", "part": ""}, {**module, "slot": "", "size": 0}], [])},
               "disk": {"uefi": True, "m2": of({"all": 2, "free": 1}, None, {"all": 1, "free": 0}), "sata": 4, "list": [{k: d[k] for k in ("name", "size", "ssd", "bus", "state")} for d in drives]},
               "todo": of([{"key": "up.ram.fine", "a": {"have": 16 * GB, "best": 64 * GB}, "level": 0}, {"key": "up.boot", "a": {}, "level": 0}], [{"key": "up.ram.unknown", "a": {}, "level": 0}],
                          [{"key": "up.disk.bad", "a": {"name": EVIL}, "level": 3}, {"key": "up.ssd.m2", "a": {"name": LONG}, "level": 2}, {"key": "up.ssd", "a": {"name": LONG}, "level": 2}, {"key": "up.bits", "a": {}, "level": 2}, {"key": "up.ram.add", "a": {"size": 8 * GB, "kind": "DDR4 SODIMM", "n": 1}, "level": 2}, {"key": "up.ram.swap", "a": {"n": 2, "size": 16 * GB, "kind": "DDR4"}, "level": 1}, {"key": "up.battery", "a": {"n": 41}, "level": 2}, {"key": "up.ram.fixed", "a": {}, "level": 0}, {"key": "up.ram.top", "a": {"have": 16 * GB}, "level": 0}])}
    wall = {"can": False, "why": "wl.mac", "rows": []} if mac else {"can": True, "why": "wl.some" if lin else "", "rows": of([{"id": f"exe:{i}", "name": n, "on": i % 5 != 1} for i, n in enumerate(names(230))], [])}
    boxw = {"how": of(os_("sandbox", "spaces", "sandbox"), os_("machine", "container", "sandbox")), "strong": not mac, "on": not bad, "need": of("", os_("machine", "tools", ""), os_("machine", "allow", "")), "screen": True, "net": not bad}
    when = {"at": {"at": NOW + 7000}, "in": {"in": 60}, "closes": {"closes": EVIL}, "net_quiet": {"net_quiet": 5}, "idle": {"idle": 30}}
    power = {"state": of({"on": False}, {"on": False}, {"on": False, "failed": {"key": "pw.missed", "a": {}, "t": NOW}}), "can": {"what": of(["off", "restart", "sleep", "hibernate", "lock"], []), "when": ["at", "in", "closes", "net_quiet", "idle"]}}
    if bad:
        power["state"] = {"on": True, "what": os_("off", "hibernate", "restart"), "when": when[os_("closes", "in", "idle")], "left": os_(None, 65, None), "last": lin}
    way = {"name": LONG, "lasts": True}
    hands = {"state": {"keyboard": {"can": "panel" if win else "switch", "on": False, **way}, "mouse": {"can": "switch", "on": True, **way}, "sticky": {"can": "install" if lin else "switch", "on": None, "name": EVIL, "lasts": False}, "big": {"can": None, "on": None, "name": "", "lasts": False}} if not none else {k: {"can": None, "on": None, "name": "", "lasts": False} for k in ("keyboard", "mouse", "sticky", "big")},
             "help": os_(["hd.win.login", "hd.win.keyboard", "hd.win.mouse", "hd.win.sticky", "hd.win.settings", "hd.pad", "hd.keys"], ["hd.linux.login", "hd.pad", "hd.keys"], ["hd.mac.login", "hd.mac.menu", "hd.mac.pad"])}
    rules = [{"id": "ram", "on": True, "when": "ram", "value": 15, "do": "squeeze"}, {"id": "game", "on": True, "when": "game", "do": "full"}, {"id": "clean", "on": True, "when": "week", "value": 12, "do": "clean"}, {"id": "disk", "on": False, "when": "disk", "value": 8, "do": "clean"}, {"id": "bat", "on": False, "when": "battery", "do": "save"}]
    more = [{"id": "x1", "on": True, "when": "app", "value": EVIL, "do": "sleep", "names": ODD}, {"id": "x2", "on": True, "when": "month", "value": 0, "do": "drivers"}, {"id": "x3", "on": True, "when": "day", "value": 23, "do": "keep"}]
    tells = [("au.squeezed", {"size": 3 * GB}), ("au.cleaned", {"size": 0}), ("au.checked", {"n": 0}), ("au.kept", {"n": 3}), ("au.drivers", {"n": 2}), ("au.full", {}), ("au.save", {}), ("au.sleep", {}), ("au.decoy", {"name": EVIL}), ("au.guest", {"name": LONG}), ("au.newstart", {"name": ARAB}), ("err.failed", {"why": "OSError: " + LONG}), ("err.busy", {})]
    auto = {"on": of(True, False), "can": of(True, True, not mac), "rules": of(rules + more, rules), "said": of([{"t": NOW - i * 9000, "k": k, "a": a} for i, (k, a) in enumerate(tells) if k in EN], [])}
    tweak = whys("tw.")
    changed = [("boost", tweak[0], {}), ("startup", "start:" + start.format(EVIL), {}), ("startup", "start:" + start.format(LONG), {}), ("boost", "gpu:" + path, {}), ("wall", "wall:" + EVIL, {}), ("net", "nt.dns", {}), ("remove", LONG, {"size": GB, "days": 29}), ("remove", EVIL, {"size": 0, "days": 0}), ("shield", "sh.firewall", {}), ("shield", EVIL, {}), ("pack", "a.zip", {}), ("hands", "hd.mouse", {}), ("stuck", path, {"days": 30})]
    # What the app writes in its diary, with the name that it gives to each change, comes from its own code.
    kinds = {k[3:] for k in EN if k.startswith("hi.")} - {"game"}
    diary = {(m[2], m[1]) for f in (ROOT / "app").glob("*.py") for m in re.finditer(r'(?:journal\(\)\.add|\b(?:set|del)_\w+)\("([\w.]+)",.*"(\w+)"(?:, \w+=\w+)?\)+:?$', f.read_text("utf-8"), re.M) if m[2] in kinds}
    changed += [(g, k, {}) for g, k in sorted(diary - {(g, k) for g, k, _ in changed})]
    history = of([{"group": g, "key": k, "ids": [str(i)], "t": NOW - i * 7000, "n": 1, "size": 0, "side": ("root", "user", "both")[i % 3], **m} for i, (g, k, m) in enumerate(changed)], [])
    offers = [{"now": bad, "name": "memory", "min": 40}, *([{"now": False, "name": "menu", "min": 5}, {"now": False, "name": "virus", "min": 15}] if win else [{"now": False, "name": "packages", "min": 5}] if lin else []), {"now": False, "name": "disk", "min": 60, "part": part, "at": at, "size": 200 * GB}]
    report = {"t": NOW - DAY, "took": 900, "jobs": [{"name": "memory", "ok": True}, {"name": "memory", "ok": False, "bad": 12}, {"name": "disk", "ok": False, "part": part, "error": "err.failed", "a": {"why": EVIL}}, {"name": "check", "part": part, "ok": False, "how": "ill"}]}
    waiting = {"can": not mac, "offers": [] if mac or none else offers, "waits": of([], [], [] if mac else [{"name": "check", "part": part}, {"name": "memory"}]), "report": of({"t": NOW, "took": 9, "jobs": [{"name": "memory", "ok": True}, {"name": "check", "part": part, "ok": False, "how": "done"}]}, None, report)}
    if mac:
        waiting["report"] = None
    past = [{"t": NOW - i * DAY, "down": 9.4e7 / (i + 1), "up": 0 if i == 2 else 1.1e7, "ms": None if i == 3 else 21.4, "jitter": 3.2, "lost": 0, "busy": None if i == 3 else 420.0, "wifi": i % 2 == 0} for i in range(30)]
    net = {"here": of({"dev": "wlan0", "ip": "192.168.1.34", "prefix": 24, "gate": "192.168.1.1", "wifi": True, "virtual": False, "dns": ["1.1.1.1"]}, {}, {"dev": "tun0", "ip": "10.0.0.2", "prefix": 24, "gate": "", "wifi": False, "virtual": True, "dns": []}), "signal": of(31, None, None), "dns": of("Cloudflare", "", ""), "history": of(past, []),
           "proxy": of(None, None, {"at": LONG, "alive": False, "own": True}), "changed": of(["nt.dns", "nt.wifi", "nt.window"], [])}
    modes = {"mode": of("read", "even", "max"), "since": NOW, "did": of(["md.light", "md.quiet", "md.dim", "md.already"], [], ["md.nolight", "md.noquiet", "md.saving", "md.full"]), "battery": of(True, False)}
    cleans = whys("cl.")
    plan = {"boost": of(tweak[:14], []), "clean": of(cleans, []), "size": of(9 * GB, 0), "startup": of([{"id": start.format(n), "name": n, "ram": 0 if i == 1 else 200 * MB} for i, n in enumerate(names(8))], []), "restart": True, "paused": bad and win}
    out = {"hello": {"version": core.VERSION, "os": system, "lang": "en", "langs": [x.stem for x in sorted((ROOT / "ui/lang").glob("*.json"))], "theme": "", "hide_donate": True, "donate_seen": NOW, "uses": 5, "now": time.time(), "playing": "", "changes": len(history)},
           "memory": memory, "new": of({"new": "v9.9.9"}, {"new": ""}, No("err.net")), "keep": {}, "open": {}, "forget": {}, "icon": {"on": True, "can": not none}, "plan": plan,
           "tweaks": of([{"id": k, "on": i % 3 == 0, "level": 1 + i % 3, "restart": i % 4 == 0, "advised": i % 2 == 0} for i, k in enumerate(tweak)], []), "clean": of([{"id": k, "size": 0 if i == 1 else 3**i * MB % (40 * GB), "advised": i % 3 != 2, "group": ("own", "net", "system")[i % 3]} for i, k in enumerate(cleans)], []),
           "disks": drives, "wall": wall, "live": live, "battery": battery, "clock": clock, "upgrade": upgrade, "modes": modes, "box": boxw, "power": power, "hands": hands, "history": history, "auto": auto, "waiting": waiting, "net": net, "apps": apps, "startup": startup, "games": games, "study": study,
           "add": {"id": "own:9", "name": EVIL, "shop": "own", "size": 0}, "turn": lambda a: {"on": bool(a.get("on")), "rules": a.get("rules") or rules}}
    def choose(a):
        kind_ = a.get("kind")
        if bad:
            return {"paths": [], "type": True}          # there is no window for it: it is written by hand
        return {"paths": [] if none else {"folder": [path], "iso": [path + ".iso"], "app": [path + ".exe"], "files": [path + ".txt", path + "2.txt"], "file": [path + ".exe"]}.get(kind_, [path])}
    out["choose"] = choose
    return out


def acts(kind, system):
    """What every action says and how it ends: {name: (events, end)}, or a function of its arguments."""
    win, lin, bad, none = system == "windows", system == "linux", kind == "trouble", kind == "empty"
    def of(full, empty, trouble=None):
        return empty if none else trouble if bad and trouble is not None else full
    def os_(w, x, m):
        return w if win else x if lin else m
    look = looks(kind, system)
    path = os_("C:\\Users\\Ana\\" + LONG, "/home/ana/" + LONG, "/Users/ana/" + LONG)
    fails = [{"id": "x", "key": "err.failed", "a": {"why": "PermissionError: " + EVIL}}, {"id": "y", "why": "OSError: " + LONG}, {"id": "z", "key": "err.denied", "a": {}}]
    def failed(ids, **more):
        return [{**f, "id": i, **more} for f, i in zip(fails, ids)] if bad else []
    mem = look["memory"]["mem"]
    after = {**mem, "used": int(mem["used"] * .6)}
    tweak, raw = whys("tw."), [{"raw": "Reading package lists... Done"}, {"raw": LONG * 3}, {"raw": EVIL}]
    def say(*keys, **a):
        return [{"k": k, "a": a} for k in keys] + [{"p": .4}]
    def boost(a):
        ids = a.get("ids") or []
        return [{"p": .5}], {"done": [] if bad or none else ids, "already": ids if none else [], "failed": failed(ids)}
    def optimize(a):
        ids = a.get("boost") or []
        return say("boost.point") + raw, {"done": ids, "already": [], "failed": failed([*ids[:2], "startup"]), "space": of(3 * GB, 0), "before": mem, "after": after}
    piece = os_(["cooling", "cpu", "ram", "disk", "gpu", "power", "battery", "clock", "net", "system"], ["cooling", "cpu", "ram", "disk", "gpu", "power", "battery", "clock", "net", "system"], ["cooling", "cpu", "ram", "disk", "gpu", "power", "battery", "clock", "net", "system"])
    ill = {"cooling": [("dr.hot", {"name": LONG, "c": 97}), ("dr.slowed", {"n": 250, "hours": 9}), ("dr.fan", {"name": "CPU"}), ("dr.heatlog", {"n": 3})], "cpu": [("dr.cpulog", {"n": 2}), ("dr.corrected", {"n": 40})], "ram": [("dr.ramlog", {"n": 1}), ("dr.ramscreen", {"n": 2})], "disk": [("dr.disk", {"name": EVIL, "why": {"key": "dk.sectors", "a": {"n": 1288}}}), ("dr.disklog", {"n": 7})],
           "gpu": [("dr.gpulog", {"n": 7})], "power": [("dr.cuts", {"n": 4}), ("dr.button", {"n": 1})], "battery": [("dr.battery", {"n": 41}), ("bt.gone", {})], "clock": [("ck.year", {})], "net": [("nt.link", {}), ("dr.netbad", {"name": "enp3s0", "n": 900}), ("dr.slowcable", {"n": 100})], "system": [("dr.driver", {"n": 1}), ("dr.system", {"n": 12})]}
    todo = {"cooling": ["do.heat", "do.paste", "do.fan"], "cpu": ["do.clock", "test.cpu"], "ram": ["test.ram", "do.ram"], "disk": ["do.backup", "go.disks", "do.cable"], "gpu": ["go.drivers", "do.heat"], "power": ["do.power"], "battery": ["do.battery", "do.refit"], "clock": ["do.cell", "go.clock"], "net": ["go.net", "do.netcable"], "system": ["go.repair", "go.drivers"]}
    doctor = {"rows": [{"part": p, "state": ("bad" if i % 2 else "watch") if bad else "unknown" if none else "good", "why": [{"k": k, "a": a, "level": ("bad", "watch", "good")[n % 3]} for n, (k, a) in enumerate(ill[p])] if bad else [], "do": todo[p] if bad else []} for i, p in enumerate(piece)], "events": []}
    advice = {"driver": ["go.drivers", "do.undo_driver"], "ram": ["do.memtest", "do.ram"], "disk": ["do.backup", "rp.disk", "do.cable"], "gpu": ["go.drivers", "do.heat"], "cpu": ["do.heat", "do.clock"], "power": ["go.drivers", "do.power"], "system": ["rp.files", "do.backup"], "app": ["do.reinstall"], "missing": ["do.runtime", "do.reinstall"], "old": ["do.old"], "nomem": ["go.memory"], "service": ["rp.services"], "update": ["rp.update"], "heat": ["do.heat"], "cut": ["do.power", "do.heat"]}
    kinds = [k[3:-4] for k in EN if k.startswith("ev.") and k.endswith(".why")]
    fam = list(advice)
    events = [{"kind": k, "family": fam[i % len(fam)], "when": NOW - i * 5000, "what": ("", LONG, EVIL, "nvlddmkm.sys")[i % 4], "code": "0x0000013A" if k == "screen" else "", "name": "KERNEL_MODE_HEAP_CORRUPTION" if k == "screen" else "", "detail": LONG * 3 if i % 3 == 0 else "", "times": 1 if i % 2 else 40, "dates": [NOW - n * 9000 for n in range(1 + i % 7)], "weight": 1 + i % 3, "advice": advice[fam[i % len(fam)]]} for i, k in enumerate(kinds + kinds)]
    fixes = os_("files disk update printer sound clock wmi dns net search icons tools", "packages services home printer clock dns net sound icons", "disk dns sound printer clock search icons").split()
    repair = {"events": of(events, []), "disks": of([], [], [{"name": EVIL, "bad": True, "warn": False, "sectors": 1288}, {"name": LONG, "bad": False, "warn": True, "sectors": 0}]), "repairs": [{"id": k, "side": "root", "every": 0, "min": 1 + i * 9, "state": of(("ok", "can", "needed")[i % 3], "can")} for i, k in enumerate(k for k in fixes if f"rp.{k}" in EN)], "dumps": win, "pc": ""}
    libs = os_([("vc2015.x64", "Visual C++ 2015-2022 (x64)", "install"), ("directx", "DirectX", "install"), ("net35", ".NET Framework 3.5", "install"), ("vc2005.x86", LONG, "install")], [("so:libssl.so.1.1:64", "libssl.so.1.1", "apt"), ("so:" + LONG + ":32", LONG, "gpu")], [])
    missing = {"libs": of([{"id": i, "name": n, "pack": "", "bits": 64, "programs": [EVIL], "for": "" if x else EVIL, "how": h_ if h_ == "install" or f"ms.{h_}" in EN else "own"} for x, (i, n, h_) in enumerate(libs)], []),
               "boot": of([{"id": f"b{i}", "k": k, "a": a, "how": h_} for i, (k, a, h_) in enumerate([("bo.disk", {"at": "/media/ana/" + LONG}, "fix"), ("bo.full", {"size": 12 * MB}, "clean"), ("bo.half", {"name": LONG}, "packages"), ("bo.rescue", {}, "fix"), ("bo.file", {"name": EVIL}, "files"), ("bo.bad", {"n": 3}, "files")])], [])}
    dv = {"sound": [("dv.mute", {}), ("dv.stopped", {}), ("dv.wrong", {"to": EVIL})], "mic": [("dv.off", {"open": os_("ms-settings:privacy-microphone", "", "x-apple.systempreferences:com.apple.preference.security")})], "camera": [("dv.private", {}), ("dv.used", {"name": EVIL})], "bluetooth": [("dv.switch", {}), ("dv.cardoff", {})], "printer": [("dv.queue", {"n": 3}), ("dv.paused", {"name": LONG}), ("dv.notopen", {"name": EVIL})],
          "usb": [("dv.usbbad", {"n": 3}), ("dv.broken", {"name": LONG, "code": 43}), ("dv.readonly", {})], "screen": [("dv.dark", {"name": "eDP-1"}), ("dv.disabled", {"name": LONG})], "wifi": [("dv.firmware", {"why": LONG}), ("dv.nodriver", {"name": EVIL}), ("dv.low", {"n": 21})], "keys": [("dv.slowkeys", {}), ("dv.nofiles", {"name": LONG})]}
    gone = {"sound": "dv.nosound", "mic": "dv.nomic", "camera": "dv.nocam", "printer": "dv.noprinter"}
    dev = {"rows": [{"id": k, "state": "ok" if kind in ("full", "refuse") else "none" if none else ("you" if k in ("mic", "wifi") else "fix"), "why": [] if kind in ("full", "refuse") else [{"k": gone.get(k, "dv.none"), "a": {}, "cure": ""}] if none else [{"k": x, "a": a, "cure": "" if k in ("mic", "wifi") else "x"} for x, a in v]} for k, v in dv.items()]}
    cells = [(0 if i > 200 else 3 if bad and i % 50 == 7 else 2 if i % 40 == 3 else 1) for i in range(240)]
    scan = {"map": [c or 1 for c in cells], "bad": of(0, 0, 5), "where": [], "slow": of(40, 0), "files": of([], [], [path, EVIL]), "mbs": of(143, 0), "whole": False, "took": 90}
    def disk_repair(_a):
        return say("dk.mending", name=EVIL) + raw, of({"boot": False, "fixed": True}, {"boot": False, "fixed": False}, {"boot": True})
    dd = {"id": "d", "name": "Realtek " + LONG, "kind": "net", "code": 0, "driver": {"version": "10.0.19041.1", "date": "2019-06-21", "maker": "Microsoft"}, "state": "ok", "found": None}
    found = {"from": "update", "id": "u1", "name": EVIL, "version": "31.0.15.3623", "date": "2024-05-01", "maker": "NVIDIA", "size": 700 * MB, "old": False}
    drivers = {"devices": of([{**dd, "id": "a", "state": "missing", "driver": None, "found": found}, {**dd, "id": "b", "state": "update", "found": {**found, "id": "u2", "old": True, "size": 0, "date": None}}, {**dd, "id": "c", "state": "wrong", "name": EVIL, "link": "https://example.org/x"}, {**dd, "id": "e", "state": "off", "driver": None}, {**dd, "id": "f", "state": "missing", "driver": None}] + [{**dd, "id": f"k{i}", "name": n} for i, n in enumerate(names(40))], []), "exact": win}
    steps = os_([("point", "all", {}), ("pieces", "all", {}), ("back", "files", {"n": 9}), ("again", "all", {}), ("reset", "files", {})], [("point", "all", {}), ("pieces", "all", {}), ("kernel", "all", {}), ("newcopy", "none", {"name": "Ubuntu 24.04"})], [("safe", "all", {"how": {"key": "rn.safe.apple"}}), ("again", "all", {}), ("recovery", "files", {"how": {"key": "rn.rec.intel"}})])
    if bad and win:
        steps[3] = ("again", "all", {"need": 20 * GB, "have": 3 * GB})
    renew = {"pc": {"called": of(os_("Windows 11 Pro 24H2", "Ubuntu 24.04.1 LTS", "macOS 26.1"), ""), "arch": "x86_64"}, "locked": bad, "first": "back" if win and bad else "again" if system == "mac" else "pieces", "steps": [{"id": i, "keeps": k, "a": a, "can": not (none or bad and n % 2)} for n, (i, k, a) in enumerate(steps)]}
    sign = [(0, "gn.pci.ok", {"name": "KIOXIA"}), (0, "gn.oui.ok", {"name": "Samsung"}), (2, "gn.oui.none", {"name": EVIL}), (1, "gn.turns", {"n": 180}), (1, "gn.notssd", {}), (3, "gn.oui.bad", {"name": LONG}), (2, "gn.usb.box", {"name": "x"}), (0, "gn.usb.ok", {"name": LONG}), (2, "gn.noname", {}), (2, "gn.serial", {"name": "0123456789"}), (3, "gn.toobig", {}), (2, "gn.slowlink", {}), (2, "gn.notrim", {}), (3, "gn.othersize", {"name": EVIL, "size": 64 * GB})]
    def genuine(a):
        n = [d["id"] for d in look["disks"]].index(a.get("id")) if look["disks"] else 0
        verdict = ("fake", "doubt", "unknown")[n % 3] if bad else ("fine", "disk", "unknown")[n % 3]
        return say("gn.asking", name=EVIL), {"id": a.get("id"), "name": EVIL, "brand": "Samsung", "verdict": verdict, "signs": [{"level": x, "k": k, "a": v} for x, k, v in sign] if verdict in ("fake", "doubt") else [], "speed": None if verdict == "unknown" else {"write": 512, "read": 0, "in": 1, "out": 1}, "part": "sda1" if n < 2 else None, "size": 2 * TB}
    def genuine_size(a):
        return say("gn.marking", "gn.looking"), {"needfull": True, "free": 100 * GB} if not a.get("full") and not bad else {"checked": 100 * GB, "lost": 9 if bad else 0, "of": 100, "holds": 14 * GB if bad else None, "verdict": "fake" if bad else "fine", "size": 2 * TB, "stopped": False}
    path_ok = [("nt.link", True, {"wifi": True}), ("nt.signal", not bad, {"n": 31}), ("nt.router", not bad, {"ms": None if bad else 2.4, "lost": 40 if bad else 0}), ("nt.out", not bad, {} if bad else {"ms": 21.6, "jitter": 3.1, "lost": 0}), ("nt.names", not bad, {"servers": ["1.1.1.1", "8.8.8.8"], "alive": True}), ("nt.proxy", not bad, {"at": LONG}), ("nt.page", not bad, {})]
    check = {"fail": "nt.router" if bad else "nt.link" if none else "", "steps": [{"k": "nt.link", "ok": False, "a": {"wifi": False}}] if none else [{"k": k, "ok": ok, "a": a} for k, ok, a in path_ok]}
    did = [{"key": "nt.dns", "on": True, "old": 48.2, "new": 11.7, "who": "Cloudflare"}, {"key": "nt.wifi", "on": True}, {"key": "nt.window", "on": False}]
    speed = {"t": NOW, "down": of(9.4e7, 0, 3.1e5), "up": of(1.1e7, 0, 9e4), "ms": of(21.4, None, 312.0), "jitter": of(3.1, None), "lost": of(0, 0, 12.5), "busy": of(60.0, None, 2100.0), "wifi": bad, "good": {k: not bad for k in ("calls", "hd", "uhd", "games", "busy", "work") if k == "busy" or f"sp.{k}" in EN}}
    home = [{"mac": f"aa:bb:cc:00:00:{i:02x}", "ip": f"192.168.1.{i + 1}", "maybe": i % 4 == 3, "name": (LONG, EVIL, "")[i % 3], "said": ARAB if i == 5 else "", "maker": ("TP-Link", "", LONG)[i % 3], "model": "SM-A505" if i % 5 == 0 else "", "what": w, "hidden": i == 3, "first": NOW - 9 * DAY, "new": bad and i > 1, "gate": i == 0, "me": i == 1} for i, w in enumerate(["router", "computer", "phone", "tv", "printer", "camera", "speaker", "home", "", "tablet", "console", "storage"])]
    lan = {"net": "n1", "gate": of("192.168.1.1", ""), "rows": home if not none else home[1:2], "away": of([{**home[3], "last": NOW - DAY, "mac": "ff:0", "new": False}, {**home[4], "last": 0, "mac": "ff:1", "new": True}], []), "watch": bad, "public": none}
    guards = [("engine", "bad", True, {"name": "Microsoft Defender" if system == "windows" else "ClamAV", "days": 40}), ("firewall", "bad", True, {}), ("ask", "warn", True, {}), ("smart", "warn", True, {}), ("ransom", "info", False, {}), ("junk", "info", True, {}), ("desk", "warn", True, {}), ("autologin", "warn", False, {}), ("forced", "warn", True, {"n": 3, "what": EVIL}), ("oldsystem", "bad", False, {}), ("guest", "warn", True, {}), ("updates", "warn", True, {}), ("preload", "bad", False, {"what": LONG}), ("masters", "warn", False, {"what": EVIL}), ("remote", "info", True, {}), ("keys", "info", False, {"n": 2}), ("core", "warn", True, {}), ("lockdisk", "info", False, {}), ("hosts", "bad", True, {"what": LONG}), ("proxy", "warn", False, {"what": EVIL}), ("decoy", "bad", True, {"n": 2}), ("decoys", "info", True, {}), ("noengine", "bad", True, {})]
    doors = [{"port": p, "what": w, "by": b} for p, w, b in ((21, "ftp", ""), (22, "ssh", "sshd"), (23, "telnet", EVIL), (80, "web", LONG), (445, "files", "System"), (631, "printer", "cupsd"), (5432, "data", "postgres"), (3389, "desk", "svchost.exe"), (11434, "ai", "ollama"), (65535, "other", ""))]
    odd = [{"id": f"o{i}", "name": n, "exe": path if i else "", "place": "x", "cmd": LONG, "points": 2 + i, "why": w} for i, (n, w) in enumerate(((EVIL, ["temp", "copy", "unsigned"]), (LONG, ["mask", "name", "hidden"]), (ARAB, ["miner", "secret", "fetch", "door"])))]
    guard = {"rows": [{"id": k, "level": lv if bad else "good", "fix": f and bad, "a": a} for k, lv, f, a in guards if k != "noengine" and (bad or k not in ("decoy", "decoys", "preload"))] if not none else [{"id": "noengine", "level": "bad", "fix": True, "a": {}}], "odd": odd if bad else [], "doors": of(doors, []), "engine": {"name": of("Microsoft Defender", ""), "on": not bad, "fresh": not bad, "days": None, "last": None, "can": True}, "level": of("good", "bad", "bad")}
    def guard_scan(a):
        if a.get("how") == "before":
            return say("sh.restarting"), {"restart": True}
        hits = [EVIL, LONG] if bad else []
        return say("sh.fetching", "sh.scanning") + [{"k": "sh.found", "a": {"name": n}} for n in hits] + raw, {"found": len(hits), "clean": False, **({"blind": [EVIL, LONG]} if win else {})} if bad else {"found": 0, "clean": True}
    def box_look(a):
        return [], {"path": a.get("path"), "name": LONG + ".exe", "kind": of("program", "document", "installer"), "size": of(3 * MB, 0), "liar": bad, "signed": of("Mozilla Corporation", None, ""), "wall": look["box"], "can": not none}
    left = [{"name": n, "size": 0 if i == 1 else 9 * MB, "stay": bad and i % 2 == 0, "program": bad and i % 3 == 0} for i, n in enumerate(names(30))]
    box_run = say("bx.building") + say("bx.open", name=EVIL) + raw, {"machine": True, "id": "b1"} if win and not bad else {"id": "b1", "took": 4000, "code": 0, "full": bad, "said": LONG if bad else "", "left": [] if none else left if bad else left[:3], "many": bad, "keys": ["x"] if bad else []}
    bits = [{"kind": k, "at": at_, "size": s, "sure": sure, "own": own, "side": "user", "why": "lf.name", **({"name": "Run"} if k == "value" else {})} for k, at_, s, sure, own in (("file", path, 3 * GB, True, False), ("file", os_("C:\\ProgramData\\", "/var/lib/", "/Library/") + EVIL, 0, True, False), ("key", "HKCU\\Software\\" + LONG, 0, False, False), ("value", "HKCU\\Software\\Run", 0, True, False), ("file", path + "/Saves", 9 * MB, False, True))]
    orphans = [{"id": f"or{i}", "kind": "file", "at": path if i % 2 else os_("C:\\", "/opt/", "/Applications/") + EVIL, "title": n, "why": {"k": k, "a": a}, "side": "user", "sure": i % 2 == 0, "size": 0 if i == 1 else 30 * MB * i} for i, (n, (k, a)) in enumerate(zip(names(9), [("or.package", {}), ("or.target", {"at": LONG}), ("or.left", {}), ("or.uninstalled", {"day": "2026-05-01"}), ("or.asleep", {"days": 400}), ("or.menu", {"at": path}), ("or.left", {}), ("or.left", {}), ("or.left", {})]))]
    def stuck(a):
        why = [("sk.open", {"name": EVIL}), ("sk.name", {}), ("sk.long", {}), ("sk.readonly", {}), ("sk.owner", {}), ("sk.locked", {}), ("sk.rodisk", {})] if bad else [("sk.free", {})]
        return [], {"rows": [{"path": p, "folder": i % 2 == 0, "size": 0 if i else GB, "why": [{"k": k, "a": x} for k, x in (why if i or not bad else [("sk.system", {})])], "can": bool(i) or not bad, "who": []} for i, p in enumerate((a.get("paths") or [path]) * (2 if bad else 1))]}
    lost = [{"id": i, "name": n + ".jpg", "path": path if i % 3 else "", "size": 0 if i == 1 else 3 * MB, "kind": "photo", "whole": ("yes", "maybe", "no")[i % 3], "when": NOW - i * DAY if i % 4 else 0, "from": ("index", "trash", "shape")[i % 3]} for i, n in enumerate(names(320))]
    notes = [("ud.trim", {}), ("ud.crypt", {}), ("ud.noraw", {}), ("ud.start", {}), ("ud.nolog", {"name": "ext4"}), ("ud.fs", {"name": EVIL}), ("ud.alive", {}), ("ud.over", {"n": 3}), ("ud.empty", {"n": 2}), ("ud.bad", {"n": 7})]
    deleted = say("ud.trashing", "ud.reading"), {"scan": "s1", "rows": [] if none else lost if not bad else lost[:12], "more": of(4000, 0), "note": [{"k": k, "a": a} for k, a in notes] if bad else []}
    broken = [("md.pieces", {"n": 3}), ("md.frames", {"n": 40}), ("md.cells", {"n": 2}), ("md.pages", {"n": 3, "all": 9}), ("md.model", {"name": EVIL}), ("md.line", {"n": 7}), ("md.wrongname", {"name": "png"}), ("md.elsewhere", {"name": LONG}), ("err.failed", {"why": LONG}), ("md.cut", {}), ("md.inside", {})]
    def mend_look(a):
        return say("md.looking"), {"rows": [{"path": p + str(i), "name": (EVIL, LONG, ARAB, "a.pdf")[i % 4], "kind": "photo", "state": s, "what": [{"k": k, "a": x} for k, x in w], "can": s == "broken"} for p in (a.get("paths") or [path])[:1] for i, (s, w) in enumerate([("broken", broken), ("ok", [("md.fine", {})]), ("hopeless", [("md.zeros", {})]), ("unknown", [("md.nokind", {})])] if not none else [("ok", [("md.fine", {})])])], "more": of(0, 0, 40)}
    def mend(a):
        return say("md.mending") + raw, {"rows": [{"path": p, "out": "" if bad and i % 2 else path + "/fixed", "saved": (100, 60, 3)[i % 3], "notes": [{"k": k, "a": x} for k, x in broken[:5 if bad else 0]]} for i, p in enumerate(a.get("paths") or [])], "more": 0}
    pack = {"files": of(1234, 0), "size": of(9 * GB, 0), "left": of(4 * GB, 0), "same": of(GB, 0), "seconds": 90, "ratio": of(44, 0), "done": of(0, 0, 8 * GB), "disk": "", "live": of(None, None, "pk.cannot" if "pk.cannot" in EN else None)}
    shred = {"files": of(12, 0), "size": of(3 * GB, 0), "links": [], "names": of(names(12), []), "no": of([], [], [path, EVIL]), "where": of("good", "ssd", "copies")}
    weeks = [{"t": NOW - (8 - i) * 7 * DAY, "total": 16 * GB, "ram": 4 * GB + i * GB // 2, "boot": 20 + i, "free": (90 - i) * GB, "disk": 200 * GB} for i in range(8)]
    keep = {"weeks": of(weeks, []), "first": of(weeks[0], None), "now": weeks[-1], "worse": of([], [], [{"key": "kp.boot", "a": {"n": 40, "first": 20, "now": 60}}, {"key": "kp.ram", "a": {"n": 90, "size": 4 * GB}}, {"key": "kp.disk", "a": {"free": 3 * GB}}]), "changed": of([], [], [{"id": k, "side": "root"} for k in tweak[:4]]), "left": []}
    extras = {"can": True, "rows": of([{"id": f"db{i}", "name": n, "group": g, "advised": i % 2 == 0, "back": ("here", "store")[i % 2], "size": 0 if i == 1 else 40 * MB, "mine": 3 * MB if i == 2 else 0} for i, (n, g) in enumerate(zip(names(24), ["trial", "news", "old", "ai", "office", "games", "tools", "maker"] * 3))], [])}
    dump = {"dumps": of([{"code": "0x1A", "name": "MEMORY_MANAGEMENT", "family": "ram", "when": NOW, "driver": "", "about": "", "maker": "", "stack": []}, {"code": "0x116", "name": "VIDEO_TDR_FAILURE", "family": "gpu", "when": NOW, "driver": "nvlddmkm.sys", "about": EVIL, "maker": LONG, "stack": []}], [])}
    def ids(done="done", **more):
        return lambda a: ([{"p": .5}, *raw], {done: [] if bad else a.get("ids") or [], "failed": failed(a.get("ids") or []), **more})
    return {
        "squeeze": (say("mem.squeezing") if "mem.squeezing" in EN else [{"p": .5}], {"before": mem, "after": after, "freed": of(3 * GB, 0)}), "sleep": ([], {"asleep": 1}), "wake": ([], {}), "startup": ([], {}), "startup_add": No("err.noapp") if bad else ([], {"name": EVIL}), "clean": ([{"p": .5}, *raw], {"freed": of(5 * GB, 0)}),
        "boost": boost, "unboost": lambda a: ([], {"done": a.get("ids"), "failed": failed(a.get("ids") or [])}), "optimize": optimize, "resume": ([{"p": .5}], {"done": [], "already": [], "failed": []}), "mode": No("err.lowbattery", n=20) if bad else ([], {"did": ["md.light", "md.quiet"], "mode": "read"}), "clock": No("err.nohour") if bad else ([], {"how": os_("net", "sum", "own"), "moved": 90, "right": True, "lost": False}),
        "battery": No("err.failed", why=EVIL) if bad else ([], {}), "debloat_look": ([], extras), "debloat": ids(), "play": ([{"k": "play.on", "a": {"name": EVIL}}], {"played": of(5400, 0)}), "doctor_look": (say("dr.looking"), doctor), "doctor_ram": (say("dr.ram") if "dr.ram" in EN else [], {"bad": 3 if bad else 0, "tested": 9 * GB, "rounds": 2, "spots": []}),
        "doctor_cpu": (say("dr.cpu"), {"bad": 0, "top": None if none else 97.6, "hot": bad, "slowed": bad, "sums": 9}), "scan_repair": (say("rp.look"), repair), "repair": lambda a: (say("rp.now", name={"key": "rp.files"}) + raw, {"done": [] if bad else a.get("ids"), "failed": failed(a.get("ids") or []), "restart": 1}), "dumps": ([], dump), "missing_look": (say("ms.looking"), missing), "missing_fix": ids(),
        "dev_look": (say("dv.looking"), dev), "dev_fix": lambda a: (say("dv.fixing", why={"key": "dv.mute", "a": {}}), {"done": [] if bad else ["x"], "failed": [{"id": "x", "key": "err.failed", "args": {"why": EVIL}}] if bad else [], "left": [{"k": "dv.wrong", "a": {"to": EVIL}, "cure": ""}] if bad else [], "ask": a.get("id") in ("sound", "mic", "camera")}), "hands": No("hd.install", name=EVIL) if bad else ([], {"on": None, "key": of("hd.panel", "hd.session")}),
        "disk_scan": ([{"k": "dk.reading", "a": {"name": EVIL}}, {"p": .3, "map": cells}, {"p": .6, "map": cells}], scan), "disk_check": (say("dk.checking", name="C:") + raw, {"clean": not bad, "said": ""}), "disk_repair": disk_repair, "disk_tidy": (say("dk.tidying", name="C:"), {"ssd": bad, "size": of(9 * GB, 0), "fine": none, "score": 0}), "disk_speed": (say("dk.writing", "dk.readback"), {"write": of(420, 0, 9), "read": 512, "iops": 12345, "verdict": "slow" if bad else "fine", "usb": none}),
        "disk_cancel": ([], {"undone": 1, "failed": []}), "offline_want": ([], {"waits": []}), "offline_cancel": ([], {}), "offline_virus": ([], {"restart": True}), "offline_seen": ([], {}), "offline_how": (say("dk.checking", name="C"), {}), "scan_drivers": (say("dr.look", "dr.old") if "dr.old" in EN and "{" not in EN["dr.old"] else say("dr.look"), drivers),
        "drivers": lambda a: (say("boost.point") + say("dr.put", name=EVIL) + raw, {"done": [] if bad else [x["id"] for x in a.get("items") or []], "failed": failed([x["id"] for x in a.get("items") or []]), "restart": True}), "renew_look": (say("rn.looking"), renew), "renew": No("err.failed", why=LONG) if bad and lin else (say("rn.comparing") + raw, {"opened": "setup" if win else "apple"} if bad else {"pieces": of(3, 0), "left": of([], [EVIL, "curl"])}),
        "genuine_look": genuine, "genuine_size": genuine_size, "net_check": (say("nt.looking"), check), "net_better": (say("nt.dns") + say("nt.wifi"), {"did": of(did, [], did[2:])}), "net_back": ([], {"done": 1, "failed": [{"id": "x", "key": "err.failed", "a": {"why": "x"}}] if bad else []}),
        "net_speed": ([{"k": "nt.down", "a": {}}, {"p": .3, "rate": 4.4e7}, {"k": "nt.up", "a": {}}, {"p": .8, "rate": 9e5}], speed) if "nt.down" in EN else ([], speed), "lan_look": No("err.nohome") if none and lin else (say("ln.looking"), lan), "lan_name": ([], {}), "lan_watch": ([], {}), "wall": No("err.wallown") if bad else lambda a: ([], {"on": a.get("on")}),
        "guard_look": (say("sh.looking"), guard), "guard_fix": ids(), "guard_decoys": lambda a: ([], {"on": a.get("on")}), "guard_scan": guard_scan, "guard_stop": ids(), "box_look": box_look, "box_run": box_run, "box_keep": lambda a: ([], {"done": a.get("names") or []}), "box_burn": ([], {"gone": True}), "box_on": ([], {"restart": True} if win else {}),
        "remove_plan": ([], {"app": {}, "with": names(4) if bad else [], "orphans": of([], [], ["libfoo", LONG])}), "leftovers": (say("rm.search"), {"app": {}, "items": of(bits, [], bits[:2])}), "remove": (say("rm.now", name=EVIL) + raw, {"removed": not (bad and win), "broken": bad and lin}), "sweep": ([], {"taken": of(3, 0), "freed": of(3 * GB, 0), "failed": failed([path, "b", "c"])}),
        "watch": lambda a: ([], {"watching": True} if a.get("start") else {"new": of([EVIL, LONG], []), "paths": of(312, 0)}), "uninstall": ([], {"how": os_("setup", "folder", "app")}), "undo": ([], {"undone": 0 if bad else 1, "failed": [{"key": "x", "why": EVIL}] if bad else []}), "restore": ([{"p": .5}], {"undone": of(14, 0), "failed": [{"key": tweak[0], "why": EVIL}, {"key": "nt.dns", "why": "err.denied", "a": {}}] if bad else []}),
        "keep_look": (say("kp.looking"), keep), "keep": lambda a: ([], {"done": a.get("again") or a.get("leave") or [], "failed": failed(tweak[:2])}), "auto": No("err.failed", why=EVIL) if bad else ([], {}), "power": No("err.failed", why=EVIL) if bad else ([], {}), "power_cancel": ([], {"cancelled": True}),
        "orphans_look": (say("or.looking"), {"rows": of(orphans, []), "size": 0, "sure": 0}), "orphans_clean": lambda a: (say("or.cleaning"), {"n": 0 if bad else len(a.get("ids") or []), "size": of(GB, 0, 0), "failed": failed(a.get("ids") or [])}), "stuck_look": stuck, "stuck_go": ([], {"gone": [] if bad else [path], "boot": [path] if bad else [], "failed": [{"name": LONG, "key": "err.denied", "a": {}}] if bad else []}),
        "undelete_look": deleted, "undelete": lambda a: (say("ud.saving", n=3), {"n": len(a.get("ids") or []), "size": GB, "to": path, "failed": [EVIL, LONG] if bad else [], "hurt": of(0, 0, 2)}), "mend_look": mend_look, "mend": mend, "pack_look": ([], pack), "pack": (say("pk.packing", "pk.checking"), {"to": path + ".7z", "size": 9 * GB, "left": 4 * GB, "ratio": 44, "files": 12, "skipped": [path, EVIL] if bad else []}),
        "unpack": (say("pk.opening"), {"to": path, "files": of(12, 0), "size": of(GB, 0), "left": [path, EVIL] if bad else []}), "shrink": No("pk.shared", size=GB) if bad else (say("pk.shrinking"), {"before": 9 * GB, "after": 5 * GB, "freed": of(4 * GB, 0)}), "shred_look": ([], shred), "shred": (say("sd.working"), {"files": of(12, 0), "size": of(GB, 0), "shared": [path] if bad else [], "failed": [{"name": path, "why": "OSError: " + EVIL}] if bad else []}),
        "shred_free": (say("sd.free", name="C:"), {"how": "trim"})}


# ------------------------------------------------------------------------------------------------- the server, with nothing real in it
class World:
    """What the window is living in now, and what it has asked for."""
    kind = system = lang = theme = ""
    looks, acts, problems = {}, {}, {}
    seen, held, hold, let = Counter(), set(), False, threading.Event()

    @classmethod
    def turn(cls, kind, system, lang, theme="", all_langs=None):
        cls.kind, cls.system, cls.lang, cls.theme = kind, system, lang, theme
        cls.looks, cls.acts = looks("full" if kind == "error" else kind, system), acts("full" if kind == "error" else kind, system)
        cls.looks["hello"].update(lang=lang, theme=theme)

    @classmethod
    def missing(cls, what, name):
        report("invented", f"{what} «{name}» has no invented answer")
        raise server.Refused("err.unknown")


class Looks(dict):
    def get(self, name, _=None):
        if name not in World.looks:
            World.missing("the look", name)
        def look(a):
            World.seen[f"look {name}"] += 1
            v = World.looks[name]
            if World.kind == "error" and name not in ("hello", "keep", "open"):
                v = No("err.failed", why="OSError: " + EVIL) if len(name) % 2 else No("err.denied")
            v = v(a) if callable(v) else v
            if isinstance(v, No):
                raise server.Refused(v.key, **v.a)
            return copy.deepcopy(v)
        return look


class Job(server.Job):
    """A job that only tells what was written for it. A held one waits until it is stopped or let go."""
    def __init__(self, name, events, end, held):
        self.id, self.name, self.events, self.more = secrets.token_hex(8), name, list(events), threading.Condition()
        self.stop, self.over, self.end = threading.Event(), False, end
        if held:
            threading.Thread(target=self.wait, daemon=True).start()
        else:
            self.finish(end)

    def wait(self):
        World.let.clear()
        while not self.stop.wait(.01) and not World.let.is_set():
            pass
        half = self.name in ("disk_scan", "doctor_ram", "doctor_cpu", "genuine_size", "box_run", "play") and "end" in self.end
        self.finish(self.end if World.let.is_set() or half else {"end": None, "error": "job.stopped", "a": {}})

    def finish(self, end):
        self.over = True
        self.put(end)


def begin(name, args):
    if name not in World.acts:
        World.missing("the action", name)
    World.seen[f"action {name}"] += 1
    v = World.acts[name]
    v = v(args) if callable(v) else v
    refused = isinstance(v, No)
    if World.kind == "refuse" and name not in ("lan_name", "offline_seen"):
        v, refused = No("err.failed", why="OSError: " + EVIL) if len(name) % 2 else No("err.denied"), True
    held = World.hold and name not in World.held
    World.held.add(name)
    job = Job(name, *(([], {"end": None, "error": v.key, "a": v.a}) if refused else (v[0], {"end": copy.deepcopy(v[1])})), held)
    server.JOBS[job.id] = job
    return {"job": job.id}


class Covers:
    """In place of the module of games: a cover for one of every two, and none for the rest."""
    @staticmethod
    def cover(name):
        return ROOT / "ui/binance-pay.jpg" if name[-1:] in "02468" else None


def never(what):
    def no(*a, **_k):
        report("invented", f"something real was asked for: {what} {str(a)[:120]}")
        raise RuntimeError("tests/pages.py never touches the system")
    return no


def serve():
    server.LOOK, server.begin, server.games = Looks(), begin, Covers
    if type(server.LOOK) is not Looks or server.begin is not begin or server.Web.route.__globals__["begin"] is not begin or server.Web.route.__globals__["LOOK"] is not server.LOOK:
        sys.exit("The answers could not be invented: nothing was opened.")
    server.Web.disable_nagle_algorithm = True             # or each answer waits 40 ms for nothing
    web = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Web)
    web.here, web.daemon_threads, web.handle_error = f"http://127.0.0.1:{web.server_port}", True, lambda *_a: None
    threading.Thread(target=web.serve_forever, daemon=True).start()
    return web


def lock():
    """Belt and braces: from now on not even a mistake here could start a program."""
    import subprocess
    subprocess.Popen, os.system = never("a program"), never("a program")
    for m in (core, server):
        for name in ("perform", "run", "ps", "open_url"):
            if hasattr(m, name):
                setattr(m, name, never(name))


# --------------------------------------------------------------------------------------------------------------- inside the window
JS = r"""
(() => {
  const K = window.__k = { flying: new Map(), asked: 0, noise: 0, late: [], n: 0 };
  const real = window.fetch, later = window.setTimeout;
  window.fetch = async (...a) => {
    const id = ++K.n, url = String(a[0]);
    K.flying.set(id, url);
    if (!/\/api\/jobs?$/.test(url)) K.asked++;
    try { const r = await real(...a); await r.clone().arrayBuffer().catch(() => {}); return r; } finally { later(() => K.flying.delete(id), 0); }
  };
  window.setTimeout = (f, ms, ...a) => ms >= 1400 ? (K.late.push([ms, f]), 0) : later(f, ms, ...a);     // what repeats itself waits to be called
  window.setInterval = ((real) => (f, ms, ...a) => ms > 2000 ? 0 : real(f, ms, ...a))(window.setInterval);
  const Sound = window.AudioContext;
  if (Sound) window.AudioContext = class extends Sound { constructor(...a) { super(...a); K.noise++; } };
  const copy = navigator.clipboard && navigator.clipboard.writeText;
  if (copy) navigator.clipboard.writeText = async () => { K.noise++; };
  Element.prototype.requestFullscreen = async () => { K.noise++; };
  addEventListener("hashchange", () => K.noise++);
  const pause = (ms) => new Promise((ok) => later(ok, ms));
  const $$ = (q, e = document) => [...e.querySelectorAll(q)];
  const seen = (e) => e.checkVisibility({ visibilityProperty: true, opacityProperty: false }) && e.getClientRects().length > 0;
  const short = (s) => String(s).replace(/\s+/g, " ").trim().slice(0, 70);
  const own = (e) => [...e.childNodes].filter((n) => n.nodeType === 3 && n.data.trim());

  /** Waits until nothing is being asked, looked for or worked on. "held" is a job that waits to be stopped. */
  K.settle = async (max = 5000) => {
    const start = performance.now();
    for (let still = 0, held = 0; ;) {
      const urls = [...K.flying.values()], spinning = $$(".wait").some(seen), row = $$("#dock .job").length;
      if (!urls.length && !spinning && !row) { if (++still > 1) return ""; } else still = 0;
      if (urls.length && urls.every((u) => u.endsWith("/api/job"))) { if (++held > 12) return "held"; } else held = 0;
      if (performance.now() - start > max) return `after ${max / 1000} s it still ${spinning ? "waits" : row ? "works" : "asks for " + urls}`;
      await pause(still ? 1 : 4);
    }
  };
  /** The page as if it had just been opened. */
  K.fresh = async (hash) => {
    for (const d of $$("dialog")) d.remove();
    $$(".whole").forEach((e) => e.remove());
    $("toast").replaceChildren();
    K.late = [];
    NEWS = null;
    if (location.hash !== "#" + hash) history.replaceState(null, "", "#" + hash);
    go();
    const how = await K.settle();
    K.open();
    return how;
  };
  K.open = () => $$("main details:not([open]), dialog details:not([open])").forEach((d) => { d.open = true; });
  /** What repeats itself by its own, once. */
  K.again = async () => { const all = K.late.splice(0); for (const [ms, f] of all) if (ms < 5000) f(); return await K.settle(); };

  const nameOf = (e) => (e.getAttribute("aria-label") || "").trim() || (e.labels && e.labels.length ? [...e.labels].map((l) => l.innerText).join(" ").trim() : "") || (e.innerText || "").trim() || $$("img", e).map((i) => i.alt).join("") || e.title || "";
  const heading = (e) => { const c = e.closest(".card, .job, dialog, details"); const x = c && c.querySelector("h2, h3, summary"); return x ? short(x.innerText).replace(/\d+/g, "#").slice(0, 30) : ""; };
  /** What can be pressed now. Of the same button repeated in a list, the first ones. */
  K.list = (most = 3) => {
    const top = $$("dialog[open]").pop() || $$(".whole").pop() || $("main") || document.body, count = {}, out = [];
    $$("[data-k]").forEach((e) => e.removeAttribute("data-k"));
    $$("button, input, select, summary, textarea, a[href^='https:'], [tabindex='0']", top).forEach((e) => {
      if (!seen(e) || e.disabled || e.closest("nav")) return;
      const tag = e.tagName.toLowerCase(), type = e.getAttribute("type") || "", row = !!e.closest(".rows, .shelf, .steps"), text = row && !["button", "summary"].includes(tag) || e.className === "sw" || e.classList.contains("game") ? "" : short(nameOf(e)).replace(/[\d.,]+/g, "#");
      const many = tag === "summary" || type === "checkbox" && row, field = ["select", "input", "textarea"].includes(tag) && !["checkbox", "radio"].includes(type), base = `${tag} ${type !== "button" ? type : ""} ${e.getAttribute("role") || ""} ${many ? "·" : text || "·"} | ${many || field ? "" : heading(e)}`.replace(/ +/g, " ").trim(), n = count[base] = (count[base] || 0) + 1;
      if (n > (field ? 1 : e.classList.contains("game") ? most * 2 : most)) return;
      e.dataset.k = out.length;
      out.push({ id: `${base} #${n}`, k: out.length, plain: !!e.closest(".rows, .shelf, .steps, details") || !e.classList.contains("btn"), tag, type, role: e.getAttribute("role") || "", options: tag === "select" ? [...e.options].map((o) => o.value) : [], name: nameOf(e).slice(0, 60) });
    });
    return out;
  };
  /** Starts to look at what a press does. */
  K.watch = () => {
    K.before = [K.asked, K.noise];
    K.moved = [];
    K.eye = new MutationObserver((all) => K.moved.push(...all));
    K.eye.observe(document, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["class", "hidden", "open", "aria-checked", "aria-pressed", "aria-expanded", "style", "data-theme", "value"] });
  };
  K.did = () => {
    const seen = K.moved.concat(K.eye.takeRecords()).filter((m) => !(m.target.closest ? m.target : m.target.parentNode || document.body).closest(".clock"));
    K.eye.disconnect();
    return seen.length + (K.asked - K.before[0]) + (K.noise - K.before[1]);
  };
  /** Writes odd things in every field, or ticks and unticks every box. */
  K.odd = (how) => {
    let n = 0;
    if (how === "tick" || how === "untick") $$("main input[type=checkbox]").filter((e) => seen(e) && !e.disabled && e.checked !== (how === "tick")).forEach((e) => { n++; e.click(); });
    else $$("main input, main textarea").filter((e) => seen(e) && !e.disabled && !["checkbox", "radio", "file"].includes(e.type)).forEach((e) => {
      n++;
      e.value = how === "empty" ? "" : e.type === "number" ? (how === "huge" ? "99999999" : "-1") : e.type === "text" || e.type === "search" || e.type === "password" || e.tagName === "TEXTAREA" ? `<b class="evil">x</b> ${"w".repeat(120)}` : e.value;
      e.dispatchEvent(new Event("input", { bubbles: true }));
      e.dispatchEvent(new Event("change", { bubbles: true }));
    });
    return n;
  };
  K.state = () => { const d = $$("dialog[open]"), a = document.activeElement; return { title: d.length ? short(d[d.length - 1].getAttribute("aria-label") || "").replace(/\d+/g, "#") : "", radios: d.length ? $$("[role=radio]", d[d.length - 1]).length : 0, dialogs: d.length, whole: $$(".whole").length, toasts: $$("#toast p").map((p) => [p.className, short(p.textContent)]), focus: a && a !== document.body && a.isConnected ? a.tagName : "", notes: $$("main .note.bad").length, stop: $$("#dock .job .bar button").filter(seen).length }; };

  /** The point where something is pressed, or what is on top of it. */
  K.spot = (k) => {
    const e = document.querySelector(`[data-k="${k}"]`);
    e.scrollIntoView({ block: "center", inline: "nearest", behavior: "instant" });
    const r = [...e.getClientRects()].find((x) => x.width && x.height), x = r.left + r.width / 2, y = r.top + r.height / 2;
    let hit = document.elementFromPoint(x, y);
    if (hit && hit.closest("#toast")) { document.getElementById("toast").replaceChildren(); hit = document.elementFromPoint(x, y); }       // a message goes away by itself
    return { x, y, under: hit && (e.contains(hit) || hit.contains(e) && hit.closest("label")) ? "" : hit ? where(hit) : "nothing: it is out of the window" };
  };
  /** What can be pressed, looking from now on at what changes; and, after it, all that has to be known. */
  K.ready = (last) => { K.open(); const all = K.list(); if (last) K.watch(); return all; };
  K.after = (most) => { const did = K.did(); K.open(); return { did, ...K.state(), all: K.list(most), bad: K.check() }; };

  // ------------------------------------------------------------------------------------------------------ what a page has to be like
  const starts = new Set(Object.keys(__EN__).map((k) => k.split(".")[0])), KEYS = new RegExp(`(?<![\\w/\\\\.@-])(?:${[...starts].join("|")})(?:\\.[a-z0-9_]+)+(?![\\w/\\\\@-])`, "g");
  const RAW = /\{\w+\}|\bundefined\b|\bNaN\b|\[object |\bnull\b|\bInvalid Date\b|∞|\bInfinity\b/g;
  const paint = document.createElement("canvas").getContext("2d", { willReadFrequently: true }), known = new Map();
  paint.canvas.width = paint.canvas.height = 1;
  const rgba = (c) => {
    if (!known.has(c)) {
      const m = c.match(/^rgba?\((\d+), (\d+), (\d+)(?:, ([\d.]+))?\)$/);
      if (m) known.set(c, [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : +m[4]]);
      else { paint.clearRect(0, 0, 1, 1); paint.fillStyle = c; paint.fillRect(0, 0, 1, 1); const [r, g, b, a] = paint.getImageData(0, 0, 1, 1).data; known.set(c, [r, g, b, a / 255]); }
    }
    return known.get(c);
  };
  const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
  const light = ([r, g, b]) => { const f = (v) => (v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const ratio = (a, b) => { const [x, y] = [light(a), light(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
  /** The colours that can be behind something: one, or the ends of a gradient. */
  const behind = (e) => {
    const layers = [];
    for (let x = e; x; x = x.parentElement) {
      const s = getComputedStyle(x), grad = s.backgroundImage.includes("gradient") ? s.backgroundImage.match(/(?:rgba?|color|oklab|oklch)\([^()]*\)|#[0-9a-f]+/gi) || [] : [];
      if (grad.length) layers.push(grad.map(rgba));
      const c = rgba(s.backgroundColor);
      if (c[3] > 0) layers.push([c]);
      if (c[3] >= 1 || grad.length && grad.every((g) => rgba(g)[3] >= 1)) break;
    }
    let out = [[...rgba(getComputedStyle(document.documentElement).backgroundColor).slice(0, 3), 1]];
    if (rgba(getComputedStyle(document.documentElement).backgroundColor)[3] === 0) out = [[255, 255, 255, 1]];
    for (const l of layers.reverse()) out = l.flatMap((c) => out.map((b) => over(c, b))).slice(0, 8);
    return out;
  };
  const faint = (e) => { let o = 1; for (let x = e; x; x = x.parentElement) o *= +getComputedStyle(x).opacity; return o; };
  K.contrast = () => {
    const out = new Map();
    const judge = (e, colour, text) => {
      const s = getComputedStyle(e), px = parseFloat(s.fontSize), big = px >= 24 || px >= 18.66 && +s.fontWeight >= 700, o = faint(e);
      for (const b of behind(e)) {
        const c = rgba(colour), r = ratio(over([c[0], c[1], c[2], c[3] * o], b), b);
        if (r < (big ? 3 : 4.5) - 0.005) { const id = `${where(e)}: ${r.toFixed(2)}:1`; if (!out.has(id)) out.set(id, ["contrast", `${id} «${short(text).slice(0, 30)}»`]); }
      }
    };
    $$("body *").forEach((e) => {
      if (!seen(e) || e.closest("[disabled], [aria-hidden=true], .li.off, li.off")) return;
      if (own(e).length) judge(e, getComputedStyle(e).color, own(e)[0].data);
      if (e.placeholder && !e.value) judge(e, getComputedStyle(e, "::placeholder").color, e.placeholder);
    });
    return [...out.values()];
  };
  const where = (e) => { const f = (x) => x.tagName.toLowerCase() + (typeof x.className === "string" && x.className.trim() ? "." + x.className.trim().split(/\s+/).join(".") : x.id ? "#" + x.id : ""); const p = e.parentElement; return (p && p !== document.body ? f(p) + " > " : "") + f(e); };
  const still = (e) => { for (let x = e; x && x !== document.body; x = x.parentElement) if (["fixed", "sticky"].includes(getComputedStyle(x).position)) return x; return null; };
  const rolls = (e) => { for (let x = e.parentElement; x && x !== document.body; x = x.parentElement) if (["auto", "scroll", "hidden", "clip"].includes(getComputedStyle(x).overflowX)) return x; return null; };

  K.check = () => {
    const out = [], bad = (kind, text) => out.push([kind, text]), wide = document.documentElement.clientWidth;
    if (document.querySelector(".evil")) bad("html", `a name was drawn as HTML in ${where(document.querySelector(".evil"))}`);
    // the words
    const words = [];
    const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walk.nextNode()) { const n = walk.currentNode, e = n.parentElement; if (n.data.trim() && !["SCRIPT", "STYLE", "NOSCRIPT", "OPTION"].includes(e.tagName) && seen(e)) words.push([n.data, e]); }
    $$("option").forEach((e) => words.push([e.text, e]));
    $$("[aria-label], [title], [placeholder], [alt]").forEach((e) => ["aria-label", "title", "placeholder", "alt"].forEach((k) => e.getAttribute(k) && words.push([e.getAttribute(k), e])));
    words.push([document.title, document.head]);
    for (const [text, e] of words) {
      for (const m of text.matchAll(KEYS)) if (!/\.(exe|dll|so|sys|com|net|org|conf|desktop|json|zip|pdf|x64|x86|app|png|jpg|msi)$/.test(m[0]) || m[0] in __EN__) bad("words", `untranslated: ${m[0]}`);
      if (__INNER__.includes(text.trim()) || /^(wall|start|gpu):/.test(text.trim())) bad("words", `a name of the inside: ${short(text)}`);
      for (const m of text.matchAll(RAW)) bad("words", `«${m[0]}» in: ${short(text)}`);
    }
    const leaves = [];
    for (const [, e] of words) {
      if (!e.isConnected || e === document.head || leaves.some((l) => l.e === e) || e.closest("option, svg") || !own(e).length || !seen(e)) continue;
      const r = document.createRange();
      r.setStartBefore(own(e)[0]);
      r.setEndAfter(own(e).pop());
      const all = [...r.getClientRects()].filter((x) => x.width > 0.5 && x.height > 0.5);
      if (all.length) leaves.push({ e, all, fixed: still(e), roll: rolls(e) });
    }
    // the shape
    if (document.documentElement.scrollWidth > wide + 1) {
      const far = $$("body *").filter((e) => seen(e) && e.getBoundingClientRect().right > wide + 1 && !rolls(e)).sort((a, b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right);
      bad("wide", `the page is ${document.documentElement.scrollWidth - wide} px too wide: ${far.length ? where(far.find((e) => !far.some((x) => x !== e && e.contains(x))) || far[0]) : where((leaves.find((l) => !l.roll && l.all.some((x) => x.right > wide + 1)) || { e: document.body }).e)}`);
    }
    for (const { e, all } of leaves) {
      const box = e.closest("button, .btn, .tag, h1, h2, h3, summary, .tile, .choice > button");
      if (!box) continue;
      const b = box.getBoundingClientRect(), s = getComputedStyle(box);
      if (all.some((x) => x.right > b.right + 1.5 || x.left < b.left - 1.5 || x.bottom > b.bottom + 3 || x.top < b.top - 3)) bad("cut", `text comes out of ${where(box)}`);
      else if (box.matches("button, .btn, .tag") && (box.scrollWidth > box.clientWidth + 1 && s.overflowX !== "visible" || box.scrollHeight > box.clientHeight + 3 && s.overflowY !== "visible")) bad("cut", `text cut in ${where(box)}`);
    }
    for (const { e, all } of leaves) {
      const w = Math.max(...all.map((x) => x.width)), lines = new Set(all.map((x) => Math.round(x.top))).size;
      if (lines > 6 && w < 120) bad("thin", `${lines} lines of a word or two: ${where(e)}`);
    }
    const shown = leaves.slice(0, 260);
    for (let i = 0; i < shown.length; i++) for (let j = i + 1; j < shown.length; j++) {
      const a = shown[i], b = shown[j];
      if (a.fixed !== b.fixed || a.e.contains(b.e) || b.e.contains(a.e) || a.roll !== b.roll) continue;
      if (a.all.some((x) => b.all.some((y) => Math.min(x.right, y.right) - Math.max(x.left, y.left) > 3 && Math.min(x.bottom, y.bottom) - Math.max(x.top, y.top) > Math.min(x.height, y.height) * 0.35))) bad("over", `${where(a.e)} is on top of ${where(b.e)}`);
    }
    // the names and the links
    $$("button, a[href], input, select, summary, textarea, [role=switch], [role=dialog], [role=radiogroup], dialog").forEach((e) => { if (seen(e) && !nameOf(e)) bad("name", `without a name: ${where(e)}`); });
    $$("img").forEach((e) => { if (!e.hasAttribute("alt")) bad("name", `without alt: ${where(e)}`); });
    const ids = $$("[id]").map((e) => e.id), twice = ids.find((x, i) => ids.indexOf(x) !== i);
    if (twice) bad("name", `the id «${twice}» is there twice`);
    $$("a[href^='#']").forEach((e) => { const [a, b] = e.getAttribute("href").slice(1).split("/"); if (!(a in MODULES || ["guide", "home"].includes(a) || WHERE[a] && tabs(WHERE[a]).includes(a)) || a === "guide" && b && !document.getElementById(`gd-${b}`) && !(`gd.${b}` in ENGLISH)) bad("link", `goes nowhere: ${e.getAttribute("href")} in ${where(e)}`); });
    return out;
  };
})();
"""


# --------------------------------------------------------------------------------------------------------------------- what is found
AT, FOUND = {}, {}
INNER = ["mode", "battery", "appx", "zram", "boost", "none", "true", "false", "root", "user"]          # words of the code that nobody has to see alone
KINDS = {"invented": "Not invented, or something real was asked for", "error": "JavaScript or server errors", "html": "Names drawn as HTML", "words": "Words", "wait": "It never ends", "dead": "Buttons that do nothing",
         "press": "Buttons that cannot be pressed", "silent": "It fails and says nothing", "busy": "Jobs", "focus": "The focus is lost", "name": "Names for who cannot see", "link": "Links", "wide": "Wider than the window", "cut": "Text cut", "thin": "Text squeezed in a thread", "over": "Text on top of text", "contrast": "Contrast"}


def report(kind, text):
    """The same thing is told once, with the first place where it happened and how many times it did."""
    same = re.sub(r"«[^»]*»|\d+(\.\d+)?", "#", text) if kind in ("wide", "cut", "thin", "over", "contrast") else text
    first = FOUND.setdefault((kind, same), {"text": text, "at": dict(AT), "n": 0, "pages": Counter()})
    first["n"] += 1
    first["pages"][AT.get("page", "?")] += 1


class Window:
    """The window of Kernice in one world, one language and one width."""
    def __init__(self, browser, web, lang, width, kind, system, theme="", hold=False):
        World.turn(kind, system, lang, theme)
        World.hold, World.held = hold, set()
        AT.clear()
        AT.update(lang=lang, width=width, world=f"{kind}/{system}" + (f"/{theme}" if theme else ""), page="start", press="")
        self.ctx = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme or "light", locale=lang, reduced_motion="reduce")
        self.ctx.add_init_script(f"try {{ sessionStorage.setItem('key', '{server.KEY}'); }} catch {{}}\n" + JS.replace("__EN__", json.dumps(dict.fromkeys(EN, 1))).replace("__INNER__", json.dumps(INNER)))
        self.page, self.web, self.presses, self.offline = self.ctx.new_page(), web, 0, False
        self.page.set_default_timeout(1500)
        self.page.on("pageerror", lambda e: report("error", f"{str(e)[:200]} {(e.stack or '').splitlines()[1:2]}"))
        self.page.on("console", lambda m: self.offline or m.type == "error" and "/api/cover" not in m.location.get("url", "") and report("error", f"console: {m.text[:300]}"))
        self.page.on("response", lambda r: r.status >= 400 and "/api/cover" not in r.url and report("error", f"HTTP {r.status} {r.url[len(web.here):][:80]}"))
        self.page.on("request", lambda r: r.url.startswith((web.here, "data:", "blob:", "about:")) or report("error", f"the window asks for something outside: {r.url[:100]}"))
        self.page.on("dialog", lambda d: (report("dead", f"a window of the browser: {d.message[:80]}"), d.accept()))
        self.load()
        self.modules = self.js("Object.fromEntries(Object.keys(MODULES).map((m) => [m, tabs(m)]))")

    def js(self, code, arg=None):
        return self.page.evaluate(code, arg)

    def load(self):
        self.page.goto("about:blank")
        self.page.goto(self.web.here + "/#guide", timeout=15000)
        self.page.wait_for_selector("#nav a", timeout=8000)

    def routes(self):
        return ["home", *(r for m, tabs in self.modules.items() for r in (m, *(f"{m}/{x}" for x in tabs))), "guide"]

    def settle(self):
        """Waits for everything to end. What is waiting to be stopped is stopped, or let go if it has no button for it."""
        for _ in range(6):
            how = self.js("__k.settle()")
            if how != "held":
                return how and report("wait", how)
            self.check()
            if self.js("(() => { const [a, b] = [...document.querySelectorAll('#dock .job .bar button')].filter((e) => !e.hidden && !e.disabled).reverse(); if (b) b.click(); if (a && a !== b && a.textContent === t('ui.stop') || a && a.textContent === t('play.stop')) { a.click(); return true; } return false; })()"):
                if self.js("new Promise((ok) => setTimeout(async () => ok(await __k.settle(700)), 80))") == "held":
                    report("busy", "«Stop» does not stop it")
                    World.let.set()
            else:
                World.let.set()
        report("wait", "one job after another, and it never ends")

    def fresh(self, hash_):
        AT.update(page=hash_, press="")
        World.let.set()
        try:
            how = self.js("(h) => __k.fresh(h)", hash_)
        except Exception as e:
            if self.js("!!document.getElementById('main')"):
                return report("error", f"the page does not open: {' '.join(str(e).splitlines()[:3])[:200]}")
            self.load()                                   # the page said goodbye: Kernice was «removed»
            how = self.js("(h) => __k.fresh(h)", hash_)
        if how == "held":
            self.settle()
            self.js("__k.open()")
        elif how:
            report("wait", how)
            return how

    def check(self):
        for kind, text in self.js("__k.check()"):
            report(kind, text)

    def step(self, step, last):
        """One thing that a person does. None if what it needs is not there, False if it could not be done and that is already told."""
        what, *more = step
        if last and what not in ("click", "set"):
            self.js("__k.watch()")
        if what in ("click", "set"):
            now = {c["id"]: c for c in self.js("(last) => __k.ready(last)", last)}
            c = now.get(more[0])
            if not c:
                return None
            AT["press"] = (AT["press"] + " > " if AT["press"] else "") + (c["name"].replace("\n", " ") or c["id"])[:40] + (f" = {str(more[1])[:20]}" if what == "set" else "")
            spot = self.page.locator(f'[data-k="{c["k"]}"]')
            try:
                if what == "click":
                    at = self.js("(k) => __k.spot(k)", c["k"])
                    if at["under"]:
                        report("press", f"{c['id']} is under {at['under']}")
                        return False
                    self.page.mouse.click(at["x"], at["y"])
                elif c["tag"] == "select":
                    spot.select_option(more[1])
                else:
                    spot.fill(more[1])
                    spot.press("Tab")
            except Exception as e:
                report("press", f"{c['id']}: {str(e).splitlines()[0][:160]}")
                return False
        elif what in ("yes", "no"):
            AT["press"] += f" > [{what}{more[0] if more and more[0] else ''}]"
            self.js("""([yes, n]) => { const d = [...document.querySelectorAll("dialog[open]")].pop(), r = d.querySelectorAll("[role=radio]"), b = d.querySelectorAll(":scope > .bar button, :scope > .bar > button");
              if (yes) { if (r[n]) r[n].click(); d.querySelectorAll("input:not([type=checkbox]), textarea").forEach((e) => { if (!e.value && !e.disabled) { e.value = e.type === "number" ? 1 : ME.os === "windows" ? "C:\\\\Data" : "/data"; e.dispatchEvent(new Event("input", { bubbles: true })); e.dispatchEvent(new Event("change", { bubbles: true })); } }); } }""", [what == "yes", *(more or [0])])
            bar = self.page.locator("dialog[open]").last.locator("> .bar button")
            try:
                (bar.last if what == "yes" else bar.first).click()
            except Exception as e:
                report("press", f"the button of a question: {str(e).splitlines()[0][:160]}")
                return False
        elif what == "whole":
            for _ in range(12):
                if not self.js("document.querySelectorAll('.whole').length"):
                    break
                self.page.keyboard.press("Escape")
                self.js("new Promise((ok) => setTimeout(ok, 15))")
            else:
                report("press", "Escape does not leave the full screen")
                return False
        elif what == "odd":
            AT["press"] = f"[{more[0]}]"
            if not self.js("(how) => __k.odd(how)", more[0]):
                return False                              # there is nothing like that in this page
        self.settle()
        return True

    def run(self, page, path, most):
        """Does the whole path from a page just opened. Gives what is on the screen, or what «step» says if it could not be done."""
        self.fresh(page)
        self.presses += 1
        for n, step in enumerate(path):
            before = Counter(World.seen)
            if not (done := self.step(step, n == len(path) - 1)):
                return done
        state = self.js("(most) => __k.after(most)", most)
        did = state["did"]
        news = World.seen - before
        if not did and step[0] == "click" and not re.match(r"(input|select|textarea)|button \S* ?radio", step[1]):
            report("dead", step[1])
        for name in news:
            a = World.acts.get(name[7:]) if name.startswith("action ") else None
            if name.startswith("action ") and (World.kind == "refuse" or isinstance(a, No)) and name[7:] not in ("lan_name", "offline_seen") and not state["notes"] and not any(c == "bad" for c, _ in state["toasts"]) and not state["dialogs"]:
                report("silent", f"{name[7:]} says no and nothing is told")
        if step[0] == "no" and not state["dialogs"] and not state["focus"]:
            report("focus", "after a question is closed, the focus is nowhere")
        for kind, text in state["bad"]:
            report(kind, text)
        return state

    def press_all(self, page, most=2):
        """Everything that can be pressed in a page, and what appears after it."""
        self.fresh(page)
        done, asked = set(), set()
        first = self.js("(most) => __k.list(most)", most)
        boxes, fields = any(c["type"] == "checkbox" for c in first), any(c["tag"] in ("input", "textarea") and c["type"] not in ("checkbox", "radio") for c in first)
        def paths(controls, start):
            for c in controls:
                if c["id"] in done:
                    continue
                done.add(c["id"])
                if c["tag"] == "select":
                    yield from ((*start, ("set", c["id"], o)) for o in c["options"][:10 if most > 1 else 0])
                elif c["tag"] in ("input", "textarea") and c["type"] not in ("checkbox", "radio"):
                    yield from ((*start, ("set", c["id"], v)) for v in (("0", "7") if c["type"] == "number" else (EVIL[:20], "e")) if c["type"] in ("number", "text", "search", "password", ""))
                else:
                    yield (*start, ("click", c["id"]))
        todo = list(paths(first, ()))
        for how in [*(("tick", "untick") if boxes else ()), *(("empty", "huge") if fields else ())] if most > 1 else ():
            todo += [(("odd", how), ("click", c["id"])) for c in first if c["tag"] == "button" and not c["plain"]][:6]
        while todo:
            path = todo.pop(0)
            t0 = time.time()
            state = self.run(page, path, most)
            if os.environ.get("KERNICE_SLOW") == "2":
                print(f"   {page}: {time.time() - t0:.2f} {AT['press']} {'' if state else 'NOT DONE'}")
            if state is None:
                report("press", f"what was there is not there any more: {path[-1][1]}")
            if not state:
                continue
            if len(path) > 7:
                continue
            more = []
            if state["whole"]:
                more = [(*path, ("whole",))]
            elif state["dialogs"]:
                if state["title"] not in asked:
                    asked.add(state["title"])
                    more = [(*path, ("no",)), *paths([c for c in state["all"] if c["plain"] or c["role"] or c["tag"] != "button"], path)]
                    more = [p for p in more if p[-1][0] != "click" or " radio " not in p[-1][1]]
                    more += [(*path, ("yes", n)) for n in range(1, min(state["radios"], 6))]
                more.append((*path, ("yes", 0)))
            elif sum(s[0] == "click" for s in path) < 3:
                more = list(paths(state["all"], path))
            todo = more + todo

    # ------------------------------------------------------------------------------------------------------------- the visits
    def look(self, only, shots):
        for page in self.routes():
            if only and not wanted(page, only):
                continue
            lost = self.fresh(page)
            self.check()
            if shots:
                self.page.screenshot(path=str(Path(shots) / f"{AT['lang']}-{AT['width']}-{AT['world'].replace('/', '-')}-{page.replace('/', '-')}.jpg"), type="jpeg", quality=int(os.environ.get("KERNICE_QUALITY", 70)), full_page=True)
            AT["press"] = "the second time it looks by itself"
            how = not lost and self.js("__k.again()")
            if how and how != "held":
                report("wait", how)

    def colours(self, only):
        for page in self.routes():
            if not only or wanted(page, only):
                self.fresh(page)
                for kind, text in self.js("__k.contrast()"):
                    report(kind, text)
        AT.update(page="home", press="donation, a message and the search")
        self.js("(() => { donate(true); toast('Bad', true); toast('Good'); })()")
        for kind, text in self.js("__k.contrast()"):
            report(kind, text)
        self.fresh("home")
        self.page.locator("#find").fill("slow")
        for kind, text in self.js("__k.contrast()"):
            report(kind, text)

    def press(self, only, most):
        for page in self.routes():
            if (not only or wanted(page, only)) and page not in self.modules:
                self.press_all(page, most)

    def around(self):
        """What is in every page: the search, the donation, the theme, the language, the guide by topics."""
        self.each(self.searching, self.donating, self.dressing, self.reading)

    def each(self, *parts):
        for part in parts:
            try:
                part()
            except Exception as e:
                report("press", f"{part.__name__}: {' '.join(str(e).splitlines()[:3])[:200]}")
                self.load()

    def searching(self):
        p = self.page
        self.fresh("home")
        for text, some in (("slow", 1), ("lento", 0), ("disk", 1), ("zzzzqqq", 0), ("<b class=\"evil\">", 0), ("w" * 200, 0), ("ram", 1)):
            AT["press"] = f"search: {text[:20]}"
            p.locator("#find").fill(text)
            self.check()
            n = self.js("document.querySelectorAll('#found a').length")
            if some and not n and AT["lang"] == "en":
                report("dead", f"the search finds nothing for «{text}»")
        AT["press"] = "search: every page by its name"
        for lost in self.js("""Object.keys(MODULES).flatMap(tabs).concat(Object.keys(TROUBLES).map((w) => "w." + w)).filter((x) => {
            const w = x.startsWith("w."), got = search(t(w ? x : `p.${x}`)).slice(0, w ? 3 : 2).map((y) => y.to);
            return !got.includes(w ? TROUBLES[x.slice(2)] : x);
        })"""):
            report("dead", f"the search does not find «{lost}» by its own name")
        for lost in self.js("""Object.keys(MODULES).flatMap(tabs).flatMap((x) => t(`p.${x}.k`).split(" ").filter((w) => w && !search(w).length).map((w) => `${x}: ${w}`))"""):
            report("dead", f"the search finds nothing for a word of its own: {lost}")
        p.locator("#find").fill("ram")
        p.locator("#find").press("ArrowDown")
        p.locator("#find").press("ArrowDown")
        to = self.js("(document.querySelector('#found [aria-selected=true]') || {}).hash || ''")
        p.locator("#find").press("Enter")
        self.settle()
        if not to or self.js("location.hash") != to or not self.js("document.getElementById('found').hidden"):
            report("press", f"Enter in the search does not open what is marked ({to})")
        for key in ("/", "Control+k"):
            self.fresh("home")
            AT["press"] = key
            self.js("document.activeElement.blur()")
            p.keyboard.press(key)
            if self.js("document.activeElement.id") != "find":
                report("focus", f"{key} does not go to the search")

    def donating(self):
        p = self.page
        self.fresh("fast/memory")
        AT["press"] = "the donation"
        p.locator("#heart").click()
        self.check()
        copies = p.locator("dialog[open] .wallet button")
        for n in range(copies.count()):
            copies.nth(n).click()
        if self.js("document.querySelectorAll('#toast p').length") != copies.count() or not copies.count():
            report("dead", "not every address of the donation can be copied")
        self.js("document.getElementById('toast').replaceChildren()")
        p.locator("dialog[open] > .bar button").last.click()
        self.settle()
        if self.js("document.activeElement === document.body"):
            report("focus", "after the donation is closed, the focus is nowhere")
        before = World.seen["look open"]
        p.locator("#heart").click()
        p.locator("dialog[open] .btn.main").first.click()
        self.settle()
        reports = p.locator("#report").is_visible()       # in a narrow window it is not there
        if reports:
            p.locator("#report").click()
            self.settle()
        if World.seen["look open"] != before + 1 + reports:
            report("dead", "the donation or the report do not open their page")

    def dressing(self):
        p = self.page
        for _ in range(2):
            AT["press"], old = "the theme", self.js("getComputedStyle(document.body).backgroundColor")
            p.locator("#theme").click()
            self.settle()
            if self.js("getComputedStyle(document.body).backgroundColor") == old:
                report("dead", "the theme does not change")
        langs = self.js("ME.langs")
        for lang in [x for x in langs if x != AT["lang"]][:2] + [AT["lang"]]:
            AT["press"] = f"language: {lang}"
            p.locator("#lang").select_option(lang)
            self.settle()
            if self.js("document.documentElement.lang") != lang:
                report("dead", f"the language does not change to {lang}")

    def reading(self):
        for topic in [k[3:-5] for k in EN if k.startswith("gd.") and k.endswith(".text")]:
            self.fresh(f"guide/{topic}")
            if not self.js("(k) => { const e = document.getElementById('gd-' + k); return e && e.open; }", topic):
                report("link", f"the guide does not open «{topic}»")
        for odd in ("nothing", "%", "fast/disks", "disks/<b class=evil>", "extras"):
            self.fresh(odd)
            self.check()

    def middle(self):
        """What happens when something is left halfway."""
        self.each(self.leaving, self.reloading, self.closing)

    def dock(self):
        return self.js("[document.querySelectorAll('#dock .job').length, document.querySelectorAll('#toast p').length, document.body.classList.contains('busy')]")

    def leaving(self):
        World.hold = True
        looks_ = [(f"{m}/{x}") for m, tabs in self.modules.items() for x in tabs]
        for page in looks_:                               # a page that looks for something by itself, and is left
            AT.update(page=page, press="left while it was still looking")
            World.held = set()
            how = self.js("(h) => __k.fresh(h)", page)
            if how == "held":
                self.js("(() => { location.hash = '#guide'; })()")
                self.js("new Promise((ok) => setTimeout(async () => ok(await __k.settle()), 60))")
                if self.dock() != [0, 0, False]:
                    report("busy", f"a page that is left while it looks leaves something behind {self.dock()}")

    def reloading(self):
        World.hold, World.held = False, set()
        self.fresh("home")
        World.hold = True
        AT["press"] = "two things at once"
        self.page.locator("main .btn.big").click()
        self.js("__k.settle()")
        if self.dock()[0] != 1 or not self.dock()[2]:
            report("busy", f"while it optimizes nothing is shown {self.dock()}")
        self.js("(() => { location.hash = '#junk'; })()")
        self.js("new Promise((ok) => setTimeout(ok, 120))")
        if not self.dock()[0]:
            report("busy", "what is being done disappears when the page is left")
        AT["press"] = "loaded again in the middle"
        self.page.reload()
        self.page.wait_for_selector("#nav a", timeout=8000)
        self.js("__k.settle()")
        if not self.dock()[0]:
            report("busy", "after loading the window again, what is being done is not shown")
        World.let.set()
        self.settle()
        if self.dock()[0] or self.dock()[2]:
            report("busy", f"it ended and the window does not know {self.dock()}")

    def closing(self):
        World.hold = False
        self.fresh("home")
        AT["press"], self.offline = "Kernice is closed", True
        self.ctx.set_offline(True)
        self.page.locator("main .btn.big").click()
        self.js("__k.settle()")
        if not self.dock()[1]:
            report("silent", "Kernice does not answer and nothing is told")
        self.ctx.set_offline(False)
        self.offline = False

    def close(self):
        World.let.set()
        self.offline = True
        self.ctx.close()


def wanted(page, only):
    return any(page == x or page.split("/")[-1] == x or page.startswith(f"{x}/") for x in only)


def tell(how):
    """Everything that was found, each thing once."""
    for kind, title in KINDS.items():
        here = sorted((f for k, f in FOUND.items() if k[0] == kind), key=lambda f: -f["n"])
        if here:
            print(f"\n{title}: {len(here)}")
        for f in here[:60]:
            at = f["at"]
            print(f"  - {f['text']}\n      {at.get('page')} · {at.get('lang')} · {at.get('width')} px · {at.get('world')}" + (f" · {at['press']}" if at.get("press") else "") + (f" · {f['n']} times, {len(f['pages'])} pages: {', '.join(list(f['pages'])[:6])}" if f["n"] > 1 else ""))
        if len(here) > 60:
            print(f"  … and {len(here) - 60} more")
    print(f"\n{'It fails' if FOUND else 'All good'}: {len(FOUND)} different problems, {how}")
    return 1 if FOUND else 0


def stopped(*_):
    """Someone stops the test: what it knows is told and nothing is left behind."""
    tell("and it was stopped halfway")
    shutil.rmtree(STATE, ignore_errors=True)
    sys.stdout.flush()
    os._exit(1)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    for name, default in (("lang", "en,es"), ("width", "1180,400"), ("world", ""), ("os", ""), ("page", ""), ("shots", ""), ("only", "")):
        p.add_argument(f"--{name}", default=default)
    p.add_argument("--all", action="store_true")
    o = p.parse_args()
    langs, widths, kinds, systems, only = o.lang.split(","), [int(x) for x in o.width.split(",")], [x for x in o.world.split(",") if x], [x for x in o.os.split(",") if x], [x for x in o.page.split(",") if x]
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("It needs Playwright: pip install playwright && playwright install chromium")
    for name in langs:
        if not (ROOT / f"ui/lang/{name}.json").exists():
            sys.exit(f"There is no ui/lang/{name}.json")
    web, start, presses = serve(), time.time(), 0
    # Everything is seen in every language and width. What is pressed is shared out, because it does not depend on them.
    see = [(x, w, k, s) for x in langs for w in widths for k, s in [("full", "windows"), ("trouble", "windows"), ("full", "linux"), ("trouble", "mac")]] + \
          [(langs[n % len(langs)], widths[n // 2 % len(widths)], k, s) for n, (k, s) in enumerate([("empty", "windows"), ("error", "windows"), ("empty", "linux"), ("error", "mac"), ("full", "mac"), ("trouble", "linux"), ("empty", "mac")])]
    do = [("full", "windows"), ("trouble", "linux"), ("refuse", "windows"), ("full", "mac")] + [("trouble", "windows"), ("full", "linux"), ("empty", "linux"), ("trouble", "mac"), ("refuse", "linux"), ("empty", "windows")] * o.all
    def ok(k, s):
        return (not kinds or k in kinds) and (not systems or s in systems)
    if kinds or systems or only:                          # something was chosen: all of it
        some = [(k, s) for k in kinds or ["full", "trouble"] for s in systems or SYSTEMS]
        see = [(x, w, k, s) for x in langs for w in widths for k, s in some if k != "refuse"]
        do = [(x, w, k, s) for x in langs for w in widths for k, s in some if k != "error"]
    else:
        do = [(langs[n % len(langs)], widths[(n + n // 2) % len(widths)], k, s) for n, (k, s) in enumerate(do)]
    if o.shots:
        Path(o.shots).mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        exe = os.environ.get("KERNICE_CHROME") or None
        browser = pw.chromium.launch(executable_path=exe, args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--autoplay-policy=no-user-gesture-required"])
        lock()
        def visit(what, *how, **more):
            nonlocal presses
            if o.only and what not in o.only.split(","):
                return
            t0, w = time.time(), Window(browser, web, *how, **more)
            try:
                yield w
            finally:
                presses += w.presses
                w.close()
                if os.environ.get("KERNICE_SLOW"):
                    print(f"{what:8} {how} {more} {time.time() - t0:.1f} s, {w.presses} presses", flush=True)
        try:
            for how in see:
                for w in visit("look", *how):
                    w.look(only, o.shots)
            for theme in ("light", "dark"):
                for w in visit("colours", langs[0], widths[0], "full", "windows", theme):
                    w.colours(only)
            for how in do:
                for w in visit("press", *how, hold=how[2] == "trouble"):
                    w.press(only, 2 if how in do[:2] or only else 1)
            if not only:
                for n, lang in enumerate(langs):
                    for w in visit("around", lang, widths[n % len(widths)], "full", "windows"):
                        w.around()
                for w in visit("middle", langs[0], widths[0], "full", "linux"):
                    w.middle()
        finally:
            browser.close()
    web.shutdown()
    return tell(f"{len(see)} walks through every page and {presses} presses in {time.time() - start:.0f} s")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stopped)
    signal.signal(signal.SIGINT, stopped)
    try:
        sys.exit(main())
    finally:
        shutil.rmtree(STATE, ignore_errors=True)
