# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The small battery of the board keeps the hour while the PC is off. When it dies the PC wakes up in another year: pages do not open, programs
complain. Here the hour comes back by itself: from the internet, or, without it, worked out from the last one that was good."""
from __future__ import annotations

import contextlib
import email.utils
import http.client
import json
import os
import re
import socket
import statistics
import struct
import time
from concurrent.futures import ThreadPoolExecutor

from core import BORN, LINUX, MAC, STATE, WIN, Refused, action, load, needs_root, psj, read, run, save, tool

FILE = STATE / "clock.json"
SERVERS = ["time.cloudflare.com", "time.google.com", "pool.ntp.org", "time.windows.com", "time.apple.com"]
PAGES = ["www.google.com", "www.microsoft.com", "www.cloudflare.com", "www.apple.com"]      # by plain HTTP: with the hour wrong no certificate is good


def _ntp(host):
    """The difference with a server of time, in seconds."""
    with contextlib.suppress(OSError, struct.error):
        for family, kind, proto, _, at in socket.getaddrinfo(host, 123, type=socket.SOCK_DGRAM)[:2]:
            with socket.socket(family, kind, proto) as s:
                s.settimeout(2)
                mine = os.urandom(8)
                a, t0 = time.monotonic(), time.time()
                s.sendto(b"\x23" + bytes(39) + mine, at)
                d, _ = s.recvfrom(256)
                took = time.monotonic() - a
                if len(d) >= 48 and d[24:32] == mine and 0 < d[1] < 16 and d[0] >> 6 != 3:      # it answers to what we asked, and it knows the hour itself
                    sec, frac = struct.unpack("!II", d[40:48])
                    sec += 0 if sec & 0x80000000 else 1 << 32      # from 2036 the count starts again
                    return sec + frac / 2**32 - 2208988800 + took / 2 - (t0 + took)
    return None


def _page(host):
    with contextlib.suppress(OSError, http.client.HTTPException, TypeError, ValueError):
        c = http.client.HTTPConnection(host, timeout=4)
        c.request("HEAD", "/", headers={"User-Agent": "Mozilla/5.0"})
        said = c.getresponse().getheader("Date")
        return email.utils.parsedate_to_datetime(said).timestamp() + 0.5 - time.time()
    return None


def ask():
    """What the internet says, if at least two that have nothing to do with each other say the same: the difference in seconds, or None."""
    for who, names, near in ((_ntp, SERVERS, 2), (_page, PAGES, 6)):
        with ThreadPoolExecutor(len(names)) as pool:
            said = sorted(x for x in pool.map(who, names) if x is not None)
        for x in said:
            same = [y for y in said if abs(y - x) <= near]
            if len(same) >= 2:
                off = statistics.median(same)
                if time.time() + off > BORN:
                    return off
    return None


def has_own():
    """The small boards, like the Raspberry, come without a clock of their own: there is no battery to change."""
    return not LINUX or os.path.isdir("/sys/class/rtc") and bool(os.listdir("/sys/class/rtc"))


def dead():
    """Signs that the battery of the board is spent: the list of them."""
    out = []
    if LINUX and not has_own():
        return []
    if LINUX:
        if re.search(r"batt_status\s*:\s*dead", read("/proc/driver/rtc")):
            out.append("ck.says")
        text = run(["journalctl", "-k", "-b", "-g", "setting system clock to|low voltage|battery", "-o", "cat", "--no-pager"], 10)[1]
        m = re.search(r"setting system clock to (\d{4})-", text)
        if m and int(m[1]) < 2025:
            out.append("ck.year")
        if re.search(r"rtc.*(?:low voltage|battery.*(?:low|dead)|date/time (?:is )?invalid)", text, re.I) and "ck.says" not in out:
            out.append("ck.says")
    elif WIN:
        rows = psj("Get-WinEvent -FilterHashtable @{LogName='System';ProviderName='Microsoft-Windows-Kernel-General';Id=1;StartTime=(Get-Date).AddDays(-60)} -MaxEvents 200"
                   " | ForEach-Object { [pscustomobject]@{D=(([datetime]$_.Properties[0].Value)-([datetime]$_.Properties[1].Value)).TotalSeconds} }", 60)
        if sum(1 for r in rows if (r.get("D") or 0) > 30 * 86400) >= 2:      # a PC that wakes up also writes one, with the days it slept: two of a month do not fit in sixty days
            out.append("ck.jumps")
    if sum(t > time.time() - 60 * 86400 for t in load(FILE, {}).get("backs", [])) >= 2:       # with a new battery it is forgotten by itself
        out.append("ck.jumps")
    return sorted(set(out))


def state():
    import machine
    note = load(FILE, {})
    off = ask()
    signs = dead() if not MAC else []
    return {"now": time.time(), "off": off, "net": off is not None, "dead": signs, "own": has_own(), "zone": time.strftime("%z"), "fixed": note.get("fixed", [])[-5:], "laptop": machine.laptop(), "kept": bool(load(STATE / "auto.json", {}).get("on"))}


def put(t):
    """Sets the hour, of the system and of the board."""
    if LINUX:
        time.clock_settime(time.CLOCK_REALTIME, t)
        if tool("hwclock"):
            run(["hwclock", "--systohc"], 30)
        return
    if MAC:
        code, out = run(["date", "-u", time.strftime("%m%d%H%M%Y.%S", time.gmtime(t))], 15)
        if code:
            raise Refused("err.failed", why=out[-160:])
        return
    import ctypes

    import win
    win.privilege("SeSystemtimePrivilege")
    g = time.gmtime(t)
    raw = (ctypes.c_ushort * 8)(g.tm_year, g.tm_mon, (g.tm_wday + 1) % 7, g.tm_mday, g.tm_hour, g.tm_min, g.tm_sec, int(t % 1 * 1000))
    if not ctypes.windll.kernel32.SetSystemTime(ctypes.byref(raw)):
        raise Refused("err.failed", why="SetSystemTime")


def guess(note, up, now):
    """Without internet: the last good hour, plus what the PC is usually off, plus what it has been on. It is never earlier than what was seen."""
    last = note.get("last", 0)
    if not last:
        return None
    gaps = note.get("gaps", [])[-10:]
    return max(last + (statistics.median(gaps) if gaps else 0) + up, now)


def uptime():
    if WIN:
        import ctypes
        ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        return ctypes.windll.kernel32.GetTickCount64() / 1000
    if LINUX:
        return float((read("/proc/uptime") or "0").split()[0])
    return time.time() - int((re.search(r"sec = (\d+)", run(["sysctl", "-n", "kern.boottime"], 5)[1]) or [0, time.time()])[1])


def zoned(off, t):
    """Windows and Linux on the same PC: one writes the hour of the place in the board and the other reads it as the one of Greenwich. What it is
    wrong by is then the time zone (or the hour of the summer), and the battery is fine."""
    z = abs(time.localtime(t).tm_gmtoff)
    return off is not None and any(x and abs(abs(off) - x) <= 120 for x in (z, z - 3600, z + 3600, 3600))


@action("clock", "root")
def fix(_ctx, args):
    """Puts the hour right. {auto: the look of every start, which does nothing if it is already right}"""
    from disks import boot_id
    off = ask()     # it can take a good while: the clock is looked at afterwards
    note, now, up, here = load(FILE, {}), time.time(), uptime(), boot_id()
    lost = now < BORN or note.get("boot") != here and now < note.get("last", 0) - 120      # time does not go back while the PC is off: the board forgot it
    if off is not None:
        good = now + off
        if note.get("boot") != here and note.get("last") and not lost:
            note["gaps"] = [*note.get("gaps", []), max(0, good - up - note["last"])][-20:]
        if abs(off) > (30 if args.get("auto") else 1):
            put(good)
        how = "net"
    elif lost:
        good = guess(note, up, max(now, BORN))
        if good is None:
            raise Refused("err.nohour")
        put(good)
        how = "sum"
    else:
        good, how = now, "own"
    moved = abs(good - now) > 30
    if lost and note.get("boot") != here and not (zoned(off, good) if off is not None else BORN < now and note.get("last", 0) - now < 15 * 3600):
        note["backs"] = [*note.get("backs", []), good][-5:]        # without internet, less than a day back could be a time zone too: it is not blamed
    if moved:
        note["fixed"] = [*note.get("fixed", []), {"t": int(good), "by": round(good - now), "how": how}][-20:]
    note.update(last=good, boot=here, sure=how != "sum")
    save(FILE, json.dumps(note))
    return {"how": how, "moved": round(good - now) if moved else 0, "right": how == "net", "lost": lost}


def tick():
    """Every look writes down the hour, so there is always a last good one. Costs one small file an hour."""
    from disks import boot_id
    note, now = load(FILE, {}), time.time()
    if note.get("boot") != boot_id() or now < BORN or not note.get("sure"):
        return fix(None, {"auto": True})
    if not -120 <= now - note.get("last", 0) <= 1800:       # also if it was put back with the PC on: that was its owner, or the system
        note["last"] = now
        save(FILE, json.dumps(note))
    return None


needs_root("clock", lambda _a: True)
