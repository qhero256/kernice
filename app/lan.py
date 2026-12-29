# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Who is on my network: every device that answers, what it is and since when. Each one says its own name out loud; Kernice only listens to
what it says. It looks at the network this PC is in and at no other, it opens nothing and throws nobody out: that is done in the router."""
from __future__ import annotations

import contextlib
import ctypes
import http.client
import ipaddress
import re
import socket
import struct
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import net
from core import APP, LINUX, USER, WIN, Refused, action, load, read, run, save, settings

FILE = USER / "network.json"
SERVICES = {"_googlecast._tcp": "tv", "_airplay._tcp": "tv", "_androidtvremote2._tcp": "tv", "_raop._tcp": "speaker", "_sonos._tcp": "speaker", "_spotify-connect._tcp": "speaker", "_ipp._tcp": "printer", "_ipps._tcp": "printer", "_printer._tcp": "printer",
            "_pdl-datastream._tcp": "printer", "_smb._tcp": "computer", "_workstation._tcp": "computer", "_companion-link._tcp": "", "_apple-mobdev2._tcp": "phone", "_hap._tcp": "home", "_matter._tcp": "home", "_esphomelib._tcp": "home", "_rtsp._tcp": "camera",
            "_device-info._tcp": "", "_adb-tls-connect._tcp": "phone", "_nvstream._tcp": "computer", "_ssh._tcp": "", "_http._tcp": "", "_services._dns-sd._udp": ""}
# what the maker usually makes, when the device says nothing
MAKES = {"router": "TP-Link|D-Link|NETGEAR|Zyxel|MikroTik|Ubiquiti|AVM|Linksys|Cisco|Arris|Sagemcom|Vantiva|Arcadyan|Askey|FiberHome|MitraStar|Tenda|Mercusys|Belkin", "console": "Nintendo|Valve", "printer": "Epson|Canon|Brother|Xerox|Kyocera|Lexmark",
         "tv": "Roku|Hisense|Vizio|Skyworth|TCL|Panasonic|Sharp", "speaker": "Sonos|Bose|JBL", "camera": "Reolink|Wyze|Hikvision|Dahua|EZVIZ", "home": "Espressif|Tuya|iRobot|Roborock|Haier|Midea|Bosch|Philips|Shelly", "computer": "Intel|Dell|HP|Lenovo|ASUS|Acer|MSI|Gigabyte|Raspberry Pi|VMware|Microsoft",
         "phone": "Motorola|OnePlus|OPPO|vivo|Tecno|Honor", "storage": "Synology|QNAP|Western Digital"}
# in this order: a «Galaxy Watch» or an «Android TV» is not a phone
WORDS = [("tv", r"\btv\b|bravia|webos|chromecast|fire ?tv|roku|tizen|shield"), ("watch", r"watch"), ("tablet", r"ipad|tablet|\btab\b"),
         ("phone", r"iphone|galaxy|android|pixel|redmi|\bpoco\b|\bmoto\b|\bphone|movil|celular"), ("printer", r"print|epson|deskjet|laserjet|officejet|ecotank"),
         ("computer", r"macbook|imac|laptop|desktop|\bpc\b|-pc|windows|ubuntu|thinkpad"), ("console", r"playstation|\bps[45]\b|xbox|nintendo|steamdeck"), ("camera", r"cam\b|camera|\bipc|doorbell"),
         ("speaker", r"speaker|homepod|\becho\b|sonos|soundbar|google.?home|nest.?mini"), ("router", r"router|gateway|repeater|extender|access point|mesh"), ("storage", r"\bnas\b|diskstation"),
         ("home", r"bulb|plug|lamp|robot|vacuum|thermostat|\besp[_-]")]
_makers = {}


def maker(mac):
    """Who made the network card, by the first half of its address."""
    if not _makers:
        for row in read(APP / "makers.txt").splitlines():
            name, tab, codes = row.partition("\t")
            if tab:
                _makers.update((codes[i:i + 6], name) for i in range(0, len(codes), 6))
    return _makers.get(mac.replace(":", "")[:6].upper(), "")


def hidden(mac):
    """Phones and new PCs use an invented address in each network, so they cannot be followed: it says nothing of the maker."""
    return bool(int(mac[:2], 16) & 2)


def neighbours():
    """{ip: address of its card} of who has answered lately, as the system has it."""
    out = {}
    if LINUX:
        rows = re.findall(r"^(\S+) dev \S+ lladdr (\S+)(?: router)? (?!FAILED)", run(["ip", "-4", "neigh"], 5)[1], re.M)
    elif WIN:
        rows = re.findall(r"^\s+(\d+\.\d+\.\d+\.\d+)\s+([0-9a-f]{2}(?:-[0-9a-f]{2}){5})\s", run(["arp", "-a"], 10)[1], re.M)
    else:
        rows = re.findall(r"\((\d+\.\d+\.\d+\.\d+)\) at ([0-9a-f:]+) on", run(["arp", "-an"], 10)[1])
    for ip, mac in rows:
        mac = ":".join(p.zfill(2) for p in re.split("[:-]", mac.lower()))
        if len(mac) == 17 and mac != "ff:ff:ff:ff:ff:ff" and not int(mac[:2], 16) & 1:
            out[ip] = mac
    return out


def _wake(ips, own):
    """A little packet to each address: the system itself asks who has it, and whoever is there has to answer."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((own, 0))
        s.setblocking(False)
        for i, ip in enumerate(ips):
            with contextlib.suppress(OSError):
                s.sendto(b"\0", (ip, 9))
            if i % 32 == 31:
                time.sleep(0.05)


