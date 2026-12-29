# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Things that take less room, in two ways.

A file to keep or send: .tar.xz, which 7-Zip, WinRAR, Windows 11, Linux and macOS open. What makes it small is the order (what looks alike
goes together, so what is repeated is written once), a filter for programs and another for sound, and it is quick because every core
works on its own piece, also to open it. Before starting it tries a sample and says how much it will take.

A folder that takes less and goes on working, without opening anything: the compression each system has inside. Good for games."""
from __future__ import annotations

import bz2
import contextlib
import gzip
import hashlib
import io
import lzma
import os
import re
import shutil
import stat
import tarfile
import time
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import core
import machine
import memory
import reach
from core import HOME, LINUX, MAC, WIN, WINDIR, Refused, action, checks, journal, needs_root, run, size_of, tool, undoes

MB = 1 << 20
CODE = {".exe", ".dll", ".so", ".sys", ".ocx", ".dylib", ".node", ".pyd", ".elf", ".bin"}
SOUND = {".wav", ".aif", ".aiff", ".pcm"}
DONE = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".avif", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wma", ".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".m4v", ".zip", ".7z", ".rar", ".gz", ".xz", ".bz2", ".zst",
        ".cab", ".msi", ".apk", ".jar", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".epub", ".pdf", ".deb", ".rpm", ".pkg", ".dmg", ".cso", ".chd", ".rvz", ".nsp", ".woff2", ".bik", ".bk2", ".usm", ".pak2"}


def kind(path):
    e = os.path.splitext(path)[1].lower()
    return "code" if e in CODE else "sound" if e in SOUND else "done" if e in DONE else "plain"


def files_of(paths, bad=None):
    """[(real place, name inside, size)], without following links out. In `bad`, what could not be read: it has to be said."""
    out, bad, used, seen = [], [] if bad is None else bad, set(), set()
    for p in paths:
        p = os.path.abspath(p)
        top = os.path.basename(p) or re.sub(r"\W", "", p) or "disk"
        stem, ext = os.path.splitext(top)
        if os.path.normcase(p) in seen or not os.path.lexists(p):
            continue
        seen.add(os.path.normcase(p))
        n = 2
        while os.path.normcase(top) in used:        # two chosen things with the same name: one would be written over the other
            top = f"{stem} ({n}){ext}"
            n += 1
        used.add(os.path.normcase(top))
        if not os.path.isdir(p) or reach.is_door(os.lstat(p)):
            _add(out, bad, p, top)
            continue
        for d, dirs, names in os.walk(p, onerror=lambda e: bad.append(e.filename)):
            here = os.path.normpath(os.path.join(top, os.path.relpath(d, p)))
            dirs.sort()
            for n in list(dirs):
                f = os.path.join(d, n)
                with contextlib.suppress(OSError):
                    if reach.is_door(os.lstat(f)):      # a link to a folder goes as a link, and nobody walks through it
                        dirs.remove(n)
                        names.append(n)
            if not names and not dirs:
                out.append((d, here, -1))
            for n in names:
                _add(out, bad, os.path.join(d, n), os.path.join(here, n))
    return out


def _add(out, bad, f, name):
    try:
        s = os.lstat(f)
    except OSError:
        bad.append(f)
        return
    if stat.S_ISREG(s.st_mode) and not reach.is_door(s) or stat.S_ISLNK(s.st_mode) and not WIN:
        out.append((f, name, s.st_size))
    elif reach.is_door(s):
        bad.append(f)       # in Windows only an administrator can make them again, and what they point at is somewhere else


def _tries(files, n=24, bit=512 << 10):
    """Pieces from here and there, by weight: [(kind, bytes)]"""
    total, out = sum(max(0, s) for _, _, s in files), []
    big = [f for f in files if f[2] > 0]
    if not total:
        return out
    marks, at, i = [total * (k + .5) / n for k in range(n)], 0, 0
    for f, _, s in sorted(big, key=lambda f: (kind(f[0]), f[0])):
        while i < n and marks[i] < at + s:
            with contextlib.suppress(OSError):
                with open(f, "rb") as h:
                    h.seek(max(0, int(marks[i] - at) - bit // 2))
                    out.append((kind(f), h.read(bit)))
            i += 1
        at += s
    return out


@action("pack_look", "user")
def measure(ctx, args):
    """How much it is, how much it would take and what is repeated: measured, not guessed."""
    ctx.say("pk.looking")
    files = files_of(args.get("paths", []))
    total = sum(max(0, s) for _, _, s in files)
    if not files:
        raise Refused("err.unknown")
    tries, before, after = _tries(files), 0, 0
    t0 = time.time()
    for n, (k, data) in enumerate(tries):
        before += len(data)
        after += min(len(data), len(lzma.compress(data, format=lzma.FORMAT_XZ, filters=_filters(k, 1 << 20, 3))))
        ctx.bar(n / len(tries))
    speed = before / max(.01, time.time() - t0) * _workers(16 * MB)[0]
    same = _same(files)
    ratio = after / before if before else 1
    left = max(1024, int((total - same) * ratio))
    return {"files": len(files), "size": total, "left": left, "same": same, "seconds": int(total / max(1, speed)) + 1, "ratio": round(total / left, 1) if left else 1,
            "done": sum(s for f, _, s in files if kind(f) == "done" and s > 0), "disk": shutil.disk_usage(os.path.dirname(os.path.abspath(args["paths"][0]))).free, "live": live(args["paths"][0]) if len(args["paths"]) == 1 else None}


def _head(f):
    h = hashlib.sha256()
    with contextlib.suppress(OSError):
        with open(f, "rb") as r:
            h.update(r.read(65536))
            r.seek(max(0, os.path.getsize(f) // 2))
            h.update(r.read(65536))
    return h.digest()


def _same(files):
    """Bytes of files that are there more than once."""
    by, extra = {}, 0
    for f, _, s in files:
        if s > 65536:
            by.setdefault(s, []).append(f)
    for s, fs in by.items():
        if len(fs) > 1:
            extra += s * (len(fs) - len({_head(f) for f in fs}))
    return extra


# ------------------------------------------------------------------------------------------------------------------------- packing
def _filters(k, book, preset):
    main = {"id": lzma.FILTER_LZMA2, "preset": 1 if k == "done" else preset, "dict_size": min(book, 8 * MB) if k == "done" else book}
    if k == "code":
        return [{"id": lzma.FILTER_X86}, main]
    if k == "sound":
        return [{"id": lzma.FILTER_DELTA, "dist": 4}, dict(main, lc=0, lp=2, pb=2)]
    return [main]


def _workers(book):
    """How many pieces at once and how big: what the free memory allows, leaving the PC able to work."""
    m = memory.usage()
    free = max(200 * MB, int((m["total"] - m["used"]) * .6))
    piece = max(4 * MB, book * 2)
    each = piece * 2 + book * 11 + 16 * MB
    n = max(1, min(machine.facts()["threads"], free // each))
    return n, piece


def _press(data, k, book, preset):
    """One piece. What is filler, or cannot get any smaller, is not worth the slow way: it comes out the same in a tenth of the time."""
    step = max(1, len(data) // 8)
    tries = [zlib.compress(data[i:i + 32768], 1) for i in range(0, len(data), step)]
    share = sum(map(len, tries)) / max(1, sum(min(32768, len(data) - i) for i in range(0, len(data), step)))
    if share > .97 or data.count(data[:1]) == len(data):
        k, preset = "plain", 1
    return lzma.compress(data, lzma.FORMAT_XZ, lzma.CHECK_CRC64, None, _filters(k, book, preset))


class _Cut(io.RawIOBase):
    """What tarfile writes, cut in pieces that go each to a core. The pieces come out in order."""

    def __init__(self, out, book, preset, ctx, total):
        super().__init__()
        self.n, self.piece = _workers(book)
        self.out, self.book, self.preset, self.ctx, self.total = out, book, preset, ctx, max(1, total)
        self.pool, self.queue, self.buf, self.kind, self.seen, self.at, self.done = ThreadPoolExecutor(self.n), [], bytearray(), "plain", {}, 0, 0

    def writable(self):
        return True

    def turn(self, k):
        """From here on it is another kind of thing: another filter, if there is enough of the last one."""
        if k != self.kind and len(self.buf) > 256 << 10:
            self._send()
        self.kind = k if not self.buf else self.kind

    def write(self, data):
        self.buf += data
        self.at += len(data)
        while len(self.buf) >= self.piece:
            self._send()
        return len(data)

    def _send(self):
        if self.ctx.stop.is_set():
            raise Refused("job.stopped")
        data, self.buf = bytes(self.buf[:self.piece]), self.buf[self.piece:]
        self.queue.append((len(data), self.pool.submit(_press, data, self.kind, min(self.book, max(4096, len(data))), self.preset)))
        while len(self.queue) > self.n + 1:
            self._take()

    def _take(self):
        size, job = self.queue.pop(0)
        self.out.write(job.result())
        self.done += size
        self.ctx.bar(self.done / self.total * .85)

    def finish(self):
        while self.buf:
            self._send()
        while self.queue:
            self._take()
        self.pool.shutdown()


POWER = {"fast": (8 * MB, 1), "good": (32 * MB, 6), "max": (64 * MB, 9 | lzma.PRESET_EXTREME)}


@action("pack", "user")
def pack(ctx, args):
    """{paths, to?, power}: makes the .tar.xz and opens it again to see that all is in and equal. The originals are not touched."""
    paths = [os.path.abspath(p) for p in args.get("paths", []) if os.path.lexists(p)]
    if not paths:
        raise Refused("err.unknown")
    skipped = []
    files = files_of(paths, skipped)
    if not files:
        raise Refused("err.unreadable" if skipped else "err.unknown")
    total = sum(max(0, s) for _, _, s in files)
    to = re.sub(r"(\.tar\.xz)?$", ".tar.xz", args.get("to") or re.sub(r"\.\w{1,5}$", "", paths[0] if os.path.basename(paths[0]) else os.path.join(paths[0], "files")), count=1)
    n = 2
    while os.path.exists(to):
        to = re.sub(r"( \(\d+\))?\.tar\.xz$", f" ({n}).tar.xz", to)
        n += 1
    free = shutil.disk_usage(os.path.dirname(to)).free
    if free < min(total, 200 * MB) or any(Path(to) == Path(f) for f, _, _ in files):
        raise Refused("err.space", need=min(total, 200 * MB), have=free)
    book, preset = POWER.get(args.get("power"), POWER["good"])
    m = memory.usage()
    while book > 4 * MB and book * 16 > m["total"] - m["used"]:
        book //= 2          # a PC with little memory does it with a smaller book, and it never runs out
    ctx.say("pk.packing")
    part, sums = to + ".kernice-part", {}
    # equal files one after the other, and the ones of the same kind together: that is what makes it small
    files.sort(key=lambda f: ({"code": 0, "plain": 1, "sound": 2, "done": 3}[kind(f[0])], os.path.splitext(f[0])[1].lower(), f[2], f[1]))
    try:
        with open(part, "wb") as out:
            cut = _Cut(out, book, preset, ctx, total)
            with tarfile.open(fileobj=cut, mode="w|", format=tarfile.PAX_FORMAT, bufsize=MB) as tar:
                for f, name, s in files:
                    if kind(f) != cut.kind and s > 0:
                        cut.turn(kind(f))
                    try:
                        info = tar.gettarinfo(f, name.replace(os.sep, "/"))
                        h = open(f, "rb") if info and (info.isreg() or info.islnk()) else None
                    except OSError:        # closed to this person, or gone in the meantime
                        skipped.append(f)
                        continue
                    if info is None:
                        skipped.append(f)
                        continue
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    if not h:
                        tar.addfile(info)
                        continue
                    with h:
                        if info.type == tarfile.LNKTYPE:        # another name of a file already inside: it goes whole, so any program opens it well
                            info.type, info.linkname = tarfile.REGTYPE, ""
                        info.size = os.fstat(h.fileno()).st_size
                        r = _Sum(h, f)
                        tar.addfile(info, r)
                        sums[info.name] = r.sum.hexdigest()
            cut.finish()
        ctx.say("pk.checking")
        if _check(part, sums, ctx):
            raise Refused("err.packbad")
        os.replace(part, to)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(part)
    left = os.path.getsize(to)
    return {"to": to, "size": total, "left": left, "ratio": round(total / max(1, left), 1), "files": len(files), "skipped": skipped[:20]}


class _Sum:
    def __init__(self, f, name):
        self.f, self.name, self.sum = f, name, hashlib.sha256()

    def read(self, n=-1):
        try:
            d = self.f.read(n)
        except OSError:
            raise Refused("err.badread", name=self.name) from None
        if n > len(d):      # it got shorter while it was being read
            raise Refused("err.changed")
        self.sum.update(d)
        return d


def _check(path, sums, ctx):
    """The names that do not come out of the packet as they went in."""
    bad, seen, n = [], set(), 0
    with _Open(path) as src, tarfile.open(fileobj=src, mode="r|", bufsize=MB) as tar:
        for i in tar:
            if i.isreg():
                h, r = hashlib.sha256(), tar.extractfile(i)
                while d := r.read(MB):
                    h.update(d)
                seen.add(i.name)
                n += 1
                ctx.bar(.85 + .15 * n / max(1, len(sums)))
                if sums.get(i.name) != h.hexdigest():
                    bad.append(i.name)
    return bad + [n for n in sums if n not in seen]


# ------------------------------------------------------------------------------------------------------------------------- opening
def _number(b, at):
    n = shift = 0
    while True:
        c = b[at]
        n |= (c & 127) << shift
        at, shift = at + 1, shift + 7
        if c < 128:
            return n, at


def pieces(path):
    """The pieces of a .xz, from its end to its start: [(where, how long)]. Each one can be opened alone."""
    out = []
    with open(path, "rb") as f:
        end = f.seek(0, 2)
        while end > 0:
            f.seek(end - 12)
            foot = f.read(12)
            if foot == b"\0" * 12:
                end -= 4
                continue
            if foot[-2:] != b"YZ":
                raise ValueError("xz")
            size = (int.from_bytes(foot[4:8], "little") + 1) * 4
            f.seek(end - 12 - size)
            index = f.read(size)
            n, at = _number(index, 1)
            blocks = whole = 0
            for _ in range(n):
                a, at = _number(index, at)
                b, at = _number(index, at)
                blocks, whole = blocks + (a + 3) // 4 * 4, whole + b
            start = end - 24 - size - blocks
            if start < 0:
                raise ValueError("xz")
            out.append((start, end - start, whole))
            end = start
    return out[::-1]


class _Open(io.RawIOBase):
    """A .xz opened with every core, if it was made in pieces."""

    def __init__(self, path):
        super().__init__()
        self.path, self.buf, self.pos = path, b"", 0
        self.parts = pieces(path)
        big = max((w for _, _, w in self.parts), default=1)
        m = memory.usage()
        self.n = max(1, min(machine.facts()["threads"], int((m["total"] - m["used"]) * .5) // (big * 2 + 70 * MB) or 1))
        self.pool, self.queue, self.next = ThreadPoolExecutor(self.n), [], 0
        self.single = None
        if big > 512 * MB or len(self.parts) == 1:
            self.single = lzma.open(path)

    def _load(self, p):
        with open(self.path, "rb") as f:
            f.seek(p[0])
            return lzma.decompress(f.read(p[1]))

    def readable(self):
        return True

    def readinto(self, b):
        if self.single:
            d = self.single.read(len(b))
            b[:len(d)] = d
            return len(d)
        while self.pos >= len(self.buf):
            while len(self.queue) < self.n and self.next < len(self.parts):
                self.queue.append(self.pool.submit(self._load, self.parts[self.next]))
                self.next += 1
            if not self.queue:
                return 0
            self.buf, self.pos = self.queue.pop(0).result(), 0
        d = self.buf[self.pos:self.pos + len(b)]
        b[:len(d)] = d
        self.pos += len(d)
        return len(d)

    def close(self):
        if not self.closed:
            self.pool.shutdown()
            if self.single:
                self.single.close()
        super().close()


def _inside(base, name):
    """Where a file of a packet goes, or None if it wants to get out of its folder."""
    name = name.replace("\\", "/") if WIN else name
    if name.startswith("/") or re.match(r"[A-Za-z]:", name) or ".." in name.split("/") or "\0" in name:
        return None
    if WIN:     # names that Windows does not allow, or that it reads as another thing: a device, a hidden part of another file, the folder above
        if any(p.strip(" .") == "" for p in name.rstrip("/").split("/") if p not in ("", ".")):
            return None
        name = "/".join(re.sub(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(?=\.|$)", r"_\1", re.sub(r'[:*?"<>|\x00-\x1f]', "_", p)) for p in name.split("/"))
    to = os.path.normpath(os.path.join(base, name))
    parent = os.path.realpath(os.path.dirname(to))
    return to if to != base and (parent + os.sep).startswith(base + os.sep) else None


OLD = {"ru": "cp866", "ja": "cp932", "ko": "cp949", "zh": "gbk", "ar": "cp720"}      # the letters of the old programs in each country; in the others, cp850


def _called(i):
    """The name of a file of a .zip. The old ones do not say in which letters it is written: it is seen by how they fit."""
    if i.flag_bits & 0x800 or i.filename.isascii():
        return i.filename
    raw = i.orig_filename.split("\0")[0].encode("cp437", "replace")
    for how in ("utf-8", "oem" if WIN else OLD.get(core.language(), "cp850")):
        with contextlib.suppress(ValueError, LookupError):
            return raw.decode(how)
    return i.filename


@action("unpack", "user")
def unpack(ctx, args):
    """{path, to?}: opens zip, 7z, tar and its family, and rar or iso with what the system has. Nothing gets out of its folder."""
    path = os.path.abspath(str(args.get("path", "")))
    if not os.path.isfile(path):
        raise Refused("err.unknown")
    name = re.sub(r"(?i)\.(tar\.\w+|t[gx]z|tbz2?|zip|7z|rar|tar|iso|cab|jar)$", "", os.path.basename(path)) or "files"
    to = args.get("to") or os.path.join(os.path.dirname(path), name)
    n = 2
    while os.path.exists(to):
        to = re.sub(r"( \(\d+\))?$", f" ({n})", to, count=1)
        n += 1
    os.makedirs(to)
    base, count, out, links, left = os.path.realpath(to), 0, 0, [], []
    room = shutil.disk_usage(base).free - 200 * MB
    mark = reach.origin(path)       # what came from the internet is still from the internet once it is out of its packet
    ctx.say("pk.opening")

    def put(r, dest, size, mode=0, when=0):
        nonlocal out, count
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as w:
            while d := r.read(MB):
                out += len(d)
                if out > room:
                    raise Refused("err.space", need=out, have=room)     # also what grows without end when it is opened
                if ctx.stop.is_set():
                    raise Refused("job.stopped")
                w.write(d)
        if mark and WIN:
            reach.brand(dest, mark)
        with contextlib.suppress(OSError):
            if when:
                os.utime(dest, (when, when))
            if mode & 0o111 and not WIN:
                os.chmod(dest, 0o755)  # noqa: S103 — a program stays a program
        count += 1
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                rows = z.infolist()
                for k, i in enumerate(rows):
                    name = _called(i)
                    dest = _inside(base, name)
                    if not dest:
                        left.append(name)
                    elif stat.S_ISLNK(i.external_attr >> 16) and i.create_system == 3 and i.file_size < 4096:
                        links.append((z.read(i).decode("utf-8", "surrogateescape"), dest, name))
                    elif not i.is_dir():
                        with z.open(i) as r:
                            put(r, dest, i.file_size, i.external_attr >> 16, _when(i.date_time))
                    else:
                        os.makedirs(dest, exist_ok=True)
                    ctx.bar(k / len(rows))
        elif _is_seven(path):
            _unseven(path, base, put, ctx, links, left)
        else:
            try:
                _untar(path, base, put, ctx, links, left)
            except tarfile.ReadError:
                alone = _alone(path)
                if count or links or not alone:
                    raise
                try:
                    with alone as r:
                        put(r, os.path.join(base, os.path.splitext(os.path.basename(path))[0] or "file"), 0)
                except OSError as e:
                    if e.errno:
                        raise
                    raise EOFError("broken") from None
        left += _links(base, links)
    except (RuntimeError, NotImplementedError, tarfile.TarError, zipfile.BadZipFile, lzma.LZMAError, zlib.error, ValueError, EOFError) as e:
        if "password" in str(e):
            shutil.rmtree(base, ignore_errors=True)
            raise Refused("err.password") from None
        good = os.path.join(os.environ.get("ProgramFiles", ""), "7-Zip", "7z.exe") if WIN else ""
        able = [x for x in (good if os.path.isfile(good) else "", "bsdtar", "7z", "7zz", "unar", "tar") if x and tool(x)]
        for exe in able:            # one after another: what one does not know how to open, the next one does
            seven = os.path.basename(exe).startswith("7z")
            code, text = run([exe, "x", f"-o{base}", "-y", path] if seven else [exe, "-o", base, path] if exe == "unar" else [exe, "-xf", path, "-C", base], 4 * 3600)
            count = sum(len(f) for _, _, f in os.walk(base))
            if count and not code:
                break
            if "assw" in text or "ncrypt" in text:       # without the password only empty files come out
                shutil.rmtree(base, ignore_errors=True)
                raise Refused("err.password") from None
        else:
            if not count:
                shutil.rmtree(base, ignore_errors=True)
            strange = isinstance(e, (NotImplementedError, tarfile.ReadError)) and not any("7z" in x or x == "unar" for x in able)
            raise Refused("err.format" if strange and not count else "err.mendpack") from None
        for d, dirs, names in os.walk(base):        # those programs have their own rules: here, no link leads out
            for x in (os.path.join(d, n) for n in (*dirs, *names)):
                if os.path.islink(x) and _out(base, x):
                    os.unlink(x)
                    left.append(os.path.relpath(x, base))
                elif mark and WIN and not os.path.isdir(x):
                    reach.brand(x, mark)
    except BaseException:       # stopped, or without room: half a folder is not what was asked for
        shutil.rmtree(base, ignore_errors=True)
        raise
    if mark and MAC:
        reach.brand(base, mark)
    return {"to": to, "files": count + len(links), "size": size_of(to), "left": left[:20]}


def _when(date):
    """The date that a .zip says, if it is one: many say day 0 of month 0."""
    try:
        return time.mktime((*date, 0, 0, -1))
    except (ValueError, OverflowError):
        return 0


def _alone(path):
    """One single file made small, without a packet around it: a book of notes of the system, the copy of a database."""
    with open(path, "rb") as f:
        head = f.read(6)
    how = gzip.open if head[:2] == b"\x1f\x8b" else bz2.open if head[:3] == b"BZh" else lzma.open if head == b"\xfd7zXZ\0" or path.lower().endswith(".lzma") else None
    return how and how(path)


def _out(base, path):
    return not (os.path.realpath(path) + os.sep).startswith(base + os.sep)


def _links(base, links):
    """The links of a packet, at the end: nothing can be written through one, and none may lead out of its folder, alone or through another.
    [names of the ones that stay out]"""
    made, left = [], []
    for at, dest, name in links:
        inner = os.path.normpath(os.path.join(os.path.relpath(os.path.dirname(dest), base), at))
        try:
            if WIN or os.path.isabs(at) or inner == ".." or inner.startswith(".." + os.sep) or _out(base, os.path.dirname(dest)):
                raise OSError("out")
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.symlink(at, dest)
            made.append((dest, name))
        except (OSError, ValueError):
            left.append(name)
    again = True
    while again:        # taking one out may change where another one leads
        again = False
        for row in [r for r in made if _out(base, r[0])]:
            with contextlib.suppress(OSError):
                os.unlink(row[0])
            made.remove(row)
            left.append(row[1])
            again = True
    return left


def _is_seven(path):
    with open(path, "rb") as f:
        return f.read(6) == b"7z\xbc\xaf\x27\x1c"


def _unseven(path, base, put, ctx, links, left):
    import seven
    whole = os.path.getsize(path)
    try:
        with open(path, "rb") as src:
            for r, one in seven.walk(src):
                dest = _inside(base, r["name"])
                if not dest:
                    if os.path.normpath(r["name"]) != ".":
                        left.append(r["name"])
                elif r["folder"]:
                    os.makedirs(dest, exist_ok=True)
                elif r["link"]:
                    links.append((b"".join(iter(lambda f=one: f.read(4096) if f else b"", b"")).decode("utf-8", "surrogateescape") if r["size"] < 4096 else "", dest, r["name"]))
                else:
                    put(one or io.BytesIO(), dest, r["size"], r["mode"], r["when"])
                ctx.bar(min(1, src.tell() / whole))
    except seven.Unknown as e:
        raise NotImplementedError(str(e)) from None


def _untar(path, base, put, ctx, links, left):
    whole = os.path.getsize(path)
    try:
        src = _Open(path) if path.lower().endswith("xz") else open(path, "rb")
    except (ValueError, IndexError, OSError):
        src = open(path, "rb")
    with src, tarfile.open(fileobj=src, mode="r|" if isinstance(src, _Open) else "r|*", bufsize=MB) as tar:
        for i in tar:
            dest = _inside(base, i.name)
            twin = _inside(base, i.linkname) if i.islnk() else None
            if not dest:
                if os.path.normpath(i.name) != ".":
                    left.append(i.name)
            elif i.isdir():
                os.makedirs(dest, exist_ok=True)
            elif i.isreg():
                put(tar.extractfile(i), dest, i.size, i.mode, i.mtime)
            elif i.issym():
                links.append((i.linkname, dest, i.name))
            elif twin and twin != dest and os.path.isfile(twin):
                with open(twin, "rb") as r:
                    put(r, dest, i.size, i.mode, i.mtime)
            else:
                left.append(i.name)
            if not isinstance(src, _Open):
                ctx.bar(src.tell() / max(1, whole))


# ----------------------------------------------------------------------------------------------- smaller and still working, in place
def room(path):
    """What a folder really takes in the disk: what it says is another thing if it is compressed inside."""
    if WIN:
        import ctypes
        f = ctypes.WinDLL("kernel32", use_last_error=True).GetCompressedFileSizeW
        f.argtypes, f.restype = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)], ctypes.c_ulong
    total = 0
    for f_, _, s in files_of([path]):
        with contextlib.suppress(OSError):
            if WIN:
                high = ctypes.c_ulong(0)
                low = f("\\\\?\\" + f_, ctypes.byref(high))
                total += s if low == 0xFFFFFFFF and ctypes.get_last_error() else (high.value << 32) + low
            else:
                total += os.lstat(f_).st_blocks * 512
    return total


def _fs(path):
    if WIN:
        import ctypes
        buf = ctypes.create_unicode_buffer(64)
        ctypes.windll.kernel32.GetVolumeInformationW(os.path.splitdrive(os.path.abspath(path))[0] + "\\", None, 0, None, None, None, buf, 64)
        return buf.value.lower()
    if MAC:
        return "apfs" if "apfs" in run(["diskutil", "info", _mount(path)], 20)[1].lower() else ""
    return run(["findmnt", "-no", "FSTYPE", "-T", str(path)], 5)[1].strip()


def _mount(path):
    path = os.path.realpath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def live(path):
    """Can this folder take less without stopping working? None if it can, or why not."""
    path = os.path.realpath(path)
    low, home, system = reach.one(path), reach.one(HOME), reach.one(WINDIR)
    if not os.path.isdir(path):
        return "pk.nofolder"
    bad = [HOME, WINDIR, core.INSTALLED, core.ROOT_DIR, *([core.PROGRAMS, os.environ.get("ProgramFiles(x86)", "")] if WIN else ["/", "/usr", "/etc", "/var", "/System", "/Library", "/Applications", "/opt"])]
    if any(low == reach.one(b) for b in bad if str(b)) or WIN and low.startswith(system + os.sep) or not WIN and re.match(r"/(usr|etc|var|bin|sbin|lib\w*|boot|proc|sys|dev|run|[Ss]ystem)(/|$)", low) or reach.mounted(path) or home.startswith(low + os.sep):
        return "pk.system"
    fs = _fs(path)
    return None if fs in ("ntfs", "btrfs", "apfs") and not (LINUX and fs == "ntfs") else "pk.cannot"


def _mine(path):
    return os.access(path, os.W_OK) and (not WIN or not reach.one(path).startswith(tuple(os.path.normcase(x) for x in (str(core.PROGRAMS), os.environ.get("ProgramFiles(x86)", "?")))))


def _shrink(ctx, args):
    path = os.path.realpath(str(args.get("path", "")))
    why = live(path)
    if why:
        raise Refused(why)
    if LINUX:
        shared = _shared(run(["btrfs", "filesystem", "du", "-s", "--raw", path], 3600)[1])
        if shared:      # pieces that a copy of the system or another folder also uses: they would be written again and take more, not less
            raise Refused("pk.shared", size=shared)
    if MAC:
        _mended(path)
    before = room(path)
    files = max(1, len(files_of([path])))
    ctx.say("pk.shrinking")
    note = journal().add(os.path.basename(path), "smaller", {"at": path}, "pack")
    n = 0

    def line(_text):
        nonlocal n
        n += 1
        ctx.bar(n / files)
    if WIN:
        how = "LZX" if machine.facts()["threads"] >= 4 else "XPRESS8K"
        run(["compact", "/c", f"/s:{path}", "/a", "/i", "/f", f"/exe:{how}", "*"], 6 * 3600, line=line)
    elif LINUX:
        os.sync()
        free = shutil.disk_usage(path).free
        code, text = run(["btrfs", "filesystem", "defragment", "-r", "-v", "-czstd", path], 6 * 3600, line=line)
        if code and "ermission" in text:
            if note:
                journal().drop(note)
            raise Refused("err.failed", why=text[-160:])
    else:
        _ditto(path, True)
    if LINUX:       # each file goes on saying the same here: what is gained is seen in what is free
        os.sync()
        after = before - min(before, max(0, shutil.disk_usage(path).free - free))
    else:
        after = room(path)
    if note:
        journal().change(note, {"at": path, "freed": before - after}) if after < before else journal().drop(note)
    return {"before": before, "after": after, "freed": max(0, before - after)}


def _shared(text):
    """What `btrfs filesystem du -s --raw` says that is shared: the third number of its last line."""
    row = re.search(r"^\s*\d+\s+\d+\s+(\d+)\s+\S.*\s*\Z", text, re.M)
    return int(row[1]) if row else 0


def _mended(path):
    """What was left if the light went out in the middle of the last time: the folder gets its name back and the copies go."""
    new, old = path + ".kernice-new", path + ".kernice-old"
    if os.path.isdir(old) and not os.path.lexists(path):
        os.rename(old, path)
    for x in (new, old):
        if os.path.isdir(x) and not os.path.islink(x) and os.path.isdir(path):
            shutil.rmtree(x, ignore_errors=True)


def _ditto(path, small):
    """In a Mac: a compressed copy at its side, compared file by file, and only then it takes its place."""
    new, old = path + ".kernice-new", path + ".kernice-old"
    _mended(path)
    if shutil.disk_usage(path).free < size_of(path) * 1.1:
        raise Refused("err.space", need=size_of(path), have=shutil.disk_usage(path).free)
    try:
        code, text = run(["ditto", *(["--hfsCompression"] if small else ["--nohfsCompression"]), path, new], 6 * 3600)
        if code or run(["diff", "-rq", path, new], 6 * 3600)[0]:
            raise Refused("err.failed", why=text[-160:] or "diff")
        os.rename(path, old)
        os.rename(new, path)
        shutil.rmtree(old, ignore_errors=True)
    finally:
        if os.path.exists(new):
            shutil.rmtree(new, ignore_errors=True)
        if os.path.exists(old) and not os.path.exists(path):
            os.rename(old, path)


@undoes("smaller")
def _grow(d):
    path = d["at"]
    if MAC:
        _mended(path)
    if not os.path.isdir(path):
        return
    if shutil.disk_usage(path).free < max(d.get("freed", 0), size_of(path) - room(path)) + 200 * MB:
        raise OSError("space")
    if WIN:
        run(["compact", "/u", f"/s:{path}", "/a", "/i", "/f", "/exe", "*"], 6 * 3600)
        run(["compact", "/u", f"/s:{path}", "/a", "/i", "/f", "*"], 6 * 3600)
    elif MAC:
        _ditto(path, False)
    else:
        run(["btrfs", "filesystem", "defragment", "-r", path], 6 * 3600)


@action("shrink", "root")
def _shrink_root(ctx, args):
    return _shrink(ctx, args)


@action("shrink", "user")
def _shrink_user(ctx, args):
    return _shrink(ctx, args) if _mine(os.path.realpath(str(args.get("path", "")))) else {}


def _look_first(args):
    why = live(str(args.get("path", "")))
    if why:
        raise Refused(why)


needs_root("shrink", lambda a: not _mine(os.path.realpath(str(a.get("path", "")))))
checks("shrink", _look_first)
