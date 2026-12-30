# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""A battery that is always full and always warm wears out in two years. Here it is told to stop at 80 %, with the switch the maker of the
PC already put inside; where there is none, Kernice says when to unplug it. Nothing is invented: what the PC does not answer is not touched."""
from __future__ import annotations

import contextlib
import json
import os
import platform
import re
import time
from pathlib import Path

from core import LINUX, MAC, STATE, USER, WIN, Refused, action, journal, load, needs_root, psj, read, save, set_file, set_sys, settings, undoes

if WIN:
    import ctypes
    from ctypes import wintypes as w

    import win

SUPPLY = Path("/sys/class/power_supply")
RULE = Path("/etc/udev/rules.d/61-kernice-battery.rules")
FILE = STATE / "battery.json"
STEPS = [60, 80, 90, 100]
# who made it → the program of the maker that has this switch, for when it cannot be done from here
APPS = {"lenovo": "Lenovo Vantage", "asus": "MyASUS", "dell": "MyDell", "alienware": "MyDell", "hp": "BIOS (F10)", "hewlett": "BIOS (F10)", "acer": "AcerSense", "micro-star": "MSI Center", "samsung": "Samsung Settings", "lg": "LG gram Link",
        "microsoft": "Surface", "huawei": "PC Manager", "honor": "PC Manager", "framework": "BIOS (F2)", "razer": "Razer Synapse", "gigabyte": "GIGABYTE Control Center", "dynabook": "Dynabook Settings", "toshiba": "Dynabook Settings"}


def maker():
    if WIN:
        return str(win.get(r"HKLM\HARDWARE\DESCRIPTION\System\BIOS", "SystemManufacturer", ""))
    return "Apple" if MAC else read("/sys/class/dmi/id/sys_vendor")


# ------------------------------------------------------------------------------------------------------------------------- the switches
def _bats():
    return sorted(p for p in SUPPLY.glob("*") if read(p / "type") == "Battery" and read(p / "scope") != "Device")


def _linux_get():
    """(limit now, the ones it takes) — read by anybody."""
    for b in _bats():
        for name in ("charge_control_end_threshold", "charge_stop_threshold"):
            v = read(b / name)
            if v.isdigit():
                return int(v) or 100, STEPS
        kinds = read(b / "charge_types")
        if "Long_Life" in kinds:
            return 80 if "[Long_Life]" in kinds else 100, [80, 100]
    for f in Path("/sys/bus/platform/drivers/ideapad_acpi").glob("VPC2004:*/conservation_mode"):
        return 80 if read(f) == "1" else 100, [80, 100]
    return None, []


def _linux_set(n):
    done, lines = False, []

    def put(path, value):
        if not set_sys("battery", str(path), value, "battery"):
            return False
        return True
    for b in _bats():
        for end, start in (("charge_control_end_threshold", "charge_control_start_threshold"), ("charge_stop_threshold", "charge_start_threshold")):
            if (b / end).exists():
                was = read(b / start)
                if (b / start).exists():
                    put(b / start, 0)       # the start cannot be above the end, not even for a moment
                good = put(b / end, n) or n == 60 and put(b / end, 80)     # some only know 80 and 100
                if (b / start).exists():
                    if not good:
                        put(b / start, was)      # nothing changed: neither does this
                    elif n < 100:
                        put(b / start, max(0, int(read(b / end) or n) - 5))
                    journal().add("battery", "battery", {"at": str(b / start), "old": 0}, "battery")     # undone first: the start out of the way, and then each one goes back to its place
                if good:
                    done = True
                    now, first = read(b / end), read(b / start)
                    also = (f'ATTR{{{start}}}="0", ', f', ATTR{{{start}}}="{first}"') if first else ("", "")      # also here the start is out of the way first
                    lines.append(f'ACTION=="add|change", SUBSYSTEM=="power_supply", KERNEL=="{b.name}", ATTR{{{end}}}!="{now}", {also[0]}ATTR{{{end}}}="{now}"{also[1]}')
                break
        else:
            kinds = read(b / "charge_types")
            if "Long_Life" in kinds and put(b / "charge_types", "Long_Life" if n < 100 else "Standard"):
                done = True
    for f in Path("/sys/bus/platform/drivers/ideapad_acpi").glob("VPC2004:*/conservation_mode"):
        if not done and put(f, 1 if n < 100 else 0):
            done = True      # the laptop itself remembers it
    if done and lines:       # some forget it when they are turned off: the system says it again as soon as it sees the battery
        set_file("battery", RULE, "# Kernice: the limit of charge. «kernice undo» takes it away.\n" + "\n".join(lines) + "\n", "battery")
    return done


# Each maker of Windows PCs has its own door. All of these are read before they are written, and read again afterwards.
ASUS = "$x=Get-CimInstance -Namespace root/wmi -ClassName AsusAtkWmi_WMNB; "
ACER = "$x=Get-CimInstance -Namespace root/wmi -ClassName BatteryControl; "
DELL = "root/dcim/sysman/biosattributes"
HP = "root/HP/InstrumentedBIOS"


def _energy(code):
    """The driver of the Lenovo laptops for home. Gives its answer or None."""
    k = win.k32
    k.CreateFileW.restype, k.CreateFileW.argtypes = w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    h = k.CreateFileW(r"\\.\EnergyDrv", 0xC0000000, 3, None, 3, 0x80, None)
    if h in (None, w.HANDLE(-1).value):
        return None
    try:
        a, b, n = w.DWORD(code), w.DWORD(), w.DWORD()
        good = k.DeviceIoControl(w.HANDLE(h), 0x831020F8, ctypes.byref(a), 4, ctypes.byref(b), 4, ctypes.byref(n), None)
        return int.from_bytes(b.value.to_bytes(4, "little"), "big") if good else None
    finally:
        k.CloseHandle(w.HANDLE(h))


def _lenovo_state():
    s = _energy(0xFF)
    if s is None:
        return None
    if s >> 17 & 1:
        return "fast" if s >> 26 & 1 else "normal"
    return "care" if s >> 29 & 1 else None


def _doors(who):
    """The door of this PC: (its name, what it says now) or nothing. Only as administrator."""
    if "lenovo" in who and _lenovo_state():
        return "lenovo", _lenovo_state()
    if "asus" in who:
        got = psj(ASUS + "Invoke-CimMethod -InputObject $x -MethodName DSTS -Arguments @{Device_ID=[uint32]0x00120057}", 30)
        v = next((v for v in (got[0] if got else {}).values() if isinstance(v, int) and v & 0x10000), None)
        if v is not None:
            return "asus", str(v & 0xFF) if 20 <= v & 0xFF <= 100 else "100"
    if "acer" in who:
        got = psj(ACER + "Invoke-CimMethod -InputObject $x -MethodName GetBatteryHealthControlStatus -Arguments @{uBatteryNo=[byte]1;uFunctionQuery=[byte]1;uReserved=[byte[]](0,0)}", 30)
        if got and (got[0].get("uFunctionList") or 0) & 1:
            return "acer", str((got[0].get("uFunctionStatus") or [0])[0])
    if "dell" in who or "alienware" in who:
        got = psj(f"Get-CimInstance -Namespace {DELL} -ClassName EnumerationAttribute -Filter \"AttributeName='PrimaryBattChargeCfg'\" | Select-Object CurrentValue", 30)
        if got and got[0].get("CurrentValue"):
            return "dell", got[0]["CurrentValue"]
    if "hp" in who or "hewlett" in who:
        got = psj(f"Get-CimInstance -Namespace {HP} -ClassName HP_BIOSEnumeration -Filter \"Name='Battery Health Manager'\" | Select-Object CurrentValue,PossibleValues,IsReadOnly", 30)
        if got and got[0].get("CurrentValue") and not got[0].get("IsReadOnly") and CARE["hp"] in (got[0].get("PossibleValues") or []):
            return "hp", got[0]["CurrentValue"]
    return None


CARE = {"lenovo": "care", "acer": "1", "dell": "PrimAcUse", "hp": "Maximize my battery health"}
FULL = {"lenovo": "normal", "acer": "0", "dell": "Standard", "hp": "Let HP manage my battery charging"}


def _open(door, value):
    """Says it to the PC. True if the PC answers that it took it, which only some do."""
    if door == "lenovo":
        was = _lenovo_state()
        codes = {"care": [8, 3] if was == "fast" else [3], "normal": [5] if was == "care" else [8], "fast": [5, 7] if was == "care" else [7]}[value]
        for c in codes:
            _energy(c)
            time.sleep(0.3)
    elif door == "asus":
        got = psj(ASUS + "Invoke-CimMethod -InputObject $x -MethodName DEVS -Arguments @{Device_ID=[uint32]0x00120057;Control_status=[uint32]$env:K_V}", 30, K_V=str(int(value)))
        return any(v == 1 and not isinstance(v, bool) for v in (got[0] if got else {}).values())
    elif door == "acer":
        psj(ACER + "Invoke-CimMethod -InputObject $x -MethodName SetBatteryHealthControl -Arguments @{uBatteryNo=[byte]1;uFunctionMask=[byte]1;uFunctionStatus=[byte]$env:K_V;uReservedIn=[byte[]](0,0,0,0,0)}", 30, K_V=str(int(value)))
    elif door == "dell":
        psj(f"Get-CimInstance -Namespace {DELL} -ClassName BIOSAttributeInterface | Invoke-CimMethod -MethodName SetAttribute -Arguments @{{SecType=[uint32]0;SecHndCount=[uint32]0;SecHandle=[byte[]]@();AttributeName='PrimaryBattChargeCfg';AttributeValue=$env:K_V}}", 60, K_V=value)
    elif door == "hp":
        psj(f"Get-CimInstance -Namespace {HP} -ClassName HP_BIOSSettingInterface | Invoke-CimMethod -MethodName SetBIOSSetting -Arguments @{{Name='Battery Health Manager';Value=$env:K_V;Password='<utf-16/>'}}", 60, K_V=value)


def _windows_set(n):
    found = _doors(maker().lower())
    if not found:
        return None
    door, old = found
    value = str(n) if door == "asus" else CARE[door] if n < 100 else FULL[door]
    if old == value:
        return n if door == "asus" or n == 100 else 80
    journal().add("battery", "battery", {"at": door, "old": old}, "battery")
    told = _open(door, value)
    now = _doors(maker().lower())
    if not told and (not now or now[1] != value):       # many ASUS take the limit and never say which one they have
        journal().undo("battery")
        raise Refused("err.nochange")
    return n if door == "asus" or n == 100 else 80


@undoes("battery")
def _back(d):
    if d["at"] in ("lenovo", "asus", "acer", "dell", "hp"):
        told, now = _open(d["at"], d["old"]), _doors(maker().lower())
        if not told and now and now[1] != d["old"]:
            raise Refused("err.nochange")
    elif LINUX and Path(d["at"]).parent.parent == SUPPLY and re.fullmatch(r"charge_(control_)?start_threshold", os.path.basename(d["at"])) and os.path.exists(d["at"]):
        with contextlib.suppress(OSError):
            Path(d["at"]).write_text("0")


# ------------------------------------------------------------------------------------------------------------------------ what is shown
def state():
    import machine
    import sensors
    there, away = machine.battery()
    if not there:
        return {"there": False, "laptop": machine.laptop()}
    b = sensors.live().get("battery") or {}
    note, who = load(FILE, {}), maker().lower()
    limit, steps = _linux_get() if LINUX else (note.get("limit"), [80, 100])
    if WIN:
        can = "maybe" if any(m in who for m in ("lenovo", "asus", "acer", "dell", "alienware", "hp", "hewlett")) and note.get("can") is not False else "app"
        steps = STEPS if "asus" in who else steps
    elif MAC:
        new = [int(x) for x in re.findall(r"\d+", platform.mac_ver()[0])[:2]] >= [26, 4] and platform.machine() == "arm64"
        can = "mac" if new else "no"      # macOS has the switch and lets nobody else touch it
    else:
        can = "yes" if limit else "no"
    habit = _habit()
    heat = b.get("temp")
    if limit and limit < 100:
        advice = "bt.kept"
    elif habit is not None and habit >= 70:
        advice = "bt.always"
    elif heat and heat >= 45:
        advice = "bt.hot"
    else:
        advice = "bt.fine" if habit is not None else "bt.limit"
    return {"there": True, "away": away, **b, "limit": limit, "steps": steps, "can": can, "app": next((v for k, v in APPS.items() if k in who), ""), "habit": habit, "advice": advice, "once": bool(note.get("back")), "tell": bool(settings().get("battery_tell"))}


def note():
    """Once an hour: is it plugged in and full? With two weeks of this it is known how this PC lives."""
    import machine
    there, away = machine.battery()
    if there:
        f = USER / "battery-habit.json"
        rows = load(f, [])
        rows.append(0 if away else 1)
        save(f, json.dumps(rows[-336:]))


def nudge():
    """For the PCs where nothing can stop the charge: it says once when to unplug it, and once when to plug it in. Only if it was asked for."""
    import machine
    import sensors
    if not settings().get("battery_tell") or not machine.battery()[0]:
        return None
    pct, away, f = (sensors.live().get("battery") or {}).get("pct"), machine.battery()[1], USER / "battery-told.json"
    if pct is None:
        return None
    why = "au.unplug" if not away and pct >= 80 else "au.plug" if away and pct <= 25 else None
    if why == load(f, {}).get("told"):
        return None
    save(f, {"told": why})
    return why


def _habit():
    """Of every hundred hours, how many plugged in. Nothing until a day has been seen."""
    rows = load(USER / "battery-habit.json", [])
    return round(sum(rows) * 100 / len(rows)) if len(rows) >= 24 else None


@action("battery", "root")
def _set(_ctx, args):
    """{limit: 60…100, once: charge it whole this time and go back to the limit}"""
    n = int(args.get("limit") or 80)
    if n not in STEPS:
        raise Refused("err.unknown")
    old = load(FILE, {})
    if LINUX:
        got = _linux_get()[0] if _linux_set(n) else None
    elif WIN:
        got = _windows_set(n)
    else:
        got = None
    if got is None:
        save(FILE, {"can": False})
        raise Refused("err.nobattery")
    data = {"limit": got, "can": True}
    if args.get("once") and old.get("limit", 100) < 100:
        data["back"], data["until"] = old["limit"], time.time() + 86400
    save(FILE, data)
    return {"limit": got}


def tick():
    """The administrator's part of the automatic look: after a full charge, the limit comes back. And if the PC forgot it, it is said again."""
    data = load(FILE, {})
    if data.get("back"):
        import sensors
        b = sensors.live().get("battery") or {}
        if (b.get("pct") or 0) >= 99 or time.time() > data.get("until", 0):
            _set(None, {"limit": data["back"]})
    elif data.get("limit", 100) < 100:
        if LINUX and _linux_get()[0] != data["limit"]:
            _linux_set(data["limit"])
        elif WIN:
            with contextlib.suppress(Refused):
                _windows_set(data["limit"])


def off():
    """What was changed goes back: for «as it was before»."""
    with contextlib.suppress(OSError):
        FILE.unlink()


needs_root("battery", lambda _a: True)