def _name(d, at, jumps=0):
    """A name inside a DNS message: (text, where it ends)"""
    parts = []
    while at < len(d):
        n = d[at]
        if n == 0:
            return ".".join(parts), at + 1
        if n & 0xC0:
            if at + 1 >= len(d) or jumps > 10:
                break
            return ".".join([*parts, _name(d, struct.unpack_from("!H", d, at)[0] & 0x3FFF, jumps + 1)[0]]), at + 2
        parts.append(d[at + 1:at + 1 + n].decode("utf-8", "replace"))
        at += n + 1
    return ".".join(parts), at + 1


def records(d):
    """(name, kind, what it says) of an answer."""
    out = []
    try:
        ask, *more = struct.unpack_from("!HHHH", d, 4)
        at = 12
        for _ in range(ask):
            at = _name(d, at)[1] + 4
        for _ in range(min(sum(more), 200)):
            name, at = _name(d, at)
            kind, _, _, n = struct.unpack_from("!HHIH", d, at)
            at += 10
            if kind == 12:
                out.append((name, "PTR", _name(d, at)[0]))
            elif kind == 16:
                body, i, texts = d[at:at + n], 0, []
                while i < len(body):
                    texts.append(body[i + 1:i + 1 + body[i]].decode("utf-8", "replace"))
                    i += body[i] + 1
                out.append((name, "TXT", texts))
            elif kind == 33:
                out.append((name, "SRV", _name(d, at + 6)[0]))
            elif kind == 1 and n == 4:
                out.append((name, "A", socket.inet_ntoa(d[at:at + 4])))
            at += n
    except (struct.error, IndexError, OSError):      # cut short
        pass
    return out


def _mdns(own, wait=3):
    """What each device announces: names and services, by its address."""
    out = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((own, 0))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own))
        s.settimeout(0.3)
        end, again = time.time() + wait, 0
        while time.time() < end:
            if time.time() > again:
                for name in SERVICES:
                    with contextlib.suppress(OSError):
                        s.sendto(net.question(f"{name}.local", 12, 0)[1], ("224.0.0.251", 5353))
                again = time.time() + 1.3
            with contextlib.suppress(OSError):
                d, (ip, _) = s.recvfrom(9000)
                e = out.setdefault(ip, {"names": [], "kinds": set(), "model": ""})
                for name, kind, value in records(d):
                    service = next((k for k in SERVICES if name.lower().endswith(f"{k}.local")), "")
                    if kind == "PTR" and service and not name.startswith("_services"):
                        e["kinds"].add(SERVICES[service])
                        e["names"].append((3 if service in ("_airplay._tcp", "_companion-link._tcp", "_smb._tcp", "_ipp._tcp", "_workstation._tcp") else 1, value[:-len(name) - 1]))
                    elif kind == "SRV" and value:
                        e["names"].append((2, value.rsplit(".local", 1)[0]))
                    elif kind == "TXT":
                        for t in value:
                            k, _, v = t.partition("=")
                            if k in ("fn",):
                                e["names"].append((5, v))
                            if k in ("md", "model", "am", "ty") and v:
                                e["model"] = e["model"] or v
    return out


def _ssdp(own, wait=2.5):
    """The same with the other way televisions and routers have of announcing themselves."""
    places = {}
    ask = b"M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 1\r\nST: upnp:rootdevice\r\n\r\n"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((own, 0))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own))
        s.settimeout(0.3)
        for _ in range(2):
            with contextlib.suppress(OSError):      # a net that does not carry these calls
                s.sendto(ask, ("239.255.255.250", 1900))
        end = time.time() + wait
        while time.time() < end:
            with contextlib.suppress(OSError):
                d, (ip, _) = s.recvfrom(4096)
                m = re.search(rb"^location:\s*(\S+)", d, re.I | re.M)
                if m:
                    places.setdefault(ip, m[1].decode("latin-1"))
    with ThreadPoolExecutor(8) as pool:
        return {ip: v for ip, v in zip(places, pool.map(lambda x: _card(*x), places.items())) if v}


