# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The parts of Windows that have no command of their own: memory, processes, registry and services."""
from __future__ import annotations

import contextlib
import ctypes
import os
import re
import winreg
from ctypes import wintypes as w

from core import journal, ps, psj, run, undoes

k32, ntdll, psapi, adv = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("ntdll"), ctypes.WinDLL("psapi"), ctypes.WinDLL("advapi32", use_last_error=True)
k32.OpenProcess.restype, k32.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
k32.CloseHandle.argtypes = [w.HANDLE]
k32.CreateToolhelp32Snapshot.restype = w.HANDLE
k32.CreateFileW.restype, k32.CreateFileW.argtypes = w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
k32.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
k32.GetCurrentProcess.restype = w.HANDLE
k32.SetProcessInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
k32.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]
k32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
k32.ProcessIdToSessionId.argtypes = [w.DWORD, ctypes.POINTER(w.DWORD)]
for f in ("NtSuspendProcess", "NtResumeProcess"):
    getattr(ntdll, f).argtypes = [w.HANDLE]
psapi.EmptyWorkingSet.argtypes = [w.HANDLE]


class MemStatus(ctypes.Structure):
    _fields_ = [("len", w.DWORD), ("load", w.DWORD)] + [(n, ctypes.c_ulonglong) for n in ("total", "avail", "ptotal", "pavail", "vtotal", "vavail", "ext")]


class Entry(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                ("ppid", w.DWORD), ("base", w.LONG), ("flags", w.DWORD), ("exe", ctypes.c_wchar * 260)]


class Counters(ctypes.Structure):
    _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, ctypes.c_size_t) for n in ("peak", "ws", "qpp", "qp", "qpn", "qn", "page", "peakpage", "private")]


k32.Process32FirstW.argtypes = k32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.POINTER(Counters), w.DWORD]


def mem():
    s = MemStatus(len=ctypes.sizeof(MemStatus))
    k32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.total, s.avail


@contextlib.contextmanager
def opened(pid, rights):
    h = k32.OpenProcess(rights, False, pid)
    try:
        yield h
    finally:
        if h:
            k32.CloseHandle(h)


def processes():
    """(pid, parent, exe name, full path, private bytes, session)"""
    snap = k32.CreateToolhelp32Snapshot(2, 0)
    e, out = Entry(size=ctypes.sizeof(Entry)), []
    more = k32.Process32FirstW(snap, ctypes.byref(e))
    while more:
        path, used, session = "", 0, w.DWORD()
        with opened(e.pid, 0x1000) as h:   # PROCESS_QUERY_LIMITED_INFORMATION
            if h:
                buf, n = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                    path = buf.value
                c = Counters(cb=ctypes.sizeof(Counters))
                if psapi.GetProcessMemoryInfo(h, ctypes.byref(c), c.cb):
                    used = min(c.ws, c.private)
        k32.ProcessIdToSessionId(e.pid, ctypes.byref(session))
        out.append((e.pid, e.ppid, e.exe, path, used, session.value))
        more = k32.Process32NextW(snap, ctypes.byref(e))
    k32.CloseHandle(snap)
    return out


def session():
    s = w.DWORD()
    k32.ProcessIdToSessionId(os.getpid(), ctypes.byref(s))
    return s.value


def desktop():
    """Who has the desktop of this session open, by the number Windows gives to each person (SID)."""
    rows = psj("Get-CimInstance Win32_Process -Filter \"Name='explorer.exe' AND SessionId=$env:K_S\" | Invoke-CimMethod -MethodName GetOwnerSid | Select-Object Sid", 30, K_S=str(session()))
    return next((r["Sid"] for r in rows if re.fullmatch(r"S-1-5-21(-\d+){4}|S-1-12-1(-\d+){4}", str(r.get("Sid")))), None)


def suspend(pid, sleep=True):
    with opened(pid, 0x0800) as h:
        return bool(h) and (ntdll.NtSuspendProcess if sleep else ntdll.NtResumeProcess)(h) == 0


def trim(pid):
    with opened(pid, 0x1000 | 0x0100) as h:   # …| PROCESS_SET_QUOTA
        return bool(h) and bool(psapi.EmptyWorkingSet(h))


