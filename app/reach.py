# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deleting and moving in folders that other people can change too.

Between looking at a name and deleting it, somebody can put a door to another place with that same name, and the administrator would go through
it. So nothing here works with names: each folder is opened step by step and what is inside is reached from the open folder (in Windows, each
thing is opened and its real place is asked before it is touched). It never goes into another disk that is mounted inside."""
from __future__ import annotations

import contextlib
import errno
import os
import re
import stat
import time

from core import LINUX, MAC, WIN, Refused, is_admin, raw, run, size_of

DEEP = 200      # folders inside folders: more than this is a trap, or a loop


def long(path):
    """The form in which Windows accepts anything: names that end in a point or a space, «con», «aux» or a path of thousands of letters."""
    path = str(path)
    if not WIN or path.startswith("\\\\?\\"):
        return path
    return "\\\\?\\UNC\\" + path[2:] if path.startswith("\\\\") else "\\\\?\\" + path


def plain(path):
    """The way a person writes it."""
    return "\\" + path[7:] if path.startswith("\\\\?\\UNC\\") else path[4:] if path.startswith("\\\\?\\") else path


def true(path):
    """The same thing by its true way, without links nor short names in the folders it is in."""
    folder, name = os.path.split(path)
    return os.path.join(plain(os.path.realpath(long(folder))), name)


def _device(path):
    """Windows 10 takes «con» or «aux.txt» for a device, in any folder."""
    return WIN and os.path.abspath(path).startswith("\\\\.\\")


def one(path, follow=True):
    """The only name of a place, to compare it with another: it can be written with links, other capitals, another form of the accents, short names…
    follow=False: if it is a link itself, the place where it is and not the one it leads to."""
    path = plain(str(path))
    share = WIN and re.match(r"\\\\[^\\]+\\([A-Za-z])\$(?=\\|$)", path)      # \\any-pc\c$ is its whole disk C:, and that PC may be this one
    path = f"{share[1]}:{path[share.end():] or os.sep}" if share else path
    path = os.path.normcase(true(path) if _device(path) or not follow else os.path.realpath(path))
    if MAC:
        import unicodedata
        path = unicodedata.normalize("NFC", path).lower()
    return path


def mounted(path):
    """Is it a whole disk, and not a folder of one?"""
    path = plain(str(path))
    return not _device(path) and os.path.ismount(os.path.realpath(path))


def origin(path):
    """The mark that Windows and macOS put on what came from the internet, so as to warn before it runs. None if it has none."""
    if WIN:
        with contextlib.suppress(OSError), open(long(path) + ":Zone.Identifier", "rb") as f:
            mark = f.read(4096)
            return mark if re.search(rb"ZoneId\s*=\s*[34]", mark) else None
    if MAC:
        code, out = run(["xattr", "-p", "com.apple.quarantine", str(path)], 10)
        return out.strip() or None if not code else None
    return None


def brand(path, mark=None):
    """Puts that mark, on a file (or, in a Mac, on a whole folder). Without `mark`, the one of something not to be trusted."""
    if WIN:
        with contextlib.suppress(OSError), open(long(path) + ":Zone.Identifier", "wb") as f:      # a USB stick has nowhere to write it
            f.write(mark or b"[ZoneTransfer]\r\nZoneId=3\r\n")
    elif MAC:
        run(["xattr", *(["-r"] if os.path.isdir(path) else []), "-w", "com.apple.quarantine", mark or f"0081;{int(time.time()):x};Kernice;", str(path)], 600)


def _fresh(s, limit):
    """Both dates count: what comes out of a package keeps the date it had, and only the other one says when it arrived."""
    return max(s.st_mtime, s.st_ctime) > limit


def _door(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s, "st_file_attributes", 0) & 0x400)


def is_door(s):
    """A link, or in Windows a junction. What OneDrive has in the cloud is marked almost the same, but it is a folder like any other."""
    return stat.S_ISLNK(s.st_mode) or getattr(s, "st_reparse_tag", 0) in (0xA0000003, 0xA000000C)


if not WIN:
    import fcntl

    FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC

    def hold(path, make=False):
        """A folder, open. The administrator only goes through a link if nobody else could have put it there. `make`: what is missing is made, of the
        same owner as the folder it is in."""
        path = os.path.abspath(path)
        if os.geteuid():
            if make:
                os.makedirs(path, exist_ok=True)
            return os.open(path, FOLDER)
        at, left, links = os.open("/", FOLDER), [x for x in path.split("/") if x], 0
        try:
            while left:
                name = left.pop(0)
                try:
                    new = os.open(name, FOLDER | os.O_NOFOLLOW, dir_fd=at)
                except FileNotFoundError:
                    if not make:
                        raise
                    s = os.fstat(at)
                    os.mkdir(name, stat.S_IMODE(s.st_mode) & 0o755 | 0o700, dir_fd=at)
                    new = os.open(name, FOLDER | os.O_NOFOLLOW, dir_fd=at)
                    os.fchown(new, s.st_uid, s.st_gid)
                except OSError:
                    s, here = os.stat(name, dir_fd=at, follow_symlinks=False), os.fstat(at)
                    links += 1
                    if not stat.S_ISLNK(s.st_mode) or s.st_uid or here.st_uid or here.st_mode & 0o022 and not here.st_mode & stat.S_ISVTX or links > 20:
                        raise
                    to = os.readlink(name, dir_fd=at)
                    left = [x for x in to.split("/") if x not in ("", ".")] + left
                    if not to.startswith("/"):
                        continue
                    new = os.open("/", FOLDER)
                os.close(at)
                at = new
            return at
        except BaseException:
            os.close(at)
            raise

    def _mounted():
        """Where there are other disks mounted."""
        if LINUX:
            with contextlib.suppress(OSError):
                return [re.sub(r"\\(\d{3})", lambda m: chr(int(m[1], 8)), r.split(" ")[4]) for r in raw("/proc/self/mountinfo").splitlines() if r.count(" ") > 4]
        return re.findall(r"^.+? on (/.*) \([^()]*\)$", run(["mount"], 15)[1], re.M)

    def doors(path):
        """The disks mounted inside a folder (or that are that folder)."""
        real = os.path.join(os.path.realpath(os.path.dirname(os.path.abspath(path))), os.path.basename(path))
        return [m for m in _mounted() if m == real or m.startswith(real.rstrip("/") + "/")]

    def _empty(fd, dev, limit, shut, rel="", deep=0):
        """What is inside an open folder. `limit` None: everything, whatever it is. (bytes, did it all go?)"""
        freed, clean = 0, True
        with os.scandir(fd) as it:
            inside = list(it)
        for e in inside:
            at = f"{rel}/{e.name}" if rel else e.name
            try:
                s = e.stat(follow_symlinks=False)
                if stat.S_ISDIR(s.st_mode):
                    if s.st_dev != dev or at in shut or deep > DEEP:
                        clean = False
                        continue
                    if limit is None and os.geteuid() and s.st_mode & 0o700 != 0o700:
                        os.chmod(e.name, 0o700, dir_fd=fd)
                    sub = os.open(e.name, FOLDER | os.O_NOFOLLOW, dir_fd=fd)
                    try:
                        if os.fstat(sub).st_dev != dev:
                            clean = False
                            continue
                        if limit is not None:
                            fcntl.flock(sub, fcntl.LOCK_EX | fcntl.LOCK_NB)      # its program says like this that it is still using it
                        n, all_gone = _empty(sub, dev, limit, shut, at, deep + 1)
                    finally:
                        os.close(sub)
                    freed += n
                    if all_gone and (limit is None or not _fresh(s, limit)):
                        os.rmdir(e.name, dir_fd=fd)
                    else:
                        clean = False
                elif limit is None or (stat.S_ISREG(s.st_mode) or stat.S_ISLNK(s.st_mode)) and not _fresh(s, limit):
                    os.unlink(e.name, dir_fd=fd)
                    freed += s.st_size if stat.S_ISREG(s.st_mode) and s.st_nlink < 2 else 0
                else:
                    clean = False
            except OSError:
                clean = False
        return freed, clean

    def _take(path, keep_top, limit):
        folder, name = os.path.split(os.path.abspath(path))
        top = hold(folder)
        try:
            s = os.stat(name, dir_fd=top, follow_symlinks=False)
            if not stat.S_ISDIR(s.st_mode):
                if limit is not None and (not stat.S_ISREG(s.st_mode) or _fresh(s, limit)):
                    return 0
                os.unlink(name, dir_fd=top)
                return s.st_size if stat.S_ISREG(s.st_mode) and s.st_nlink < 2 else 0
            if limit is None and os.geteuid() and s.st_mode & 0o700 != 0o700:
                os.chmod(name, 0o700, dir_fd=top)
            fd = os.open(name, FOLDER | os.O_NOFOLLOW, dir_fd=top)
            try:
                here = os.path.join(os.path.realpath(folder), name)
                freed, clean = _empty(fd, os.fstat(fd).st_dev, limit, {m[len(here) + 1:] for m in doors(path)})
            finally:
                os.close(fd)
            if not keep_top and (limit is None or clean and not _fresh(s, limit)):
                os.rmdir(name, dir_fd=top)
            return freed
        finally:
            os.close(top)

    def move(src, dst):
        """To another name in the same disk, whole or not at all. What the destination lacks on the way is made."""
        a = hold(os.path.dirname(os.path.abspath(src)))
        try:
            b = hold(os.path.dirname(os.path.abspath(dst)), True)
            try:
                with contextlib.suppress(FileNotFoundError):
                    os.stat(os.path.basename(dst), dir_fd=b, follow_symlinks=False)
                    raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), str(dst))
                os.rename(os.path.basename(src), os.path.basename(dst), src_dir_fd=a, dst_dir_fd=b)
            finally:
                os.close(b)
        finally:
            os.close(a)

    def give(path, uid, gid):
        """Changes the owner of that, and only of that: not of what a link leads to."""
        folder, name = os.path.split(os.path.abspath(path))
        fd = hold(folder)
        try:
            os.chown(name, uid, gid, dir_fd=fd, follow_symlinks=False)
        finally:
            os.close(fd)

    def loosen(path, deep=False):
        """Takes off the marks that do not let it be deleted."""
        if MAC:
            run(["chflags", "-h", *(["-R"] if deep else []), "nouchg,noschg", str(path)], 300)
            return
        folder, name = os.path.split(os.path.abspath(path))
        with contextlib.suppress(OSError):
            fd = hold(folder)
            try:
                run(["chattr", *(["-R"] if deep else []), "-f", "-i", "-a", f"/proc/{os.getpid()}/fd/{fd}/{name}"], 300)
            finally:
                os.close(fd)

else:
    import ctypes
    from ctypes import wintypes as w

    import win

    NONE = w.HANDLE(-1).value
    _k = win.k32
    _create = ctypes.WINFUNCTYPE(w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE, use_last_error=True)(("CreateFileW", _k))
    _final = ctypes.WINFUNCTYPE(w.DWORD, w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD, use_last_error=True)(("GetFinalPathNameByHandleW", _k))
    _set = ctypes.WINFUNCTYPE(w.BOOL, w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, use_last_error=True)(("SetFileInformationByHandle", _k))
    _whole = ctypes.WINFUNCTYPE(w.DWORD, w.LPCWSTR, w.LPWSTR, w.DWORD, use_last_error=True)(("GetLongPathNameW", _k))

    class _Rename(ctypes.Structure):
        _fields_ = [("flags", w.DWORD), ("root", w.HANDLE), ("size", w.DWORD), ("name", w.WCHAR * 1)]

    def _open(path, access=0x80, share=7, how=3, flags=0x02200000):
        """Opens a name without going through it if it is a door."""
        h = _create(long(path), access, share, None, how, flags, None)
        if h in (None, NONE):
            raise ctypes.WinError(ctypes.get_last_error())
        return h

    def _place(h):
        """Where what is open really is. Empty if its disk does not say."""
        buf = ctypes.create_unicode_buffer(32768)
        return buf.value if 0 < _final(h, buf, 32768, 0) < 32768 else ""

    def _told(path):
        """The same name without its short forms (PROGRA~1)."""
        path = str(path)
        if not path.startswith("\\\\?\\"):
            folder, name = os.path.split(path)
            path = os.path.join(os.path.abspath(folder), name) if name.strip(".") else os.path.abspath(path)     # `abspath` takes away a final point
        folder, name = os.path.split(path)
        buf = ctypes.create_unicode_buffer(32768)
        n = _whole(long(folder), buf, 32768)
        return long(os.path.join(buf.value if 0 < n < 32768 else folder, name))

    def _same(h, path):
        """Is what was opened where its name says? Without permissions it can only harm its own things, and it does not matter."""
        return not is_admin() or os.path.normcase(_place(h)) == os.path.normcase(_told(path))

    def doors(_path):
        return []       # in Windows a disk inside a folder is a door, and the doors are never crossed

    def _remove(path, top):
        """Deletes a file, an empty folder or a door, if it really is inside `top`."""
        h = _open(path, 0x10080)
        try:
            if top and not os.path.normcase(_place(h)).startswith(top):
                raise PermissionError(errno.EACCES, "moved", path)
            if not _set(h, 21, ctypes.byref(w.DWORD(0x13)), 4) and not _set(h, 4, ctypes.byref(w.BOOL(True)), 4):       # at once, also what is only for reading; in older disks, when it is closed
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            _k.CloseHandle(h)

    def _empty(path, top, limit, deep=0):
        freed, clean = 0, True
        for name in os.listdir(path):
            at = path + "\\" + name
            try:
                s = os.lstat(at)
                if stat.S_ISDIR(s.st_mode) and not _door(s):
                    if deep > DEEP:
                        clean = False
                        continue
                    n, all_gone = _empty(at, top, limit, deep + 1)
                    freed += n
                    if not all_gone or limit is not None and _fresh(s, limit):
                        clean = False
                        continue
                    _remove(at, top)
                elif limit is None or not _door(s) and not _fresh(s, limit):
                    _remove(at, top)
                    freed += s.st_size if not _door(s) else 0
                else:
                    clean = False
            except OSError:
                clean = False
        return freed, clean

    def _take(path, keep_top, limit):
        path = _told(path)
        s = os.lstat(path)
        inside = stat.S_ISDIR(s.st_mode) and not _door(s)
        if not inside and limit is not None and (_door(s) or _fresh(s, limit)):
            return 0
        h = _open(path)
        try:
            top = os.path.normcase(_place(h))
            if not _same(h, path) or is_admin() and not top:
                raise PermissionError(errno.EACCES, "moved", path)
        finally:
            _k.CloseHandle(h)
        freed, clean = _empty(path, top and top.rstrip("\\") + "\\", limit) if inside else (0 if _door(s) else s.st_size, True)
        if not inside or not keep_top and clean and (limit is None or not _fresh(s, limit)):
            _remove(path, top)
        return freed

    def move(src, dst):
        """To another name in the same disk, whole or not at all. While it lasts, nobody can change the folder where it goes."""
        src, dst = _told(src), long(dst)
        folder = os.path.dirname(dst)
        os.makedirs(folder, exist_ok=True)
        dst = _told(dst)
        if os.path.lexists(dst):
            raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), dst)
        pin = _open(os.path.join(folder, f".kernice-{os.getpid()}-{time.time_ns()}"), 0x10080, 0, 1, 0x04200000)        # a file of its own that goes when it is closed
        try:
            h = _open(src, 0x10080)
            try:
                if not _same(h, src) or is_admin() and os.path.normcase(os.path.dirname(_place(pin))) != os.path.normcase(os.path.dirname(dst)):
                    raise PermissionError(errno.EACCES, "moved", src)
                name = dst.encode("utf-16-le")
                buf = ctypes.create_string_buffer(ctypes.sizeof(_Rename) + len(name) + 2)
                _Rename.from_buffer(buf).size = len(name)
                ctypes.memmove(ctypes.addressof(buf) + _Rename.name.offset, name, len(name))
                if not _set(h, 3, buf, len(buf)):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                _k.CloseHandle(h)
        finally:
            _k.CloseHandle(pin)

    def loosen(path, deep=False):
        """Takes off the permissions and marks that do not let it be deleted."""
        p = long(path)
        many = deep and os.path.isdir(p)
        if is_admin():
            for yes in ("Y", "S", "O", "J") if many else ("",):      # the letter of «yes» changes with the language of Windows
                if run(["takeown", "/f", p, "/a", *(["/r", "/skipsl", "/d", yes] if many else [])], 900)[0] == 0:
                    break
            run(["icacls", p, "/grant", "*S-1-5-32-544:F", "/l", "/c", "/q", *(["/t"] if many else [])], 900)
        run(["attrib", "-r", "-s", "-h", p, "/l"], 60)


def wipe(path, keep_top=True, older=0):
    """Empties a folder (or deletes a file) and says how many bytes went. What is in use, newer than `older` seconds or not ours is left alone."""
    try:
        if _door(os.lstat(path)):
            return 0
        return _take(str(path), keep_top, time.time() - older)
    except OSError:
        return 0


def scrap(path):
    """Out for good, whole. It fails if something stays."""
    if not os.path.lexists(long(path)):
        return 0
    size = size_of(long(path))
    if doors(path):
        raise Refused("err.mounted", name=os.path.basename(path))
    try:
        gone = _take(str(path), False, None)
    except OSError:
        loosen(path, True)
        gone = _take(str(path), False, None)
    if os.path.lexists(long(path)):
        raise OSError(errno.ENOTEMPTY, os.strerror(errno.ENOTEMPTY), str(path))
    return max(size, gone)
