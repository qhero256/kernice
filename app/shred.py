# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Destroys files for good: written over, renamed and deleted. And cleans the trace of what was deleted before.

It is the only thing in Kernice that cannot be undone, so it is told before, and a long list of places is never accepted. In an SSD the disk
itself decides where it writes, and in a disk with copies of itself (Btrfs, APFS) the old pieces may stay: there it is said."""
from __future__ import annotations

import contextlib
import errno
import os
import re
import secrets
import shutil
import stat
import time
from pathlib import Path

import core
import disks
import reach
from core import HOME, LINUX, MAC, WIN, WINDIR, Refused, action, needs_root, run, who

MB = 1 << 20


# what hangs from a disk itself and is of nobody: without some of it the PC does not even start
ROOTS = {"bootmgr", "bootnxt", "boot", "efi", "recovery", "system volume information", "documents and settings", "pagefile.sys", "swapfile.sys", "hiberfil.sys", "dumpstack.log.tmp"}
ALONE = {"/cdrom", "/cores", "/home", "/initrd.img", "/lost+found", "/media", "/mnt", "/private/tmp", "/srv", "/swap.img", "/swapfile", "/tmp", "/users/shared", "/vmlinuz", "/volumes"}        # what is inside can go; they, not


def forbidden(path):
    """Is this a place that nobody wants destroyed whole? The system, the folder of a person and its big drawers, a whole disk, Kernice."""
    name = reach.plain(str(path))
    if WIN and (name.startswith("\\\\.\\") or not os.path.isabs(name)) or reach.mounted(path):
        return True
    return any(map(_needed, {reach.one(path), reach.one(name.rstrip("/" + os.sep) or name, follow=False)}))        # where it leads, and where it is: the system may need the link too


def _needed(here):
    homes = {reach.one(p) for p in (HOME, who()[2])}
    drawers = {reach.one(os.path.join(h, n)) for h in (HOME, who()[2]) for n in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos", "Movies", "Library", "Applications", "AppData", "OneDrive", "Dropbox", ".config", ".local", ".ssh", ".gnupg",
                                                                          "Escritorio", "Documentos", "Descargas", "Imágenes", "Música", "Vídeos")}
    drawers |= {reach.one(p) for p in _drawers()}
    above, top = os.path.dirname(here), os.path.splitdrive(here)[1].strip(os.sep).split(os.sep)[0]
    if above == here or here in drawers or any(h == here or h.startswith(here.rstrip(os.sep) + os.sep) for h in homes):
        return True
    if any(above == p and os.path.dirname(p) != p for p in map(os.path.dirname, homes)) or any(above == reach.one(os.path.join(h, n)) for h in homes for n in ("AppData", "Library", ".local")):
        return True         # the whole folder of another person, or where the programs of this one keep everything
    if WIN and (top in ROOTS or re.fullmatch(r"(ntuser|usrclass)\.(dat|ini|pol)", os.path.basename(here))):
        return True
    if not WIN and (here.lower() in ALONE or LINUX and here in _swaps()):
        return True
    system = [str(WINDIR), os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramData", "")] if WIN else \
        ["/System", "/Library", "/Applications", "/usr", "/bin", "/sbin", "/private/etc", "/private/var/db", "/private/var/root", "/private/var/vm", "/opt", "/nix"] if MAC else \
        ["/bin", "/boot", "/dev", "/efi", "/etc", "/gnu", "/lib", "/lib64", "/nix", "/opt", "/ostree", "/proc", "/root", "/run", "/sbin", "/snap", "/sys", "/sysroot", "/usr", "/var"]
    if not here.startswith((reach.one("/var/tmp") + os.sep, "/dev/shm/", "/run/media/", *(h + os.sep for h in homes))):
        if any(here == s or here.startswith(s + os.sep) or s.startswith(here + os.sep) for s in (reach.one(x) for x in system if x)):
            return True
    return any(here == k or here.startswith(k + os.sep) or k.startswith(here + os.sep) for k in map(reach.one, (core.ROOT_DIR, core.STATE, core.USER, core.INSTALLED)))


def _swaps():
    """The files the PC uses as more memory."""
    return {core.unescaped(line.split()[0]) for line in core.read("/proc/swaps").splitlines()[1:] if line.startswith("/")}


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


def walk(path):
    """(files, folders from the inside out, links) without ever going through a link, nor into another disk that is mounted inside."""
    if reach.doors(path):
        raise Refused("err.mounted", name=os.path.basename(path) or path)
    files, folders, links, todo = [], [], [], [reach.long(path)]
    while todo:
        p = todo.pop()
        s = os.lstat(p)
        if reach.is_door(s):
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
    out, moved = {"files": 0, "size": 0, "links": 0, "names": [], "no": [], "where": "good"}, False
    for p in _paths(args):
        if not os.path.lexists(reach.long(p)):
            continue
        if forbidden(p):
            out["no"].append(p)
            continue
        try:
            files, _, links = walk(p)
        except (OSError, Refused):
            out["no"].append(p)
            continue
        out["files"] += len(files)
        out["links"] += len(links)
        out["size"] += sum(s.st_size for _, s in files)
        out["names"].append(p)
        moved = moved or any(getattr(s, "st_file_attributes", 0) & 0xA00 for _, s in files)      # what Windows keeps compressed or with holes is written in another place
    if out["names"]:
        out["where"] = where(out["names"][0])
        if moved and out["where"] == "good":
            out["where"] = "copies"
    return out


def _paths(args):
    got = args.get("paths") or []
    return [os.path.normpath(p) for p in got if isinstance(p, str) and os.path.isabs(p) and "\0" not in p][:2000]


def _pieces(fd, size):
    """Where a file has something: the disk of a virtual machine says 100 GB and takes 5, and filling the holes would leave the disk full."""
    at = 0
    while hasattr(os, "SEEK_DATA") and at < size:
        try:
            at = os.lseek(fd, at, os.SEEK_DATA)
            end = os.lseek(fd, at, os.SEEK_HOLE)
        except OSError as e:
            if e.errno == errno.ENXIO:      # from here on, only holes
                return
            break      # this disk does not know
        yield at, min(end, size)
        at = end
    if at < size:
        yield at, size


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
            _fill(fd, now.st_size, ctx, told)
            os.ftruncate(fd, 0)
            os.fsync(fd)
        finally:
            os.close(fd)
    _gone(path, os.unlink)
    return alone


def _fill(fd, size, ctx, told):
    for at, end in list(_pieces(fd, size)):
        os.lseek(fd, at, os.SEEK_SET)
        while at < end and not (ctx and ctx.stop.is_set()):
            try:
                n = os.write(fd, os.urandom(min(MB, end - at)))
            except OSError as e:
                if e.errno == errno.ENOSPC:      # it had holes and there is no room to fill them: what there was is already covered
                    break
                raise
            at += n
            if told:
                told(n)
    os.fsync(fd)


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
    there = [p for p in paths if os.path.lexists(reach.long(p))]
    if any(map(forbidden, there)):
        raise Refused("err.system")
    total = max(1, sum(s.st_size for p in there for _, s in walk(p)[0]))
    out, done, last = {"files": 0, "size": 0, "failed": [], "shared": []}, 0, 0.0

    def told(n):
        nonlocal done, last
        done += n
        if time.monotonic() - last > 0.4:
            last = time.monotonic()
            ctx.bar(done / total)
    ctx.say("sd.working")
    for p in there:
        if not os.path.lexists(reach.long(p)):      # it was inside another one
            continue
        files, folders, links = walk(p)
        for f, s in files:
            if ctx.stop.is_set():
                raise Refused("job.stopped")
            try:
                if not one(f, s, ctx, told):
                    out["shared"].append(reach.plain(f))      # the same content is still in another name
                out["files"] += 1
                out["size"] += s.st_size
            except OSError as e:
                out["failed"].append({"name": reach.plain(f), "why": e.strerror or str(e)})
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
    folder = Path("/private/var/tmp" if MAC and p["at"] == "/" else p["at"]) if side == "root" else disks._writable(p)      # the disk of a Mac is sealed: its free space is that of the data
    if folder is None:
        raise Refused("err.nowrite")
    return _over(ctx, folder, top=4 * 1024 * MB - 4 * MB if re.search("fat|vfat|msdos|dos", p["fs"].lower()) and "ex" not in p["fs"].lower() else 0)


def _fresh(folder):
    """A file that nobody sees and that goes away by itself: if Kernice is closed by force or the light goes out, the space comes back.
    With what is called at the end, in case it did not."""
    f = Path(folder) / f".kernice-{secrets.token_hex(6)}"
    over = core.litter(f)
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOINHERIT", 0) | getattr(os, "O_TEMPORARY", 0), 0o600)
    with contextlib.suppress(OSError):      # Windows takes it away when it is closed, if it does not let it be deleted now
        os.unlink(f)
    return fd, over


def _over(ctx, folder, keep=None, top=0):
    """Files that grow with random bytes until almost no place is free, and are deleted. `top`: how big one can be there."""
    free = shutil.disk_usage(folder).free
    keep = max(200 * MB, free // 100) if keep is None else keep      # the system always has some air
    total, done, last, fds, full = max(1, free - keep), 0, 0.0, [], 0
    try:
        fds.append(_fresh(folder))
        while done < total:
            if ctx.stop.is_set():
                raise Refused("job.stopped")
            if top and full >= top:
                os.fsync(fds[-1][0])
                fds.append(_fresh(folder))
                full = 0
            n = os.write(fds[-1][0], os.urandom(4 * MB if total - done > 4 * MB else total - done))
            done, full = done + n, full + n
            if time.monotonic() - last > 0.7:
                last = time.monotonic()
                ctx.bar(done / total)
                if shutil.disk_usage(folder).free < keep:
                    break
        os.fsync(fds[-1][0])
    except OSError as e:
        if e.errno != errno.ENOSPC:      # full is what we wanted
            raise Refused("err.failed", why=str(e)[:160]) from e
    finally:
        for fd, over in fds:
            os.close(fd)
            over()
    return {"how": "over", "size": done}


@action("shred_free", "root")
def free_root(ctx, args):
    return _free(ctx, args, "root")


needs_root("shred_free", lambda _a: True)