def efficient(pid, on=True):
    """EcoQoS and low memory priority: what is behind leaves the good cores and the RAM to what is in front."""
    with opened(pid, 0x0200) as h:
        if not h:
            return False
        power, low = (ctypes.c_ulong * 3)(1, 1 if on else 0, 1 if on else 0), ctypes.c_ulong(2 if on else 5)
        k32.SetProcessInformation(h, 0, ctypes.byref(low), 4)
        return bool(k32.SetProcessInformation(h, 4, ctypes.byref(power), 12))


def priority(pid, cls):
    with opened(pid, 0x0200) as h:
        return bool(h) and bool(k32.SetPriorityClass(h, cls))


def asleep():
    """When it went to sleep and when it woke up, the last time: seconds, in the count of GetTickCount64. Zeros if it has not slept."""
    f, out = ctypes.WinDLL("powrprof").CallNtPowerInformation, []
    f.argtypes = [ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p, w.ULONG]
    for what in (15, 14):      # LastSleepTime, LastWakeTime
        n = ctypes.c_ulonglong(0)
        out.append(n.value / 1e7 if f(what, None, 0, ctypes.byref(n), 8) == 0 else 0)
    return tuple(out)


@contextlib.contextmanager
def device(path, rights=0):
    """A part of the PC, to be asked: ask(code, question, room) gives the bytes it answers, or nothing. Without `rights` it is only asked, never read or written."""
    h = k32.CreateFileW(path, rights, 3, None, 3, 0, None)
    if h in (None, w.HANDLE(-1).value):
        raise OSError(ctypes.get_last_error(), path)

    def ask(code, question=b"", room=64):
        said, got = ctypes.create_string_buffer(room), w.DWORD()
        return said.raw[:got.value] if k32.DeviceIoControl(h, code, question, len(question), said, room, ctypes.byref(got), None) else b""
    try:
        yield ask
    finally:
        k32.CloseHandle(h)


def interfaces(guid):
    """The paths of the parts of the PC of one class, to open them."""
    import uuid
    cfg, kind, n = ctypes.WinDLL("cfgmgr32"), uuid.UUID(guid).bytes_le, w.ULONG()
    if cfg.CM_Get_Device_Interface_List_SizeW(ctypes.byref(n), kind, None, 0) or n.value < 2:
        return []
    names = (ctypes.c_wchar * n.value)()
    return [] if cfg.CM_Get_Device_Interface_ListW(kind, None, names, n, 0) else [x for x in names[:].split("\0") if x]


def privilege(name):
    class Luid(ctypes.Structure):
        _fields_ = [("count", w.DWORD), ("low", w.DWORD), ("high", w.LONG), ("attr", w.DWORD)]
    adv.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    adv.AdjustTokenPrivileges.argtypes = [w.HANDLE, w.BOOL, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    tok, t = w.HANDLE(), Luid(count=1, attr=2)
    if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x28, ctypes.byref(tok)):
        return False
    adv.LookupPrivilegeValueW(None, name, ctypes.byref(t, 4))
    done = adv.AdjustTokenPrivileges(tok, False, ctypes.byref(t), 0, None, None) and ctypes.get_last_error() == 0
    k32.CloseHandle(tok)
    return bool(done)


def memory_list(command):
    """2 empties working sets, 3 writes what changed, 5 drops the least used of the standby list (not the useful part)."""
    c = ctypes.c_int(command)
    return ntdll.NtSetSystemInformation(80, ctypes.byref(c), 4) == 0


# ------------------------------------------------------------------------------------------------------------------------ registry
HIVES = {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE, "HKCR": winreg.HKEY_CLASSES_ROOT, "HKU": winreg.HKEY_USERS}
SZ, DWORD, BINARY = winreg.REG_SZ, winreg.REG_DWORD, winreg.REG_BINARY


def split(path):
    hive, _, sub = path.partition("\\")
    return HIVES[hive], sub


