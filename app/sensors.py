# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""How the PC is right now: temperatures, fans, processor, network, disks and battery. It only looks, and each look costs very little.

What a system does not say is not made up: it is simply not in the answer."""
from __future__ import annotations

import contextlib
import os
import re
import threading
import time
from pathlib import Path

import memory
from core import LINUX, MAC, WIN, read, run, tool

if WIN:
    import ctypes
    from ctypes import wintypes as w

HOT = {"cpu": 88, "gpu": 87, "disk": 60, "battery": 50, "board": 80, "other": 90}      # from here on, it is too much for that part
HOT_SSD = 75      # it works well where a disk that turns suffers
_last, _held, _asked = {}, threading.Lock(), {}


def _num(path):
    try:
        return int(read(path))
    except ValueError:
        return None


def rate(name, total):
    """How much something that only grows has grown per second since the last look."""
    now = time.monotonic()
    then, before = _last.get(name, (None, 0))
    _last[name] = (now, total)
    return max(0, (total - before) / (now - then)) if then and now > then else None


# --------------------------------------------------------------------------------------------------------------------------- Linux
CPU_CHIPS = ("coretemp", "k10temp", "zenpower", "cpu_thermal", "cpu-thermal", "soc_thermal", "fam15h_power", "via_cputemp")
GPU_CHIPS = ("amdgpu", "radeon", "nouveau", "nvidia", "i915", "xe")


def _linux_heat():
    temps, fans = [], []
    for h in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        chip = read(h / "name")
        part = "cpu" if chip in CPU_CHIPS else "gpu" if chip in GPU_CHIPS else "disk" if chip in ("nvme", "drivetemp") else "battery" if chip.startswith("BAT") else "board" if chip in ("acpitz", "pch_skylake") or "pch" in chip else "other"
        name = read(h / "device/model") if part == "disk" else ""
        top = HOT_SSD if part == "disk" and (chip == "nvme" or any(_num(f) == 0 for f in h.glob("device/block/*/queue/rotational"))) else HOT[part]
        rows = []
        for f in h.glob("temp*_input"):
            v, base = _num(f), str(f)[:-6]
            if v is None or not 1000 < v < 150000:      # a sensor that is not connected says 0, -128 or 127.5
                continue
            crit = _num(base + "_crit") or _num(base + "_max") or 0
            rows.append({"part": part, "name": name or read(base + "_label") or chip, "c": round(v / 1000), "max": crit // 1000 if 40000 < crit < 130000 else top + 10, "hot": top})
        if part in ("cpu", "gpu", "disk") and rows:
            rows = [max(rows, key=lambda r: r["c"])]      # the hottest core is the one that counts
        temps += rows
        fans += [{"name": read(str(f)[:-6] + "_label") or chip, "rpm": v} for f in h.glob("fan*_input") if (v := _num(f)) is not None and v < 20000]
    if not any(t["part"] == "cpu" for t in temps):
        for z in Path("/sys/class/thermal").glob("thermal_zone*"):
            kind, v = read(z / "type"), _num(z / "temp")
            if v and 1000 < v < 150000 and re.search(r"(x86_pkg|cpu|soc|package)", kind, re.I):
                temps.append({"part": "cpu", "name": kind, "c": round(v / 1000), "max": 98})
                break
    if not any(t["part"] == "gpu" for t in temps):
        temps += _nvidia()
    return temps, fans


_nv = {"t": 0, "rows": []}


def _nvidia():
    """Its own tool, but not at every look: it wakes the card up."""
    if tool("nvidia-smi") and time.monotonic() - _nv["t"] > 10:
        _nv["t"] = time.monotonic()
        code, out = run(["nvidia-smi", "--query-gpu=name,temperature.gpu", "--format=csv,noheader,nounits"], 6)
        _nv["rows"] = [{"part": "gpu", "name": n, "c": int(c), "max": 97} for n, _, c in (x.rpartition(", ") for x in out.splitlines()) if c.isdigit()] if code == 0 else []
    return _nv["rows"]


def _linux():
    out = dict(zip(("temps", "fans"), _linux_heat()))
    f = [int(x) for x in (read("/proc/stat").splitlines() or ["cpu 0 0 0 0 0"])[0].split()[1:9]]
    idle, total = f[3] + f[4], sum(f)
    a, b = rate("idle", idle), rate("total", total)
    out["cpu"] = round(100 * (1 - a / b)) if a is not None and b else None
    speeds = [int(x) for x in (read(p) for p in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/cpufreq/scaling_cur_freq")) if x.isdigit()]
    out["mhz"] = max(speeds) // 1000 if speeds else 0
    out["slowed"] = sum(_num(p) or 0 for p in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/thermal_throttle/package_throttle_count"))
    links = []
    for d in sorted(Path("/sys/class/net").glob("*")):
        if d.name == "lo" or not (d / "device").exists():       # only real cards: not the ones of virtual machines or VPN
            continue
        wifi, up = (d / "wireless").exists() or (d / "phy80211").exists(), read(d / "operstate") == "up"
        speed = _num(d / "speed") if up and not wifi else None
        links.append({"name": d.name, "kind": "wifi" if wifi else "cable", "up": up, "mbps": speed if speed and speed > 0 else 0, "signal": _linux_signal(d.name) if wifi and up else None,
                      "bad": sum(_num(d / "statistics" / n) or 0 for n in ("rx_errors", "tx_errors"))})
    out["net"] = {"links": links, "down": _sum("down", "rx_bytes", links), "up": _sum("up", "tx_bytes", links)}
    disks = []
    for r in (x.split() for x in read("/proc/diskstats").splitlines()):
        if len(r) > 12 and re.fullmatch(r"sd[a-z]+|hd[a-z]|vd[a-z]|nvme\d+n\d+|mmcblk\d+", r[2]):
            busy = rate(f"busy {r[2]}", int(r[12]))
            disks.append({"id": r[2], "read": rate(f"read {r[2]}", int(r[5]) * 512), "write": rate(f"write {r[2]}", int(r[9]) * 512), "busy": min(100, round(busy / 10)) if busy is not None else None})
    out["disks"] = disks
    out["uptime"] = int(float((read("/proc/uptime") or "0").split()[0]))
    for p in Path("/sys/class/power_supply").glob("*"):
        if read(p / "type") == "Battery" and read(p / "scope") != "Device":
            full, new = _num(p / "energy_full") or _num(p / "charge_full"), _num(p / "energy_full_design") or _num(p / "charge_full_design")
            power = _num(p / "power_now") or (_num(p / "current_now") or 0) * (_num(p / "voltage_now") or 0) // 10**6
            out["battery"] = {"pct": _num(p / "capacity"), "charging": read(p / "status") in ("Charging", "Full", "Not charging"), "health": min(100, round(full * 100 / new)) if full and new else None, "cycles": _num(p / "cycle_count") or None,
                              "watts": round(abs(power) / 10**6, 1) if power else None}
            break
    return out


def _linux_signal(dev):
    """How well the wifi arrives, of a hundred. The newest cards are not in the old list of the system: those are asked with «iw», every ten seconds."""
    m = re.search(rf"^\s*{re.escape(dev)}:\s+\S+\s+[\d.]+\s+(-?[\d.]+)", read("/proc/net/wireless"), re.M)
    if not m and tool("iw"):
        at, m = _asked.get(dev, (-99, None))
        if time.monotonic() - at > 10:
            m = re.search(r"signal:\s+(-?\d+)", run(["iw", "dev", dev, "link"], 5)[1])
            _asked[dev] = time.monotonic(), m
    dbm = float(m[1]) if m else 0
    return max(0, min(100, round(2 * (dbm + 100)))) if dbm < 0 else None


def _sum(name, stat, links):
    return rate(name, sum(_num(f"/sys/class/net/{x['name']}/statistics/{stat}") or 0 for x in links))


# ------------------------------------------------------------------------------------------------------------------------- Windows
class Pdh:
    """The counters of Windows, always by their English name, so they work in any language."""
    PATHS = {"cpu": r"\Processor Information(_Total)\% Processor Utility", "mhz": r"\Processor Information(_Total)\Actual Frequency", "zone": r"\Thermal Zone Information(*)\Temperature", "limit": r"\Processor Information(_Total)\% Performance Limit",
             "down": r"\Network Interface(*)\Bytes Received/sec", "up": r"\Network Interface(*)\Bytes Sent/sec", "band": r"\Network Interface(*)\Current Bandwidth", "bad": r"\Network Interface(*)\Packets Received Errors",
             "read": r"\PhysicalDisk(*)\Disk Read Bytes/sec", "write": r"\PhysicalDisk(*)\Disk Write Bytes/sec", "idle": r"\PhysicalDisk(*)\% Idle Time"}

    def __init__(self):
        class Item(ctypes.Structure):
            _fields_ = [("name", w.LPWSTR), ("status", w.DWORD), ("value", ctypes.c_double)]
        self.item, self.lib, self.query, self.counters = Item, ctypes.WinDLL("pdh"), ctypes.c_void_p(), {}
        self.lib.PdhOpenQueryW(None, ctypes.c_void_p(), ctypes.byref(self.query))
        self.lib.PdhAddEnglishCounterW.argtypes = [ctypes.c_void_p, w.LPCWSTR, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        self.lib.PdhGetFormattedCounterArrayW.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        for k, p in self.PATHS.items():
            c = ctypes.c_void_p()
            if self.lib.PdhAddEnglishCounterW(self.query, p, None, ctypes.byref(c)) == 0:
                self.counters[k] = c
        self.lib.PdhCollectQueryData(self.query)

    def look(self):
        self.lib.PdhCollectQueryData(self.query)
        out = {}
        for k, c in self.counters.items():
            size, n = w.DWORD(0), w.DWORD(0)
            self.lib.PdhGetFormattedCounterArrayW(c, 0x200, ctypes.byref(size), ctypes.byref(n), None)     # PDH_FMT_DOUBLE
            out[k] = {}
            if not size.value:
                continue
            buf = ctypes.create_string_buffer(size.value)
            if self.lib.PdhGetFormattedCounterArrayW(c, 0x200, ctypes.byref(size), ctypes.byref(n), buf) == 0:
                rows = ctypes.cast(buf, ctypes.POINTER(self.item))
                out[k] = {rows[i].name: rows[i].value for i in range(n.value) if rows[i].status in (0, 1)}
        return out


def _windows_gpu():
    """The temperature the Task Manager shows, from the same place: no administrator and no program of the maker."""
    class Info(ctypes.Structure):
        _fields_ = [("handle", w.UINT), ("low", w.DWORD), ("high", w.LONG), ("sources", w.ULONG), ("precise", w.BOOL)]

    class Enum(ctypes.Structure):
        _fields_ = [("n", w.ULONG), ("list", ctypes.POINTER(Info))]

    class Ask(ctypes.Structure):
        _fields_ = [("handle", w.UINT), ("kind", ctypes.c_int), ("data", ctypes.c_void_p), ("size", w.UINT)]

    class Perf(ctypes.Structure):
        _fields_ = [("index", w.ULONG)] + [(n, ctypes.c_ulonglong) for n in ("mem", "max", "oc", "band", "pcie")] + [("fan", w.ULONG), ("power", w.ULONG), ("heat", w.ULONG), ("state", ctypes.c_ubyte)]
    gdi, temps, fans = ctypes.WinDLL("gdi32"), [], []
    rows = (Info * 16)()
    e = Enum(16, rows)
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(e)):
        return temps, fans
    for i in range(min(16, e.n)):
        p, name = Perf(), (ctypes.c_wchar * 1040)()
        if gdi.D3DKMTQueryAdapterInfo(ctypes.byref(Ask(rows[i].handle, 62, ctypes.addressof(p), ctypes.sizeof(p)))) == 0 and 50 < p.heat < 1500:
            gdi.D3DKMTQueryAdapterInfo(ctypes.byref(Ask(rows[i].handle, 8, ctypes.addressof(name), ctypes.sizeof(name))))
            temps.append({"part": "gpu", "name": name.value[:80] or "GPU", "c": round(p.heat / 10), "max": 97})
            if p.fan:
                fans.append({"name": name.value[:80] or "GPU", "rpm": p.fan})
        gdi.D3DKMTCloseAdapter(ctypes.byref(w.UINT(rows[i].handle)))
    return temps, fans


def _windows_battery():
    """How worn the battery is, how many times it was charged and what comes out of it now, asked to the battery itself."""
    import win
    rows = []
    for path in win.interfaces("72631e54-78a4-11d0-bcf7-00aa00b7b32a"):
        with contextlib.suppress(OSError), win.device(path, 0x80000000) as ask:
            tag = ask(0x294040, bytes(4), 4)       # without a battery in its place there is no number
            if any(tag):
                rows.append((ask(0x294044, tag + bytes(8), 36), ask(0x29404C, tag + bytes(16), 16)))
    return worn(rows)


def worn(rows):
    """From what each battery answers (what it is, how it goes) to what is shown. With two of them, both count."""
    full = new = cycles = 0
    watts = None
    for info, now in rows:
        kind, a, b, n = (int.from_bytes(info[i:i + 4], "little") for i in (0, 12, 16, 32)) if len(info) >= 36 else (0, 0, 0, 0)
        if kind & 0x40000000 or not 0 < a < 0xFFFFFFFF or not 0 < b < 0xFFFFFFFF:      # it counts in percent, or does not know
            continue
        new, full, cycles = new + a, full + b, max(cycles, n)
        rate = int.from_bytes(now[12:16], "little", signed=True) if len(now) >= 16 else 0
        if rate and rate != -(1 << 31):
            watts = (watts or 0) + abs(rate) / 1000
    return {"health": min(100, round(full * 100 / new)) if new else None, "cycles": cycles or None, "watts": round(watts, 1) if watts else None}


VIRTUAL = re.compile(r"(isatap|teredo|loopback|virtual|vmware|hyper-v|tap-|tunnel|wireguard|npcap|bluetooth)", re.I)


def _windows():
    if "pdh" not in _last:
        _last["pdh"] = Pdh()
        time.sleep(0.3)
    got = _last["pdh"].look()
    temps, fans = _windows_gpu()
    zones = [v - 273.15 for v in got.get("zone", {}).values() if 283 < v < 400]
    if zones:      # it is the one of the board next to the processor, not the one of each core
        temps.insert(0, {"part": "board", "name": "ACPI", "c": round(max(zones)), "max": 98})
    first = lambda k: next(iter(got.get(k, {}).values()), None)    # noqa: E731
    out = {"temps": temps, "fans": fans, "cpu": min(100, round(first("cpu"))) if first("cpu") is not None else None, "mhz": round(first("mhz") or 0), "slowed": 1 if first("limit") is not None and first("limit") < 95 else 0}
    names = [n for n in got.get("band", {}) if not VIRTUAL.search(n)]
    out["net"] = {"down": sum(got["down"].get(n, 0) for n in names) if got.get("down") else None, "up": sum(got["up"].get(n, 0) for n in names) if got.get("up") else None,
                  "links": [{"name": n, "kind": "wifi" if re.search(r"(wi-?fi|wireless|802\.11|wlan)", n, re.I) else "cable", "up": got["band"][n] > 0, "mbps": round(got["band"][n] / 1e6), "signal": None, "bad": round(got.get("bad", {}).get(n, 0))} for n in names]}
    out["disks"] = [{"id": n.split()[0], "read": v, "write": got.get("write", {}).get(n), "busy": max(0, min(100, round(100 - got.get("idle", {}).get(n, 100))))} for n, v in got.get("read", {}).items() if n != "_Total"]
    ctypes.windll.kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    out["uptime"] = ctypes.windll.kernel32.GetTickCount64() // 1000
    s = (ctypes.c_ubyte * 12)()
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
    if s[1] not in (128, 255) and s[2] <= 100:
        out["battery"] = {"pct": s[2], "charging": s[0] == 1, **_windows_battery()}
    return out


# ----------------------------------------------------------------------------------------------------------------------------- mac
def _mac():
    """The processor's temperature is only for an administrator in a Mac; that it is being slowed down by heat, for everybody."""
    out = {"temps": [], "fans": [], "mhz": 0}
    out["cpu"] = min(100, round(sum(float(x.replace(",", ".")) for x in run(["ps", "-A", "-o", "%cpu="], 10)[1].split()) / (os.cpu_count() or 1)))
    m = re.search(r"CPU_Speed_Limit\s*=\s*(\d+)", run(["pmset", "-g", "therm"], 10)[1])
    out["slowed"] = 1 if m and int(m[1]) < 95 else 0
    t = run(["ioreg", "-rn", "AppleSmartBattery"], 10)[1]
    val = lambda k: next((int(x) for x in re.findall(rf'"{k}" = (\d+)', t)), None)     # noqa: E731
    if val("DesignCapacity"):
        most = val("MaxCapacity") or 100       # 100 in the new ones, where all of it goes in percent; in the older ones, mAh
        full = val("AppleRawMaxCapacity") or val("NominalChargeCapacity") or (most if most > 100 else 0)
        out["battery"] = {"pct": min(100, round((val("CurrentCapacity") or 0) * 100 / most)), "charging": '"ExternalConnected" = Yes' in t, "health": min(100, round(full * 100 / val("DesignCapacity"))) if full else None, "cycles": val("CycleCount"), "watts": None}
        if val("Temperature"):
            out["temps"].append({"part": "battery", "name": "", "c": round(val("Temperature") / 100), "max": 60})
    down = up = 0
    links = []
    ports = dict(re.findall(r"Hardware Port: (.+)\nDevice: (\w+)", run(["networksetup", "-listallhardwareports"], 10)[1]))
    kinds = {v: k for k, v in ports.items()}
    for r in (x.split() for x in run(["netstat", "-ibn"], 10)[1].splitlines()):
        if len(r) >= 10 and r[2].startswith("<Link#") and r[0] in kinds:
            r = r if len(r) > 10 else [*r[:3], "", *r[3:]]      # a card without an address leaves its column empty
            down, up = down + int(r[6]), up + int(r[9])
            links.append({"name": r[0], "kind": "wifi" if "Wi-Fi" in kinds[r[0]] else "cable", "up": "status: active" in run(["ifconfig", r[0]], 5)[1], "mbps": 0, "signal": None, "bad": int(r[5]) + int(r[8])})
    out["net"] = {"down": rate("down", down), "up": rate("up", up), "links": links}
    rows = run(["iostat", "-Id"], 10)[1].splitlines()
    if len(rows) > 2:
        numbers = rows[2].split()
        out["disks"] = [{"id": d, "read": rate(f"all {d}", float(numbers[3 * n + 2].replace(",", ".")) * 2**20), "write": None, "busy": None} for n, d in enumerate(rows[0].split()) if len(numbers) > 3 * n + 2]
    m = re.search(r"sec = (\d+)", run(["sysctl", "-n", "kern.boottime"], 5)[1])
    out["uptime"] = int(time.time() - int(m[1])) if m else 0
    return out


