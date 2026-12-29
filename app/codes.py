# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What the codes of Windows mean. The name is the one of Microsoft; the family says where to look first, not who is guilty: only the
driver named in the dump, or a test, says that. Reference: learn.microsoft.com, «Bug check code reference»."""
from __future__ import annotations

import re
import struct

# code: (name, family) — families: driver, ram, disk, gpu, cpu, power, system
SCREENS = {
    0x01: ("APC_INDEX_MISMATCH", "driver"), 0x0A: ("IRQL_NOT_LESS_OR_EQUAL", "driver"), 0x12: ("TRAP_CAUSE_UNKNOWN", "cpu"), 0x18: ("REFERENCE_BY_POINTER", "driver"), 0x19: ("BAD_POOL_HEADER", "driver"),
    0x1A: ("MEMORY_MANAGEMENT", "ram"), 0x1E: ("KMODE_EXCEPTION_NOT_HANDLED", "driver"), 0x23: ("FAT_FILE_SYSTEM", "disk"), 0x24: ("NTFS_FILE_SYSTEM", "disk"), 0x2E: ("DATA_BUS_ERROR", "ram"),
    0x3B: ("SYSTEM_SERVICE_EXCEPTION", "driver"), 0x3D: ("INTERRUPT_EXCEPTION_NOT_HANDLED", "driver"), 0x3F: ("NO_MORE_SYSTEM_PTES", "driver"), 0x44: ("MULTIPLE_IRP_COMPLETE_REQUESTS", "driver"),
    0x4E: ("PFN_LIST_CORRUPT", "ram"), 0x50: ("PAGE_FAULT_IN_NONPAGED_AREA", "ram"), 0x51: ("REGISTRY_ERROR", "system"), 0x74: ("BAD_SYSTEM_CONFIG_INFO", "system"), 0x77: ("KERNEL_STACK_INPAGE_ERROR", "disk"),
    0x7A: ("KERNEL_DATA_INPAGE_ERROR", "disk"), 0x7B: ("INACCESSIBLE_BOOT_DEVICE", "disk"), 0x7C: ("BUGCODE_NDIS_DRIVER", "driver"), 0x7E: ("SYSTEM_THREAD_EXCEPTION_NOT_HANDLED", "driver"),
    0x7F: ("UNEXPECTED_KERNEL_MODE_TRAP", "ram"), 0x80: ("NMI_HARDWARE_FAILURE", "cpu"), 0x8E: ("KERNEL_MODE_EXCEPTION_NOT_HANDLED", "driver"), 0x92: ("SPIN_LOCK_NOT_OWNED", "driver"),
    0x9C: ("MACHINE_CHECK_EXCEPTION", "cpu"), 0x9F: ("DRIVER_POWER_STATE_FAILURE", "power"), 0xA0: ("INTERNAL_POWER_ERROR", "power"), 0xA5: ("ACPI_BIOS_ERROR", "power"), 0xBE: ("ATTEMPTED_WRITE_TO_READONLY_MEMORY", "driver"),
    0xC1: ("SPECIAL_POOL_DETECTED_MEMORY_CORRUPTION", "driver"), 0xC2: ("BAD_POOL_CALLER", "driver"), 0xC4: ("DRIVER_VERIFIER_DETECTED_VIOLATION", "driver"), 0xC5: ("DRIVER_CORRUPTED_EXPOOL", "driver"),
    0xCA: ("PNP_DETECTED_FATAL_ERROR", "driver"), 0xCE: ("DRIVER_UNLOADED_WITHOUT_CANCELLING_PENDING_OPERATIONS", "driver"), 0xD1: ("DRIVER_IRQL_NOT_LESS_OR_EQUAL", "driver"),
    0xD5: ("DRIVER_PAGE_FAULT_IN_FREED_SPECIAL_POOL", "driver"), 0xDA: ("SYSTEM_PTE_MISUSE", "driver"), 0xDE: ("POOL_CORRUPTION_IN_FILE_AREA", "driver"), 0xE2: ("MANUALLY_INITIATED_CRASH", "system"),
    0xE3: ("RESOURCE_NOT_OWNED", "driver"), 0xEA: ("THREAD_STUCK_IN_DEVICE_DRIVER", "gpu"), 0xED: ("UNMOUNTABLE_BOOT_VOLUME", "disk"), 0xEF: ("CRITICAL_PROCESS_DIED", "system"), 0xF4: ("CRITICAL_OBJECT_TERMINATION", "disk"),
    0xF7: ("DRIVER_OVERRAN_STACK_BUFFER", "driver"), 0xFC: ("ATTEMPTED_EXECUTE_OF_NOEXECUTE_MEMORY", "driver"), 0xFE: ("BUGCODE_USB_DRIVER", "driver"), 0x101: ("CLOCK_WATCHDOG_TIMEOUT", "cpu"),
    0x109: ("CRITICAL_STRUCTURE_CORRUPTION", "ram"), 0x10D: ("WDF_VIOLATION", "driver"), 0x10E: ("VIDEO_MEMORY_MANAGEMENT_INTERNAL", "gpu"), 0x113: ("VIDEO_DXGKRNL_FATAL_ERROR", "gpu"),
    0x116: ("VIDEO_TDR_FAILURE", "gpu"), 0x117: ("VIDEO_TDR_TIMEOUT_DETECTED", "gpu"), 0x119: ("VIDEO_SCHEDULER_INTERNAL_ERROR", "gpu"), 0x11B: ("DRIVER_RETURNED_HOLDING_CANCEL_LOCK", "driver"),
    0x122: ("WHEA_INTERNAL_ERROR", "cpu"), 0x124: ("WHEA_UNCORRECTABLE_ERROR", "cpu"), 0x12B: ("FAULTY_HARDWARE_CORRUPTED_PAGE", "ram"), 0x133: ("DPC_WATCHDOG_VIOLATION", "driver"),
    0x139: ("KERNEL_SECURITY_CHECK_FAILURE", "driver"), 0x13A: ("KERNEL_MODE_HEAP_CORRUPTION", "driver"), 0x141: ("VIDEO_ENGINE_TIMEOUT_DETECTED", "gpu"), 0x144: ("BUGCODE_USB3_DRIVER", "driver"),
    0x14F: ("PDC_WATCHDOG_TIMEOUT", "power"), 0x154: ("UNEXPECTED_STORE_EXCEPTION", "disk"), 0x15E: ("BUGCODE_NDIS_DRIVER_LIVE_DUMP", "driver"), 0x160: ("WIN32K_ATOMIC_CHECK_FAILURE", "system"),
    0x18B: ("SECURE_KERNEL_ERROR", "system"), 0x1A8: ("SOFT_RESTART_FATAL_ERROR", "system"), 0x1C7: ("STORE_DATA_STRUCTURE_CORRUPTION", "ram"), 0x1CA: ("SYNTHETIC_WATCHDOG_TIMEOUT", "driver"),
    0x1D5: ("DRIVER_PNP_WATCHDOG", "driver"), 0x1D8: ("REFERENCE_COUNT_CORRUPTION", "driver"), 0xC000021A: ("WINLOGON_FATAL_ERROR", "system"), 0xC0000221: ("STATUS_IMAGE_CHECKSUM_MISMATCH", "disk"),
}


def screen(code):
    code &= 0xFFFFFFFF
    if code & 0xF0000000 == 0x10000000:      # the same one, seen by Windows with an «M» at the end of the name
        code &= 0x0FFFFFFF
    name, family = SCREENS.get(code, ("", "driver"))
    return {"code": f"0x{code:08X}", "name": name, "family": family}


# what its numbers add: code → (which number, {value: key of the text}). Only what Microsoft documents and changes what has to be done.
_IO = {0xC000009C: "hn.sector", 0xC000016A: "hn.sector", 0xC000003F: "hn.sector", 0xC000009D: "hn.gone", 0xC000000E: "hn.gone", 0xC00000A3: "hn.gone", 0xC0000185: "hn.cable", 0xC000009A: "hn.full", 0xC0000034: "hn.gone"}
HINTS = {0x9F: (1, {1: "hn.held", 2: "hn.held", 3: "hn.held", 4: "hn.stuck"}), 0x124: (1, {0: "hn.chip", 4: "hn.pcie", 5: "hn.chip"}), 0x133: (1, {0: "hn.long", 1: "hn.long"}), 0x7A: (2, _IO), 0x77: (1, _IO),
         0x1A: (1, {0x41792: "hn.onebit", 0x41201: "hn.onebit", 0x41284: "hn.onebit", 0x403: "hn.onebit", 0x411: "hn.onebit"}), 0x139: (1, {2: "hn.over", 3: "hn.list"}), 0x101: (4, {}), 0xF4: (1, {3: "hn.system", 6: "hn.system"})}


def hint(code, params):
    """One sentence more about this blue screen in particular, or nothing. params: numbers, or the text «0x1, 0x2…» of Windows."""
    if isinstance(params, str):
        params = [int(x, 16) for x in re.findall(r"0x([0-9a-fA-F]+)", params)]
    where, keys = HINTS.get(code & 0x0FFFFFFF, (0, {}))
    return keys.get(params[where - 1] & 0xFFFFFFFF, "") if where and len(params) >= where else ""


def cut(button, sleeping, code=0):
    """Why the PC was cut off, from what Windows writes down on coming back (Kernel-Power 41): the button held down is a frozen PC, not the plug."""
    return "" if code else "button" if button else "asleep" if sleeping else "cut"


# what stops a program: code of the exception → family
STOPS = {"c0000005": "app", "c0000409": "app", "c0000374": "app", "c00000fd": "app", "e0434352": "app", "c0000135": "missing", "c000007b": "missing", "c0000142": "missing", "c0000139": "missing",
         "c0000017": "nomem", "c000012d": "nomem", "c0000006": "disk", "c000001d": "old"}


def dump(data):
    """The driver a dump of a blue screen points at. What does not look like a driver is not said: better nothing than an innocent.
    data: the file, whole or its first megabyte. {code, params, when, driver, stack}"""
    if data[:8] != b"PAGEDU64" or len(data) < 0x2100:
        return None
    code, = struct.unpack_from("<I", data, 0x38)
    params = struct.unpack_from("<4Q", data, 0x40)
    out = {"code": code, "params": [f"0x{p:X}" for p in params], "driver": "", "stack": []}
    kind, = struct.unpack_from("<I", data, 0xF98)
    when, = struct.unpack_from("<Q", data, 0xFA8)
    if 0x01D00000 < when >> 32 < 0x02000000:
        out["when"] = when / 1e7 - 11644473600
    if kind != 4:      # only the small ones have the list we read
        return out

    def u32(at):
        return struct.unpack_from("<I", data, at)[0] if 0 <= at <= len(data) - 4 else 0

    def name(at):
        n = u32(at)
        if not at or not 4 < n < 200 or at + 4 + n * 2 > len(data):
            return ""
        s = data[at + 4:at + 4 + n * 2].decode("utf-16-le", "replace").split("\0")[0]
        s = s.replace("/", "\\").rsplit("\\", 1)[-1]
        return s if s.isprintable() and s.isascii() and s.lower().endswith((".sys", ".dll", ".exe")) else ""
    head = 0x2000
    first, count, stack, size, broken = u32(head + 0x30), u32(head + 0x34), u32(head + 0x28), u32(head + 0x2C), u32(head + 0x40)
    out["driver"] = name(broken)
    mods = []
    if 4 < count < 2000:
        for step in range(0x80, 0x100, 8):
            if all(name(u32(first + i * step)) for i in range(4)):     # the size of each entry changes with Windows: the good one gives names
                for i in range(count):
                    at = first + i * step
                    if (n := name(u32(at))) and at + 0x50 < len(data):
                        base, = struct.unpack_from("<Q", data, at + 8 + 0x30)
                        length = u32(at + 8 + 0x40)
                        if base >> 47 == 0x1FFFF and 0 < length < 1 << 28:
                            mods.append((base, base + length, n))
                break
    seen = []
    for at in range(stack, min(stack + size, len(data) - 8), 8) if stack else []:
        p, = struct.unpack_from("<Q", data, at)
        if p >> 47 == 0x1FFFF:
            n = next((n for a, b, n in mods if a <= p < b), "")
            if n and n not in seen:
                seen.append(n)
    out["stack"] = seen[:12]
    if not out["driver"]:
        out["driver"] = next((n for n in seen if n.lower() not in OWN), "")
    return out


# parts of Windows that are in every dump: they are where it showed, not who did it
OWN = {"ntoskrnl.exe", "ntkrnlmp.exe", "ntkrnlpa.exe", "hal.dll", "win32k.sys", "win32kbase.sys", "win32kfull.sys", "ci.dll", "clipsp.sys", "wdf01000.sys", "ntfs.sys", "fltmgr.sys", "ndis.sys", "tcpip.sys",
       "netio.sys", "dxgkrnl.sys", "dxgmms1.sys", "dxgmms2.sys", "watchdog.sys", "acpi.sys", "pci.sys", "storport.sys", "classpnp.sys", "disk.sys", "volsnap.sys", "partmgr.sys", "cng.sys", "ksecdd.sys",
       "pshed.dll", "intelppm.sys", "amdppm.sys", "usbxhci.sys", "usbhub3.sys", "ucx01000.sys", "portcls.sys", "ks.sys", "hidclass.sys", "win32kbase_rs.sys", "bootvid.dll", "kdcom.dll"}
