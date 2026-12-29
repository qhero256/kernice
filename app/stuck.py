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
import stat
from pathlib import Path

import core
from core import LINUX, MAC, STATE, WIN, Refused, action, journal, load, needs_root, ok, run, save, tool, undoes
from reach import doors, long, loosen, move, plain, scrap, true
from shred import forbidden

WAIT = STATE / "stuck.json"      # what goes at the next start
PENDING = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager"


def _paths(args):
    out = []
    for p in (args.get("paths") or [])[:200]:
        if not isinstance(p, str) or "\0" in p or not os.path.isabs(p) or ".." in re.split(r"[\\/]", p):
            continue
        p = p.rstrip("/") if not WIN else p.rstrip("\\/") if len(p) > 3 else p      # normpath would take away the final point that makes it impossible
        if os.path.lexists(long(p)) and os.path.normcase(p) not in map(os.path.normcase, out):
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
            with contextlib.suppress(OSError), os.scandir(f"/proc/{pid}/fd") as fds:
                for fd in fds:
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
            files += [plain(os.path.join(base, n)) for n in names]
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
            need, have, why, code = w.UINT(64), w.UINT(), w.DWORD(), 234
            for _ in range(4):
                have.value = need.value + 8
                rows = (Proc * have.value)()
                code = rm.RmGetList(h, ctypes.byref(need), ctypes.byref(have), rows, ctypes.byref(why))
                if code != 234:     # there were more than what fitted
                    break
            if code:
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
    for p in dict.fromkeys(map(true, _paths(args))):
        s = os.lstat(long(p))
        why = reasons(p)
        rows.append({"path": p, "folder": stat.S_ISDIR(s.st_mode), "size": core.size_of(long(p), 20000), "why": why or [{"k": "sk.free", "a": {}}], "can": not any(w["k"] in ("sk.system", "sk.rodisk") for w in why), "who": holders(p)})
    if not rows:
        raise Refused("err.nofile")
    return {"rows": rows}


# --------------------------------------------------------------------------------------------------------------------- how it goes
def bin_for(path):
    """A corner in the same disk, only for the administrator, where what is taken out waits 30 days. It can only be a rename: never a long copy."""
    parent = os.path.dirname(path)
    if not WIN and os.stat(parent).st_dev == os.stat(STATE).st_dev:
        return STATE / "stuck"
    if WIN:
        return Path(os.path.splitdrive(path)[0] + "\\") / "Kernice.bin"
    while not os.path.ismount(parent):
        parent = os.path.dirname(parent)
    return Path(parent) / ".kernice-bin"


def _ours(folder, new):
    """Is that corner of the administrator, or did somebody else leave it there to be used by us?"""
    s = os.lstat(folder)
    if not stat.S_ISDIR(s.st_mode) or getattr(s, "st_file_attributes", 0) & 0x400:
        return False
    if WIN:
        import win
        return new or win.owner(folder) in ("S-1-5-32-544", "S-1-5-18", "S-1-1-0")      # the last one, in the disks where nothing is of anybody
    return new or s.st_uid in (0, os.stat(os.path.dirname(folder)).st_uid)      # a USB drive gives everything the same owner


def corner(path):
    """A free name in that corner."""
    STATE.mkdir(parents=True, exist_ok=True)
    first = bin_for(path)
    for n in range(20):
        folder, new = first.with_name(f"{first.name}-{n}") if n else first, False
        with contextlib.suppress(FileExistsError):
            os.mkdir(folder, 0o700)
            new = True
        if not _ours(folder, new):
            continue
        if WIN:
            if new:
                run(["icacls", str(folder), "/setowner", "*S-1-5-32-544", "/q"], 30)
            run(["icacls", str(folder), "/inheritance:r", "/grant:r", "*S-1-5-32-544:(OI)(CI)F", "/grant:r", "*S-1-5-18:(OI)(CI)F", "/q"], 30)
            run(["attrib", "+h", str(folder)], 10)
        elif new:
            os.chmod(folder, 0o700)
        return str(folder / secrets.token_hex(8))
    raise Refused("err.nowrite")


def _marks(path):
    """What has to be put back if it returns: whose it was and the marks that held it."""
    if WIN:
        import win
        return {"owner": win.owner(long(path))}
    if MAC:
        return {"flags": os.lstat(path).st_flags & (stat.UF_IMMUTABLE | stat.SF_IMMUTABLE)}
    m = re.match(r"[-A-Za-z]{8,}(?= )", run(["lsattr", "-d", path], 10)[1]) if tool("lsattr") else None
    return {"marks": "".join(x for x in "ia" if m and x in m[0])}


def _tight(d):
    """The marks and permissions it had, again."""
    at = long(d["path"])
    if WIN and os.path.exists(d["to"] + ".acl"):
        run(["icacls", long(os.path.dirname(d["path"])), "/restore", d["to"] + ".acl", "/q"], 300)
        if re.fullmatch(r"S-1-[\d-]+", d.get("owner", "")):
            run(["icacls", at, "/setowner", "*" + d["owner"], "/l", "/q"], 60)
        os.unlink(d["to"] + ".acl")
    elif d.get("flags"):
        with contextlib.suppress(OSError):
            os.chflags(at, os.lstat(at).st_flags | d["flags"], follow_symlinks=False)
    elif d.get("marks") and not os.path.islink(at):
        run(["chattr", *("+" + m for m in d["marks"]), at], 30)