def get(path, name, default=None):
    hive, sub = split(path)
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def kind(path, name):
    """The type a value has, or None."""
    hive, sub = split(path)
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return winreg.QueryValueEx(k, name)[1]
    except OSError:
        return None


def subkeys(path, view=winreg.KEY_WOW64_64KEY):
    hive, sub = split(path)
    out = []
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | view) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                with contextlib.suppress(OSError):
                    out.append(winreg.EnumKey(k, i))
    except OSError:
        pass
    return out


def values(path, view=winreg.KEY_WOW64_64KEY):
    hive, sub = split(path)
    out = {}
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | view) as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                with contextlib.suppress(OSError):
                    n, v, _ = winreg.EnumValue(k, i)
                    out[n] = v
    except OSError:
        pass
    return out


def put(path, name, value, kind):
    hive, sub = split(path)
    with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, name, 0, kind, value)


def drop(path, name):
    hive, sub = split(path)
    with contextlib.suppress(FileNotFoundError):
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
            winreg.DeleteValue(k, name)


def drop_tree(path, view=winreg.KEY_WOW64_64KEY):
    hive, sub = split(path)
    for child in subkeys(path, view):
        drop_tree(f"{path}\\{child}", view)
    with contextlib.suppress(OSError):
        winreg.DeleteKeyEx(hive, sub, view)


def flush():
    """The registry goes to the disk now. By itself it waits a little, and what was still waiting is lost if the light goes out."""
    import core
    for at in [*(f"HKLM\\{n}" for n in ("SYSTEM", "SOFTWARE", "DRIVERS", "BCD00000000")), *(f"HKU\\{n}" for n in subkeys("HKU"))] if core.is_admin() else ["HKCU", r"HKCU\Software\Classes"]:
        hive, sub = split(at)
        with contextlib.suppress(OSError):
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                winreg.FlushKey(k)


def _new(path):
    """The first folder of the registry on the way to `path` that is not there yet, or None."""
    hive, sub = split(path)
    parts = sub.split("\\")
    for n in range(1, len(parts) + 1):
        try:
            winreg.OpenKey(hive, "\\".join(parts[:n]), 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY).Close()
        except FileNotFoundError:
            return path.partition("\\")[0] + "\\" + "\\".join(parts[:n])
        except OSError:
            return None
    return None


def there(path):
    return _new(path) is None


def _unmake(path, made):
    """Takes out the folders that were made to write there, from the last one up to `made`, as long as they are empty."""
    while made and (path + "\\").startswith(made + "\\"):
        hive, sub = split(path)
        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
                if any(winreg.QueryInfoKey(k)[:2]):
                    return
            winreg.DeleteKeyEx(hive, sub, winreg.KEY_WOW64_64KEY)
        except FileNotFoundError:
            pass
        except OSError:
            return
        path = path.rpartition("\\")[0]


def set_reg(key, path, name, value, kind=DWORD, group="boost"):
    hive, sub = split(path)
    old, old_kind = None, kind
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            old, old_kind = winreg.QueryValueEx(k, name)
    except OSError:
        pass
    if old == value:
        return
    keep = old.hex() if isinstance(old, bytes) else old
    row = {"at": f"{path}|{name}", "path": path, "name": name, "old": keep, "type": old_kind, "bin": isinstance(old, bytes), "new": value.hex() if isinstance(value, bytes) else value, "kind": kind}
    # The folder may be there because of an earlier change: whichever of them is undone last takes it out.
    made = _new(path) or next((r["data"]["made"] for r in journal().all() if r["kind"] == "reg" and r["data"].get("made") and (path + "\\").startswith(r["data"]["made"] + "\\")), None)
    wrote = journal().add(key, "reg", {**row, "made": made} if made else row, group)
    try:
        put(path, name, value, kind)
    except OSError:
        if wrote:
            journal().drop(wrote)       # Windows did not let it: nothing changed
        raise


