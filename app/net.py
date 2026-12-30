# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The internet: where it fails, how fast it goes and making it better for real. Every improvement is measured before and after, and what does
not make it better is put back. The speed is measured only when somebody asks, because it spends data."""
from __future__ import annotations

import contextlib
import http.client
import ipaddress
import json
import os
import random
import re
import socket
import ssl
import statistics
import string
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from core import LINUX, MAC, USER, WIN, Refused, action, checks, journal, load, needs_root, ok, ps, psj, read, run, save, tool, undoes

if WIN:
    import win

DNS = {"Cloudflare": ["1.1.1.1", "1.0.0.1"], "Google": ["8.8.8.8", "8.8.4.4"], "Quad9": ["9.9.9.9", "149.112.112.112"]}
FAR = [("1.1.1.1", 443), ("8.8.8.8", 443), ("9.9.9.9", 443)]
NAMES = ["www.wikipedia.org", "www.youtube.com", "www.amazon.com", "github.com", "www.microsoft.com", "www.netflix.com", "www.apple.com", "www.reddit.com"]
HISTORY = USER / "speed.json"
INET = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings"


# ------------------------------------------------------------------------------------------------------------------------ where we are
def here():
    """The network this PC goes out through: {ip, prefix, gate, dev, wifi, dns} or nothing if it has none."""
    out = {}
    if LINUX:
        with contextlib.suppress(ValueError, IndexError, KeyError):
            r = min(json.loads(run(["ip", "-j", "-4", "route", "show", "default"], 5)[1] or "[]"), key=lambda r: r.get("metric", 0))
            out = {"dev": r["dev"], "gate": r.get("gateway", "")}
            a = next(x for x in json.loads(run(["ip", "-j", "-4", "addr", "show", "dev", r["dev"]], 5)[1])[0]["addr_info"] if x.get("scope") == "global")
            out.update(ip=r.get("prefsrc") or a["local"], prefix=a["prefixlen"], wifi=any(os.path.exists(f"/sys/class/net/{r['dev']}/{x}") for x in ("wireless", "phy80211")), virtual=not os.path.exists(f"/sys/class/net/{r['dev']}/device"))
            out["dns"] = _linux_dns(r["dev"])
    elif WIN:
        rows = psj("Get-NetRoute -DestinationPrefix '0.0.0.0/0' | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1 | ForEach-Object { $a=Get-NetIPAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4 | Select-Object -First 1;"
                   " $n=Get-NetAdapter -InterfaceIndex $_.ifIndex; [pscustomobject]@{dev=[string]$_.ifIndex;gate=$_.NextHop;ip=$a.IPAddress;prefix=$a.PrefixLength;wifi=($n.NdisPhysicalMedium -eq 9);virtual=[bool]$n.Virtual;"
                   "dns=@((Get-DnsClientServerAddress -InterfaceIndex $_.ifIndex -AddressFamily IPv4).ServerAddresses);name=$n.Name;public=((Get-NetConnectionProfile -InterfaceIndex $_.ifIndex).NetworkCategory -eq 0)} }", 40)
        out = rows[0] if rows else {}
    else:
        t = run(["route", "-n", "get", "default"], 5)[1]
        dev, gate = re.search(r"interface: (\S+)", t), re.search(r"gateway: (\S+)", t)
        if dev:
            a = re.search(r"inet (\S+) netmask 0x(\w+)", run(["ifconfig", dev[1]], 5)[1])
            ports = run(["networksetup", "-listallhardwareports"], 10)[1]
            port = re.search(rf"Hardware Port: (.+)\nDevice: {re.escape(dev[1])}\b", ports)
            out = {"dev": dev[1], "gate": gate[1] if gate else "", "ip": a[1] if a else "", "prefix": bin(int(a[2], 16)).count("1") if a else 24, "name": port[1] if port else "", "wifi": bool(port and "Wi-Fi" in port[1]), "virtual": dev[1].startswith(("utun", "ppp")),
                   "dns": list(dict.fromkeys(re.findall(r"nameserver\[\d+\] : (\d+\.\d+\.\d+\.\d+)", run(["scutil", "--dns"], 5)[1])))}
    return out if out.get("ip") else {}


def _linux_dns(dev):
    got = re.findall(r"\b\d+\.\d+\.\d+\.\d+\b", run(["resolvectl", "dns", dev], 5)[1]) if tool("resolvectl") else []
    return got or [x for x in re.findall(r"^nameserver\s+(\d+\.\d+\.\d+\.\d+)", read("/etc/resolv.conf"), re.M) if not x.startswith("127.")]


def private(ip):
    with contextlib.suppress(ValueError):
        a = ipaddress.ip_address(ip)
        return a.is_private and not a.is_loopback and not a.is_link_local
    return False


# ------------------------------------------------------------------------------------------------------------------------ measuring
def touch(host, port, timeout=1.5):
    """How long it takes to say hello, in ms, or None. Being told «no» is also an answer."""
    t = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout):
            pass
    except ConnectionRefusedError:
        pass
    except OSError:
        return None
    return (time.perf_counter() - t) * 1000


def _echoes(text):
    """The ms of each answer of the ping of Windows, in any language: «time=12ms TTL=117», «время<1мс TTL=117». What it adds up at the end is
    not an answer, and with one ping at a time it would hide the ones that were lost."""
    out = []
    for line in text.splitlines():
        n = re.findall(r"[=<]\s?(\d+(?:[.,]\d+)?)", line)
        if "TTL" in line and len(n) > 1:
            out.append(float(n[-2].replace(",", ".")))
        elif len(n) == 1 and re.search(r"\d\s?[^\W\d_]{1,3}\s*$", line):       # with the new addresses there is no TTL
            out.append(float(n[0].replace(",", ".")))
    return out


def ping(host, times=3, wait=1):
    """The same, for what has no door open (a router): (ms, lost of every 100)."""
    if WIN:
        with ThreadPoolExecutor(times) as pool:      # one after another, Windows takes almost two seconds for each one that is lost
            out = "\n".join(pool.map(lambda _: run(["ping", "-n", "1", "-w", str(wait * 1000), host], wait + 5)[1], range(times)))
    else:
        out = run(["ping", "-c", str(times), "-i", "0.25", "-W" if LINUX else "-t", str(wait if LINUX else times + 1), host], times * wait + 5)[1]
    got = (_echoes(out) if WIN else [float(x.replace(",", ".")) for x in re.findall(r"[=<]\s?(\d+(?:[.,]\d+)?)\s?ms", out)])[:times]
    return (round(statistics.median(got), 1) if got else None), round(100 * (times - len(got)) / times)


def question(name, kind=1, qid=None):
    qid = random.randrange(1, 65536) if qid is None else qid
    return qid, struct.pack("!HHHHHH", qid, 0x0100, 1, 0, 0, 0) + b"".join(bytes([len(p)]) + p.encode() for p in name.rstrip(".").split(".")) + struct.pack("!BHH", 0, kind, 1)


def ask(server, name, timeout=1.5):
    """How long a name server takes to answer, in ms, or None."""
    qid, data = question(name)
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        t = time.perf_counter()
        s.sendto(data, (server, 53))
        while time.perf_counter() - t < timeout:
            got, who = s.recvfrom(4096)
            if who[0] == server and got[:2] == struct.pack("!H", qid):
                return (time.perf_counter() - t) * 1000 if len(got) > 3 and got[3] & 15 in (0, 3) else None      # it exists, or it does not: both are good answers
    return None


def names_time(server):
    """What a name costs with this server, in ms: known names and others nobody has asked for before, as when a page is opened."""
    asked = NAMES + ["".join(random.choices(string.ascii_lowercase, k=12)) + ".com" for _ in range(4)]
    with ThreadPoolExecutor(4) as pool:
        got = [x for x in pool.map(lambda n: ask(server, n), asked) if x is not None]
    return round(statistics.mean(got), 1) if len(got) >= len(asked) - 1 else None


def pulse(times=12):
    """The answer of the internet: {ms, jitter, lost}"""
    host = next((h for h in FAR if touch(*h) is not None), None)
    if not host:
        return None
    got = []
    for _ in range(times):
        got.append(touch(*host))
        time.sleep(0.05)
    good = [x for x in got if x is not None]
    if not good:
        return None
    return {"ms": round(statistics.median(good), 1), "jitter": round(statistics.mean(abs(a - b) for a, b in zip(good, good[1:])) if len(good) > 1 else 0, 1), "lost": round(100 * (times - len(good)) / times)}


def signal():
    import sensors
    with contextlib.suppress(Exception):
        return sensors.wifi_signal()
    return None


def proxy():
    """A proxy put by a program that is no longer there leaves the browser without internet: (address, is there anybody)"""
    at = ""
    if WIN:
        if win.get(INET, "ProxyEnable", 0):
            at = str(win.get(INET, "ProxyServer", ""))
    elif MAC:
        t = run(["scutil", "--proxy"], 5)[1]
        if re.search(r"HTTPSEnable : 1", t):
            at = ":".join(m[1] for m in (re.search(r"HTTPSProxy : (\S+)", t), re.search(r"HTTPSPort : (\d+)", t)) if m)
    elif tool("gsettings") and "manual" in run(["gsettings", "get", "org.gnome.system.proxy", "mode"], 5)[1]:
        g = [run(["gsettings", "get", "org.gnome.system.proxy.https", k], 5)[1].strip().strip("'") for k in ("host", "port")]
        at = ":".join(g) if all(g) and g[1] != "0" else ""
    m = re.search(r"(?:https=)?([\w.-]+):(\d+)", at)
    if not m:
        return None
    return {"at": f"{m[1]}:{m[2]}", "alive": touch(m[1], int(m[2])) is not None, "own": m[1] in ("localhost",) or m[1].startswith("127.")}


@action("net_check", "user")
def check(ctx, _args):
    """Step by step, from the plug to the world: the first one that fails says what is wrong."""
    steps = []

    def put(key, good, **a):
        steps.append({"k": key, "ok": good, "a": a})
        return good
    ctx.say("nt.looking")
    at = here()
    ctx.bar(0.2)
    if not put("nt.link", bool(at), wifi=bool(at.get("wifi"))):
        return {"steps": steps, "fail": "nt.link"}
    if at.get("wifi"):
        s = signal()
        if s is not None:
            put("nt.signal", s >= 40, n=s)
    with ThreadPoolExecutor(2) as pool:      # the router and the world, at once: a few bytes do not get in each other's way
        near, far = pool.submit(ping, at["gate"], 4) if at.get("gate") else None, pool.submit(pulse, 6)
        (ms, lost), out = near.result() if near else (None, 0), far.result()
    ms = ms if ms is not None else next((x for x in (touch(at["gate"], p, 0.8) for p in (80, 443, 53)) if x is not None), None) if at.get("gate") else None
    ctx.bar(0.6)
    if at.get("gate"):
        put("nt.router", ms is not None and ms < 60 and lost < 30 or ms is None and bool(out), ms=ms, lost=lost)      # some routers do not answer: if there is internet they are fine
    put("nt.out", bool(out) and out["lost"] < 20, **(out or {}))
    real = [s for s in at.get("dns", []) if ask(s, NAMES[0]) is not None]
    try:
        socket.getaddrinfo(NAMES[0], 443)
        named = True
    except OSError:
        named = False
    put("nt.names", named, servers=", ".join(at.get("dns", [])), alive=len(real))
    ctx.bar(0.8)
    p = proxy()
    if p:
        put("nt.proxy", p["alive"], at=p["at"])
    put("nt.page", _page())
    ctx.bar(1)
    fail = next((s["k"] for s in steps if not s["ok"]), "")
    return {"steps": steps, "fail": fail}


def _page():
    """A page opens, and it is not the one of a hotel asking to sign in."""
    with contextlib.suppress(OSError, http.client.HTTPException):
        c = http.client.HTTPConnection("connectivitycheck.gstatic.com", timeout=5)
        c.request("GET", "/generate_204")
        return c.getresponse().status == 204
    return False


# --------------------------------------------------------------------------------------------------------------------------- the speed
HOST = "speed.cloudflare.com"
FROM = ((HOST, "/__down?bytes=50000000"), ("proof.ovh.net", "/files/100Mb.dat"))      # whoever does not want to give more leaves its place to the next one


def _down(until, count, stop):
    ctx, n = ssl.create_default_context(), 0
    while time.perf_counter() < until and not stop.is_set():
        host, what = FROM[n % len(FROM)]
        c = http.client.HTTPSConnection(host, timeout=8, context=ctx)
        try:
            c.request("GET", what, headers={"User-Agent": "Mozilla/5.0"})
            r = c.getresponse()
            if r.status != 200:
                n += 1
                time.sleep(0.1)
                continue
            while time.perf_counter() < until and not stop.is_set():
                got = len(r.read(65536))
                if not got:
                    break
                count.append((time.perf_counter(), got))
        except (OSError, http.client.HTTPException):
            n += 1
            time.sleep(0.2)
        finally:
            c.close()


def _up(until, count, stop):
    ctx, piece = ssl.create_default_context(), os.urandom(65536)
    while time.perf_counter() < until and not stop.is_set():
        c = http.client.HTTPSConnection(HOST, timeout=8, context=ctx)
        try:
            c.putrequest("POST", "/__up")
            c.putheader("Content-Length", str(20000000))
            c.putheader("Content-Type", "application/octet-stream")
            c.putheader("User-Agent", "Mozilla/5.0")
            c.endheaders()
            for _ in range(20000000 // 65536):
                if time.perf_counter() > until or stop.is_set():
                    break
                c.send(piece)
                count.append((time.perf_counter(), 65536))
        except (OSError, http.client.HTTPException):
            time.sleep(0.2)
        finally:
            c.close()


def _flow(work, seconds, ctx, a, b, lines=6):
    """(bits per second, delay while it is full) with several lines at a time. The first seconds, while it speeds up, do not count."""
    count, stop, begin = [], threading.Event(), time.perf_counter()
    until, slow = begin + seconds, []
    crew = [threading.Thread(target=work, args=(until, count, stop), daemon=True) for _ in range(lines)]
    for t in crew:
        t.start()
    try:
        while time.perf_counter() < until:
            if ctx.stop.is_set():
                raise Refused("job.stopped")
            x = touch(*FAR[0], 2)
            slow.append(x if x is not None else 2000)
            now = time.perf_counter()
            last = sum(n for t, n in list(count) if t > now - 1)
            ctx.sink({"p": round(a + (b - a) * min(1, (now - begin) / seconds), 3), "rate": last * 8})
            time.sleep(0.25)
    finally:
        stop.set()
    for t in crew:
        t.join(1)
    first = begin + seconds * 0.3
    good = [(t, n) for t, n in count if first <= t <= until]
    return round(sum(n for _, n in good) * 8 / (until - first)) if good else 0, round(statistics.median(slow), 1) if slow else None


@action("net_speed", "user")
def speed(ctx, _args):
    """Download, upload and what the delay does while the line is full, which is what is noticed in games and calls."""
    ctx.say("nt.pulse")
    calm = pulse(15)
    if not calm:
        raise Refused("err.nonet")
    ctx.bar(0.08)
    ctx.say("nt.down")
    down, busy1 = _flow(_down, 8, ctx, 0.08, 0.54)
    ctx.say("nt.up")
    up, busy2 = _flow(_up, 8, ctx, 0.54, 1, 4)
    if not down:
        raise Refused("err.nospeed")
    busy = max(x for x in (busy1, busy2, calm["ms"]) if x is not None)
    row = {"t": int(time.time()), "down": down, "up": up or None, "ms": calm["ms"], "jitter": calm["jitter"], "lost": calm["lost"], "busy": busy, "wifi": bool(here().get("wifi"))}
    save(HISTORY, [*load(HISTORY, []), row][-100:])
    return dict(row, good=good_for(row))


def good_for(r):
    """What this is enough for: what people want to know, instead of a number."""
    m = 1e6
    late, up = r["busy"] - r["ms"], r["up"] or 0
    out = {"calls": r["down"] > 3 * m and up > 2 * m and r["jitter"] < 30, "hd": r["down"] > 6 * m, "uhd": r["down"] > 25 * m, "games": r["ms"] < 60 and r["jitter"] < 15 and r["lost"] < 3,
            "busy": late < 60, "work": up > 10 * m}
    return out if up else {k: v for k, v in out.items() if k not in ("calls", "work")}      # the upload could not be measured: nothing is said of what needs it


def state():
    """For the page: where we are and the last measures."""
    at = here()
    owner = next((n for n, ips in DNS.items() if set(ips) & set(at.get("dns", []))), "")
    return {"here": at, "signal": signal() if at.get("wifi") else None, "dns": owner, "history": load(HISTORY, [])[-30:], "proxy": proxy(), "changed": sorted({r["key"] for r in journal().all() if r["group"] == "net"} | {r["key"] for r in _root_rows()})}


def _root_rows():
    from core import STATE
    return [r for r in load(STATE / "undo.json", []) if r.get("group") == "net"]


# ----------------------------------------------------------------------------------------------------------------------- making it better
def _nm(at):
    """The connection of NetworkManager in use, by its number."""
    return run(["nmcli", "-g", "GENERAL.CON-UUID", "device", "show", at["dev"]], 10)[1].strip() if LINUX and tool("nmcli") else ""


def _nm_get(uuid, field):
    return run(["nmcli", "-g", field, "connection", "show", "uuid", uuid], 10)[1].strip().replace("\\", "")


CARD = r"HKLM\SYSTEM\CurrentControlSet\Services\{}\Parameters\Interfaces\{}"


def _guid(at):
    """The name of a network card of Windows that does not change: its number does, from one start to another."""
    got = psj("[pscustomobject]@{g=[string](Get-NetAdapter -InterfaceIndex $env:K_I).InterfaceGuid}", 30, K_I=str(at["dev"]))
    guid = str(got[0].get("g") or "") if got else ""
    return guid if re.fullmatch(r"\{[0-9A-Fa-f-]{36}\}", guid) else ""


def _chosen(at, now):
    """Somebody chose these name servers: they may be what keeps a child away from some pages, or a filter of the house. They are not ours to change."""
    if any(private(s) and s != at.get("gate") for s in now):
        return True
    if WIN:
        guid = _guid(at)
        return not guid or any(win.get(CARD.format(kind, guid), "NameServer") for kind in ("Tcpip", "Tcpip6"))
    if MAC:
        return bool(at.get("name")) and bool(re.search(r"^[0-9a-fA-F.:]+$", run(["networksetup", "-getdnsservers", at["name"]], 10)[1], re.M))
    uuid = _nm(at)
    return bool(uuid) and (any(_nm_get(uuid, f"{ip}.dns") for ip in ("ipv4", "ipv6")) or _nm_get(uuid, "ipv4.ignore-auto-dns") == "yes")


def _set_dns(at, servers):
    """Changes the name servers of this connection only. False if this PC has no way we know."""
    if WIN:
        guid = _guid(at)
        if not guid:
            return False
        journal().add("nt.dns", "dns", {"at": guid, "old": re.findall(r"\d+(?:\.\d+){3}", str(win.get(CARD.format("Tcpip", guid), "NameServer", "") or ""))}, "net")
        return not ps("Set-DnsClientServerAddress -InterfaceIndex $env:K_I -ServerAddresses ($env:K_S -split ',') -ErrorAction Stop; Clear-DnsClientCache; exit 0", 30, K_I=str(at["dev"]), K_S=",".join(servers))[0]
    if MAC:
        if not at.get("name"):
            return False
        old = re.findall(r"^\d+\.\d+\.\d+\.\d+$|^[0-9a-f:]+$", run(["networksetup", "-getdnsservers", at["name"]], 10)[1], re.M)
        journal().add("nt.dns", "dns", {"at": at["name"], "old": old}, "net")
        return ok(["networksetup", "-setdnsservers", at["name"], *servers], 20)
    uuid = _nm(at)
    if not uuid:
        return False
    journal().add("nt.dns", "dns", {"at": uuid, "dev": at["dev"], "old": [_nm_get(uuid, "ipv4.dns"), _nm_get(uuid, "ipv4.ignore-auto-dns") or "no"]}, "net")
    return ok(["nmcli", "connection", "modify", "uuid", uuid, "ipv4.dns", " ".join(servers), "ipv4.ignore-auto-dns", "yes"], 20) and ok(["nmcli", "device", "reapply", at["dev"]], 30)


@undoes("dns")
def _undns(d):
    if WIN:
        six = re.split(r"[\s,]+", str(win.get(CARD.format("Tcpip6", d["at"]), "NameServer", "") or "").strip()) if not d["old"] else []       # the reset takes these away too, and they were not ours
        to = "-ServerAddresses ($env:K_S -split ',')" if d["old"] else "-ResetServerAddresses"
        code, text = ps(f"$i=(Get-NetAdapter -IncludeHidden | Where-Object InterfaceGuid -eq $env:K_G).ifIndex; if(-not $i){{exit 7}}; Set-DnsClientServerAddress -InterfaceIndex $i {to} -ErrorAction Stop; "
                        "if($env:K_6){Set-DnsClientServerAddress -InterfaceIndex $i -ServerAddresses ($env:K_6 -split ',') -ErrorAction Stop}; Clear-DnsClientCache; exit 0", 40, K_G=d["at"], K_S=",".join(d["old"]), K_6=",".join(x for x in six if x))
        if code == 7:       # a card that is not plugged in now: it is left written for when it comes back
            if win.get(CARD.format("Tcpip", d["at"]), "NameServer") is not None:
                win.put(CARD.format("Tcpip", d["at"]), "NameServer", ",".join(d["old"]), win.SZ)
        elif code:
            raise OSError(text[-160:])
    elif MAC:
        def now():
            return re.findall(r"^[0-9a-fA-F.:]+$", run(["networksetup", "-getdnsservers", d["at"]], 10)[1], re.M)
        code, text = run(["networksetup", "-setdnsservers", d["at"], *(d["old"] or ["empty"])], 20)
        if now() != d["old"] and re.search(rf"^\*?{re.escape(d['at'])}$", run(["networksetup", "-listallnetworkservices"], 10)[1], re.M):      # a network that is not there any more has nothing to put back
            raise OSError(text.strip()[-160:] or f"networksetup {code}")
    else:
        if run(["nmcli", "connection", "show", "uuid", d["at"]], 10)[0]:
            return      # that network is no longer known: nothing to put back
        if not ok(["nmcli", "connection", "modify", "uuid", d["at"], "ipv4.dns", d["old"][0].replace(",", " "), "ipv4.ignore-auto-dns", d["old"][1]], 20):
            raise OSError("nmcli")
        run(["nmcli", "device", "reapply", d["dev"]], 30)


def _wifi_awake(at):
    """The wifi stops sleeping between packets: the answer stops jumping. Costs some battery, so not in one that runs on it."""
    if LINUX:
        uuid = _nm(at)
        if not uuid or not re.search(r"Power save:\s*on\b", run(["iw", "dev", at["dev"], "get", "power_save"], 5)[1], re.I):
            return False
        rid = journal().add("nt.wifi", "nmset", {"at": f"{uuid}|802-11-wireless.powersave", "uuid": uuid, "dev": at["dev"], "field": "802-11-wireless.powersave", "old": _nm_get(uuid, "802-11-wireless.powersave") or "0"}, "net")
        good = ok(["nmcli", "connection", "modify", "uuid", uuid, "802-11-wireless.powersave", "2"], 20) and ok(["iw", "dev", at["dev"], "set", "power_save", "off"], 10)
        if not good and rid:
            journal().undo(ids=[rid])
        return good
    if WIN:
        plan = re.search(r"[0-9a-f-]{36}", run(["powercfg", "/getactivescheme"], 10)[1])
        text = run(["powercfg", "/q", "SCHEME_CURRENT", "19cbb8fa-5279-450e-9fac-8a3d5fedd0c1", "12bbebe6-58d6-4636-95bb-3217ef867c1a"], 15)[1]
        now = re.findall(r"0x([0-9a-f]{8})", text)[-2:]
        if not plan or len(now) < 2 or int(now[0], 16) == 0:
            return False
        head = ["powercfg", "/setacvalueindex", plan[0], "19cbb8fa-5279-450e-9fac-8a3d5fedd0c1", "12bbebe6-58d6-4636-95bb-3217ef867c1a"]
        rid = journal().add("nt.wifi", "many", {"at": "wifi-power", "back": [[*head, str(int(now[0], 16))], ["powercfg", "/setactive", "SCHEME_CURRENT"]], "may_fail": True}, "net")
        good = ok([*head, "0"], 15) and ok(["powercfg", "/setactive", plan[0]], 15)
        if not good and rid:
            journal().undo(ids=[rid])
        return good
    return False


@undoes("nmset")
def _unset(d):
    if ok(["nmcli", "connection", "show", "uuid", d["uuid"]], 10):
        code, text = run(["nmcli", "connection", "modify", "uuid", d["uuid"], d["field"], d["old"]], 20)
        if code:
            raise OSError(text.strip()[-160:] or "nmcli")
        run(["nmcli", "device", "reapply", d["dev"]], 30)
        if d["field"].endswith(".powersave"):
            run(["iw", "dev", d["dev"], "set", "power_save", "on"], 10)     # it was sleeping, or it would not have been touched: not only from the next time it connects


def _tuning():
    """Windows adjusts by itself how much it asks for at a time. Some «optimizers» turn that off, and then a fast line never fills."""
    if not WIN:
        return False
    text = psj("Get-NetTCPSetting -SettingName Internet | ForEach-Object { [pscustomobject]@{a=[string]$_.AutoTuningLevelLocal} }", 30)
    old = text[0].get("a", "") if text else ""
    if old in ("", "Normal"):
        return False
    journal().add("nt.window", "cmd", {"at": "autotuning", "back": ["netsh", "int", "tcp", "set", "global", f"autotuninglevel={old.lower()}"]}, "net")
    return ok(["netsh", "int", "tcp", "set", "global", "autotuninglevel=normal"], 20)


@action("net_better", "root", first="user")
def _better(ctx, args):
    """Measures, changes one thing, measures again, and puts back what did not help."""
    at, out = here(), []
    if not at:
        raise Refused("err.nonet")
    todo = [("nt.dns", _try_dns), ("nt.wifi", _try_wifi), ("nt.window", lambda a, _c: {"on": True} if _tuning() else None), ("nt.queue", _try_queue)]
    for i, (key, work) in enumerate(todo):
        ctx.say(key)
        try:
            got = work(at, args)
        except (OSError, Refused) as e:
            ctx.raw(e)
            journal().undo("net", key)
            got = None
        if got:
            out.append(dict(got, key=key))
        ctx.bar((i + 1) / len(todo))
    return {"did": out}


def _try_dns(at, _args):
    if at.get("virtual"):
        return None      # behind a VPN the names go where it says
    now = [s for s in at.get("dns", []) if s]
    if not now or _managed() or any(s in ips for s in now for ips in DNS.values()):
        return None      # it already has one of the fast ones, or it is not ours to choose
    if _chosen(at, now):
        return None
    old = names_time(now[0])
    with ThreadPoolExecutor(3) as pool:
        new = dict(zip(DNS, pool.map(lambda n: names_time(DNS[n][0]), DNS)))
    good = {n: v for n, v in new.items() if v is not None}
    if not good:
        return None
    best = min(good, key=good.get)
    if old is not None and not (good[best] < old * 0.75 and old - good[best] >= 5):
        return {"on": False, "old": old, "new": good[best], "who": best}
    if not _set_dns(at, DNS[best]):
        journal().undo("net", "nt.dns")
        return None
    time.sleep(1.5)
    try:
        socket.getaddrinfo(NAMES[1], 443)
        again = names_time(DNS[best][0])
    except OSError:
        again = None
    if again is None or old is not None and again > old * 0.9:
        journal().undo("net", "nt.dns")
        return {"on": False, "old": old, "new": again, "who": best}
    return {"on": True, "old": old, "new": again, "who": best}


def _managed():
    """The PC of a company or a school: there the names are its business."""
    return WIN and bool(win.get(r"HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters", "Domain", ""))


def _steady(at):
    """How much the answer of the router jumps: with nothing in between it is the wifi and nobody else."""
    if WIN:
        rows = _echoes(run(["ping", "-n", "20", "-w", "1000", at["gate"]], 40)[1])[:20]
    else:
        rows = re.findall(r"time=([\d.]+)", run(["ping", "-c", "20", "-i", "0.2", at["gate"]], 30)[1])
    rows = [float(x) for x in rows]
    return statistics.mean(rows) + statistics.pstdev(rows) if len(rows) >= 10 else None


def _try_wifi(at, _args):
    import machine
    if not at.get("wifi") or machine.battery()[1]:
        return None
    old = _steady(at)
    if old is None or old < 8 or not _wifi_awake(at):
        return None
    time.sleep(1)
    new = _steady(at)
    if new is None or new > old * 0.85:
        journal().undo("net", "nt.wifi")
        return {"on": False, "old": round(old, 1), "new": round(new or 0, 1)}
    return {"on": True, "old": round(old, 1), "new": round(new, 1)}


def _try_queue(_at, _args):
    """Linux: packets wait their turn fairly (fq) and the line is filled without drowning it (BBR)."""
    if not LINUX:
        return None
    from core import Ctx
    import tweaks
    row = next((t for t in tweaks.listing() if t["id"] == "net"), None)
    if not row or row["on"]:
        return None
    old = pulse(20)
    tweaks._apply("root", Ctx(lambda _e: None), {"ids": ["net"]})
    new = pulse(20)
    if not old or not new or new["ms"] > old["ms"] * 1.2 + 3:
        journal().undo("boost", "net")
        return {"on": False}
    return {"on": True, "old": old["ms"], "new": new["ms"]}


@action("net_better", "user", first="user")
def _better_user(_ctx, _args):
    """The proxy nobody answers at is a setting of the user."""
    p = proxy()
    if not p or p["alive"] or not p["own"]:
        return {"did": []}
    if WIN:
        win.set_reg("nt.proxy", INET, "ProxyEnable", 0, group="net")
    elif LINUX:
        journal().add("nt.proxy", "cmd", {"at": "proxy", "back": ["gsettings", "set", "org.gnome.system.proxy", "mode", "manual"]}, "net")
        run(["gsettings", "set", "org.gnome.system.proxy", "mode", "none"], 10)
    else:
        return {"did": []}
    return {"did": [{"key": "nt.proxy", "on": True, "who": p["at"]}]}


@action("net_back", "root")
def _back(_ctx, _args):
    done, failed = journal().undo("net")
    return {"done": done, "failed": failed}


@action("net_back", "user")
def _back_user(_ctx, _args):
    done, failed = journal().undo("net")
    return {"done": done, "failed": failed}


needs_root("net_back", lambda _a: bool(_root_rows()))
checks("net_better", lambda _a: None if here() else (_ for _ in ()).throw(Refused("err.nonet")))
