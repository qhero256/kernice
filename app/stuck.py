# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Files and folders that «cannot be deleted»: why not, and how they go.

First it is found out who has them (a program, a permission, a mark, an impossible name). Then they go to the quarantine of Kernice, from where
they come back. If something will not let go while the system runs, they go at the next start, before anything opens them."""
from __future__ import annotations

import contextlib
import os
import re
import secrets
import shutil
import stat
import time
from pathlib import Path

import core
from core import LINUX, MAC, STATE, WIN, Refused, action, journal, load, needs_root, ok, run, save, tool, undoes
from shred import forbidden

WAIT = STATE / "stuck.json"      # what goes at the next start


def long(path):
    """The form in which Windows accepts anything: names that end in a point or a space, «con», «aux» or a path of thousands of letters."""
    path = str(path)
    if not WIN or path.startswith("\\\\?\\"):
        return path
    return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path


def _paths(args):
    out = []
    for p in (args.get("paths") or [])[:200]:
        if not isinstance(p, str) or "\0" in p or not os.path.isabs(p) or ".." in re.split(r"[\\/]", p):
            continue
        p = p.rstrip("/") if not WIN else p.rstrip("\\/") if len(p) > 3 else p      # normpath would take away the final point that makes it impossible
        if os.path.lexists(long(p)):
            out.append(p)
    return out


# ---------------------------------------------------------------------------------------------------------------------- who has it
def holders(path):
    """The programs that have it open: [{pid, name, system}]"""
    if WIN:
        return _windows_holders(path)
    out = {}
    if LINUX:
        real = os.path.realpath(path)
        for pid in filter(str.isdigit, os.listdir("/proc")):
            hit = False
            for what in ("cwd", "exe"):
                with contextlib.suppress(OSError):
                    at = os.readlink(f"/proc/{pid}/{what}")
                    hit = hit or at == real or at.startswith(real + "/")
            with contextlib.suppress(OSError):
                for fd in os.scandir(f"/proc/{pid}/fd"):
                    with contextlib.suppress(OSError):
                        at = os.readlink(fd.path)
                        if at == real or at.startswith(real + "/"):
                            hit = True
                            break
            if hit and int(pid) != os.getpid():
                out[int(pid)] = core.read(f"/proc/{pid}/comm")
    elif tool("lsof"):
        for line in run(["lsof", "-w", "-F", "pc", *(["+D"] if os.path.isdir(path) else ["--"]), path], 60)[1].splitlines():
            if line[:1] == "p":
                pid = int(line[1:])
            elif line[:1] == "c" and pid != os.getpid():
                out[pid] = line[1:]
    return [{"pid": p, "name": n, "system": p < 100 or n in ("systemd", "launchd", "kernel_task", "Finder")} for p, n in out.items()]


def _windows_holders(path):
    """Windows itself tells it (Restart Manager), the same way the installers ask."""
    import ctypes
    from ctypes import wintypes as w

    class Proc(ctypes.Structure):
        _fields_ = [("pid", w.DWORD), ("start", w.FILETIME), ("name", w.WCHAR * 256), ("service", w.WCHAR * 64), ("kind", ctypes.c_int), ("status", w.ULONG), ("session", w.DWORD), ("again", w.BOOL)]
    files = [str(path)]
    if os.path.isdir(long(path)):
        files = []
        for base, _, names in os.walk(long(path)):
            files += [os.path.join(base, n).replace("\\\\?\\", "", 1) for n in names]
            if len(files) > 2000:
                break
    if not files:
        return []
    with contextlib.suppress(OSError):
        rm = ctypes.WinDLL("rstrtmgr")
        h, key = w.DWORD(), ctypes.create_unicode_buffer(33)
        if rm.RmStartSession(ctypes.byref(h), 0, key):
            return []
        try:
            files = files[:2000]
            rm.RmRegisterResources.argtypes = [w.DWORD, w.UINT, ctypes.POINTER(w.LPCWSTR), w.UINT, ctypes.c_void_p, w.UINT, ctypes.c_void_p]
            if rm.RmRegisterResources(h, len(files), (w.LPCWSTR * len(files))(*files), 0, None, 0, None):
                return []
            need, have, why = w.UINT(), w.UINT(64), w.DWORD()
            rows = (Proc * 64)()
            if rm.RmGetList(h, ctypes.byref(need), ctypes.byref(have), rows, ctypes.byref(why)):
                return []
            return [{"pid": r.pid, "name": r.name or r.service, "system": r.kind == 1000, "service": r.service, "explorer": r.kind == 4} for r in rows[:have.value]]
        finally:
            rm.RmEndSession(h)
    return []


def reasons(path):
    """Why it does not go, in order: [{k, a}]"""
    out, p = [], long(path)
    s = os.lstat(p)
    if forbidden(path):
        return [{"k": "sk.system", "a": {}}]
    who_has = holders(path)
    if who_has:
        out.append({"k": "sk.open", "a": {"name": ", ".join(sorted({h["name"] for h in who_has})[:4])}})
    base = os.path.basename(path)
    if WIN:
        if base != base.rstrip(". ") or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", base):
            out.append({"k": "sk.name", "a": {}})
        if len(path) > 255:
            out.append({"k": "sk.long", "a": {}})
        if getattr(s, "st_file_attributes", 0) & 1:
            out.append({"k": "sk.readonly", "a": {}})
        if not os.access(p, os.W_OK):
            out.append({"k": "sk.owner", "a": {}})
        return out
    if LINUX and re.match(r"\S*[ia]\S*\s", run(["lsattr", "-d", p], 10)[1]) and re.match(r"[-A-Za-z]*[ia]", run(["lsattr", "-d", p], 10)[1].split(" ")[0]):
        out.append({"k": "sk.locked", "a": {}})
    if MAC and getattr(s, "st_flags", 0) & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE):
        out.append({"k": "sk.locked", "a": {}})
    parent = os.path.dirname(path)
    if os.statvfs(parent).f_flag & os.ST_RDONLY:
        out.append({"k": "sk.rodisk", "a": {}})
    elif not os.access(parent, os.W_OK) or os.stat(parent).st_mode & stat.S_ISVTX and s.st_uid != os.getuid():
        out.append({"k": "sk.owner", "a": {}})
    return out


@action("stuck_look", "user")
def look(_ctx, args):
    rows = []
    for p in _paths(args):
        s = os.lstat(long(p))
        why = reasons(p)
        rows.append({"path": p, "folder": stat.S_ISDIR(s.st_mode), "size": core.size_of(long(p), 20000), "why": why or [{"k": "sk.free", "a": {}}], "can": not any(w["k"] in ("sk.system", "sk.rodisk") for w in why), "who": holders(p)})
    if not rows:
        raise Refused("err.nofile")
    return {"rows": rows}


# --------------------------------------------------------------------------------------------------------------------- how it goes
def _loosen(path, deep=False):
    """Takes off the marks and permissions that hold it. To take a folder away only the folder counts; to empty it, also what is inside, and
    never what a link inside points at."""
    p = long(path)
    if WIN:
        many = deep and os.path.isdir(p)
        if core.is_admin():
            for yes in ("Y", "S", "O", "J") if many else ("",):      # the letter of «yes» changes with the language of Windows
                if run(["takeown", "/f", p, "/a", *(["/r", "/skipsl", "/d", yes] if many else [])], 900)[0] == 0:
                    break
            run(["icacls", p, "/grant", "*S-1-5-32-544:F", "/l", "/c", "/q", *(["/t"] if many else [])], 900)
        run(["attrib", "-r", "-s", "-h", p, "/l"], 60)
    elif LINUX:
        run(["chattr", *(["-R"] if deep else []), "-f", "-i", "-a", p], 300)
    else:
        run(["chflags", "-h", *(["-R"] if deep else []), "nouchg,noschg", p], 300)


def bin_for(path):
    """A corner in the same disk, only for the administrator, where what is taken out waits 30 days. It can only be a rename: never a long copy."""
    parent = os.path.dirname(path)
    if os.stat(parent).st_dev == os.stat(STATE).st_dev and not WIN:
        return STATE / "stuck"
    if WIN:
        return Path(os.path.splitdrive(path)[0] + "\\") / "Kernice.bin"
    while not os.path.ismount(parent):
        parent = os.path.dirname(parent)
    return Path(parent) / ".kernice-bin"


def _bin(path):
    folder = bin_for(path)
    if not folder.exists():
        folder.mkdir(mode=0o700, parents=True)
        if WIN:
            run(["icacls", str(folder), "/inheritance:r", "/grant", "*S-1-5-32-544:(OI)(CI)F", "/grant", "*S-1-5-18:(OI)(CI)F"], 30)
            run(["attrib", "+h", str(folder)], 10)
    s = os.lstat(folder)
    if not stat.S_ISDIR(s.st_mode) or stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400 or not WIN and s.st_uid != 0:
        raise Refused("err.failed", why=str(folder))      # somebody left there a door to another place
    return folder / secrets.token_hex(8)


@action("stuck_go", "root")
def go(ctx, args):
    """Takes each one away: now if it can be, and if not at the next start."""
    out = {"gone": [], "boot": [], "failed": []}
    for path in _paths(args):
        if forbidden(path):
            raise Refused("err.system")
        if os.path.realpath(os.path.dirname(path)) != os.path.normpath(os.path.dirname(path)) and not WIN:
            out["failed"].append({"name": path, "why": "link"})      # the folder it is in is really another one
            continue
        ctx.say("sk.taking", name=os.path.basename(path))
        to, p = _bin(path), long(path)
        wrote = journal().add(os.path.basename(path), "stuck", {"at": path, "to": str(to), "t": int(time.time())}, "stuck")
        with contextlib.suppress(OSError):
            os.rename(p, to)
            out["gone"].append(path)
            continue
        _loosen(path)
        try:
            os.rename(p, to)
            out["gone"].append(path)
        except OSError as e:
            if _later(path, to):
                out["boot"].append(path)
            else:
                if wrote:
                    journal().drop(wrote)
                out["failed"].append({"name": path, "why": e.strerror or str(e)})
    return out


def _later(path, to):
    """At the next start, before any program opens it."""
    if WIN:
        import win
        win.k32.MoveFileExW.argtypes = [win.w.LPCWSTR, win.w.LPCWSTR, win.w.DWORD]
        return bool(win.k32.MoveFileExW(long(path), long(to), 4))      # MOVEFILE_DELAY_UNTIL_REBOOT
    if LINUX and ok(["systemctl", "--version"], 10):
        import offline
        rows = load(WAIT, [])
        save(WAIT, [*[r for r in rows if r["at"] != path], {"at": path, "to": str(to)}])
        return offline.want("stuck")
    return False


@undoes("stuck")
def _back(d):
    save(WAIT, [r for r in load(WAIT, []) if r["at"] != d["at"]]) if WAIT.exists() else None
    if not os.path.lexists(d["to"]):
        if os.path.lexists(long(d["at"])):
            if WIN:
                _forget(d)
            return      # it had not gone yet
        raise OSError("gone")
    if os.path.lexists(long(d["at"])):
        raise FileExistsError(d["at"])
    os.makedirs(os.path.dirname(d["at"]), exist_ok=True)
    os.rename(d["to"], long(d["at"]))


def _forget(d):
    """Out of the list of what Windows moves at the next start: pairs «from, to»."""
    import win
    at = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager"
    rows = win.get(at, "PendingFileRenameOperations") or []
    keep = []
    for a, b in zip(rows[::2], rows[1::2]):
        if a.lower() != ("\\??\\" + d["at"]).lower():
            keep += [a, b]
    if keep != rows:
        win.put(at, "PendingFileRenameOperations", keep, win.winreg.REG_MULTI_SZ) if keep else win.drop(at, "PendingFileRenameOperations")


def at_boot():
    """The part that `offline.py` calls before the system starts."""
    done = []
    for r in load(WAIT, []):
        with contextlib.suppress(OSError):
            _loosen(r["at"])
            os.rename(r["at"], r["to"])
            done.append(r["at"])
    with contextlib.suppress(OSError):
        WAIT.unlink()
    return done


def old(days=30):
    """What has been waiting for a month goes for good. Gives the bytes."""
    freed = 0
    for r in journal().all():
        if r["kind"] == "stuck" and time.time() - r["t"] > days * 86400:
            to = r["data"]["to"]
            if os.path.lexists(to):
                freed += core.size_of(to)
                _loosen(to, True)
                shutil.rmtree(to, ignore_errors=True) if os.path.isdir(to) and not os.path.islink(to) else os.unlink(to)
            journal().drop(r["id"])
    return freed


needs_root("stuck_go", lambda _a: True)