def live():
    """Everything at once. A part that fails is left out, the rest is shown."""
    with _held:
        out = {"temps": [], "fans": [], "disks": [], "net": {"links": [], "down": None, "up": None}, "battery": None, "cpu": None, "mhz": 0, "slowed": 0, "uptime": 0}
        with contextlib.suppress(OSError, ValueError, IndexError, KeyError, AttributeError):
            out.update(_windows() if WIN else _mac() if MAC else _linux())
        for t in out["temps"]:
            top = min(t.pop("hot", HOT[t["part"]]), t["max"])
            t["state"] = "hot" if t["c"] >= top else "warm" if t["c"] >= top - 12 else "ok"
        out["mem"] = memory.usage()
        return out


def warmest():
    """The number for the icon next to the clock: the processor's, or the board's if that is all there is."""
    temps = _windows()["temps"] if WIN else _linux_heat()[0] if LINUX else []
    return next((t["c"] for part in ("cpu", "board", "gpu") for t in temps if t["part"] == part), None)


def wifi_signal():
    if WIN:
        m = re.search(r":\s*(\d{1,3})\s?%", run(["netsh", "wlan", "show", "interfaces"], 15)[1])
        return int(m[1]) if m else None
    return next((x["signal"] for x in live()["net"]["links"] if x["kind"] == "wifi" and x["up"] and x["signal"] is not None), None) if LINUX else None