def _card(ip, url):
    """The card a device shows of itself. Only if it is in itself: nobody sends us to another place."""
    u = urlsplit(url)
    with contextlib.suppress(OSError, ValueError, http.client.HTTPException):
        if u.scheme != "http" or u.hostname != ip:
            return None
        c = http.client.HTTPConnection(ip, u.port or 80, timeout=2)
        c.request("GET", (u.path or "/") + (f"?{u.query}" if u.query else ""))
        t = c.getresponse().read(65536).decode("utf-8", "replace")

        def tag(k):
            m = re.search(rf"<{k}>([^<]{{1,120}})</{k}>", t)
            return m[1].strip() if m else ""
        return {"name": tag("friendlyName"), "maker": tag("manufacturer"), "model": tag("modelName"), "kind": "router" if "InternetGatewayDevice" in t else "tv" if "MediaRenderer" in t or "dial" in t else ""}
    return None


def _netbios(ips, own, wait=1.5):
    """The name of the Windows PCs that still say it the old way."""
    out = {}
    ask = b"\x4b\x4e\0\0\0\x01\0\0\0\0\0\0\x20CK" + b"A" * 30 + b"\0\0\x21\0\x01"
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind((own, 0))
        s.settimeout(0.3)
        for ip in ips:
            with contextlib.suppress(OSError):
                s.sendto(ask, (ip, 137))
        end = time.time() + wait
        while time.time() < end:
            with contextlib.suppress(OSError):
                d, (ip, _) = s.recvfrom(2048)
                for i in range(d[56] if len(d) > 56 else 0):
                    row = d[57 + 18 * i:75 + 18 * i]
                    if len(row) == 18 and row[15] == 0 and not row[16] & 0x80:
                        out[ip] = row[:15].decode("latin-1").strip()
                        break
    return out


def _reverse(ip):
    with contextlib.suppress(OSError):
        n = socket.gethostbyaddr(ip)[0]
        return "" if n in (ip, "_gateway") or re.match(r"[\d-]+\.", n) else re.sub(r"\.(lan|home|local|localdomain|fritz\.box|router|domain|internal)$", "", n)
    return ""


def _backs(ips, wait=6):
    """The name that the router has for each one. Windows takes seconds for each one without a name: whoever is late is left without it."""
    out, todo, go, end = {}, list(ips)[::-1], threading.Event(), 0

    def some():
        go.wait()
        while time.monotonic() < end:
            try:
                ip = todo.pop()
            except IndexError:
                return
            out[ip] = _reverse(ip)
    crew = [threading.Thread(target=some, daemon=True) for _ in range(min(16, len(todo)))]
    for t in crew:
        t.start()
    end = time.monotonic() + wait       # from here: in a very busy PC they take more than a second to begin
    go.set()
    for t in crew:
        t.join(max(0, end - time.monotonic()))
    return dict(out)


def _alone(there, said):
    """In some networks (hotels, offices, the cloud) the router answers for every address: those are nobody. Whoever has said something stays."""
    many = {mac for mac, n in Counter(there.values()).items() if n > 8}
    return {ip: mac for ip, mac in there.items() if mac not in many or ip in said}


def guess(names, brand, kinds, gate):
    """What it is, from what it says, what it offers and who made it."""
    if gate:
        return "router"
    text = " ".join(names)
    for kind, words in WORDS:
        if re.search(words, text, re.I):
            return kind
    for k in ("printer", "camera", "tv", "speaker", "phone", "home", "computer"):
        if k in kinds:
            return k
    return next((k for k, v in MAKES.items() if brand and brand.lower() in v.lower().split("|")), "")


def _me(at):
    with contextlib.suppress(OSError):
        if LINUX:
            return read(f"/sys/class/net/{at['dev']}/address")
    if WIN:
        class Table(ctypes.Structure):
            _fields_ = [("raw", ctypes.c_ubyte * 8)]
        mac, n = Table(), ctypes.c_ulong(6)
        if ctypes.windll.iphlpapi.SendARP(struct.unpack("<I", socket.inet_aton(at["ip"]))[0], 0, ctypes.byref(mac), ctypes.byref(n)) == 0:
            return ":".join(f"{b:02x}" for b in mac.raw[:6])
        return ""
    m = re.search(r"ether (\S+)", run(["ifconfig", at["dev"]], 5)[1])
    return m[1] if m else ""


