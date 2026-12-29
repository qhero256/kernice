# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Destroys files for good: written over, renamed and deleted. And cleans the trace of what was deleted before.

It is the only thing in Kernice that cannot be undone, so it is told before, and a long list of places is never accepted. In an SSD the disk
itself decides where it writes, and in a disk with copies of itself (Btrfs, APFS) the old pieces may stay: there it is said."""
from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import stat
import time
from pathlib import Path

import core
import disks
from core import HOME, LINUX, MAC, WIN, WINDIR, Refused, action, needs_root, run, tool, who

MB = 1 << 20


def forbidden(path):
    """Is this a place that nobody wants destroyed whole? The system, the folder of the person and its big drawers, a whole disk, Kernice."""
    here = os.path.normcase(os.path.realpath(path))
    home = {os.path.normcase(os.path.realpath(p)) for p in (HOME, who()[2])}
    drawers = {os.path.join(h, os.path.normcase(n)) for h in home for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "Movies", "Library", "Applications", "AppData", "OneDrive", "Dropbox", ".config", ".local", ".ssh", ".gnupg",
                                                                        "Escritorio", "Documentos", "Descargas", "Imágenes", "Música", "Vídeos")}
    drawers |= {os.path.normcase(os.path.realpath(p)) for p in _drawers()}
    if os.path.ismount(here) or os.path.dirname(here) == here or here in drawers:
        return True
    if any(h == here or h.startswith(here.rstrip(os.sep) + os.sep) for h in home):
        return True
    system = [str(WINDIR), os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramData", "")] if WIN else ["/System", "/Library", "/Applications", "/usr", "/bin", "/sbin", "/private/etc", "/private/var/db", "/opt"] if MAC else \
        ["/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/opt", "/proc", "/root", "/run/systemd", "/sbin", "/snap", "/sys", "/usr", "/var"]
    if not here.startswith((os.path.realpath("/var/tmp") + os.sep, "/dev/shm/", *(h + os.sep for h in home))):
        if any(s and (here == s or here.startswith(s + os.sep)) for s in (os.path.normcase(os.path.realpath(x)) if x else "" for x in system)):
            return True
    return any(here == k or here.startswith(k + os.sep) or k.startswith(here + os.sep) for k in (os.path.normcase(os.path.realpath(p)) for p in (core.ROOT_DIR, core.STATE, core.USER, core.INSTALLED)))


def _drawers():
    """The real names of the big folders of the person, whatever the language."""
    if LINUX:
        for line in core.read(HOME / ".config/user-dirs.dirs").splitlines():
            if line.startswith("XDG_") and '"' in line:
                yield line.split('"')[1].replace("$HOME", str(HOME))
    elif WIN:
        import win
        for v in win.values(r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders").values():
            yield os.path.expandvars(str(v))


def _is_link(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


def walk(path):
    """(files, folders from the inside out, links) without ever going through a link."""
    files, folders, links, todo = [], [], [], [path]
    while todo:
        p = todo.pop()
        s = os.lstat(p)
        if _is_link(s):
            links.append(p)
        elif stat.S_ISDIR(s.st_mode):
            folders.append(p)
            todo += [e.path for e in os.scandir(p)]
        else:
            files.append((p, s))
    return files, folders[::-1], links


def where(path):
    """What can be promised about this place: «good» (a disk that writes on the same spot), «ssd» or «copies» (the old pieces may stay)."""
    if MAC:
        return "copies"
    with contextlib.suppress(Exception):
        real = os.path.realpath(path)
        best = max(((d, p) for d in disks.listing() for p in d["parts"] if p["at"] and os.path.normcase(real).startswith(os.path.normcase(p["at"]))), key=lambda x: len(x[1]["at"]))
        return "copies" if best[1]["fs"].lower() in ("btrfs", "zfs", "apfs", "refs", "f2fs") else "ssd" if best[0]["ssd"] else "good"
    return "ssd"


@action("shred_look", "user")
def look(_ctx, args):
    """What would go, before asking if it is sure."""
    out = {"files": 0, "size": 0, "links": 0, "names": [], "no": [], "where": "good"}
    for p in _paths(args):
        if not os.path.lexists(p):
            continue
        if forbidden(p):
            out["no"].append(p)
            continue
        try:
            files, _, links = walk(p)
        except OSError:
            out["no"].append(p)
            continue
        out["files"] += len(files)
        out["links"] += len(links)
        out["size"] += sum(s.st_size for _, s in files)
        out["names"].append(p)
    if out["names"]:
        out["where"] = where(out["names"][0])
    return out


def _paths(args):
    got = args.get("paths") or []
    return [os.path.normpath(p) for p in got if isinstance(p, str) and os.path.isabs(p) and "\0" not in p][:2000]


def one(path, s, ctx=None, told=None):
    """A file: random bytes on top, cut to nothing, another name, gone. False if it has other names (what is inside belongs to them too)."""
    alone = s.st_nlink <= 1
    if stat.S_ISREG(s.st_mode) and alone and s.st_size:
        if s.st_mode & 0o200 == 0:
            os.chmod(path, 0o600)
        fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        try:
            now = os.fstat(fd)
            if (now.st_ino, now.st_dev) != (s.st_ino, s.st_dev) and not WIN or now.st_nlink > 1:
                raise OSError("changed")
            left = now.st_size
            while left > 0:
                n = os.write(fd, os.urandom(min(MB, left)))
                left -= n
                if told:
                    told(n)
                if ctx and ctx.stop.is_set():
                    break
            os.fsync(fd)
            os.ftruncate(fd, 0)
            os.fsync(fd)
        finally:
            os.close(fd)
    _gone(path, os.unlink)
    return alone


def _gone(path, how):
    """Its name also says things: it is changed before."""
    new = os.path.join(os.path.dirname(path), secrets.token_hex(6))
    with contextlib.suppress(OSError):
        os.rename(path, new)
        path = new
    how(path)


@action("shred", "user")
def shred(ctx, args):
    if args.get("sure") is not True:
        raise Refused("err.notsure")
    paths = _paths(args)
    if any(forbidden(p) for p in paths if os.path.lexists(p)):
        raise Refused("err.system")
    total = max(1, sum(s.st_size for p in paths if os.path.lexists(p) for _, s in walk(p)[0]))
    out, done, last = {"files": 0, "size": 0, "failed": [], "shared": []}, 0, 0.0

    def told(n):
        nonlocal done, last
        done += n
        if time.monotonic() - last > 0.4:
            last = time.monotonic()
            ctx.bar(done / total)
    ctx.say("sd.working")
    for p in paths:
        if not os.path.lexists(p):
            continue
        files, folders, links = walk(p)
        for f, s in files:
            if ctx.stop.is_set():
                raise Refused("job.stopped")
            try:
                if not one(f, s, ctx, told):
                    out["shared"].append(f)      # the same content is still in another name
                out["files"] += 1
                out["size"] += s.st_size
            except OSError as e:
                out["failed"].append({"name": f, "why": e.strerror or str(e)})
        for x in links:      # only the link: what it points at is not what was chosen
            with contextlib.suppress(OSError):
                os.rmdir(x) if WIN and os.path.isdir(x) else os.unlink(x)
        for x in folders:
            with contextlib.suppress(OSError):
                _gone(x, os.rmdir)
    ctx.bar(1)
    return out


# ------------------------------------------------------------------------------------------------- the trace of what was deleted before
def _free(ctx, args, side):
    d, p = disks.part(args.get("part"))
    if d["state"] == "bad":
        raise Refused("err.copyfirst")
    ctx.say("sd.free", name=p["label"] or p["at"] or p["id"])
    if not p["at"]:
        raise Refused("err.nowrite")
    if d["ssd"] and side == "root":      # the disk empties by itself every place it is told that is free: seconds, and no wear
        if WIN:
            code = core.ps("Optimize-Volume -DriveLetter $env:K_L -ReTrim -ErrorAction Stop", 3600, K_L=p["id"])[0]
        elif LINUX:
            code = run(["fstrim", p["at"]], 3600)[0]
        else:
            code = 0      # macOS does it by itself
        if code == 0:
            return {"how": "trim"}
        raise Refused("err.notrim")
    if WIN:
        code, text = run([tool("cipher") or "cipher", f"/w:{p['at']}"], 86400, line=ctx.raw)
        if code:
            raise Refused("err.failed", why=text[-160:])
        return {"how": "over"}
    folder = Path(p["at"]) if side == "root" else disks._writable(p)
    if folder is None:
        raise Refused("err.nowrite")
    return _over(ctx, folder)


def _over(ctx, folder, keep=None):
    """A file that grows with random bytes until almost no place is free, and is deleted."""
    f = Path(folder) / f".kernice-{secrets.token_hex(6)}"
    free = shutil.disk_usage(folder).free
    keep = max(200 * MB, free // 100) if keep is None else keep      # the system always has some air
    total, done, last = max(1, free - keep), 0, 0.0
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.unlink(f)      # without a name from the start: if the light goes out, the space comes back by itself
        while done < total:
            if ctx.stop.is_set():
                raise Refused("job.stopped")
            done += os.write(fd, os.urandom(4 * MB if total - done > 4 * MB else total - done))
            if time.monotonic() - last > 0.7:
                last = time.monotonic()
                ctx.bar(done / total)
                if shutil.disk_usage(folder).free < keep:
                    break
        os.fsync(fd)
    except OSError as e:
        if e.errno != 28:      # full is what we wanted
            raise Refused("err.failed", why=str(e)[:160]) from e
    finally:
        os.close(fd)
    return {"how": "over", "size": done}


@action("shred_free", "root")
def free_root(ctx, args):
    return _free(ctx, args, "root")


needs_root("shred_free", lambda _a: True)