def _waits(path):
    """Is it already noted to go at the next start?"""
    if WIN:
        return any(_said(a) == path.lower() for a in _pending()[::2])
    return any(r["at"] == path for r in load(WAIT, []))


def waiting():
    """What is to go at the next start and is still in its place: its rows in the journal."""
    noted = {_said(a) for a in _pending()[::2]} if WIN else {r["at"] for r in load(WAIT, [])}
    return [r for r in core.Journal(STATE / "undo.json").all() if r["kind"] == "stuck" and (r["data"]["path"].lower() if WIN else r["data"]["path"]) in noted] if noted else []


def call_off():
    """They stay where they are."""
    rows = waiting()
    if rows:
        journal().undo("stuck", ids=[r["id"] for r in rows])
    with contextlib.suppress(OSError):
        WAIT.unlink()


@action("stuck_go", "root")
def go(ctx, args):
    """Takes each one away: now if it can be, and if not at the next start."""
    out = {"gone": [], "boot": [], "failed": []}
    for path in _paths(args):
        name = os.path.basename(path)
        if forbidden(path):
            raise Refused("err.system")
        try:
            if os.path.normcase(true(path)) != os.path.normcase(path):
                raise Refused("err.changed")        # the folder it is in is really another one
            if doors(path):
                raise Refused("err.mounted", name=name)
            ctx.say("sk.taking", name=name)
            out["gone" if _go(path, name) else "boot"].append(path)
        except Refused as e:
            out["failed"].append({"name": path, "key": e.key, "a": e.args_})
        except OSError as e:
            out["failed"].append({"name": path, "why": e.strerror or str(e)})
    return out


def _go(path, name):
    """True if it is out, False if it goes at the next start."""
    j = journal()
    for r in j.rows():
        if r["kind"] == "stuck" and r["data"]["path"] == path and not os.path.lexists(r["data"]["to"]):
            if _waits(path):
                return False
            j.drop(r["id"])     # it was to go in a start that could not take it either
    to = corner(path)
    d = {"at": to, "path": path, "to": to, **_marks(path)}
    wrote = j.add(name, "stuck", d, "stuck")
    with contextlib.suppress(OSError):
        move(path, to)
        return True
    if WIN:
        run(["icacls", long(path), "/save", to + ".acl", "/l", "/q"], 300)
    loosen(path)
    try:
        move(path, to)
        return True
    except OSError:
        if _later(path, to):
            return False
        if not os.path.lexists(to):
            _tight(d)
            j.drop(wrote)
        raise


def _later(path, to):
    """At the next start, before any program opens it."""
    if WIN:
        import win
        return win.next_start(long(path), long(to))
    if LINUX and ok(["systemctl", "--version"], 10):
        import offline
        save(WAIT, [*[r for r in load(WAIT, []) if r["at"] != path], {"at": path, "to": to}])
        if offline.want("stuck"):
            return True
        _forget({"path": path})
    return False


@undoes("stuck")
def _back(d):
    if os.path.lexists(d["to"]):
        try:
            move(d["to"], d["path"])
        except FileExistsError:
            raise Refused("err.there", name=os.path.basename(d["path"])) from None
    elif not os.path.lexists(long(d["path"])):
        raise Refused("err.lost")
    _forget(d)
    _tight(d)
    _tidy(d["to"])


def _pending():
    """What Windows moves at the next start: pairs «from, to»."""
    import win
    return win.get(PENDING, "PendingFileRenameOperations") or []


def _said(name):
    """A name of that list, without what Windows writes before it: «\\??\\», and in the newest ones «*1\\??\\»."""
    return re.sub(r"^(\*\d+)?!?\\\?\?\\", "", name).lower()


def _forget(d):
    """Out of the list of what goes at the next start."""
    if not WIN:
        rows = load(WAIT, [])
        left = [r for r in rows if r["at"] != d["path"]]
        if left != rows:
            save(WAIT, left) if left else WAIT.unlink()
        return
    import win
    rows, keep = _pending(), []
    for a, b in zip(rows[::2], rows[1::2]):
        if _said(a) != d["path"].lower():
            keep += [a, b]
    if len(keep) < len(rows) // 2 * 2:
        win.put(PENDING, "PendingFileRenameOperations", keep, win.winreg.REG_MULTI_SZ) if keep else win.drop(PENDING, "PendingFileRenameOperations")


def _tidy(to):
    """The corner goes with the last thing it kept."""
    with contextlib.suppress(OSError):
        os.rmdir(os.path.dirname(to))


def at_boot():
    """The part that `offline.py` calls before the system starts."""
    done = []
    for r in load(WAIT, []):
        with contextlib.suppress(OSError):
            loosen(r["at"])
            move(r["at"], r["to"])
            done.append(r["at"])
    with contextlib.suppress(OSError):
        WAIT.unlink()
    return done


def old(days=30):
    """What has been waiting for a month goes for good. Gives the bytes."""
    freed, j = 0, journal()
    for r in j.ripe("stuck", days):
        d = r["data"]
        if not os.path.lexists(d["to"]):
            if days > 0 and _waits(d["path"]):
                continue
            _forget(d)
        try:
            freed += scrap(d["to"])
        except (OSError, Refused):
            continue        # it stays written down, and is tried again another day
        with contextlib.suppress(OSError):
            os.unlink(d["to"] + ".acl")
        _tidy(d["to"])
        j.drop(r["id"])
    return freed


needs_root("stuck_go", lambda _a: True)
