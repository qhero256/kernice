# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The small battery of the board keeps the hour while the PC is off. When it dies the PC wakes up in another year: pages do not open, programs
complain. Here the hour comes back by itself: from the internet, or, without it, worked out from the last one that was good."""
from __future__ import annotations

import calendar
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


# The last start of Windows. R: which one. B: what the board said, in the hour it keeps (Windows 11 writes it down). F: that Windows did not believe it, and
# went on from the last hour it had seen. Windows 10 does not say so, but it shows: what comes from the board is always half past a second, and the
# other one is not; and between turning off and that start there is not even the time that a PC needs to start. Seen in both, in the cloud.
START = r"""$k='Microsoft-Windows-Kernel-'; $z=[datetime]'1970-01-01'; function half($e){ $e.Properties[6].Value.Ticks % 5000000 -eq 0 }
$g=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName=$k+'General';Id=12,13} -MaxEvents 40); $b=@(Get-WinEvent -FilterHashtable @{LogName='System';ProviderName=$k+'Boot';Id=238} -MaxEvents 1)
if($g.Count -gt 1 -and $g[0].Id -eq 12){ $on=$g[0].Properties[6].Value.ToUniversalTime(); $f=-not (half $g[0])
if($f){ if($g[1].Id -eq 13){ $f=($on-$g[1].Properties[0].Value.ToUniversalTime()).TotalSeconds -lt 3 } else { $f=@($g | Where-Object { $_.Id -eq 12 -and (half $_) }).Count -gt 0 } }
$h=$null; if($b.Count -and $b[0].RecordId -gt $g[0].RecordId -and $b[0].Properties.Count -gt 2){ $h=($b[0].Properties[2].Value.ToUniversalTime()-$z).TotalSeconds }
[pscustomobject]@{R=$g[0].RecordId;B=$h;F=$f} }"""


def board(up, note=None):
    """What the board would say now, by what it said when this start began. None if it is not known.
    Many systems hide it: if the board woke up in the past, they put the last hour they saw, which is all the night behind."""
    if WIN:
        import win
        said = (psj(START, 60) or [{}])[0]
        if note is not None:       # a start is looked at once: a PC that turns off without closing Windows does not write another
            if said.get("R") is None or said["R"] == note.get("start"):
                return None
            note["start"] = said["R"]
        if (said.get("B") or 0) > 0:
            own = win.get(r"HKLM\SYSTEM\CurrentControlSet\Control\TimeZoneInformation", "RealTimeIsUniversal")
            return said["B"] - (0 if own else time.localtime().tm_gmtoff) + up
        return 1 + up if said.get("F") else None       # some hour that could not be: which one, it does not say
    if not LINUX or not has_own():
        return None
    said = re.findall(r"setting system clock to .*\((\d+)\)", run(["journalctl", "-k", "-b", "-g", "setting system clock to", "-o", "cat", "--no-pager"], 10)[1])
    return int(said[-1]) + up if said else None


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
        if 86400 < (board(0) or 0) < 1735689600:      # 2025
            out.append("ck.year")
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
    gaps = note.get("dark", [])[-5:] or [g for g in note.get("gaps", [])[-10:] if g > 600]      # the times that the board forgot it say more; a restart, nothing
    return max(last + (statistics.median(gaps) if gaps else 0) + up, now)


def uptime():
    if WIN:
        import ctypes
        ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        return ctypes.windll.kernel32.GetTickCount64() / 1000
    if LINUX:
        return float((read("/proc/uptime") or "0").split()[0])
    return time.time() - int((re.search(r"sec = (\d+)", run(["sysctl", "-n", "kern.boottime"], 5)[1]) or [0, time.time()])[1])


# Windows comes with a «fast startup» that is not a start: its inside is kept on the disk and goes on where it was, as when it is left asleep there. It
# writes a 27 that says so (1 or 2) and, just before, a 1 with the hour that it took from the board. When the board has forgotten it, there is no such 1:
# it goes on from the hour it was turned off, all the night behind. Seen in Windows 10 and 11, in the cloud.
WAKES = "*[System[Provider[@Name='Microsoft-Windows-Kernel-Boot' or @Name='Microsoft-Windows-Kernel-General'] and (EventID=1 or EventID=27)]]"


def wakes():
    """The last time that Windows came back from the disk: [which one, whether the board had forgotten the hour, when]. None if the last one was a whole start."""
    rows = []
    for x in run(["wevtutil", "qe", "System", "/q:" + WAKES, "/rd:true", "/c:60", "/f:xml"], 30)[1].split("<Event ")[1:]:
        m = [re.search(p, x) for p in (r"<EventID[^>]*>(\d+)<", r"<EventRecordID>(\d+)<", r"SystemTime=['\"]([\d-]+T[\d:]+)", r"Name=['\"](?:BootType|Reason)['\"]>(\w+)<")]
        if all(m):
            rows.append((int(m[0][1]), int(m[1][1]), m[2][1], int(m[3][1], 0)))
    for i, (what, n, at, kind) in enumerate(rows):
        if what == 27:
            took = any(w == 1 and k == 2 and n - r < 40 for w, r, _, k in rows[i + 1:])
            return [n, not took, calendar.timegm(time.strptime(at, "%Y-%m-%dT%H:%M:%S"))] if kind in (1, 2) else None
    return None


def since(note):
    """(which start of the PC this is, the seconds it has been on, whether it is known that the board had forgotten the hour)"""
    from disks import boot_id
    here, up = boot_id(), uptime()
    if not WIN:
        return here, up, False
    import win
    slept, woke = win.asleep()
    if not woke:
        return here, up, False
    old = note.get("woke") or [here, 0, None]
    last = old[2] if old[0] == here else None
    if old[:2] != [here, round(woke)]:       # it woke up: was it from the disk? It is looked at once
        found = wakes()
        if found and found != last:
            last = found
        elif up - woke < 300:       # Windows may not have written it yet
            return f"{here}.{last[0]}" if last else here, up, False
        note["woke"] = [here, round(woke), last]
    if not last:
        return here, up, False
    return f"{here}.{last[0]}", max(0, min(x for x in (up - woke, time.time() - last[2], up) if x >= 0)), last[1] and woke - slept < 600


def zoned(off, t):
    """Windows and Linux on the same PC: one writes the hour of the place in the board and the other reads it as the one of Greenwich. What it is
    wrong by is then the time zone (or the hour of the summer), and the battery is fine."""
    z = abs(time.localtime(t).tm_gmtoff)
    return off is not None and any(x and abs(abs(off) - x) <= 120 for x in (z, z - 3600, z + 3600, 3600))


@action("clock", "root")
def fix(_ctx, args):
    """Puts the hour right. {auto: the look of every start, which does nothing if it is already right}"""
    note, now, began = load(FILE, {}), time.time(), time.monotonic()
    here, up, forgot = since(note)
    new, last, own = note.get("boot") != here, note.get("last", 0), now
    # An hour that was worked out here is worth less than the one of a board that gives one after the last that was really seen: it was put right by somebody
    known = last if note.get("sure", True) or forgot or not has_own() else note.get("from", last)
    lost = now < BORN or new and now < known - 120      # time does not go back while the PC is off: the board forgot it
    if new and not lost:
        own = 1 + up if forgot and now - up > last - 120 else "." not in here and board(up, note) or now
    for _ in range(3):
        t, count = time.time(), time.monotonic()
        off = ask()
        if abs(time.time() - t - (time.monotonic() - count)) < 1:      # if not, somebody put it right meanwhile, and what was asked is of the hour before
            break
    late = time.monotonic() - began
    now, up = time.time(), up + late     # what came before can take its time: the clock is looked at now
    if new and not lost:
        lost = own < known - 15 * 3600 and (off is not None or now - up < last + 2700)      # the system hid it (`last` can be half an hour old). Fewer hours could be the ones of another place
    gap = None
    if off is not None:
        good = now + off
        if new and last and note.get("sure") and good - up >= last:       # both hours are good, also with the battery spent: this is how long it was off
            gap = good - up - last
            note["gaps"] = [*note.get("gaps", []), gap][-20:]
        if abs(off) > (30 if args.get("auto") else 1):
            put(good)
        how = "net"
    elif lost:
        good = guess(note, up, max(now, BORN))
        if good is None:
            raise Refused("err.nohour")
        put(good)
        how = "sum"
        note.setdefault("from", last)
    else:
        good, how = now, "own"
    moved = abs(good - now) > 30
    if lost and new and not (zoned(good - own, good) if off is not None else BORN < own and last - own < 15 * 3600):
        if gap is not None:
            note["dark"] = [*note.get("dark", []), gap][-5:]
        note["backs"] = [*note.get("backs", []), good][-5:]        # without internet, less than a day back could be a time zone too: it is not blamed
    if moved:
        note["fixed"] = [*note.get("fixed", []), {"t": int(good), "by": round(good - now), "how": how}][-20:]
    note.update(last=good, boot=here, sure=how == "net" or how == "own" and note.get("sure", True))       # one that was worked out is not good until somebody says so
    if note["sure"]:
        note.pop("from", None)
    save(FILE, json.dumps(note))
    return {"how": how, "moved": round(good - now) if moved else 0, "right": how == "net", "lost": lost}


def tick():
    """Every look writes down the hour, so there is always a last good one. Costs one small file an hour."""
    from disks import boot_id
    note, now = load(FILE, {}), time.time()
    was, here = note.get("woke"), since(note)[0] if WIN else boot_id()
    if note.get("boot") != here or now < BORN or not note.get("sure"):
        return fix(None, {"auto": True})
    late = not -120 <= now - note.get("last", 0) <= 1800       # also if it was put back with the PC on: that was its owner, or the system
    if late or note.get("woke") != was:
        note["last"] = now if late else note["last"]
        save(FILE, json.dumps(note))
    return None


needs_root("clock", lambda _a: True)