def del_reg(key, path, name, group="boost"):
    """Takes a value out, written down first."""
    hive, sub = split(path)
    try:
        with winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            old, kind = winreg.QueryValueEx(k, name)
    except OSError:
        return
    wrote = journal().add(key, "reg", {"at": f"{path}|{name}", "path": path, "name": name, "old": old.hex() if isinstance(old, bytes) else old, "type": kind, "bin": isinstance(old, bytes), "new": None, "kind": kind}, group)
    try:
        drop(path, name)
    finally:
        if wrote and get(path, name) is not None:
            journal().drop(wrote)       # Windows did not let it: nothing changed


@undoes("reg")
def _reg(d):
    if d["old"] is None:
        if get(d["path"], d["name"]) is not None:       # where Windows does not let it be written, it does not let it be deleted either
            drop(d["path"], d["name"])
        _unmake(d["path"], d.get("made"))
    else:
        put(d["path"], d["name"], bytes.fromhex(d["old"]) if d.get("bin") else d["old"], d["type"])


# ------------------------------------------------------------------------------------------------------------------------ services
SERVICES = r"HKLM\SYSTEM\CurrentControlSet\Services"
START = {2: "auto", 3: "demand", 4: "disabled"}


def service(name):
    """How a service starts (2 with Windows, 3 when asked, 4 never), or None if it is not in this PC."""
    return get(f"{SERVICES}\\{name}", "Start")


def next_start(path, to):
    """Windows gives it that name the next time it starts, before anything opens it."""
    k32.MoveFileExW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.DWORD]
    return bool(k32.MoveFileExW(str(path), str(to), 4))


def running(name):
    return "RUNNING" in run(["sc", "query", name], 15)[1]


def set_service(key, name, start, group="boost"):
    old = service(name)
    if old is None or old == start:
        return
    delayed = get(f"{SERVICES}\\{name}", "DelayedAutostart", 0)
    wrote = journal().add(key, "service", {"at": name, "old": "delayed-auto" if old == 2 and delayed else START.get(old, "demand"), "ran": running(name), "new": start}, group)
    if run(["sc", "config", name, "start=", START[start]], 30)[0]:
        if wrote:
            journal().drop(wrote)   # Windows did not let it: nothing changed
    elif start == 4:
        run(["sc", "stop", name], 30)


@undoes("service")
def _service(d):
    if service(d["at"]) is None:        # its program is not here any more: there is nothing to put back
        return
    code, out = run(["sc", "config", d["at"], "start=", d["old"]], 30)
    if code:
        raise OSError(out[-200:])
    if d.get("ran"):
        run(["sc", "start", d["at"]], 30)
    elif d["old"] == "disabled":
        run(["sc", "stop", d["at"]], 30)


def owner(path):
    """Whose a file or a folder is, as Windows writes it (S-1-5-32-544: the administrators). Empty if it is not known."""
    adv, sid, box, text = ctypes.WinDLL("advapi32"), ctypes.c_void_p(), ctypes.c_void_p(), w.LPWSTR()
    adv.GetNamedSecurityInfoW.argtypes = [w.LPCWSTR, ctypes.c_int, w.DWORD, *[ctypes.c_void_p] * 5]
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(w.LPWSTR)]
    if adv.GetNamedSecurityInfoW(str(path), 1, 1, ctypes.byref(sid), None, None, None, ctypes.byref(box)):
        return ""
    try:
        return text.value if adv.ConvertSidToStringSidW(sid, ctypes.byref(text)) else ""
    finally:
        k32.LocalFree(ctypes.c_void_p(box.value))


RESTORE = r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore"


def protected():
    """Whether Windows keeps restore points."""
    return bool(get(RESTORE, "RPSessionInterval"))


def restore_point():
    """A restore point of Windows, if its protection is on: where it is off, or nobody has set it up yet, asking for one either fails or turns it on, and it is
    left written. Windows makes one a day at most, unless this is said, and it is written down as any other change: the light may go out meanwhile."""
    if not protected():
        return False
    try:
        with contextlib.suppress(OSError):
            set_reg("point", RESTORE, "SystemRestorePointCreationFrequency", 0, group="point")
        return ps("Checkpoint-Computer -Description 'Kernice' -RestorePointType MODIFY_SETTINGS -ErrorAction Stop; 'made'", 180)[1].strip().endswith("made")
    finally:
        journal().undo("point")
