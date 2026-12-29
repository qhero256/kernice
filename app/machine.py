# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What this PC is: processor, memory, graphics, disk, battery and system. It only looks."""
from __future__ import annotations

import contextlib
import functools
import json
import os
import platform
import re
import shutil
from pathlib import Path

from core import HOME, LINUX, MAC, WIN, read, run, tool

if WIN:
    import win

GB = 1 << 30
CARRIED = (8, 9, 10, 11, 14, 30, 31, 32)       # SMBIOS, type 3: portable, laptop, notebook, hand held, sub notebook, tablet, convertible, detachable
DISPLAY = r"HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def battery():
    """(there is one, it is what the PC runs on now)"""
    if LINUX:
        kinds = {p: read(p / "type") for p in Path("/sys/class/power_supply").glob("*")}
        bats = [p for p, k in kinds.items() if k == "Battery" and read(p / "scope") != "Device"]
        return bool(bats), bool(bats) and any(read(p / "status") == "Discharging" for p in bats)
    if WIN:
        import ctypes
        s = (ctypes.c_ubyte * 12)()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))
        there = s[1] not in (128, 255)
        return there, there and s[0] == 0
    out = run(["pmset", "-g", "batt"], 10)[1]
    return "InternalBattery" in out, "Battery Power" in out


def laptop():
    """Whether it is one of those that carry a battery, although it does not show up: the board says in which kind of box it is."""
    if battery()[0]:
        return True
    if LINUX:
        return read("/sys/class/dmi/id/chassis_type") in map(str, CARRIED)
    if WIN:
        import upgrade
        return any(kind == 3 and len(b) > 5 and b[5] & 0x7F in CARRIED for kind, b, _ in upgrade.pieces(upgrade.table()))
    return "MacBook" in run(["system_profiler", "SPHardwareDataType"], 20)[1]


def gpus():
    out = []
    if WIN:
        for k in win.subkeys(DISPLAY):
            if re.fullmatch(r"\d{4}", k):
                v = win.values(f"{DISPLAY}\\{k}")
                size = v.get("HardwareInformation.qwMemorySize") or v.get("HardwareInformation.MemorySize") or 0
                if isinstance(size, bytes):
                    size = int.from_bytes(size[:8], "little")
                if v.get("DriverDesc") and "Basic" not in v["DriverDesc"]:
                    out.append({"name": v["DriverDesc"], "vram": int(size), "driver": v.get("DriverVersion", "")})
    elif MAC:
        with contextlib.suppress(ValueError):
            for g in json.loads(run(["system_profiler", "SPDisplaysDataType", "-json"], 30)[1] or "{}").get("SPDisplaysDataType", []):
                m = re.match(r"(\d+)\s*(GB|MB)", g.get("spdisplays_vram", ""))
                out.append({"name": g.get("sppci_model", ""), "vram": int(m[1]) * (GB if m[2] == "GB" else 1 << 20) if m else 0, "driver": ""})
    else:
        text = run(["lspci", "-D"], 10)[1] if tool("lspci") else ""
        for d in sorted({os.path.realpath(p) for p in Path("/sys/class/drm").glob("card[0-9]*/device")}):
            at, ids = os.path.basename(d), read(f"{d}/vendor")
            m = re.search(rf"^{re.escape(at)} [^:]+: (.+?)(?: \(rev \w+\))?$", text, re.M)
            maker = {"0x10de": "NVIDIA", "0x1002": "AMD", "0x8086": "Intel"}.get(ids)
            if not m and not maker:
                continue   # a virtual screen, not a graphics card
            name, vram = m[1] if m else maker, int(read(f"{d}/mem_info_vram_total") or 0)
            if ids == "0x10de" and tool("nvidia-smi"):
                code, row = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], 15)
                if code == 0 and "," in row:
                    name, mb = row.splitlines()[0].rsplit(",", 1)
                    vram = int(re.sub(r"\D", "", mb) or 0) << 20
            driver = os.path.basename(os.path.realpath(f"{d}/driver")) if os.path.exists(f"{d}/driver") else ""
            out.append({"name": re.sub(r"\b(Corporation|Inc\.|Advanced Micro Devices, |\[AMD/ATI\] ?)", "", name).strip(), "vram": vram, "driver": driver})
    return out


def system_name():
    if WIN:
        v = win.values(r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion")
        name, build = v.get("ProductName", "Windows"), int(v.get("CurrentBuildNumber", 0) or 0)
        return f"{name.replace('Windows 10', 'Windows 11') if build >= 22000 else name} {v.get('DisplayVersion', '')}".strip()
    if MAC:
        return f"macOS {platform.mac_ver()[0]}"
    m = re.search(r'^PRETTY_NAME="?([^"\n]+)', read("/etc/os-release"), re.M)
    return m[1] if m else "Linux"


def distro():
    """The families of this distro: {'ubuntu', 'debian'}…"""
    t = read("/etc/os-release")
    return {w for k in ("ID", "ID_LIKE") for m in [re.search(rf'^{k}="?([^"\n]+)', t, re.M)] if m for w in m[1].split()}


@functools.lru_cache(1)
def facts():
    """What does not change while Kernice is open."""
    if WIN:
        cpu = win.values(r"HKLM\HARDWARE\DESCRIPTION\System\CentralProcessor\0")
        name, mhz, ram = cpu.get("ProcessorNameString", ""), cpu.get("~MHz", 0), win.mem()[0]
        cores = 0
    elif MAC:
        name = run(["sysctl", "-n", "machdep.cpu.brand_string"], 5)[1].strip()
        mhz = int(run(["sysctl", "-n", "hw.cpufrequency_max"], 5)[1].strip() or 0) // 10**6 if platform.machine() == "x86_64" else 0
        ram, cores = int(run(["sysctl", "-n", "hw.memsize"], 5)[1] or 0), int(run(["sysctl", "-n", "hw.physicalcpu"], 5)[1].strip() or 0)
    else:
        info = read("/proc/cpuinfo")
        m = re.search(r"^(?:model name|Model|Hardware)\s*:\s*(.+)$", info, re.M)
        name = m[1] if m else platform.machine()
        mhz = int(read("/sys/devices/system/cpu/cpu0/cpufreq/cpuinfo_max_freq") or 0) // 1000
        if not mhz and (m := re.search(r"^cpu MHz\s*:\s*(\d+)", info, re.M)):
            mhz = int(m[1])
        ram = int(re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))[1]) * 1024
        cores = len({read(p) for p in Path("/sys/devices/system/cpu").glob("cpu[0-9]*/topology/thread_siblings_list")})
    return {"system": system_name(), "cpu": re.sub(r"\((R|TM)\)|\s+(CPU|Processor)\b", "", name).strip(), "mhz": mhz, "threads": os.cpu_count() or 1,
            "cores": cores or os.cpu_count() or 1, "ram": ram, "gpus": gpus(), "arch": platform.machine(), "battery": battery()[0]}


def disk():
    """The disk of the system."""
    u = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\" if WIN else HOME if LINUX else "/")
    return {"total": u.total, "free": u.free}


def low():
    """A PC with little memory, for which more is worth giving up."""
    return facts()["ram"] <= 4.5 * GB