def look(say=lambda *_a: None):
    """Everybody in this network: [{mac, ip, name, maker, what, new, me, gate…}]"""
    at = net.here()
    if not at or not net.private(at["ip"]) or at.get("virtual"):
        raise Refused("err.nohome")
    whole = ipaddress.ip_network(f"{at['ip']}/{max(int(at['prefix']), 22)}", strict=False)      # a home fits in this; more is a company
    ips = [str(i) for i in whole.hosts() if str(i) != at["ip"]]
    say(0.1)
    with ThreadPoolExecutor(3) as pool:
        said, cards = pool.submit(_mdns, at["ip"], 4), pool.submit(_ssdp, at["ip"])
        for _ in range(2):
            _wake(ips, at["ip"])
            time.sleep(0.8)
        said, cards = said.result(), cards.result()
    say(0.6)
    there = _alone({ip: mac for ip, mac in neighbours().items() if ip in set(ips)}, {at.get("gate"), *said, *cards})
    old = _netbios(there, at["ip"])
    say(0.8)
    back = _backs([ip for ip in there if not (said.get(ip) or {}).get("names") and not (cards.get(ip) or {}).get("name") and not old.get(ip)])
    gate = there.get(at.get("gate"), "")
    book = load(FILE, {})
    known, now, rows = book.setdefault(gate or at["gate"], {}), int(time.time()), []
    first = not known
    for ip, mac in sorted(there.items(), key=lambda x: socket.inet_aton(x[0])):
        s, c = said.get(ip, {"names": [], "kinds": set(), "model": ""}), cards.get(ip) or {}
        names = [n for _, n in sorted(s["names"], key=lambda x: -x[0]) if n and not re.fullmatch(r"[0-9a-fA-F:-]{12,}|[0-9a-f-]{36}", n)]
        brand = maker(mac) if not hidden(mac) else ""
        label = c.get("name") or next(iter(names), "") or old.get(ip) or back.get(ip) or ""
        e = known.setdefault(mac, {"first": now, "ok": first})      # the first time everybody is known: from then on, who is new shows
        e["last"], e["said"] = now, label or e.get("said", "")
        e["what"] = guess([e["said"], c.get("model", ""), s["model"], c.get("kind", ""), old.get(ip, "") and "windows"], brand, s["kinds"] | {c.get("kind", "")}, ip == at.get("gate")) or e.get("what", "")
        maybe = hidden(mac) and not e["what"]      # only phones and new laptops hide like this
        rows.append({"mac": mac, "ip": ip, "maybe": maybe, "name": e.get("name", ""), "said": e["said"], "maker": brand or c.get("maker", ""), "model": c.get("model") or s["model"], "what": "phone" if maybe else e["what"], "hidden": hidden(mac), "first": e["first"], "new": not e["ok"], "gate": ip == at.get("gate"), "me": False})
    rows.append({"mac": _me(at), "ip": at["ip"], "name": "", "said": socket.gethostname(), "maker": "", "model": "", "what": "computer", "hidden": False, "first": 0, "new": False, "gate": False, "me": True})
    away = [dict({k: e.get(k, "") for k in ("name", "said", "what", "first", "last")}, mac=m, new=not e["ok"]) for m, e in known.items() if m not in there.values() and now - e.get("last", 0) < 60 * 86400]
    book[gate or at["gate"]] = {m: e for m, e in known.items() if e.get("name") or now - e["last"] < 180 * 86400}
    save(FILE, book)
    say(1)
    return {"net": gate or at["gate"], "gate": at.get("gate", ""), "rows": rows, "away": away, "watch": settings().get("lan") == (gate or at["gate"]), "public": bool(at.get("public"))}


@action("lan_look", "user")
def _look(ctx, _args):
    ctx.say("ln.looking")
    return look(ctx.bar)


@action("lan_name", "user")
def _named(_ctx, args):
    """{net, mac, name?, ok?}: what the owner says of a device: its name, or that it is known."""
    book = load(FILE, {})
    e = book.get(str(args.get("net")), {}).get(str(args.get("mac")))
    if e is None:
        raise Refused("err.unknown")
    if "name" in args:
        e["name"] = str(args["name"])[:60].strip()
    e["ok"] = bool(args.get("ok", True))
    save(FILE, book)
    return {}


@action("lan_watch", "user")
def _watch(_ctx, args):
    """{net or ""}: tell me when somebody new comes into this network, which is mine."""
    settings(lan=str(args.get("net") or ""))
    return {}


def guests():
    """For the automatic look: who is new since the last time, only in the network the owner said is theirs. A minimum of noise: no scan if we
    are in another."""
    mine = settings().get("lan")
    at = net.here() if mine else {}
    if not at or neighbours().get(at.get("gate")) != mine:
        return []
    before = {m for m, e in load(FILE, {}).get(mine, {}).items() if not e.get("ok")}
    return [r for r in look()["rows"] if r["new"] and r["mac"] not in before]
