# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deleted files: which ones can still be read from the disk, and saving them on another disk. The disk itself is only read, never written.

Three places are looked at. The trash; the index of the disk, where a deleted file usually keeps its name for a while (NTFS, FAT, exFAT, and
in Linux the notebook of ext4); and, if asked for, all the free space, where photos, videos and documents are known by their shape. What
has already been written over cannot come back, and an SSD empties what is deleted by itself: that is said, not hidden."""
from __future__ import annotations

import base64
import bisect
import calendar
import contextlib
import errno
import json
import os
import re
import secrets
import stat
import struct
import time
import urllib.parse
import zlib
from array import array
from collections import OrderedDict
from pathlib import Path

import disks
from core import LINUX, MAC, STATE, WIN, Refused, _real, action, run, tool, who

if WIN:
    import ctypes
    from ctypes import wintypes as w

    import win

MB = 1 << 20
PAGE = 64 << 10
ROWS = 20000            # more than this nobody reads, and it would fill the memory
HELD = 60000            # and more than this are not even kept while looking
BAD = 64                # places of 4 KB the disk may fail to read before it is left alone

u16 = lambda b, at=0: int.from_bytes(b[at:at + 2], "little")
u32 = lambda b, at=0: int.from_bytes(b[at:at + 4], "little")
u64 = lambda b, at=0: int.from_bytes(b[at:at + 8], "little")
b16 = lambda b, at=0: int.from_bytes(b[at:at + 2], "big")
b32 = lambda b, at=0: int.from_bytes(b[at:at + 4], "big")
b64 = lambda b, at=0: int.from_bytes(b[at:at + 8], "big")

EXTS = {
    "photo": "jpg jpeg jpe jfif png gif bmp webp heic heif avif tif tiff cr2 cr3 crw nef nrw arw srf sr2 dng orf rw2 raf pef srw psd xcf svg",
    "video": "mp4 m4v mov avi mkv webm 3gp 3g2 mpg mpeg mts m2ts ts vob wmv asf flv insv lrv",
    "audio": "mp3 wav flac m4a m4b aac ogg oga opus wma amr aif aiff mid midi",
    "doc": "pdf doc docx docm dot dotx xls xlsx xlsm ppt pptx pptm pps ppsx odt ods odp odg rtf txt md csv tsv epub mobi zip rar 7z pages numbers key msg eml vcf ics one tex json xml html htm"}
KIND = {e: k for k, es in EXTS.items() for e in es.split()}


# -------------------------------------------------------------------------------------------------------------------- reading the disk
class Disk:
    """The disk, only to read. What it cannot read comes as zeros and is tried once; if that happens often, nobody works it any more."""

    def __init__(self, path, size=0):
        self.f = None
        try:
            self.raw = disks.Raw(path, size)
            self.size = self.raw.size
        except OSError as e:
            if e.errno != errno.EINVAL or not os.path.isfile(path):
                raise
            self.f = open(path, "rb", 0)        # a file that is in the RAM cannot be read without the memory in between
            self.size = self.f.seek(0, 2)
        self.pages, self.bad, self.done = OrderedDict(), 0, 0

    def _get(self, pos, n):
        if self.f:
            self.f.seek(pos)
            return self.f.read(n).ljust(n, b"\0")
        if WIN:
            return self.raw.buf[:n] if self.raw.read(pos, n) is not None else None
        part = memoryview(self.raw.buf)[:n]
        try:
            if hasattr(os, "preadv"):
                got = os.preadv(self.raw.h, [part], pos)
            else:                               # a Mac with an old Python
                os.lseek(self.raw.h, pos, os.SEEK_SET)
                got = os.readv(self.raw.h, [part])
        except OSError:
            return None
        return self.raw.buf[:n] if got == n else None                # half a read would leave there what was read before

    def pull(self, pos, n):
        """n bytes from there, straight from the disk."""
        n = min(n, self.size - pos)
        if n <= 0 or pos < 0:
            return b""
        first, last, out = pos & ~4095, min(self.size, (pos + n + 4095) & ~4095), []
        for a in range(first, last, MB):
            size = min(MB, last - a)
            d = self._get(a, size)
            if d is None:
                d = b""
                for p in range(a, a + size, 4096):
                    bit = min(4096, a + size - p)
                    x = self._get(p, bit)
                    if x is None:
                        self.bad += 1
                        if self.bad > BAD:
                            raise Refused("err.copyfirst")
                    d += x or bytes(bit)
            out.append(d)
        d = b"".join(out)
        return d if len(d) == n and first == pos else d[pos - first:pos - first + n]

    def at(self, pos, n):
        """The same, remembering the last pieces: for reading here and there."""
        if n > 4 * PAGE or pos < 0 or n <= 0:
            return self.pull(pos, n)
        out = []
        for i in range(pos // PAGE, (pos + n - 1) // PAGE + 1):
            d = self.pages.get(i)
            if d is None:
                d = self.pages[i] = self.pull(i * PAGE, PAGE)
                if len(self.pages) > 48:
                    self.pages.popitem(False)
            else:
                self.pages.move_to_end(i)
            out.append(d)
        a = pos % PAGE
        return out[0][a:a + n] if len(out) == 1 else b"".join(out)[a:a + n]

    def close(self):
        if self.f:
            self.f.close()
        else:
            self.raw.close()


class Space:
    """Pieces of a disk one after another, as if they were one file. A piece at -1 is a hole: zeros. (The one of mend.py reads the same way.)"""

    def __init__(self, disk, runs, size=None):
        self.disk, self.where, self.starts, n = disk, array("q"), array("q"), 0
        for at, many in runs:
            if many > 0:
                self.where.append(at)
                self.starts.append(n)
                n += many
        self.end = n
        self.size = n if size is None else min(size, n)

    def runs(self, pos, n):
        """Where in the disk those bytes are."""
        out, i = [], bisect.bisect_right(self.starts, pos) - 1
        n = min(n, self.end - pos)
        while n > 0 and i >= 0:
            skip = pos - self.starts[i]
            many = min(n, (self.starts[i + 1] if i + 1 < len(self.starts) else self.end) - pos)
            out.append((-1 if self.where[i] < 0 else self.where[i] + skip, many))
            pos, n, i = pos + many, n - many, i + 1
        return out

    def at(self, pos, n):
        n = min(n, self.size - pos)
        if n <= 0 or pos < 0:
            return b""
        out = [bytes(many) if at < 0 else self.disk.at(at, many) for at, many in self.runs(pos, n)]
        return out[0] if len(out) == 1 else b"".join(out)

    def pieces(self, start=0, end=None, n=MB):
        end = self.size if end is None else min(end, self.size)
        while start < end:
            d = self.at(start, min(n, end - start))
            if not d:
                return
            yield d
            start += len(d)

    def find(self, what, start=0, end=None):
        end = self.size if end is None else min(end, self.size)
        while start < end:
            d = self.at(start, min(MB, end - start))
            i = d.find(what)
            if i >= 0:
                return start + i
            if len(d) < len(what) or start + len(d) >= end:
                return -1
            start += len(d) - len(what) + 1
        return -1

    def scan(self, rx, start=0, end=None, keep=64):
        end = self.size if end is None else min(end, self.size)
        lead = 0
        while start < end:
            d = self.at(start - lead, min(MB, end - start) + lead + keep)
            last = start + MB >= end
            for m in rx.finditer(d, lead):
                if m.start() >= lead + MB and not last or start - lead + m.start() >= end:
                    break
                yield start - lead + m.start(), m
            start, lead = start + MB, 8


ONES = bytes(bin(i).count("1") for i in range(256))


class Bits:
    """A map with one bit for each piece of the disk: 1, in use. Read as it is needed: the one of a big disk does not fit in the memory."""

    def __init__(self, space, total):
        self.space, self.total = space, min(total, space.size * 8)

    def used(self, a, n):
        """How many of those n are in use. What is out of the map counts as in use."""
        if a < 0 or n <= 0 or a >= self.total:
            return max(0, n)
        out = max(0, a + n - self.total)
        n -= out
        while n > 0:
            many = min(n, PAGE * 8 - a % 8)
            d = self.space.at(a // 8, (a % 8 + many + 7) // 8)
            x = int.from_bytes(d, "little") >> a % 8 & (1 << many) - 1
            out += sum(x.to_bytes(len(d), "little").translate(ONES)) if x else 0
            a, n = a + many, n - many
        return out

    def holes(self):
        """(first, how many) of each free stretch, in order."""
        start, at = None, 0
        for d in self.space.pieces(0, (self.total + 7) // 8, PAGE):
            for m in re.finditer(b"\0+|\xff+|[^\0\xff]+", d, re.S):
                x = m[0]
                if x[0] == 0:
                    start = at + m.start() * 8 if start is None else start
                elif x[0] == 255:
                    if start is not None:
                        yield start, at + m.start() * 8 - start
                        start = None
                else:
                    for i, b in enumerate(x, m.start()):
                        for k in range(8):
                            if b >> k & 1:
                                if start is not None:
                                    yield start, at + i * 8 + k - start
                                    start = None
                            elif start is None:
                                start = at + i * 8 + k
            at += len(d) * 8
        if start is not None and start < self.total:
            yield start, self.total - start


def _add(runs, at, n):
    """Joins the pieces that go one after another."""
    if n > 0:
        if runs and at >= 0 and runs[-1][0] >= 0 and runs[-1][0] + runs[-1][1] == at or runs and at < 0 and runs[-1][0] < 0:
            runs[-1][1] += n
        else:
            runs.append([at, n])


def _cut(runs, size):
    """The pieces that hold the first `size` bytes."""
    out = []
    for at, n in runs:
        if size <= 0:
            break
        out.append([at, min(n, size)])
        size -= n
    return out


def _other(fs, runs, size, when):
    """A deleted file that nobody asked for: only where it was, because it may be over one that is wanted."""
    if len(fs.others) < 200000:
        fs.others += [(at, at + n, size, when) for at, n in runs[:64] if at >= 0]


def _wtime(t):
    """The clock of Windows, in the usual seconds. 0 if it is not a sane date."""
    t = t // 10000000 - 11644473600
    return t if 0 < t < 4102444800 else 0


def _ext(name):
    return os.path.splitext(name)[1][1:].lower()


def _file(name, folder, size, when, runs, sure, **more):
    """One found file. `sure`: it is known where all its pieces are, and not only where it starts."""
    return {"name": name, "path": folder, "size": size, "when": when, "runs": runs, "sure": sure, **more}


# ------------------------------------------------------------------------------------------------------------------------------ NTFS
def _mend_record(d):
    """An index record with the last two bytes of each 512 put back. None if it is torn."""
    at, n = u16(d, 4), u16(d, 6)
    if d[:4] != b"FILE" or not 1 < n <= len(d) // 512 + 1 or at + 2 * n > len(d):
        return None
    d, mark = bytearray(d), d[at:at + 2]
    for i in range(1, n):
        if d[i * 512 - 2:i * 512] != mark:
            return None
        d[i * 512 - 2:i * 512] = d[at + 2 * i:at + 2 * i + 2]
    return bytes(d)


def _attributes(d):
    """(type, its own name, the whole attribute) of each part of a record."""
    at, end = u16(d, 20), min(u32(d, 24), len(d))
    while at + 16 <= end:
        kind, n = u32(d, at), u32(d, at + 4)
        if kind == 0xFFFFFFFF or n < 24 or n & 7 or at + n > end:
            return
        name = u16(d, at + 10)
        yield kind, d[at + name:at + name + 2 * d[at + 9]].decode("utf-16-le", "replace"), d[at:at + n]
        at += n


def _content(a):
    """What an attribute that lives inside its record holds."""
    n, at = u32(a, 16), u16(a, 20)
    return a[at:at + n] if not a[8] and at + n <= len(a) else b""


class Ntfs:
    name = "NTFS"

    def __init__(self, disk, boot):
        self.disk = disk
        sector, per = u16(boot, 11), boot[13]
        self.unit = sector * (per if per <= 128 else 1 << 256 - per)
        if sector not in (512, 1024, 2048, 4096) or not 512 <= self.unit <= 2 * MB or self.unit & self.unit - 1:
            raise ValueError
        self.total = min(u64(boot, 40) * sector, disk.size) // self.unit
        size = struct.unpack("b", boot[64:65])[0]
        self.rec = 1 << -size if size < 0 else size * self.unit
        if self.rec not in (512, 1024, 2048, 4096):
            raise ValueError
        self.mft = None
        for start in (u64(boot, 48), u64(boot, 56)):
            d = _mend_record(disk.at(start * self.unit, self.rec))
            if d:
                data = self.data(d, 0)
                if data and data["runs"]:
                    self.mft = Space(disk, data["runs"], data["size"])
                    data = self.data(d, 0)                      # now its other pieces can be read too, if its map did not fit in one record
                    self.mft = Space(disk, data["runs"], data["size"])
                    break
        if not self.mft:
            raise ValueError
        d = self.record(6)
        data = d and self.data(d, 6)
        self.bits = Bits(Space(disk, data["runs"], data["size"]), self.total) if data and data["runs"] else None
        self.others = []
        self.dirs = {5: ("", 5, 5)}                             # record → (name, record of its folder, its turn)
        self.old, self.loose = {5: ("", 5, 5)}, []              # the same, and the files, of an index from before a format

    def record(self, n):
        return _mend_record(self.mft.at(n * self.rec, self.rec)) if self.mft and 0 <= n < self.mft.size // self.rec else None

    def used(self, at, n):
        """How many of those bytes of the disk belong now to another file."""
        a, b = at // self.unit, (at + n - 1) // self.unit + 1
        return self.bits.used(a, b - a) * self.unit if self.bits else 0

    def holes(self):
        if self.bits:
            for a, n in self.bits.holes():
                yield a * self.unit, min(n, self.total - a) * self.unit
        else:
            yield 0, self.total * self.unit

    def runs(self, a):
        """The pieces of an attribute that lives outside its record, in bytes."""
        at, lcn, out = u16(a, 32), 0, []
        while at < len(a) and a[at]:
            n, o = a[at] & 15, a[at] >> 4
            if n > 8 or o > 8 or at + 1 + n + o > len(a):
                return None
            many = int.from_bytes(a[at + 1:at + 1 + n], "little")
            if o:
                lcn += int.from_bytes(a[at + 1 + n:at + 1 + n + o], "little", signed=True)
                if lcn < 0 or lcn + many > self.total:
                    return None
            if not many or many > 1 << 42:
                return None
            _add(out, lcn * self.unit if o else -1, many * self.unit)
            at += 1 + n + o
        return out

    def data(self, d, n):
        """What a file holds: {"size", "runs"} or {"size", "text"} for the small ones that live in the index itself. None if it is not known."""
        parts, listed = [], None
        for kind, name, a in _attributes(d):
            if kind == 0x80 and not name:
                if not a[8]:
                    text = _content(a)
                    return {"size": len(text), "text": text, "runs": [], "comp": 0} if text else None
                parts.append((u64(a, 16), a))
            elif kind == 0x20:
                listed = a
            elif kind == 0xC0 and u32(_content(a)) in (0x80000017, 0x9000601A, 0x9000001A):       # packed by Windows itself, or only in the cloud
                return None
        if listed is not None:
            text = _content(listed)
            if listed[8]:
                runs = self.runs(listed)
                text = Space(self.disk, runs, u64(listed, 48)).at(0, 256 << 10) if runs else b""
            at, seen = 0, set()
            while at + 26 <= len(text) and u16(text, at + 4) >= 26:
                other = u64(text, at + 16) & 0xFFFFFFFFFFFF
                if u32(text, at) == 0x80 and not text[at + 6] and other != n and other not in seen and len(seen) < 4096:
                    seen.add(other)
                    x = self.record(other)
                    if x and (u64(x, 32) & 0xFFFFFFFFFFFF) == n:
                        parts += [(u64(a, 16), a) for kind, name, a in _attributes(x) if kind == 0x80 and not name and a[8]]
                at += u16(text, at + 4)
        parts.sort(key=lambda p: p[0])
        if not parts or parts[0][0] or len(parts[0][1]) < 64:
            return None
        a, runs, at = parts[0][1], [], 0
        size, flags, comp = u64(a, 48), u16(a, 12), u16(a, 34)
        for vcn, x in parts:
            more = self.runs(x) if vcn * self.unit == at else None
            if more is None:
                break                                           # from here on it is not known where it is
            for where, many in more:
                _add(runs, where, many)
                at += many
        if flags & 0x4000 or size <= 0 or size > 1 << 44:       # ciphered by Windows: nobody else can read it
            return None
        packed = bool(flags & 0xFF) and 0 < comp <= 6
        whole = at >= size
        return {"size": size, "runs": runs if packed else _cut(runs, size), "comp": self.unit << comp if packed else 0, "short": not whole, "full": min(size, u64(a, 56))}

    def parse(self, d, n, dirs):
        """The file of a record, or None. A folder is kept in `dirs`."""
        name, best, when = None, 9, 0
        for kind, _x, a in _attributes(d):
            c = _content(a) if kind in (0x10, 0x30) else b""
            if kind == 0x10 and len(c) >= 32:
                when = _wtime(u64(c, 8))
            elif kind == 0x30 and len(c) > 66 and len(c) >= 66 + 2 * c[64]:
                rank = {1: 0, 3: 0, 0: 1, 2: 2}.get(c[65], 3)
                if rank < best:
                    best, name = rank, (c[66:66 + 2 * c[64]].decode("utf-16-le", "replace"), u64(c) & 0xFFFFFFFFFFFF, u16(c, 6))
        if not name or not name[0]:
            return None
        if u16(d, 22) & 2:
            if len(dirs) < 200000:
                dirs[n] = (name[0], name[1], u16(d, 16) - (0 if u16(d, 22) & 1 else 1), name[2])
            return None
        return name[0], name[1:], when

    def files(self, want, step):
        """Every deleted file its index still remembers."""
        at, found = 0, []
        for d in self.mft.pieces():
            step(at / self.mft.size)
            for i, (a, b) in enumerate(zip(d[0::self.rec], d[22::self.rec])):
                if a != 70 or b & 1:
                    continue
                n, x = at // self.rec + i, _mend_record(d[i * self.rec:(i + 1) * self.rec])
                if not x or u64(x, 32) & 0xFFFFFFFFFFFF:        # torn, or a piece of another record
                    continue
                f = self.parse(x, n, self.dirs)
                data = f and self.data(x, n)
                if data:
                    if not want(f[0]):
                        _other(self, data["runs"], data["size"], f[2])
                    else:
                        found.append(self.file(f, data))
                        if len(found) > HELD * 2:
                            found = _best(found)
            at += len(d)
        self.folders(found)
        return found

    def file(self, f, data):
        more = {k: data[k] for k in ("text", "comp", "short") if data.get(k)}
        if data.get("full", data["size"]) < data["size"]:
            more["full"] = data["full"]
        return _file(f[0], f[1], data["size"], f[2], data["runs"], True, **more)

    def folders(self, found):
        """Puts to each one the folder it was in. The records of the folders are read in order, level by level: a disk with a needle likes it."""
        need, seen = {f["path"][0] for f in found}, set()
        while need and len(self.dirs) < 200000:
            up = set()
            for n in sorted(need):
                if n not in self.dirs:
                    self.dirs[n] = None
                    d = self.record(n)
                    if d and u16(d, 22) & 2:
                        self.parse(d, n, self.dirs)
                if self.dirs[n]:
                    up.add(self.dirs[n][1])
            seen |= need
            need = up - seen
        for f in found:
            f["path"] = self.where(*f["path"], self.dirs)

    def where(self, n, turn, dirs):
        out = []
        while n != 5 and len(out) < 64:
            x = dirs.get(n)
            if not x or x[2] != turn and x[2] + 1 != turn:      # the folder is gone and another one took its place
                out.append("?")
                break
            out.append(x[0])
            n, turn = x[1], x[3]
        return "/".join(reversed(out))

    def orphan(self, d, _at):
        """Is that a record of an index that is not used any more? It is kept aside."""
        x = _mend_record(d[:self.rec])
        if x and not u64(x, 32) & 0xFFFFFFFFFFFF and u16(x, 4) == 48 and len(self.loose) < HELD:
            f = self.parse(x, u32(x, 44), self.old)
            data = f and self.data(x, u32(x, 44))
            if data:
                self.loose.append(self.file(f, data))

    def orphans(self, _lost, want):
        out = [f for f in self.loose if want(f["name"]) or _other(self, f["runs"], f["size"], f["when"])]
        for f in out:
            f["path"] = self.where(*f["path"], self.old)
        return out


def _unpack(d, size):
    """A piece that NTFS kept compressed (LZNT1)."""
    out, at = bytearray(), 0
    while at + 2 <= len(d) and len(out) < size:
        head = u16(d, at)
        if not head:
            break
        end = min(len(d), at + 3 + (head & 0xFFF))
        at += 2
        if not head & 0x8000:
            out += d[at:end]
            at = end
            continue
        base = len(out)
        while at < end:
            flags = d[at]
            at += 1
            for k in range(8):
                if at >= end:
                    break
                if not flags >> k & 1:
                    out.append(d[at])
                    at += 1
                    continue
                x, here = u16(d, at), len(out) - base
                at += 2
                bits = max(4, (here - 1).bit_length()) if here else 4
                back, many = (x >> 16 - bits) + 1, (x & (1 << 16 - bits) - 1) + 3
                if back > here:
                    raise ValueError
                for _ in range(many):
                    out.append(out[-back])
        out += bytes(-(len(out) - base) % 4096) if len(out) < size else b""
    return bytes(out[:size]).ljust(size, b"\0")


# ------------------------------------------------------------------------------------------------------------------------- FAT, exFAT
class Table:
    """The table of a FAT disk: for each piece, 0 if it is free or the one that goes after it."""

    def __init__(self, disk, at, bits, total):
        self.disk, self.start, self.bits, self.total = disk, at, bits, total
        self.small = None
        if bits == 12:
            d = disk.at(at, (total + 2) * 3 // 2 + 1)
            self.small = array("H", [u16(d, i * 3 // 2) >> (4 if i & 1 else 0) & 0xFFF for i in range(total + 2)])

    def many(self, a, n):
        """The numbers of those pieces."""
        if self.small:
            return self.small[a:a + n]
        size = self.bits // 8
        d = self.disk.at(self.start + a * size, n * size)
        return array("H" if size == 2 else "I", d[:len(d) // size * size])

    def next(self, c):
        x = self.many(c, 1) if 2 <= c < self.total + 2 else None
        x = x[0] & 0x0FFFFFFF if x else 0
        return x if 2 <= x < self.total + 2 else 0

    def used(self, a, n):
        out = 0
        while n > 0:
            many = min(n, 16384)
            x = self.many(a, many) if a < self.total + 2 else ()
            out += many - x.count(0) if x else many
            a, n = a + many, n - many
        return out

    def holes(self):
        start, a = None, 2
        while a < self.total + 2:
            x = self.many(a, min(65536, self.total + 2 - a))
            if not x:
                break
            zeros = x.count(0)
            if zeros == len(x):
                start = a if start is None else start
            elif not zeros:
                if start is not None:
                    yield start, a - start
                    start = None
            else:
                for i, v in enumerate(x, a):
                    if v:
                        if start is not None:
                            yield start, i - start
                            start = None
                    elif start is None:
                        start = i
            a += len(x)
        if start is not None:
            yield start, self.total + 2 - start


FIRST = {"MG_": "I", "SC_": "D", "SC0": "D", "SCN": "D", "SCF": "D", "VI_": "M", "OV_": "M", "ICT": "P", "101": "P", "100": "P", "102": "P", "JI_": "D", "OPR": "G", "H01": "G", "X01": "G", "ID_": "V", "ID0": "V", "OC0": "D"}


def _dos_date(day, clock):
    with contextlib.suppress(ValueError, OverflowError):
        return max(0, int(time.mktime(((day >> 9) + 1980, day >> 5 & 15 or 1, day & 31 or 1, clock >> 11, clock >> 5 & 63, (clock & 31) * 2, 0, 0, -1))))
    return 0


def _entry(e):
    """Does it look like one name of a FAT folder?"""
    if e[11] == 0x0F:
        return e[12] == 0 and e[26:28] == b"\0\0" and (e[0] == 0xE5 or 1 <= e[0] & 0x3F <= 20)
    return not e[11] & 0xC0 and (e[0] == 0xE5 or e[0] >= 32 or e[0] == 5) and all(c >= 32 and c not in b'"*+,/:;<=>?[\\]|' and not 97 <= c <= 122 for c in e[1:11]) and u16(e, 24) >> 5 & 15 <= 12


class Fat:
    def __init__(self, disk, boot):
        self.disk = disk
        sector, per, keep, copies, root, small, one, big = u16(boot, 11), boot[13], u16(boot, 14), boot[16], u16(boot, 17), u16(boot, 19), u16(boot, 22), u32(boot, 32)
        if sector not in (512, 1024, 2048, 4096) or per not in (1, 2, 4, 8, 16, 32, 64, 128) or not keep or copies not in (1, 2) or not (one or u32(boot, 36)):
            raise ValueError
        size, self.unit = (one or u32(boot, 36)) * sector, sector * per
        self.root_at = keep * sector + copies * size
        self.root_size = (root * 32 + sector - 1) // sector * sector
        self.base = self.root_at + self.root_size - 2 * self.unit       # the first piece is number 2
        self.total = (min((small or big) * sector, disk.size) - self.base) // self.unit - 2
        if self.total < 1 or self.root_at >= disk.size:
            raise ValueError
        self.bits = 32 if not one else 12 if (((small or big) * sector - self.base) // self.unit - 2) < 4085 else 16
        self.total = min(self.total, size * 8 // self.bits - 2)
        self.name = f"FAT{self.bits}"
        self.table = Table(disk, keep * sector, self.bits, self.total)
        self.root, self.others = u32(boot, 44) if self.bits == 32 else 0, []
        self.missed = {}                                        # the files that are in none of the places where they could be, and why

    def used(self, at, n):
        a, b = (at - self.base) // self.unit, (at + n - 1 - self.base) // self.unit + 1
        return self.table.used(a, b - a) * self.unit

    def holes(self):
        for a, n in self.table.holes():
            yield self.base + a * self.unit, n * self.unit

    def chain(self, c, limit):
        """The pieces of something that is not deleted."""
        out, seen = [], set()
        while c and c not in seen and len(seen) * self.unit < limit:
            seen.add(c)
            _add(out, self.base + c * self.unit, self.unit)
            c = self.table.next(c)
        return out

    def guess(self, c, size):
        """The pieces of a deleted file: only the first is written down. The rest go after it, jumping over what belongs to others."""
        need, out = -(-size // self.unit), []
        if self.table.used(c, need) == 0:
            return [[self.base + c * self.unit, size]], True
        if self.table.used(c, 1) or need > 1 << 20:
            return [[self.base + c * self.unit, size]], False
        jumps = 0
        while need > 0 and c < self.total + 2 and jumps < 4 * MB:
            x = self.table.many(c, 4096)
            if not x:
                break
            for i, v in enumerate(x, c):
                if not v and i < self.total + 2:
                    _add(out, self.base + i * self.unit, self.unit)
                    need -= 1
                    if not need:
                        break
            c, jumps = c + len(x), jumps + len(x)
        return _cut(out, size), False

    def files(self, want, step):
        found, seen, todo = [], set(), [("", None, False)]
        if self.bits == 32:
            todo = [("", self.root, False)]
        while todo and len(seen) < 200000 and len(found) < HELD * 2:
            folder, c, gone = todo.pop()
            if c in seen or folder.count("/") > 60:
                continue
            seen.add(c)
            step(min(.9, len(seen) / (len(seen) + len(todo) + 5)))
            if c is None:
                d = self.disk.at(self.root_at, self.root_size)
            elif gone:
                d = self.ghost(c)
            else:
                d = Space(self.disk, self.chain(c, 4 * MB)).at(0, 4 * MB)
            self.folder(d, folder, c or 0, gone, want, found, todo)
        return found

    def ghost(self, c):
        """What a deleted folder still has written: its first piece, and the ones after it while they go on looking like it."""
        out = b""
        while 2 <= c < self.total + 2 and len(out) < 2 * MB and not self.table.used(c, 1):
            d = self.disk.at(self.base + c * self.unit, self.unit)
            if not out and d[:12] != b".          \x10" or out and (d[0] in (0, 46) or not all(_entry(d[i:i + 32]) for i in range(0, 128, 32) if d[i])):
                break
            out += d
            if not d[-32]:
                break
            c += 1
        return out

    def folder(self, d, folder, mine, gone, want, found, todo):
        """Reads one folder: its deleted files go to `found` and its folders to `todo`."""
        long, high, first, rows = [], [mine >> 16], {}, []
        for at in range(0, len(d) - 31, 32):
            e = d[at:at + 32]
            if not e[0]:
                break
            if e[11] == 0x0F:
                if e[0] & 0x40 and e[0] != 0xE5 or long and long[0][13] != e[13]:
                    long = []
                long.insert(0, e)
                continue
            parts, long = long, []
            if e[11] & 0xC8 or e[0] == 46 or gone and not _entry(e):
                continue
            dead = gone or e[0] == 0xE5
            name = b"".join(x[1:11] + x[14:26] + x[28:32] for x in parts).decode("utf-16-le", "replace").split("\0")[0].rstrip("\uffff")
            stem, ext = e[1:8].decode("cp850").rstrip(), e[8:11].decode("cp850").rstrip()
            if name:
                c = self.lost(parts[0][13], e)
                if e[0] != 0xE5 and c != e[0] or c < 32 or c < 128 and chr(c).isalnum() and name[0].isalnum() and name[0] < "\x80" and chr(c) != name[0].upper():
                    name = ""                                   # that long name was of another one
            if not name:
                c = "?" if e[0] == 0xE5 else bytes([0xE5 if e[0] == 5 else e[0]]).decode("cp850")
                stem, ext = (stem.lower() if e[12] & 8 else stem), (ext.lower() if e[12] & 16 else ext)
                name = c + stem + ("." + ext if ext else "")
            if e[0] != 0xE5 and e[0] != 5:
                first.setdefault(e[1:4], chr(e[0]))
            if e[20:22] != b"\0\0" and self.bits == 32:
                high.append(u16(e, 20))
            rows.append((name, dead, e))
        for name, dead, e in rows:
            if name[0] == "?":
                name = (first.get(e[1:4]) or FIRST.get(e[1:4].decode("cp850")) or "_") + name[1:]
            c = u16(e, 26) | (u16(e, 20) << 16 if self.bits == 32 else 0)
            if e[11] & 16:
                if 2 <= c < self.total + 2:
                    todo.append((folder + "/" + name if folder else name, c, dead))
                continue
            size = u32(e, 28)
            when, half = _dos_date(u16(e, 24), u16(e, 22)), self.bits == 32 and not c >> 16 and self.total > 65536
            if not dead or not size or not c or size > self.total * self.unit:
                continue
            if not want(name):
                if not half:
                    _other(self, [(self.base + c * self.unit, size)], size, when)
                continue
            tries = [c]
            if half:         # Windows erases half of the number: it was close to its brothers
                tops = list(dict.fromkeys(high[::-1] + [h + k for h in high[-3:] for k in (1, -1)] + (list(range(self.total + 2 >> 16)) if self.total >> 16 < 64 else [])))
                tries = [c | h << 16 for h in tops[:80] if h >= 0]
            good = self.pick([x for x in tries if 2 <= x < self.total + 2], _ext(name), size)
            if good:
                runs, whole = self.guess(good, size)
                found.append(_file(name, folder, size, when, runs, False, **({} if whole else {"jump": True})))
            elif tries:
                self.missed[name, size, c] = self.why([x for x in tries if 2 <= x < self.total + 2])

    def why(self, tries):
        """Why there is nothing left of a file: the disk emptied it, or another one wrote on it."""
        blank = not any(self.table.used(c, 1) or self.disk.at(self.base + c * self.unit, 512).strip(b"\0") for c in tries)
        return "ud.empty" if blank else "ud.over"

    def lost(self, total, e):
        """The first letter of a short name, that is erased, from the sum its long name keeps."""
        for x in range(10, 0, -1):
            total = total - e[x] & 255
            total = (total << 1 | total >> 7) & 255
        return total

    def pick(self, tries, ext, size):
        if len(tries) < 2:
            return tries[0] if tries else 0
        free = [c for c in tries if not self.table.used(c, 1)]
        for c in free:
            if _head(self.disk.at(self.base + c * self.unit, 512), ext):
                return c
        return free[0] if free and ext not in SIGNS else 0

    orphan_mark = b".          \x10"

    def orphan(self, d, at):
        """Is that the start of a folder that nothing points to any more? Then its number."""
        if d[:12] == self.orphan_mark and d[32:44] == b"..         \x10":
            c = (at - self.base) // self.unit
            if (at - self.base) % self.unit == 0 and u16(d, 26) == c & 0xFFFF and (self.bits != 32 or u16(d, 20) == c >> 16):
                return c, u16(d, 58) | (u16(d, 52) << 16 if self.bits == 32 else 0)
        return None

    def orphans(self, lost, want):
        """The files of the folders that were found loose: what is left after a quick format."""
        found, seen, first = [], set(), [c for c, up in lost.items() if up not in lost]
        for c in first + [c for c in lost if lost[c] in lost]:
            todo = [("?", c, True)]
            while todo and len(found) < HELD:
                folder, c, _gone = todo.pop()
                if c not in seen and folder.count("/") < 60:
                    seen.add(c)
                    self.folder(self.ghost(c), folder, c, True, want, found, todo)
        return found


def _sum16(d):
    """What an exFAT folder uses to know that the entries of a file belong together."""
    x = 0
    for i, c in enumerate(d):
        if i not in (2, 3):
            x = ((x & 1) << 15) + (x >> 1) + c & 0xFFFF
    return x


class ExFat:
    name = "exFAT"

    def __init__(self, disk, boot):
        self.disk = disk
        if not 9 <= boot[108] <= 12 or boot[109] > 25 - boot[108] or boot[110] not in (1, 2):
            raise ValueError
        sector, self.unit = 1 << boot[108], 1 << boot[108] + boot[109]
        self.base = u32(boot, 88) * sector - 2 * self.unit
        self.total = min(u32(boot, 92), (disk.size - self.base) // self.unit - 2, u32(boot, 84) * sector // 4 - 2)
        self.root, self.others = u32(boot, 96), []
        if self.total < 1 or not 2 <= self.root < self.total + 2:
            raise ValueError
        self.table, self.bits = Table(disk, u32(boot, 80) * sector, 32, self.total), None
        for e in self.sets(self.read(self.root, 0, False), raw=True):
            if e[0] == 0x81 and not e[1] & 1:
                size = u64(e, 24)
                self.bits = Bits(Space(disk, self.runs(u32(e, 20), size, False)[0]), self.total)
                if self.bits.total < self.total:
                    self.bits = None
                break
        if not self.bits:
            raise ValueError

    def used(self, at, n):
        a, b = (at - self.base) // self.unit, (at + n - 1 - self.base) // self.unit + 1
        return self.bits.used(a - 2, b - a) * self.unit

    def holes(self):
        for a, n in self.bits.holes():
            yield self.base + (a + 2) * self.unit, n * self.unit

    def runs(self, c, size, straight):
        """(the pieces, is it known for sure): one after another, or following the table, that usually stays after deleting."""
        need, out, first = -(-size // self.unit), [], c
        if not 2 <= c < self.total + 2 or need > self.total:
            return [], False
        if not straight:
            seen = 0
            while seen < need and c:
                _add(out, self.base + c * self.unit, self.unit)
                c, seen = self.table.next(c), seen + 1
            if seen == need and not c:
                return _cut(out, size), True
            c = first
        need = min(need, self.total + 2 - c)
        return [[self.base + c * self.unit, min(size, need * self.unit)]], straight

    def read(self, c, size, straight):
        if size:
            runs = self.runs(c, min(size, 64 * MB), straight)[0]
        else:
            runs, seen = [], set()                              # the main folder: its size is not written anywhere
            while c and c not in seen and len(seen) * self.unit < 16 * MB:
                seen.add(c)
                _add(runs, self.base + c * self.unit, self.unit)
                c = self.table.next(c)
        s = Space(self.disk, runs)
        return s.at(0, s.size)

    def sets(self, d, raw=False):
        """Each file of a folder: its entries together, with the marks of being alive put back. `raw`: every entry, as it is."""
        at = 0
        while at + 32 <= len(d):
            e = d[at:at + 32]
            if raw:
                if not e[0]:
                    return
                yield e
            elif e[0] in (0x85, 5) and 2 <= e[1] <= 18:
                x = bytearray(d[at:at + 32 * (e[1] + 1)])
                for i in range(0, len(x), 32):
                    x[i] |= 0x80
                if len(x) == 32 * (e[1] + 1) and x[32] == 0xC0 and x[64] == 0xC1 and _sum16(x) == u16(x, 2):
                    yield e[0] == 5, bytes(x)
                    at += len(x)
                    continue
            at += 32

    def files(self, want, step):
        found, seen, todo = [], set(), [("", self.root, 0, False, False)]
        while todo and len(seen) < 200000 and len(found) < HELD * 2:
            folder, c, size, straight, gone = todo.pop()
            if c in seen or folder.count("/") > 60:
                continue
            seen.add(c)
            step(min(.9, len(seen) / (len(seen) + len(todo) + 5)))
            self.folder(self.read(c, size, straight), folder, gone, want, found, todo)
        return found

    def folder(self, d, folder, gone, want, found, todo):
        for dead, x in self.sets(d):
            n = x[35]
            name = b"".join(x[i + 2:i + 32] for i in range(64, len(x), 32) if x[i] == 0xC1)[:2 * n].decode("utf-16-le", "replace")
            c, size, straight = u32(x, 52), u64(x, 56), bool(x[33] & 2)
            if not name or not 2 <= c < self.total + 2 or not 0 < size <= self.total * self.unit:
                continue
            if u16(x, 4) & 16:
                todo.append((folder + "/" + name if folder else name, c, size, straight, gone or dead))
            elif dead or gone:
                runs, sure = self.runs(c, size, straight)
                good = u64(x, 40)
                if not want(name):
                    _other(self, runs, size, self.when(u32(x, 12), x[23]))
                    continue
                found.append(_file(name, folder, size, self.when(u32(x, 12), x[23]), runs, sure, **({"full": good} if good < size else {})))

    @staticmethod
    def when(t, zone):
        if zone & 0x80:                                         # it says in which part of the world it was written
            zone = (zone & 0x7F) - (128 if zone & 0x40 else 0)
            with contextlib.suppress(ValueError, OverflowError):
                return max(0, calendar.timegm(((t >> 25) + 1980, t >> 21 & 15 or 1, t >> 16 & 31 or 1, t >> 11 & 31, t >> 5 & 63, (t & 31) * 2)) - zone * 900)
            return 0
        return _dos_date(t >> 16, t & 0xFFFF)

    def orphan(self, d, at):
        if d[0] in (0x85, 5) and 2 <= d[1] <= 18 and d[32] & 0x7F == 0x40 and (at - self.base) % self.unit == 0 and next(self.sets(d), None):
            return (at - self.base) // self.unit, 0
        return None

    def orphans(self, lost, want):
        found, seen, left = [], set(), sorted(lost)
        inside = {}
        for c in left:                                          # first, who is inside whom
            d, todo = self.disk.at(self.base + c * self.unit, self.unit), []
            self.folder(d, "?", True, lambda _: False, [], todo)
            for t in todo:
                inside[t[1]] = c
        for c in [c for c in left if c not in inside] + left:
            todo = [("?", c, 0, False, True)]
            while todo and len(found) < HELD:
                folder, c, size, straight, _gone = todo.pop()
                if c not in seen and folder.count("/") < 60:
                    seen.add(c)
                    d = self.read(c, size or self.unit, straight)
                    self.folder(d, folder, True, want, found, todo)
        return found


# ------------------------------------------------------------------------------------------------------------------------- ext2, 3, 4
class Ext:
    def __init__(self, disk, sb, at=1024):
        self.disk = disk
        self.unit = 1024 << min(u32(sb, 24), 7)
        need, compat, self.ro = u32(sb, 96), u32(sb, 92), u32(sb, 100)
        self.first, self.per, self.each, self.ino = u32(sb, 20), u32(sb, 32), u32(sb, 40), u16(sb, 88) if u32(sb, 76) else 128
        wide = bool(need & 0x80)
        self.total = min(u32(sb, 4) | (u32(sb, 336) << 32 if wide else 0), disk.size // self.unit)
        self.name = "ext4" if need & 0x3C0 or self.ro & 0x478 else "ext3" if compat & 4 else "ext2"
        if self.unit > 65536 or not self.per or not self.each or self.ino not in (128, 256, 512, 1024, 2048, 4096) or need & 8 or self.first > 1 or self.total <= self.first:
            raise ValueError
        size = u16(sb, 254) if wide else 32
        groups = -(-(self.total - self.first) // self.per)
        if size not in (32, 64) or groups > 1 << 21 or self.per % 8:
            raise ValueError
        self.piece = self.unit << (u32(sb, 28) - u32(sb, 24) if self.ro & 0x200 else 0)     # with "bigalloc" the space is given in bigger pieces
        if self.piece < self.unit or self.piece > 64 * MB or self.per * self.unit % (self.piece * 8) or self.per * self.unit // self.piece > self.unit * 8:
            raise ValueError
        each, meta = self.unit // size, u32(sb, 260) if need & 0x10 else 1 << 40
        self.tables, self.maps, self.empty = array("q"), array("q"), set()
        self.others = []
        self.newest = {}                                        # block → where the notebook has a copy that is newer than the disk
        self.size, self.sb = size, sb
        self.seed = None
        self.inodes = min(u32(sb, 0), groups * self.each)
        for g in range(0, groups, each):
            block = at // self.unit + 1 + g // each if g // each < meta else self.first + g * self.per + (1 if self.backup(g) else 0)
            d = disk.at(block * self.unit, self.unit)
            for i in range(min(each, groups - g)):
                x = d[i * size:(i + 1) * size]
                self.maps.append(u32(x, 0) | (u32(x, 32) << 32 if size == 64 else 0))
                self.tables.append(u32(x, 8) | (u32(x, 40) << 32 if size == 64 else 0))
                if u16(x, 18) & 2 and self.ro & 0x410 and at == 1024:
                    self.empty.add(g + i)
        self.order = sorted((t, g) for g, t in enumerate(self.tables))
        self.starts = [t for t, g in self.order]
        self.bits = self.map()
        self.log = None
        if compat & 4:
            if u32(sb, 224):
                self.log = self.journal(u32(sb, 224), sb)
        self.names, self.dirs, self.seen_up = {}, {}, {}

    def backup(self, g):
        if not self.ro & 1 or g < 2:
            return True
        return any(g == p ** k for p in (3, 5, 7) for k in range(1, 14))

    def map(self):
        """The map of what is in use, taking from the notebook what is not on the disk yet."""
        many, runs = self.per * self.unit // self.piece // 8, []
        for g, b in enumerate(self.maps):
            new = self.newest.get(b)
            _add(runs, -1 if g in self.empty and new is None else new if new is not None else b * self.unit, many)
        return Bits(Space(self.disk, runs), (self.total - self.first) * self.unit // self.piece)

    def used(self, at, n):
        at -= self.first * self.unit
        a, b = at // self.piece, (at + n - 1) // self.piece + 1
        return self.bits.used(a, b - a) * self.piece

    def holes(self):
        for a, n in self.bits.holes():
            yield self.first * self.unit + a * self.piece, n * self.piece

    def block(self, n):
        """A block as it is now, also when it is only in the notebook yet."""
        at = self.newest.get(n)
        return self.disk.at(n * self.unit if at is None else at, self.unit)

    def inode(self, n):
        g, i = divmod(n - 1, self.each)
        if n < 1 or n > self.inodes or g >= len(self.tables):
            return b""
        at = i * self.ino
        return self.block(self.tables[g] + at // self.unit)[at % self.unit:at % self.unit + self.ino]

    def orphan(self, _d, _at):
        return None

    def orphans(self, _lost, _want):
        return []

    # -------------------------------------------------------------------------- where the pieces of a file are
    def runs(self, x, old=None):
        """The pieces of the file of an inode. `old`: block → older copies of it, for what was already emptied."""
        size = u32(x, 4) | (u32(x, 108) << 32)
        flags, out = u32(x, 32), []
        if flags & 0x10000000:                                  # so small that it lives in the inode
            return None
        if flags & 0x80000:
            spent = [0]
            if not self.tree(x[40:100], 0, out, old, 0, spent):
                return None
            out.sort()
            runs, at = [], 0
            for logical, n, where in out:
                if logical < at:
                    return None
                _add(runs, -1, (logical - at) * self.unit)
                _add(runs, where * self.unit if where else -1, n * self.unit)
                at = logical + n
            _add(runs, -1, size - at * self.unit)
            return _cut(runs, size)
        need, runs, per = -(-size // self.unit), [], self.unit // 4
        todo = [(u32(x, 40 + 4 * i), max(0, i - 11)) for i in range(15)]
        todo.reverse()
        while todo and need > 0:
            b, level = todo.pop()
            if b >= self.total or b and b < self.first:
                return None
            if not level or not b:
                n = min(need, per ** level)
                _add(runs, b * self.unit if b else -1, n * self.unit)
                need -= n
                continue
            d = self.disk.at(b * self.unit, self.unit)
            if old and not any(d):
                for at in old(b):
                    d = self.disk.at(at, self.unit)
                    if any(d):
                        break
            todo += [(v, level - 1) for v in reversed(array("I", d))]
            if len(todo) > 1 << 22:
                return None
        return _cut(runs, size)

    def tree(self, d, block, out, old, level, spent):
        """The pieces under a node of the tree of ext4: (first block of the file, how many, where)."""
        many, depth = u16(d, 2), u16(d, 6)
        if u16(d) != 0xF30A or many > (len(d) - 12) // 12 or depth > 5 or level > 5 or level and not many:
            return False
        for i in range(12, 12 + many * 12, 12):
            e = d[i:i + 12]
            if depth:
                b = u32(e, 4) | u16(e, 8) << 32
                spent[0] += 1
                if not self.first <= b < self.total or spent[0] > 20000:
                    return False
                for at in [b * self.unit, *(old(b) if old else ())]:
                    x = self.disk.at(at, self.unit)
                    if u16(x) == 0xF30A and u16(x, 6) == depth - 1 and u16(x, 2) and u32(x, 12) == u32(e):
                        size = len(out)
                        if self.tree(x, b, out, old, level + 1, spent):
                            break
                        del out[size:]
                else:
                    return False
            else:
                n, where = u16(e, 4), u32(e, 8) | u16(e, 6) << 32
                if n > 32768:                                   # a place that was kept but never written: it reads as zeros
                    n, where = n - 32768, 0
                    out.append((u32(e), n, 0))
                    continue
                if not n or not self.first <= where or where + n > self.total or len(out) > 1 << 20:
                    return False
                out.append((u32(e), n, where))
        return True

    # ---------------------------------------------------------------------------------------- its notebook (jbd2)
    def journal(self, n, sb):
        """Every block that is written in the notebook: [(number of its note, block of the disk, where the copy is)], in the order of the notes."""
        x = self.inode(n)
        runs = self.runs(x) if x else None
        if not runs and sb[253] == 1:                           # its data are twice
            x = bytearray(128)
            x[40:100], x[4:8], x[108:112] = sb[268:328], sb[332:336], sb[328:332]
            x[32:36] = struct.pack("<I", 0x80000 if u16(sb, 268) == 0xF30A else 0)
            runs = self.runs(bytes(x))
        if not runs:
            return None
        s = Space(self.disk, runs)
        h = s.at(0, 1024)
        size, many, first, need = b32(h, 12), b32(h, 16), b32(h, 20), b32(h, 40) if b32(h, 4) == 4 else 0
        if b32(h) != 0xC03B3998 or b32(h, 4) not in (3, 4) or size != self.unit or not 1 <= first < many:
            return None
        many = min(many, s.size // size)
        if need & 0x20:                                         # its last blocks are for something else
            many -= b32(h, 84) or 256
        wide, three = need & 2, need & 16
        step = 16 if three else 8 + (2 if need & 8 else 0) + (4 if wide else 0)
        where = lambda j: s.runs(j * size, size)[0][0]
        out, j = [], first
        while j < many:
            h = s.at(j * size, 12)
            if b32(h) != 0xC03B3998 or b32(h, 4) != 1:
                j += 1
                continue
            turn, d, at, last, note, full = b32(h, 8), s.at(j * size, size), 12, False, [], True
            end = size - (4 if need & 24 else 0)
            j += 1
            k = j
            while not last and at + step <= end:
                b, flags = b32(d, at), b32(d, at + 4) if three else b16(d, at + 6)
                b |= b32(d, at + 8) << 32 if wide else 0
                at += step + (0 if flags & 2 else 16)
                last = bool(flags & 8)
                if k >= many:
                    k, full = first, False
                c = s.at(k * size, 12)
                if b32(c) == 0xC03B3998 and 1 <= b32(c, 4) <= 5 and not flags & 1:
                    break                                       # newer notes were written over the rest
                if b < self.total and not flags & 4:
                    note.append((turn, b, where(k), full))
                k += 1
            if not full:                                        # it goes on at the beginning: is that still of this note?
                c = s.at(k * size, 12)
                if b32(c) != 0xC03B3998 or b32(c, 8) != turn:
                    note = [t for t in note if t[3]]
            out += [t[:3] for t in note]
            if full:
                j = k
            if len(out) > 1 << 19:
                break
        out.sort(key=lambda t: t[0])
        h = s.at(0, 1024)
        if b32(h, 28):                                          # what is written since then may not be in its place yet
            for turn, b, at in out:
                if turn - b32(h, 24) & 0xFFFFFFFF < 1 << 31:
                    self.newest[b] = at
        return out

    # -------------------------------------------------------------------------------------------------- the search
    def place(self, b):
        """If that block is of the table of inodes, the number of its first one."""
        i = bisect.bisect_right(self.starts, b) - 1
        if i < 0:
            return 0
        t, g = self.order[i]
        n = (b - t) * (self.unit // self.ino)
        return g * self.each + n + 1 if n < self.each else 0

    def files(self, want, step):
        if not self.log:
            return []
        if self.newest:
            self.bits = self.map()
        tables, others, copies = [], [], {}
        for turn, b, at in self.log:
            n = self.place(b)
            (tables if n else others).append((at, turn, n or b))
            if not n:
                copies.setdefault(b, []).append(at)
        per, now = self.unit // self.ino, {}
        for n in sorted({t[2] for t in tables}):                # how each one is today
            g, i = divmod(n - 1, self.each)
            d = self.block(self.tables[g] + i * self.ino // self.unit)
            now[n] = array("Q", [(1 << 32) + u32(d, a + 100) if u16(d, a) and u16(d, a + 26) and not u32(d, a + 20) else 0 for a in range(0, per * self.ino, self.ino)])
        gone, folders = {}, {}
        for k, (at, turn, n) in enumerate(sorted(tables)):
            step(.5 * k / len(tables))
            d, live = self.disk.at(at, self.unit), now[n]
            for i in range(per):
                x = d[i * self.ino:i * self.ino + 128]
                mode = u16(x) & 0xF000
                if mode not in (0x8000, 0x4000) or not u16(x, 26) or u32(x, 20) or not any(x[40:100]):
                    continue
                me, dead = (n + i, u32(x, 100)), live[i] != (1 << 32) + u32(x, 100)
                if n + i < 11 and n + i != 2:
                    continue
                book = folders if mode == 0x4000 else gone if dead and u32(x, 4) | u32(x, 108) else None
                if book is not None and (me not in book or book[me][0] <= turn) and len(book) < HELD * 2:
                    book[me] = (turn, x)
        old = lambda b: reversed(copies.get(b, ()))
        self.read_names(others, {n for n, _ in gone}, folders, step)
        found = []
        for (n, _gen), (turn, x) in gone.items():
            flags, size = u32(x, 32), u32(x, 4) | u32(x, 108) << 32
            if flags & 0x800 or size > self.total * self.unit * 64:          # ciphered, or a lie
                continue
            runs = self.runs(x, old)
            if not runs:
                continue
            name, up = self.called(n, turn)
            if not want(name or "?"):
                _other(self, runs, size, u32(x, 16))
                continue
            found.append(_file(name, self.path(up) if up else "?", size, u32(x, 16), runs, True, **({} if name else {"noname": n})))
        return found

    def entries(self, d, slack=True):
        """(inode, name, type, does it exist still) of each entry of the block of a folder, also what was erased between them. None if it is not one."""
        at, out = 0, []
        while at + 8 <= len(d):
            n, size, many, kind = u32(d, at), u16(d, at + 4), d[at + 6], d[at + 7]
            if size == 0 and self.unit == 65536 or size == 65535:
                size = 65536
            if size < 8 or size & 3 or at + size > len(d) or n and (not many or 8 + many > size or n > self.inodes) or kind > 7 and kind != 0xDE:
                return None
            if n and many:
                out.append((n, d[at + 8:at + 8 + many], kind, True))
            p = at + (8 + many + 3 & ~3 if n else 0 if kind != 0xDE else size)
            while slack and p + 12 <= at + size:
                n, many, kind = u32(d, p), d[p + 6], d[p + 7]
                name = d[p + 8:p + 8 + many]
                if 0 < n <= self.inodes and 1 <= kind <= 2 and many and 8 + many <= at + size - p and u16(d, p + 4) >= 8 + many and b"\0" not in name and b"/" not in name:
                    out.append((n, name, kind, False))
                    p += 8 + many + 3 & ~3
                else:
                    p += 4
            at += size
        return out

    def read_names(self, others, gone, folders, step):
        """How they were called, from the copies of the folders."""
        spots = []
        for (n, _gen), (_turn, x) in folders.items():
            runs = self.runs(x) if len(spots) < 1 << 18 else None
            spots += [(at, many, n) for at, many in runs or () if at >= 0]
        spots.sort()
        starts = [t[0] for t in spots]
        for k, (at, turn, b) in enumerate(sorted(others)):
            step(.5 + .4 * k / len(others))
            d = self.disk.at(at, self.unit)
            rows = self.entries(d)
            if not rows:
                continue
            i, up = bisect.bisect_right(starts, b * self.unit) - 1, 0
            if rows[0][1] == b"." and len(rows) > 1 and rows[1][1] == b"..":
                up = rows[0][0]
                self.dirs.setdefault(up, rows[1][0])
                rows = rows[2:]
            elif i >= 0 and spots[i][0] <= b * self.unit < spots[i][0] + spots[i][1]:
                up = spots[i][2]
            for n, name, kind, _alive in rows:
                if (n in gone or kind == 2) and len(self.names) < HELD * 4:
                    book = self.names.setdefault(n, [])
                    if len(book) < 16 and (turn, name, up) not in book:
                        book.append((turn, name, up))

    def called(self, n, turn):
        """The name that inode had when that note was written, and its folder."""
        best = min(self.names.get(n, ()), key=lambda t: (abs(t[0] - turn), not t[2]), default=None)
        return (best[1].decode("utf-8", "replace"), best[2]) if best else ("", 0)

    def path(self, n):
        """Where that folder was, going up from one to the next."""
        out, seen = [], set()
        while n != 2 and n not in seen and len(seen) < 64:
            seen.add(n)
            up, name = self.dirs.get(n), ""
            if n in self.names:
                name, more = self.called(n, max(t[0] for t in self.names[n]))
                up = up or more
            if not up or not name:
                live = self.parent(n)
                if live:
                    up, name = live[0], name or live[1]
            out.append(name or "?")
            if not up:
                break
            n = up
        return "/".join(reversed(out))

    def parent(self, n):
        """(the folder above, its name) of a folder that still exists."""
        if n in self.seen_up:
            return self.seen_up[n]
        got = None
        x = self.inode(n)
        if x and u16(x) & 0xF000 == 0x4000 and u16(x, 26):
            runs = self.runs(x)
            rows = self.entries(self.latest(runs[0][0])) if runs and runs[0][0] >= 0 else None
            if rows and len(rows) > 1 and rows[1][1] == b"..":
                up, name = rows[1][0], ""
                y = self.inode(up)
                for at, many in (self.runs(y) or ()) if y and u16(y) & 0xF000 == 0x4000 else ():
                    for a in range(at, at + min(many, 4 * MB), self.unit) if at >= 0 and not name else ():
                        for m, called, _kind, alive in self.entries(self.latest(a), False) or ():
                            if m == n and alive and called not in (b".", b".."):
                                name = called.decode("utf-8", "replace")
                                break
                got = up, name
        self.seen_up[n] = got
        return got

    def latest(self, at):
        return self.block(at // self.unit)


# ---------------------------------------------------------------------------------------------------------------------- by their shape
class Flow(Space):
    """The free space, read in big pieces that are remembered a little: each part of the disk is read once."""

    def __init__(self, disk, runs):
        super().__init__(disk, runs)
        self.kept = OrderedDict()

    def piece(self, i):
        d = self.kept.get(i)
        if d is None:
            d = self.kept[i] = super().at(i * MB, MB)
            if len(self.kept) > 4:
                self.kept.popitem(False)
        return d

    def at(self, pos, n):
        n = min(n, self.size - pos)
        if n <= 0 or pos < 0:
            return b""
        a, b = pos // MB, (pos + n - 1) // MB
        if a == b:
            return self.piece(a)[pos - a * MB:pos - a * MB + n]
        return b"".join(self.piece(i)[max(0, pos - i * MB):pos + n - i * MB] for i in range(a, b + 1))


class Hit:
    """Something with a known shape: how long it is, if it looks whole, its type, and what it says of itself."""

    def __init__(self, size, whole, ext, when=0, title=""):
        self.size, self.whole, self.ext, self.when, self.title = size, whole, ext, when, title


def _said_date(d):
    """The date a photo has written inside."""
    m = re.search(rb"((?:19|20)\d\d):([01]\d):([0-3]\d) ([0-2]\d):([0-5]\d):([0-5]\d)", d)
    if m:
        with contextlib.suppress(ValueError, OverflowError):
            return max(0, int(time.mktime((*map(int, m.groups()), 0, 0, -1))))
    return 0


MARK, TURNS = re.compile(rb"\xff+[^\x00\xff\xd0-\xd7]"), re.compile(rb"\xff[\xd0-\xd7]")
VOID = bytes(PAGE)


def _quiet(s, p):
    """Does the rest of that sector have only zeros? That is how a file that ends there leaves it."""
    n = -p % 512
    return n > 7 and not any(s.at(p, n))


def _s_jpg(s, at):
    p, tables, frame, turns, scans, date = at + 2, False, None, 0, 0, _said_date(s.at(at, PAGE))
    most = 64 * MB
    broken = lambda p: Hit(p - at, "no", "jpg", date) if scans and p - at > 32768 else None
    while p - at < most:
        h = s.at(p, 4)
        if len(h) < 2 or h[0] != 255:
            return broken(p)
        m = h[1]
        if m == 255:
            p += 1
        elif m == 0xD9:
            return Hit(p + 2 - at, "yes", "jpg", date) if scans else None
        elif m == 1 or 0xD0 <= m <= 0xD7:
            p += 2
        else:
            n = b16(h, 2)
            if m < 0xC0 or n < 2 or scans and frame and frame[0] < 0xC2 and frame[1] == scans:
                return broken(p)                                # after the only scan of a normal photo there is nothing else
            d = s.at(p + 4, min(n - 2, 64))
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                if frame or len(d) < 6 or not b16(d, 1) or not b16(d, 3) or not 1 <= d[5] <= 4:
                    return broken(p)
                frame, most = (m, d[5]), min(most, b16(d, 1) * b16(d, 3) * 6 + 4 * MB)
            elif m == 0xDB:
                tables = True
            elif m == 0xDD:
                turns = b16(d)
            elif m == 0xDA:
                if not frame or not tables or not d or not 1 <= d[0] <= 4:
                    return broken(p)
                scans += d[0] if frame[0] < 0xC2 else 1
            p += 2 + n
            if m != 0xDA:
                continue
            want = 0
            while True:
                d = s.at(p, MB - p % MB + 1)
                x = MARK.search(d)
                body = d[:x.start()] if x else d
                hole = body.find(VOID)
                if len(d) < 2 or hole >= 0:
                    return broken(p + max(0, hole))
                if turns:                                       # its marks go 0, 1, 2… 7, 0: another photo in the middle breaks the count
                    got = b"".join(TURNS.findall(body))[1::2]
                    if got != (bytes(range(0xD0, 0xD8)) * (len(got) // 8 + 2))[want:want + len(got)]:
                        return broken(p)
                    want = (want + len(got)) % 8
                p += x.end() - 2 if x else len(d) - 1
                if x:
                    break
                if p - at > most:
                    return broken(p)
    return broken(at + most)


def _s_png(s, at):
    if s.at(at, 8) != b"\x89PNG\r\n\x1a\n" or s.at(at + 12, 4) != b"IHDR":
        return None
    p, body = at + 8, 0
    while p - at < 512 * MB:
        h = s.at(p, 8)
        n = b32(h)
        if len(h) < 8 or n > 256 * MB or not h[4:].isalpha():
            break
        crc = zlib.crc32(h[4:])
        for a in range(p + 8, p + 8 + n, MB):
            crc = zlib.crc32(s.at(a, min(MB, p + 8 + n - a)), crc)
        if crc != b32(s.at(p + 8 + n, 4)):
            break
        body += h[4:] == b"IDAT"
        p += 12 + n
        if h[4:] == b"IEND":
            return Hit(p - at, "yes", "png") if body else None
    return Hit(p - at, "no", "png") if body and p - at > 32768 else None


def _s_gif(s, at):
    h = s.at(at, 13)
    if h[:6] not in (b"GIF87a", b"GIF89a") or len(h) < 13 or not u16(h, 6) or not u16(h, 8):
        return None
    p, pictures = at + 13 + (3 << (h[10] & 7) + 1 if h[10] & 128 else 0), 0
    while p - at < 256 * MB:
        k = s.at(p, 10)
        if k[:1] == b";":
            return Hit(p + 1 - at, "yes", "gif") if pictures else None
        if k[:1] == b"!" and len(k) > 1:
            p += 2
        elif k[:1] == b"," and len(k) == 10:
            p += 11 + (3 << (k[9] & 7) + 1 if k[9] & 128 else 0)
            pictures += 1
        else:
            break
        while True:
            n = s.at(p, 1)
            p += 1 + (n[0] if n else 0)
            if not n or not n[0]:
                break
    return Hit(p - at, "no", "gif") if pictures and p - at > 32768 else None


def _s_pdf(s, at):
    head = s.at(at, 1024)
    if not re.match(rb"%PDF-\d\.\d", head):
        return None
    m = re.search(rb"/Linearized.{0,200}?/L\s+(\d+)", head, re.S)
    if m and 1024 < int(m[1]) < 4096 * MB and b"%%EOF" in s.at(at + int(m[1]) - 32, 32):
        return Hit(int(m[1]), "yes", "pdf")
    p, last = at + 8, 0
    while p - at < 512 * MB:
        d = s.at(p, MB)
        m = re.search(rb"%%EOF[ \t]*(?:\r\n|\r|\n)?|%PDF-\d\.\d", d)
        hole = d.find(VOID, 0, m.start() if m else len(d))
        if not d or hole >= 0 or m and m[0][:4] == b"%PDF" and (p + m.start() - at) % 512 == 0:
            break
        if not m or m.end() == len(d) and len(d) == MB:
            if len(d) < MB:
                break
            p += m.start() if m and m.start() else MB - 16
            continue
        p += m.end()
        if m[0][:4] == b"%PDF":
            continue
        last, after = p, s.at(p, 32).lstrip()
        if re.match(rb"\d+ \d+ obj|xref|startxref|%[^%]", after):          # it was saved more than once: it goes on
            continue
        tail = s.at(max(at, p - 1100), p - max(at, p - 1100))
        x = re.findall(rb"startxref\s+(\d+)\s+%%EOF", tail)
        there = s.at(at + int(x[-1]), 24) if x and int(x[-1]) < p - at else b""
        return Hit(p - at, "yes" if re.match(rb"\s*(xref|\d+\s+\d+\s+obj)", there) else "no", "pdf")
    return Hit(last - at, "no", "pdf") if last else None


def _s_zip(s, at):
    p, names, day, n = at, [], 0, 0
    while n < 300000:
        h = s.at(p, 30)
        if h[:4] == b"PK\1\2" and n:
            break
        if h[:4] != b"PK\3\4" or len(h) < 30:
            if n and s.at(p + 8 + u64(h) - 16, 16) == b"APK Sig Block 42" and u64(h) < 256 * MB:
                p += 8 + u64(h)
                continue
            return Hit(p - at, "no", _zip_kind(names), day) if n and p - at > 4096 else None
        size, name, more = u32(h, 18), u16(h, 26), u16(h, 28)
        if u16(h, 4) & 0xFF > 63 or not name or name > 4096:
            return None
        if len(names) < 64:
            names.append(s.at(p + 30, name).decode("utf-8", "replace"))
            if u16(h, 8) == 0 and names[-1] == "mimetype":
                names.append(s.at(p + 30 + name + more, min(size, 100)).decode("latin-1"))
        if u16(h, 12) >> 9 < 60 and u16(h, 12) > 33 + (1 << 9):
            day = max(day, _dos_date(u16(h, 12), u16(h, 10)))
        start, n = p + 30 + name + more, n + 1
        if size == 0xFFFFFFFF:
            x = s.at(p + 30 + name, more)
            size = u64(x, 12) if u16(x) == 1 and len(x) >= 20 else size
        if not u16(h, 6) & 8 or size:
            p = start + size
            if u16(h, 6) & 8:
                x = s.at(p, 24)
                p += (4 if x[:4] == b"PK\7\x08" else 0) + (12 if x[(16 if x[:4] == b"PK\7\x08" else 12):][:2] == b"PK" else 20)
            if p > s.size:
                return None
            continue
        for a, m in s.scan(re.compile(rb"PK(?:\x07\x08|\x03\x04|\x01\x02)"), start, start + 256 * MB):       # its size was written after it
            if m[0][2] == 7:
                x = s.at(a, 24)
                if u32(x, 8) == a - start & 0xFFFFFFFF:
                    p = a + (16 if x[16:18] == b"PK" else 24)
                    break
            elif u32(s.at(a - 8, 4)) == a - 12 - start & 0xFFFFFFFF:
                p = a
                break
        else:
            return Hit(start - at, "no", _zip_kind(names), day) if n > 1 and start - at > 4096 else None
    first, many = p, 0
    while many <= n:
        h = s.at(p, 46)
        if h[:4] != b"PK\1\2":
            break
        p, many = p + 46 + u16(h, 28) + u16(h, 30) + u16(h, 32), many + 1
    h = s.at(p, 56)
    if h[:4] == b"PK\6\6":
        p += 12 + u64(h, 4) + 20
        h = s.at(p, 22)
    kind = _zip_kind(names)
    if h[:4] != b"PK\5\6":
        return Hit(p - at, "no", kind, day)
    good = many == n and u32(h, 16) in (first - at, 0xFFFFFFFF)
    return Hit(p + 22 + u16(h, 20) - at, "yes" if good else "maybe", kind, day)


def _zip_kind(names):
    if "mimetype" in names[:1]:
        kind = names[1] if len(names) > 1 else ""
        return "epub" if "epub" in kind else "ods" if "spreadsheet" in kind else "odp" if "presentation" in kind else "odg" if "graphics" in kind else "odt"
    for start, kind in (("word/", "docx"), ("xl/", "xlsx"), ("ppt/", "pptx"), ("AndroidManifest.xml", "apk"), ("META-INF/MANIFEST", "jar"), ("Index/", "pages")):
        if any(n.startswith(start) for n in names):
            return kind
    return "zip"


BOXES = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"uuid", b"pnot", b"moof", b"mfra", b"sidx", b"styp", b"udta", b"meta", b"beam", b"PICT", b"junk", b"emsg", b"prft", b"ssix", b"dat ", b"GPS ", b"iods", b"pdin", b"sefd", b"mpvd"}


def _s_mp4(s, at):
    p, seen, ext, date, h = at, [], "mp4", 0, s.at(at, 32)
    if h[4:8] == b"ftyp":
        brand = h[8:12]
        ext = {b"qt  ": "mov", b"M4A ": "m4a", b"M4B ": "m4b", b"M4V ": "m4v", b"avif": "avif", b"avis": "avif", b"crx ": "cr3"}.get(brand) or ("3gp" if brand[:2] == b"3g" else "heic" if brand in (b"heic", b"heix", b"mif1", b"msf1", b"hevc", b"heim", b"heis") else "mp4")
    elif h[4:8] in (b"moov", b"mdat", b"wide"):
        ext = "mov"
    else:
        return None
    while True:
        h = s.at(p, 16)
        n, k, head = b32(h), h[4:8], 8
        if n == 1:
            n, head = b64(h, 8), 16
        if k not in BOXES or n < head or k == b"ftyp" and p > at or k == b"moov" and b"moov" in seen:
            break
        if p + n > s.size:
            return Hit(s.size - at, "no", ext, date) if b"moov" in seen and s.size - p > 32768 else None
        if k == b"moov":
            d = s.at(p + 8, 200)
            i = d.find(b"mvhd")
            if i >= 0:
                t = (b64(d, i + 8) if d[i + 4:i + 5] == b"\1" else b32(d, i + 8)) - 2082844800
                date = t if 0 < t < 1 << 31 else 0
        seen.append(k)
        p += n
    body, head = b"mdat" in seen or b"moof" in seen, b"moov" in seen or b"moof" in seen or b"meta" in seen
    if not body and not head or len(seen) < 2 or not body and ext != "heic":
        return None
    if not head:
        return Hit(p - at, "no", ext, date) if p - at > 65536 else None
    return Hit(p - at, "yes" if body and (seen[-1] != b"mdat" or _quiet(s, p)) else "maybe" if body else "no", ext, date)


def _ends(s, at, p, last):
    """A thing without a mark at its end: if it stops inside a piece of the disk that is its own end; just in the joint, maybe a piece is missing."""
    unit = max(512, getattr(s, "unit", 512))
    return "maybe" if last // unit != (p - 1) // unit else "yes"


def _s_mp3(s, at):
    from mend import _mp3, _tag, mp3_chain
    n = _tag(s.at(at, 10))
    p = at + n
    while n and p < at + n + 8192 and s.at(p, 1) == b"\0":       # some leave a gap after the label
        p += 1
    f = _mp3(s.at(p, 4))
    if not f or not mp3_chain(s, p, 4 if n else 12, f[2]):
        return None
    like, start, last, many, d = f[2], p, p, 0, s.at(p + f[3], 12)
    while True:
        f = _mp3(s.at(p, 4))
        if not f or f[2] != like or p + f[0] > s.size:
            break
        last, p, many = p, p + f[0], many + 1
    whole = _ends(s, at, p, last)
    if d[:4] in (b"Xing", b"Info") and d[7] & 1:                # it says how many it has
        whole = "yes" if many >= b32(d, 8) else "no"
    x = s.at(p, 32)
    if x[:8] == b"APETAGEX":
        p += u32(x, 12) + (32 if u32(x, 20) >> 31 else 0)
        x = s.at(p, 3)
    if x[:3] == b"TAG":
        p, whole = p + 128, whole if whole == "no" else "yes"
    return Hit(p - at, whole, "mp3", 0, _song(s.at(at, min(n, MB)))) if many >= 30 and p - start > 16384 else None


def _song(d):
    """Who sings and how it is called, from its label."""
    if d[:3] != b"ID3" or d[3] not in (3, 4):
        return ""
    at, got = 10, {}
    while at + 11 < len(d) and len(got) < 2:
        n = b32(d, at + 4) if d[3] == 3 else d[at + 4] << 21 | d[at + 5] << 14 | d[at + 6] << 7 | d[at + 7]
        if not d[at] or n <= 0:
            break
        if d[at:at + 4] in (b"TIT2", b"TPE1") and n < 1000 and d[at + 10] < 4:
            got[d[at:at + 4]] = d[at + 11:at + 10 + n].decode(("latin-1", "utf-16", "utf-16-be", "utf-8")[d[at + 10]], "replace").split("\0")[0].strip()
        at += 10 + n
    return " - ".join(x for x in (got.get(b"TPE1"), got.get(b"TIT2")) if x)


def _s_riff(s, at):
    h = s.at(at, 12)
    ext = {b"WAVE": "wav", b"AVI ": "avi", b"WEBP": "webp"}.get(h[8:12])
    end = at + 8 + u32(h, 4)
    if not ext or u32(h, 4) < 32 or end > s.size:
        return None
    p, many, last = at + 12, 0, b""
    while p + 8 <= end and many < 100000:
        x = s.at(p, 8)
        if not re.match(rb"[\w ]{4}", x):
            break
        p, many, last = p + 8 + u32(x, 4) + (u32(x, 4) & 1), many + 1, x[:4]
    good = "yes" if end <= p <= end + 1 and (last not in (b"data", b"movi") and many > 1 or _quiet(s, p)) else "maybe" if end <= p <= end + 1 else "no"
    while ext == "avi" and s.at(end + (end - at & 1), 4) == b"RIFF" and s.at(end + (end - at & 1) + 8, 4) == b"AVIX":       # the long ones go in several parts
        p = end + (end - at & 1)
        if p + 8 + u32(s.at(p, 8), 4) > s.size:
            good = "no"
            break
        end = p + 8 + u32(s.at(p, 8), 4)
    return Hit(end - at, good, ext)


def _size(d, p):
    """A number of Matroska: (value, bytes). -1 when it says that it does not know it."""
    if p >= len(d) or not d[p]:
        return None, 0
    n = 9 - d[p].bit_length()
    x = int.from_bytes(d[p:p + n], "big") & (1 << 7 * n) - 1
    return (None, 0) if p + n > len(d) else (-1 if x == (1 << 7 * n) - 1 else x, n)


def _s_mkv(s, at):
    h = s.at(at, 128)
    n, k = _size(h, 4)
    if n is None or not 0 < n < 100 or h[4 + k + n:8 + k + n] != b"\x18\x53\x80\x67":
        return None
    ext, p = "webm" if b"webm" in h[:4 + k + n] else "mkv", at + 8 + k + n
    n, k = _size(h, p - at)
    if n is None:
        return None
    p += k
    end, films, last = p + n if n >= 0 else 0, 0, 0
    if end > s.size:
        return None
    while not end or p < end:
        h = s.at(p, 12)
        k = {b"\x1f\x43\xb6\x75": 1, b"\x1c\x53\xbb\x6b": 2, b"\x11\x4d\x9b\x74": 2, b"\x15\x49\xa9\x66": 2, b"\x16\x54\xae\x6b": 2, b"\x12\x54\xc3\x67": 2, b"\x10\x43\xa7\x70": 2, b"\x19\x41\xa4\x69": 2}.get(h[:4], 0)
        n, m = _size(h, 4 if k else 1)
        if n == -1 and k == 1:                                  # recorded live: it did not know how long it would be, so its pieces are looked at one by one
            n = 0
        if not k and h[:1] not in (b"\xec", b"\xbf", b"\xe7", b"\xa3", b"\xa0", b"\xab", b"\xa7") or n is None or n < 0 or p + n > s.size:
            break
        films, last = films + (k == 1), k
        p += (4 if k else 1) + m + n
    if not films:
        return None
    return Hit(p - at, ("yes" if last != 1 or _quiet(s, p) else "maybe") if end and p == end else "no" if end else "yes" if _quiet(s, p) else "maybe", ext)


def _s_sqlite(s, at):
    h = s.at(at, 108)
    page = b16(h, 16) if len(h) == 108 else 0
    page = 65536 if page == 1 else page
    if h[:16] != b"SQLite format 3\0" or page < 512 or page & page - 1 or h[100] not in (2, 5, 10, 13):
        return None
    many = b32(h, 28)
    if not many or h[24:28] != h[92:96] or at + many * page > s.size or not s.at(at + (many - 1) * page, 1):
        return None
    return Hit(many * page, "maybe", "sqlite")


def _s_ole(s, at):
    """The old Word, Excel and PowerPoint, and the messages of Outlook."""
    h = s.at(at, 512)
    if h[:8] != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or h[28:30] != b"\xfe\xff" or u16(h, 30) not in (9, 12):
        return None
    unit = 1 << u16(h, 30)
    sector = lambda i: s.at(at + (i + 1) * unit, unit)
    many, lists, x = u32(h, 44), [i for i in array("I", h[76:512]) if i < 0xFFFFFFFA], u32(h, 68)
    while len(lists) < many <= 65536 and x < 0xFFFFFFFA:
        d = array("I", sector(x))
        if len(d) < unit // 4:
            return None
        lists, x = lists + [i for i in d[:-1] if i < 0xFFFFFFFA], d[-1]
    if not lists or many > len(lists):
        return None
    last = 0
    for i in range(many - 1, -1, -1):
        d = sector(lists[i])
        used = len(d.rstrip(b"\xff")) + 3 & ~3
        if len(d) < unit:
            return None
        if used:
            last = i * (unit // 4) + used // 4
            break
    names = s.at(at + (u32(h, 48) + 1) * unit, 4096)
    kind = next((k for n, k in (("WordDocument", "doc"), ("Workbook", "xls"), ("Book", "xls"), ("PowerPoint Document", "ppt"), ("__properties_version1.0", "msg"), ("__nameid_version1.0", "msg")) if n.encode("utf-16-le") in names), "")
    if not last or not names.startswith("Root Entry".encode("utf-16-le")) and not names.startswith(b"R\0"):
        return None
    return Hit((last + 1) * unit, "yes" if kind else "maybe", kind or "ole") if at + (last + 1) * unit <= s.size else None


def _s_7z(s, at):
    h = s.at(at, 32)
    if h[:6] != b"7z\xbc\xaf\x27\x1c" or zlib.crc32(h[12:32]) != u32(h, 8) or u64(h, 20) > 64 * MB:
        return None
    end = at + 32 + u64(h, 12) + u64(h, 20)
    return Hit(end - at, "yes" if zlib.crc32(s.at(end - u64(h, 20), u64(h, 20))) == u32(h, 28) else "no", "7z") if end <= s.size else None


def _s_ogg(s, at):
    p, h, done, many = at, s.at(at, 64), False, 0
    ext = "opus" if b"OpusHead" in h else "ogv" if b"\x80theora" in h else "ogg"
    if h[5:6] != b"\2":
        return None
    while True:
        h = s.at(p, 282)
        if h[:5] != b"OggS\0" or len(h) < 27 + h[26]:
            break
        done, many = bool(h[5] & 4), many + 1
        p += 27 + h[26] + sum(h[27:27 + h[26]])
    return Hit(p - at, "yes" if done else "no", ext) if many > 3 and p <= s.size else None


def _s_bmp(s, at):
    h = s.at(at, 54)
    size, wide, high, bits = u32(h, 2), u32(h, 18), abs(struct.unpack("<i", h[22:26])[0]) if len(h) == 54 else 0, u16(h, 28)
    if u32(h, 6) or u32(h, 14) not in (40, 108, 124) or u16(h, 26) != 1 or bits not in (1, 4, 8, 16, 24, 32) or not 0 < wide < 65536 or not 0 < high < 65536 or u32(h, 30) not in (0, 3):
        return None
    need = u32(h, 10) + (wide * bits + 31) // 32 * 4 * high
    return Hit(need, "maybe", "bmp") if size in (need, need + 2, 0) and at + need <= s.size else None


def _s_asf(s, at):
    p, seen = at, 0
    while p < s.size:
        h = s.at(p, 24)
        n = u64(h, 16)
        if h[:4] not in (b"\x30\x26\xb2\x75", b"\x36\x26\xb2\x75", b"\x90\x08\x00\x33", b"\xd3\x29\xe2\xd6", b"\xd8\x29\xe2\xd6", b"\xf8\x03\xb1\xad") or n < 24 or p > at and h[:4] == b"\x30\x26\xb2\x75" or p + n > s.size:
            break
        seen, p = seen + 1, p + n
    video = b"\xc0\xef\x19\xbc\x4d\x5b\xcf\x11\xa8\xfd\x00\x80\x5f\x5c\x44\x2b" in s.at(at, min(u64(s.at(at, 24), 16), PAGE))
    return Hit(p - at, "yes" if seen > 2 or _quiet(s, p) else "maybe", "wmv" if video else "wma") if seen > 1 else None


def _s_ts(s, at):
    """The video of a camcorder or a TV recording: small packets, one after another."""
    h = s.at(at, 4 * 192 + 8)
    for step, lead, ext in ((192, 4, "mts"), (188, 0, "ts")):
        if len(h) > 4 * step and all(h[lead + step * i] == 0x47 for i in range(4)) and any(b16(h, lead + step * i + 1) & 0x5FFF == 0x4000 for i in range(2)):
            p, many = at, step * 4096
            while True:
                d = s.at(p, many)
                x = d[lead::step]
                n = len(x) - len(x.lstrip(b"\x47"))
                p += min(n * step, len(d))
                if n < 4096:
                    break
            return Hit(p - at, "maybe", ext) if p - at > 256 << 10 else None
    return None


def _s_tiff(s, at):
    """A TIFF, and what many cameras call RAW, that is a TIFF with its own name."""
    h = s.at(at, 16)
    end = "<" if h[:2] == b"II" else ">"
    if h[2:4] not in (b"*\0", b"\0*"):
        return None
    n16, n32 = (lambda b, i: struct.unpack_from(end + "H", b, i)[0]), (lambda b, i: struct.unpack_from(end + "I", b, i)[0])
    todo, seen, top, maker, body, raw = [n32(h, 4)], set(), 8, b"", 0, False
    while todo and len(seen) < 64:
        i = todo.pop()
        d = s.at(at + i, 2)
        if i in seen or i < 8 or len(d) < 2:
            continue
        seen.add(i)
        many = n16(d, 0)
        d = s.at(at + i + 2, many * 12 + 4)
        if not 0 < many < 1000 or len(d) < many * 12:
            return None
        got = {}
        for e in range(0, many * 12, 12):
            tag, kind, n = n16(d, e), n16(d, e + 2), n32(d, e + 4)
            size = n * {3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 12: 8, 13: 4}.get(kind, 1)
            if not 0 < kind < 14 or size > 512 * MB:
                continue
            where = i + 2 + e + 8 if size <= 4 else n32(d, e + 8)
            top = max(top, where + size)
            if tag in (0x10F, 0xC612):
                maker, raw = maker or s.at(at + where, min(size, 20)), raw or tag == 0xC612
            if kind in (3, 4, 13) and n <= 65536 and tag in (0x111, 0x117, 0x144, 0x145, 0x14A, 0x201, 0x202, 0x8769):
                x = s.at(at + where, size)
                if len(x) == size:
                    got[tag] = [n16(x, k) if kind == 3 else n32(x, k) for k in range(0, size, 2 if kind == 3 else 4)]
        for a, b in ((0x111, 0x117), (0x144, 0x145), (0x201, 0x202)):
            for x, n in zip(got.get(a, ()), got.get(b, ())):
                top, body = max(top, x + n), body + n
        todo += got.get(0x14A, []) + got.get(0x8769, [])
        nxt = d[many * 12:many * 12 + 4]
        if len(nxt) == 4 and n32(nxt, 0):
            todo.append(n32(nxt, 0))
    if body < 4096 or top > 1024 * MB or at + top > s.size:
        return None
    ext = "dng" if raw else "cr2" if h[8:10] == b"CR" else "nef" if maker[:5] == b"NIKON" else "arw" if maker[:4] == b"SONY" else "pef" if maker[:6] == b"PENTAX" else "tif"
    return Hit(top, "maybe", ext, _said_date(s.at(at, PAGE)))


SHAPES = {b"\xff\xd8": _s_jpg, b"\x89P": _s_png, b"GI": _s_gif, b"%P": _s_pdf, b"PK": _s_zip, b"ID": _s_mp3, b"RI": _s_riff, b"\x1a\x45": _s_mkv, b"SQ": _s_sqlite, b"\xd0\xcf": _s_ole,
          b"7z": _s_7z, b"Og": _s_ogg, b"BM": _s_bmp, b"0&": _s_asf, b"II": _s_tiff, b"MM": _s_tiff, **{bytes([255, x]): _s_mp3 for x in (0xFA, 0xFB, 0xF2, 0xF3, 0xE2, 0xE3)}}
FIRST_BYTE = re.compile(b"[" + re.escape(bytes(sorted({k[0] for k in SHAPES} | {0x2E, 0x85, 5, 0x46, 0x47}))) + b"]")
FIFTH_BYTE = re.compile(rb"[fmwG]")
SMALL = {"photo": 8192, "video": 32768, "audio": 16384}         # less than this is an icon or a click, and there are thousands


def shapes(s, fs, disk, want, known, tell):
    """Looks at the start of every sector of the free space. (files, folders and records that were found loose)."""
    found, lost, pos = [], {}, 0
    s.unit = fs.unit if fs else 512
    while pos < s.size:
        base = pos - pos % MB
        d = s.piece(base // MB)
        tell(pos)
        if d.count(0) < len(d):
            spots = {m.start() * 512 for m in FIRST_BYTE.finditer(d[::512])}
            spots.update(m.start() * 512 for m in FIFTH_BYTE.finditer(d[4::512]))
            for o in sorted(spots):
                if base + o < pos:
                    continue
                head, hit = d[o:o + 64], None
                if len(head) < 64:
                    continue
                if fs and head[0] in b"\x2e\x85\5F":
                    at = s.runs(base + o, 1)[0][0]
                    x = fs.orphan(s.at(base + o, 4096), at) if len(lost) < 100000 else None
                    if x:
                        lost[x[0]] = x[1]
                    continue
                look = SHAPES.get(head[:2]) or (_s_mp4 if head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide") else _s_ts if head[4] == 0x47 or head[0] == 0x47 else None)
                if not look:
                    continue
                try:
                    hit = look(s, base + o)
                except (IndexError, struct.error, ValueError, OverflowError):       # it said something impossible: it was not one
                    hit = None
                if not hit or hit.size < 512 and hit.whole != "yes":
                    continue
                kind = KIND.get(hit.ext, "other")
                at = s.runs(base + o, 1)[0][0]
                if hit.size >= SMALL.get(kind, 256) and at not in known and want((hit.title or "?") + "." + hit.ext) and len(found) < HELD:
                    name = hit.title or (time.strftime("%Y-%m-%d %H.%M.%S", time.localtime(hit.when)) if hit.when else f"{at // 512:010d}")
                    found.append(_file(name + "." + hit.ext, "", hit.size, hit.when, s.runs(base + o, hit.size), True, whole=hit.whole))
                if hit.whole != "no":
                    pos = base + o + (hit.size + 511 & ~511)
        pos = max(pos, base + MB)
    return found, lost


# ----------------------------------------------------------------------------------------------------------------- is it still whole?
BOX = rb".{4}(?:ftyp|moov|mdat|wide|free|skip|pnot|uuid)"
SIGNS = {e: re.compile(x, re.S) for es, x in (
    ("jpg jpeg jpe jfif", rb"\xff\xd8\xff"), ("png", rb"\x89PNG"), ("gif", rb"GIF8"), ("bmp", rb"BM"), ("webp", rb"RIFF.{4}WEBP"), ("psd", rb"8BPS"), ("raf", rb"FUJIFILM"),
    ("tif tiff cr2 nef nrw arw srf sr2 dng pef srw orf rw2", rb"II[*URS]|MM\x00\*|MMOR"), ("heic heif avif cr3 mp4 m4v mov 3gp 3g2 m4a m4b insv lrv", BOX), ("avi", rb"RIFF.{4}AVI "),
    ("mkv webm", rb"\x1a\x45\xdf\xa3"), ("mpg mpeg vob", rb"\x00\x00\x01[\xba\xb3]"), ("wmv asf wma", rb"0&\xb2u"), ("flv", rb"FLV"), ("mts m2ts", rb".{4}G|G"), ("ts", rb"G|.{4}G"),
    ("mp3", rb"ID3|\xff[\xe2-\xff]|\x00"), ("wav", rb"RIFF.{4}WAVE|RF64"), ("flac", rb"fLaC|ID3"), ("aac", rb"\xff[\xf0\xf1\xf8\xf9]|ID3|ADIF"), ("ogg oga opus ogv", rb"OggS"), ("amr", rb"#!AMR"), ("aif aiff", rb"FORM"), ("mid midi", rb"MThd"),
    ("pdf", rb".{0,1000}%PDF"), ("doc xls ppt pps dot msg", rb"\xd0\xcf\x11\xe0|PK\x03\x04|\{\\rt|\s*<|\xdb\xa5|\x09\x08"), ("docx docm dotx xlsx xlsm pptx pptm ppsx", rb"PK\x03\x04|\xd0\xcf\x11\xe0"), ("odt ods odp odg epub zip pages numbers key", rb"PK\x03\x04|PK\x05\x06"),
    ("rar", rb"Rar!"), ("7z", rb"7z\xbc\xaf"), ("rtf", rb"\s*\{\\rt"), ("sqlite db", rb"SQLite f|\x00\x05")) for e in es.split()}


def _head(d, ext):
    """Does it start as that type of file does? None if that type has no fixed start."""
    x = SIGNS.get(ext)
    return bool(x.match(d)) if x else None


def _tail(s, ext):
    """Does it end as it should? None if it cannot be known without reading it all."""
    n = s.size
    if ext in ("jpg", "jpeg", "jpe", "jfif"):
        return b"\xff\xd9" in s.at(max(0, n - 4096), 4096) or None
    if ext == "png":
        return b"IEND" in s.at(max(0, n - 64), 64)
    if ext == "gif":
        return s.at(max(0, n - 64), 64).rstrip(b"\0")[-1:] == b";"
    if ext == "pdf":
        return b"%%EOF" in s.at(max(0, n - 4096), 4096)
    if ext == "7z" or SIGNS.get(ext) and SIGNS[ext].match(b"PK\3\4") and s.at(0, 2) == b"PK":
        return bool(_s_7z(s, 0)) if ext == "7z" else b"PK\5\6" in s.at(max(0, n - 66000), 66000)
    if ext == "mp3":
        return _sings(s) or None
    look = _s_riff if ext in ("wav", "avi", "webp") else _s_mkv if ext in ("mkv", "webm") else _s_mp4 if SIGNS.get(ext) and SIGNS[ext].pattern == BOX else None
    if look:
        with contextlib.suppress(IndexError, struct.error, ValueError, OverflowError):
            hit = look(s, 0)
            return bool(hit) and hit.whole != "no" and n - hit.size < 65536
    return None


def _sings(s):
    """Does an MP3 end with the same sound it starts with?"""
    from mend import _mp3, _mp3_next, _tag
    p, n = _tag(s.at(0, 10)), s.size
    first = _mp3(s.at(p, 4))
    if not first:
        return False
    p = _mp3_next(s, max(p, n - 8192), n, 3, first[2])
    while p < n:
        f = _mp3(s.at(p, 4))
        if not f or f[2] != first[2]:
            return s.at(p, 3) == b"TAG" or s.at(p, 8) == b"APETAGEX" or not any(s.at(p, 4096))
        p += f[0]
    return p == n


def _best(files, n=HELD):
    """The newest ones, when there are too many to keep."""
    files.sort(key=lambda f: -f["when"])
    del files[n:]
    return files


def judge(disk, fs, files, tell, patience=90):
    """Which of the files of the index can still be read, and how each one looks. (files, how many are under others, how many are empty)."""
    out, seen, over, empty = [], set(), 0, 0
    for i, f in enumerate(files):
        if i % 512 == 0:
            tell(.3 * i / len(files))
        if "text" in f:
            out.append({**f, "whole": "yes"})
            continue
        real = [(at, n) for at, n in f["runs"] if at >= 0]
        total, first = sum(n for _, n in real), (real[0][0] if real else -1)
        me = (first, f["size"], f["name"])
        if not real or me in seen or len(f["runs"]) > 200000:
            continue
        seen.add(me)
        used = sum(fs.used(at, n) for at, n in real)
        if used >= total:
            over += 1
            continue
        f["whole"] = "no" if used or f.get("short") else "yes" if f["sure"] else "maybe"
        out.append(f)
    spans = [(at, at + n, f["size"], f["when"], i) for i, f in enumerate(out) if len(out) < HELD * 2 for at, n in f["runs"] if at >= 0]
    spans = sorted(spans + [(*x, -1) for x in fs.others] if spans else ())
    end, last, then, twin = 0, None, 0, None
    for a, b, size, when, i in spans:                           # two deleted ones in the same place: the older one is under the other
        if a < end and i != last and (a, size) != twin:
            worse = i if when < then else last
            if worse >= 0:
                out[worse].update(whole="maybe" if out[worse]["whole"] == "yes" else out[worse]["whole"], under=True)
        if b > end:
            end, last, then, twin = b, i, when, (a, size)
    spans = None
    todo, start = sorted((f for f in out if "text" not in f), key=lambda f: (_ext(f["name"]) not in SIGNS, -f["when"])), time.monotonic()
    done = 0
    while done < len(todo):                                     # the newest first, and each batch in the order of the disk
        batch = sorted(todo[done:done + 1000], key=lambda f: f["runs"][0][0])
        for i, f in enumerate(batch):
            if time.monotonic() - start > patience:
                break
            if i % 16 == 0:
                tell(.3 + .7 * (done + i) / len(todo))
            _look_at(disk, f)
        else:
            done += 1000
            continue
        for f in todo[done:]:                                   # not looked at: nothing is promised
            f["whole"] = "maybe" if f["whole"] == "yes" and not f.get("seen") else f["whole"]
        break
    good = []
    for f in out:
        if f.get("empty"):
            empty += 1
        else:
            good.append(f)
    return good, over, empty


def _look_at(disk, f):
    s, ext = Space(disk, f["runs"], f["size"]), _ext(f["name"])
    f["seen"] = True
    if f.get("comp"):
        return
    d = s.at(0, 1024)
    if not any(d):
        if not any(s.at(0, 65536)) and not any(s.at(s.size // 2, 4096)) and not any(s.at(max(0, s.size - 65536), 65536).rstrip(b"\0")[-4096:]):
            f["empty"] = True
        elif ext in SIGNS and ext != "mp3":
            f["whole"] = "no"
        return
    if "noname" in f:                                           # its name was lost: at least its type
        x = next((e for e in ("jpg", "png", "gif", "webp", "mp4", "avi", "mkv", "wmv", "wav", "flac", "ogg", "pdf", "docx", "doc", "rar", "7z", "psd", "rtf") if _head(d, e)), "")
        if x == "docx":
            hit = _s_zip(s, 0)
            x = hit.ext if hit else "zip"
        f["name"], ext = f"{f['noname']}" + ("." + x if x else ""), x
    good = _head(d, ext)
    if good is False:
        f["whole"] = "maybe" if f["whole"] == "yes" and f["sure"] and any(x.match(d) for e, x in SIGNS.items() if e not in ("mp3", "ts", "mts", "doc")) else "no"
    elif good:
        end = _tail(s, ext) if f["whole"] != "no" else None
        if end and not f.get("under"):
            f["whole"] = "yes"
        elif end is False:
            f["whole"] = "maybe"


# --------------------------------------------------------------------------------------------------------------------------- the trash
@contextlib.contextmanager
def _as_user():
    """What belongs to the user is read and written being the user: that way nobody can use the administrator to reach what is not theirs."""
    if WIN or os.geteuid():
        yield
        return
    import pwd
    uid, gid, _home = who()
    was, group = os.getgroups(), os.getegid()
    try:
        mine = os.getgrouplist(pwd.getpwuid(uid).pw_name, gid)
    except (KeyError, OSError):
        mine = [gid]
    try:
        os.setgroups(mine[:16] if MAC else mine)                     # a Mac admits no more than 16
        os.setegid(gid)
        os.seteuid(uid)
        yield
    finally:
        os.seteuid(0)
        os.setegid(group)
        os.setgroups(was)


def _under(path, limit):
    """The files of a folder and its folders, without going through any link: (path inside it, whole path, stat)."""
    todo = [("", path)]
    while todo and limit > 0:
        inside, at = todo.pop()
        with contextlib.suppress(OSError), os.scandir(at) as rows:
            for e in rows:
                with contextlib.suppress(OSError):
                    good, s = _real(e)
                    if good and stat.S_ISDIR(s.st_mode) and inside.count("/") < 60:
                        todo.append((inside + e.name + "/", e.path))
                    elif good and stat.S_ISREG(s.st_mode):
                        limit -= 1
                        yield inside + e.name, e.path, s


def _small(path, most=PAGE):
    with contextlib.suppress(OSError), open(path, "rb") as f:
        return f.read(most)
    return b""


def _bins(p):
    """The trash cans of a partition that this user can see: (kind, folder)."""
    at = p["at"]
    if at:
        with contextlib.suppress(OSError):
            for e in os.scandir(at):
                if e.name.lower() == "$recycle.bin" and _real(e)[0]:
                    yield "win", e.path
                    for x in os.scandir(e.path):
                        if x.name[:4].upper() == "S-1-" and _real(x)[0]:
                            yield "win", x.path
    if WIN:
        return
    uid, _gid, home = who()
    mine = os.path.realpath(home / (".Trash" if MAC else ".local/share/Trash"))
    with contextlib.suppress(OSError):
        if MAC and at == "/" or LINUX and _name_of(os.stat(mine).st_dev, mine) == p["id"]:
            yield "mac" if MAC else "linux", mine
    if at:
        for kind, x in (("mac", f".Trashes/{uid}"),) if MAC else (("linux", f".Trash-{uid}"), ("linux", f".Trash/{uid}")):
            yield kind, os.path.join(at, x)


def trash(p, want):
    """What is still in the trash: it is whole, and it says where it was."""
    out = []

    def put(real, s, name, folder, when):
        if s.st_size and want(name):
            if WIN:
                with contextlib.suppress(OSError):
                    s = os.stat(real, follow_symlinks=False)         # the list of a folder there does not say which file it is
            out.append({"name": name, "path": folder.strip("/"), "size": s.st_size, "when": when or int(s.st_mtime), "whole": "yes", "from": "trash", "real": real, "key": [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns]})

    with _as_user():
        for kind, folder in list(_bins(p)):
            if not _plain(folder):
                continue
            box = os.path.join(folder, "files") if kind == "linux" else folder
            with contextlib.suppress(OSError), os.scandir(box) as rows:
                for e in rows:
                    if len(out) >= HELD:
                        break
                    with contextlib.suppress(OSError, ValueError):
                        good, s = _real(e)
                        if not good or kind == "win" and e.name[:2].upper() != "$R" or e.name in (".DS_Store", "desktop.ini"):
                            continue
                        was, when = e.name, 0
                        if kind == "win":
                            was, when = _card(_small(os.path.join(folder, "$I" + e.name[2:]))) or (e.name, 0)
                        elif kind == "linux":
                            was, when = _note(_small(os.path.join(folder, "info", e.name + ".trashinfo"))) or (e.name, 0)
                        up, _, name = was.replace("\\", "/").rpartition("/") if kind == "win" else was.rpartition("/")
                        if stat.S_ISDIR(s.st_mode):
                            for inside, real, s in _under(e.path, HELD - len(out)):
                                more, _, last = inside.rpartition("/")
                                put(real, s, last, "/".join(x for x in (up, name, more) if x), when)
                        elif stat.S_ISREG(s.st_mode):
                            put(e.path, s, name, up, when)
    return out


def _plain(path):
    """Is it a real folder, and also the one above it?"""
    try:
        return all(not os.path.islink(x) and not getattr(os.lstat(x), "st_file_attributes", 0) & 0x400 and os.path.isdir(x) for x in (path, os.path.dirname(path)))
    except OSError:
        return False


def _card(d):
    """The note that Windows writes about each thing in the trash: (where it was, when it was deleted)."""
    if len(d) < 28 or u64(d) not in (1, 2):
        return None
    name = d[24:544] if u64(d) == 1 else d[28:28 + 2 * min(u32(d, 24), 32768)]
    name = name.decode("utf-16-le", "replace").split("\0")[0]
    return (re.sub(r"^(\\\\\?\\)?[A-Za-z]:", "", name), _wtime(u64(d, 16))) if name else None


def _note(d):
    """The same in Linux."""
    d = d.decode("utf-8", "replace")
    m, t = re.search(r"^Path=(.+)$", d, re.M), re.search(r"^DeletionDate=(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)", d, re.M)
    when = 0
    if t:
        with contextlib.suppress(ValueError, OverflowError):
            when = int(time.mktime(time.strptime(t[1], "%Y-%m-%dT%H:%M:%S")))
    return (urllib.parse.unquote(m[1].strip()), when) if m else None


# -------------------------------------------------------------------------------------------------------------------------- the search
def system(disk):
    """(what knows how to read its index or None, its name, is it ciphered, did its start have to be taken from the copy, what tells it apart from others)."""
    d = disk.at(0, 4096)
    if d[:6] == b"LUKS\xba\xbe" or d[3:11] == b"-FVE-FS-":
        return None, "LUKS" if d[:4] == b"LUKS" else "BitLocker", True, False, b""
    end = disk.size // 512 * 512
    tries = [(Ntfs, 0, b"NTFS    ", (72, 80)), (ExFat, 0, b"EXFAT   ", (100, 104)), (Fat, 0, b"", (67, 71)), (Ext, 1024, b"", (104, 120))]
    if d[3:11] not in (b"NTFS    ", b"EXFAT   ") and u16(d, 1080) != 0xEF53:
        tries += [(Fat, 6 * 512, b"", (67, 71)), (ExFat, 12 * 512, b"EXFAT   ", (100, 104)), (Ntfs, end - 512, b"NTFS    ", (72, 80))]
        tries += [(Ext, a, b"", (104, 120)) for a in (8193 << 10, 16384 << 11, 32768 << 12)]
    for what, at, mark, own in tries:
        x = disk.at(at, 1024)
        if what is Ext and (u16(x, 56) != 0xEF53 or len(x) < 1024) or mark and x[3:11] != mark or what is Fat and (x[510:512] != b"\x55\xaa" or not (x[21:22] == b"\xf0" or x[21:22] >= b"\xf8") or x[3:11] in (b"NTFS    ", b"EXFAT   ")):
            continue
        with contextlib.suppress(ValueError, IndexError, struct.error, OverflowError, ZeroDivisionError):
            fs = Ext(disk, x, at) if what is Ext else what(disk, x)
            return fs, fs.name, False, at > 1024 or at > 0 and what is not Ext, x[own[0]:own[1]]
    for name, at, mark in (("APFS", 32, b"NXSB"), ("XFS", 0, b"XFSB"), ("btrfs", 0x10040, b"_BHRfS_M"), ("ReFS", 3, b"ReFS"), ("HFS+", 1024, b"H+"), ("HFS+", 1024, b"HX"), ("F2FS", 1024, b"\x10\x20\xf5\xf2")):
        if disk.at(at, len(mark)) == mark:
            return None, name, False, False, b""
    return None, "", False, False, b""


def search(disk, want, deep, ctx):
    """Looks in the index of a disk, and if asked in all its free space. (files, notes, what it is)."""
    notes, files, state, last = [], [], [0, 1], [0]
    note = lambda k, **a: notes.append({"k": k, "a": a})

    def tell(x):
        if ctx.stop.is_set():
            raise Refused("job.stopped")
        if time.monotonic() - last[0] > .5:
            last[0] = time.monotonic()
            ctx.bar(state[0] + (state[1] - state[0]) * min(1, x))

    ctx.say("ud.reading")
    fs, name, ciphered, copy, mark = system(disk)
    if ciphered:
        note("ud.crypt")
        return files, notes, name, mark
    if copy:
        note("ud.start")
    if fs:
        state[:] = 0, .03 if deep else .5
        wide = lambda name: want(name) or name[:2] in ("$R", "$I") or name.endswith(".trashinfo")
        found = _unbin(disk, fs.files(wide, tell), want)
        if isinstance(fs, Ext) and not fs.log:
            note("ud.nolog", name=name)
        if len(found) > HELD:
            _best(found)
        ctx.say("ud.judging")
        state[:] = state[1], .05 if deep else 1
        files, over, empty = judge(disk, fs, found, tell)
    else:
        over = empty = 0
        note("ud.fs", name=name or "?")
    if deep:
        ctx.say("ud.deepening")
        runs, tiny = [], 0
        for at, n in fs.holes() if fs else [(0, disk.size)]:
            n = min(n, disk.size - at)
            if n > 0 and n >= tiny:
                runs.append((at, n))
            if len(runs) > 1 << 20:                             # a disk in crumbs: only the big ones, or it would fill the memory
                tiny = max(PAGE, tiny * 2)
                runs = [r for r in runs if r[1] >= tiny]
        s = Flow(disk, runs)
        runs = None
        known = {f["runs"][0][0] for f in files if f.get("runs")}
        state[:] = state[1], .97
        loose, lost = shapes(s, fs, disk, want, known, lambda pos: tell(pos / s.size))
        s.kept.clear()
        found = _unbin(disk, fs.orphans(lost, wide), want) if fs else []
        if found:
            state[:] = .97, 1
            more, a, b = judge(disk, fs, [f for f in found if not f["runs"] or f["runs"][0][0] not in known], tell)
            files, over, empty = files + more, over + a, empty + b
            known |= {f["runs"][0][0] for f in more if f.get("runs")}
            loose = [f for f in loose if f["runs"][0][0] not in known]
        for f in loose:
            f["from"] = "shape"
        files += loose
        if not fs:
            note("ud.alive")
    missed = list(getattr(fs, "missed", {}).values())
    over, empty = over + missed.count("ud.over"), empty + missed.count("ud.empty")
    if over:
        note("ud.over", n=over)
    if empty:
        note("ud.empty", n=empty)
    if disk.bad:
        note("ud.bad", n=disk.bad)
    return files, notes, name, mark


def _unbin(disk, files, want):
    """What went through the trash before it was emptied has another name there: the notes of the trash still know the real one."""
    cards, out = {}, []
    for f in files:
        name, path = f["name"], f["path"]
        if name[:2] == "$I" or name.endswith(".trashinfo"):
            d = f["text"] if "text" in f else Space(disk, f["runs"], f["size"]).at(0, PAGE)
            card = _card(d) if name[:2] == "$I" else _note(d)
            if card:
                cards[(path + "/$R" + name[2:] if name[:2] == "$I" else path[:-4] + "files/" + name[:-10]).lower()] = card[0].replace("\\", "/") if name[:2] == "$I" else card[0]
        else:
            out.append(f)
    for f in out if cards else ():
        whole = f["path"] + "/" + f["name"]
        for m in re.finditer("/|$", whole):
            was = cards.get(whole[:m.start()].lower())
            if was:
                f["path"], _, f["name"] = (was + whole[m.start():]).strip("/").rpartition("/")
                break
    return [f for f in out if "noname" in f or want(f["name"])]


ORDER = {"yes": 0, "maybe": 1, "no": 2}


def _wanted(args):
    kinds = args.get("kinds")
    kinds = {k for k in kinds if isinstance(k, str)} if isinstance(kinds, list) and kinds else {"all"}
    if kinds - {"photo", "video", "audio", "doc", "all"}:
        raise Refused("err.unknown")
    part = str(args.get("name") or "")[:100].lower()

    def want(name):
        kind = KIND.get(_ext(name), "other") if name != "?" else "all"
        return ("all" in kinds or kind in kinds or kind == "all") and part in name.lower()
    return want, kinds


def _gentle():
    """What the user is doing goes first."""
    if WIN:
        win.k32.SetPriorityClass(win.k32.GetCurrentProcess(), 0x4000)
        return
    with contextlib.suppress(OSError):
        os.nice(10)
    if tool("ionice"):
        run(["ionice", "-c3", "-p", str(os.getpid())], 5)


def _settle(p):
    """What was deleted a moment ago may be known only in the memory: the system is asked to write now what it was going to write in some seconds."""
    if WIN:
        with contextlib.suppress(OSError):
            h = _hold(rf"\\.\{p['id']}:", 0x40000000, 0)
            win.k32.FlushFileBuffers.argtypes = [w.HANDLE]
            win.k32.FlushFileBuffers(h)
            win.k32.CloseHandle(h)
    elif p["at"]:
        run(["sync", "-f", p["at"]] if LINUX else ["sync"], 30)


def _trims(d, p):
    """Does this disk empty by itself what is deleted?"""
    if LINUX:
        base = os.path.realpath(f"/sys/class/block/{p['id']}")
        for x in (base, os.path.dirname(base)):
            with contextlib.suppress(OSError, ValueError):
                return int(Path(x, "queue/discard_max_bytes").read_text()) > 0
        return False
    return bool(d["ssd"] and not d["usb"])


def _disk(d, p):
    """The partition, open only to read."""
    path = rf"\\.\{p['id']}:" if WIN else f"/dev/r{p['id']}" if MAC else f"/dev/{p['id']}"
    if not re.fullmatch(r"[A-Za-z]" if WIN else r"[\w!:.-]+", p["id"]):
        raise Refused("err.nodisk")
    try:
        disk = Disk(path, (p["size"] or 0) if MAC else 0)
    except OSError as e:
        raise Refused("err.failed", why=e.strerror or str(e)) from e
    if disk.size < 65536:
        disk.close()
        raise Refused("err.nodisk")
    return disk


@action("undelete_look", "root")
def look_action(ctx, args):
    """The deleted files of a partition that can still be read. It only reads."""
    want, kinds = _wanted(args)
    d, p = disks.part(args.get("part") or args.get("disk"))
    if d["state"] == "bad":
        raise Refused("err.copyfirst")
    _gentle()
    ctx.say("ud.trashing")
    _settle(p)
    files, notes, mark, size = trash(p, want), [], b"", 0
    if _trims(d, p):
        notes.append({"k": "ud.trim", "a": {}})
    if MAC and any(disks._plist(["diskutil", "info", "-plist", p["id"]]).get(k) for k in ("FileVault", "Encryption")):
        notes.append({"k": "ud.crypt", "a": {}})
    try:
        disk = _disk(d, p)
    except Refused:
        if not files:
            raise
        notes.append({"k": "ud.noraw", "a": {}})
        disk = None
    if disk:
        try:
            size = disk.size
            found, more, _name, mark = search(disk, want, args.get("deep") is True, ctx)
        finally:
            disk.close()
        files += found
        notes += more
    if "all" not in kinds:                                      # those that had lost their name have a type now
        files = [f for f in files if KIND.get(_ext(f["name"]), "other") in kinds]
    files.sort(key=lambda f: (ORDER[f["whole"]], -f["when"]))
    kept, pieces = [], 0
    for f in files:
        pieces += len(f.get("runs") or ())
        if len(kept) >= ROWS or pieces > 1 << 20:
            break
        kept.append(f)
    scan = _remember({"part": p["id"], "disk": d["id"], "mark": mark.hex(), "size": size}, kept)
    rows = [{"id": i, "name": f["name"], "path": f["path"], "size": f["size"], "kind": KIND.get(_ext(f["name"]), "other"), "whole": f["whole"], "when": f["when"], "from": f.get("from", "index")} for i, f in enumerate(kept)]
    seen = {n["k"]: n for n in notes}
    return {"scan": scan, "rows": rows, "more": len(files) - len(kept), "note": list(seen.values())}


def _box():
    """The folder of the searches: only the administrator reads it, because it says what others deleted."""
    box = STATE / "undelete"
    box.mkdir(parents=True, exist_ok=True, mode=0o700)       # in Windows, Python itself leaves it to administrators only
    if not WIN:
        os.chmod(box, 0o700)
    return box


def _remember(about, files):
    box, scan = _box(), secrets.token_hex(8)
    for i, old in enumerate(sorted(box.glob("*.json"), key=lambda f: -f.stat().st_mtime)):
        if i > 3 or time.time() - old.stat().st_mtime > 7 * 86400:
            with contextlib.suppress(OSError):
                old.unlink()
    rows = []
    for f in files:
        x = {k: f[k] for k in ("name", "path", "size", "when", "whole", "real", "key", "comp", "full") if f.get(k)}
        if "text" in f:
            x["text"] = base64.b64encode(f["text"]).decode()
        elif "real" not in f:
            x["runs"] = [v for r in f["runs"] for v in r]
        rows.append(x)
    fd = os.open(box / f"{scan}.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with open(fd, "w", encoding="utf-8") as f:
        json.dump({**about, "files": rows}, f, separators=(",", ":"))
    return scan


# ------------------------------------------------------------------------------------------------------- where it is going to be saved
def _name_of(dev, path):
    """The block device something lives in, in Linux: its name, "" if it is not in a disk of this PC (the network, the memory), None if it is not known."""
    with contextlib.suppress(OSError):
        if os.major(dev):
            return os.path.basename(os.readlink(f"/sys/dev/block/{os.major(dev)}:{os.minor(dev)}"))
    best = None
    for row in _small("/proc/self/mountinfo", 4 * MB).decode("utf-8", "replace").splitlines():
        a, _, b = row.partition(" - ")
        a, b = a.split(), b.split()
        if len(a) < 5 or len(b) < 2:
            continue
        at = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), a[4])
        if (path + "/").startswith(at.rstrip("/") + "/") and (best is None or len(at) >= len(best[0])):
            best = at, b[0], b[1]
    if not best:
        return None
    if best[1] in ("nfs", "nfs4", "cifs", "smb3", "smbfs", "ceph", "9p", "davfs", "fuse.sshfs", "fuse.rclone", "fuse.gvfsd-fuse", "fuse.davfs2", "tmpfs", "ramfs"):
        return ""
    with contextlib.suppress(OSError):
        s = os.stat(best[2])
        if stat.S_ISBLK(s.st_mode):
            return os.path.basename(os.readlink(f"/sys/dev/block/{os.major(s.st_rdev)}:{os.minor(s.st_rdev)}"))
    return None


def _wholes(name, seen=None):
    """The physical disks under a block device of Linux: through ciphers, volumes, RAID and images. With a "?" if part of it is not known."""
    seen = set() if seen is None else seen
    if not name or name in seen:
        return set()
    seen.add(name)
    at = os.path.realpath(f"/sys/class/block/{name}")
    out = set()
    with contextlib.suppress(OSError):
        for x in os.listdir(at + "/slaves"):
            out |= _wholes(x, seen)
    for group in Path("/sys/fs/btrfs").glob("*/devices"):
        with contextlib.suppress(OSError):
            mates = os.listdir(group)
            if name in mates:
                for x in mates:
                    out |= _wholes(x, seen)
    if os.path.exists(at + "/partition"):
        return out | _wholes(os.path.basename(os.path.dirname(at)), seen)
    image = _small(at + "/loop/backing_file").decode("utf-8", "replace").strip()
    if image:
        try:
            under = _name_of(os.stat(image).st_dev, image)
        except OSError:
            under = None
        return out | ({"?"} if under is None else _wholes(under, seen))
    return out or {name}


def _mac_whole(dev, path):
    """The same in a Mac. None if it is not known."""
    name = next((n for n in os.listdir("/dev") if n.startswith("disk") and os.stat("/dev/" + n).st_rdev == dev), "")
    if not name:
        best = ("", "")
        for m in re.finditer(r"^.+? on (/.*) \((\w+)", run(["mount"])[1], re.M):
            if (path + "/").startswith(m[1].rstrip("/") + "/") and len(m[1]) > len(best[0]):
                best = m[1], m[2]
        return set() if best[1] in ("smbfs", "nfs", "afpfs", "webdav") else None
    return _stores(name)


def _stores(name):
    i = disks._plist(["diskutil", "info", "-plist", name])
    if not i or i.get("BusProtocol") == "Disk Image":
        return None
    stores = [str(x.get("APFSPhysicalStore")) for x in i.get("APFSPhysicalStores", [])] or [str(i.get("ParentWholeDisk"))]
    return {m[0] for m in (re.match(r"disk\d+", x) for x in stores) if m} or None


if WIN:
    class _Info(ctypes.Structure):
        _fields_ = [("attr", w.DWORD), ("times", w.DWORD * 6), ("volume", w.DWORD), ("high", w.DWORD), ("low", w.DWORD), ("links", w.DWORD), ("ihigh", w.DWORD), ("ilow", w.DWORD)]

    def _hold(path, access=0x80, flags=0x02200000):
        """Opens a folder without following it if it is a door to another one, and nobody can move it or change it for another while it is open."""
        k = win.k32
        k.CreateFileW.restype, k.CreateFileW.argtypes = w.HANDLE, [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
        k.GetFileInformationByHandle.argtypes = [w.HANDLE, ctypes.POINTER(_Info)]
        h = k.CreateFileW(str(path), access, 3, None, 3, flags, None)
        if h in (None, w.HANDLE(-1).value):
            raise OSError(errno.ENOENT if ctypes.get_last_error() in (2, 3, 53, 67) else errno.EACCES, "CreateFile", str(path))      # it is not there, or its computer is not
        if flags:
            i = _Info()
            if not k.GetFileInformationByHandle(h, ctypes.byref(i)) or i.attr & 0x400 or not i.attr & 0x10:
                k.CloseHandle(h)
                raise OSError(errno.ENOTDIR, "", str(path))
        return h

    def _win_disks(volume):
        """The numbers of the disks where a volume is."""
        k, buf, got = win.k32, ctypes.create_string_buffer(8 + 24 * 64), w.DWORD()
        k.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        try:
            h = _hold(volume, 0, 0)
        except OSError:
            return None
        try:
            if not k.DeviceIoControl(h, 0x560000, None, 0, buf, len(buf), ctypes.byref(got), None):       # IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS
                return None
            return {u32(buf.raw, 8 + 24 * i) for i in range(min(u32(buf.raw), 64))} or None
        finally:
            k.CloseHandle(h)

    def _final(h, how):
        k, buf = win.k32, ctypes.create_unicode_buffer(32768)
        k.GetFinalPathNameByHandleW.argtypes = [w.HANDLE, w.LPWSTR, w.DWORD, w.DWORD]
        return buf.value if 0 < k.GetFinalPathNameByHandleW(h, buf, 32768, how) < 32768 else ""


def _ours(server):
    """Whether that name or address of the network is this same PC, whatever way it is written."""
    import socket
    server = server.split("@")[0].lower()
    if server.endswith(".ipv6-literal.net"):
        server = server[:-17].replace("-", ":").replace("s", "%")
    if server in ("localhost", socket.gethostname().lower(), socket.getfqdn().lower()):
        return True
    try:
        for family, kind, _, _, address in socket.getaddrinfo(server, 0, type=socket.SOCK_DGRAM):
            with contextlib.suppress(OSError), socket.socket(family, kind) as s:
                s.bind(address)         # only an address of its own lets itself be taken
                return True
    except (OSError, UnicodeError):
        pass
    return False


class Place:
    """The folder where they are saved: checked once by what it really is, and then used through what is already open, not through its name."""

    def __init__(self, to, d, p):
        if not isinstance(to, str) or not os.path.isabs(to) or "\0" in to:
            raise Refused("err.nofile")
        self.open, self.made = {}, {}
        try:
            if WIN:
                self._windows(to, p)
            else:
                self.path = os.path.realpath(to)
                self.top = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                self.open[()] = self.top
                dev = os.fstat(self.top).st_dev
                if MAC:
                    there, here = _mac_whole(dev, self.path), {d["id"]} | (_stores(p["id"]) or set())
                else:
                    name = _name_of(dev, self.path)
                    there, here = None if name is None else _wholes(name), _wholes(p["id"]) | {d["id"]}
                if there is None or "?" in there or there & here:
                    raise Refused("err.samedisk")
        except OSError as e:
            self.close()
            raise Refused("err.nofile" if e.errno == errno.ENOENT else "err.nowrite") from e
        except Refused:
            self.close()
            raise

    def _windows(self, to, p):
        self.top = self.open[()] = _hold(os.path.realpath(to))
        self.path = _final(self.top, 0)
        if self.path.upper().startswith("\\\\?\\UNC\\"):
            if _ours(self.path.split("\\")[4]):
                raise Refused("err.samedisk")
            return
        there, here = _win_disks(_final(self.top, 1)[:48]), _win_disks(rf"\\.\{p['id']}:")
        if not self.path or not there or not here or there & here:
            raise Refused("err.samedisk")
        buf = ctypes.create_unicode_buffer(260)
        win.k32.GetWindowsDirectoryW.argtypes = [w.LPWSTR, w.UINT]
        win.k32.GetWindowsDirectoryW(buf, 260)
        if self.path[4:6].upper() == buf.value[:2].upper() and not self.path[6:].upper().startswith("\\USERS\\"):       # the disk of Windows: only what is of the users
            raise Refused("err.nowrite")

    def free(self):
        if WIN:
            import shutil
            return shutil.disk_usage(self.path).free
        s = os.fstatvfs(self.top)
        return s.f_bavail * s.f_frsize

    def folder(self, parts):
        """The folder inside, made if it was not there. (Unix: open; Windows: held.)"""
        got = self.open.get(parts)
        if got is not None:
            return got
        up = self.folder(parts[:-1])
        if WIN:
            path = "\\".join((self.path.rstrip("\\"), *parts))
            with contextlib.suppress(FileExistsError):
                os.mkdir(path)
            got = _hold(path)
        else:
            with contextlib.suppress(FileExistsError):
                os.mkdir(parts[-1], 0o755, dir_fd=up)
            got = os.open(parts[-1], os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=up)
        if len(self.open) > 200:                                # not too many open at once
            for k in [k for k in self.open if k and k != parts[:len(k)]]:
                self._shut(self.open.pop(k))
        self.open[parts] = got
        return got

    def new(self, parts, name):
        """(the new file, how to remove it): with a number if there is one called the same. It never writes over anything."""
        at = self.folder(parts)
        stem, ext = os.path.splitext(name)
        for i in range(self.made.get((parts, name), 1), 100000):
            x = f"{stem} ({i}){ext}" if i > 1 else name
            path = "\\".join((self.path.rstrip("\\"), *parts, x)) if WIN else x
            try:
                f = open(path, "xb") if WIN else open(os.open(x, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=at), "wb")
            except FileExistsError:
                continue
            self.made[parts, name] = i + 1
            return f, (lambda: os.remove(path)) if WIN else (lambda: os.remove(x, dir_fd=at))
        raise Refused("err.nowrite")

    @staticmethod
    def _shut(x):
        if WIN:
            win.k32.CloseHandle(x)
        else:
            os.close(x)

    def close(self):
        for x in self.open.values():
            self._shut(x)
        self.open = {}


# ------------------------------------------------------------------------------------------------------------------------- saving them
def _clean(name, most=180):
    """A name any disk accepts: many USB sticks do not take the ones of Linux."""
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*\ud800-\udfff]', "_", name).strip().rstrip(". ") or "_"
    if re.match(r"(con|prn|aux|nul|com\d|lpt\d|conin\$|conout\$)(\.|$)", name, re.I):
        name = "_" + name
    stem, ext = os.path.splitext(name)
    ext = ext if len(ext.encode()) <= 20 else ""
    stem = (stem if ext else name)[:most]
    while len((stem + ext).encode()) > most:
        stem = stem[:-1]
    return stem.rstrip(". ") + ext if stem.rstrip(". ") else "_" + ext


def _parts(path):
    return tuple(_clean(x, 100) for x in path.split("/") if x not in ("", ".", "..", "?"))[-12:]


def pour(disk, f, out, tell):
    """Writes the content of one file of the list."""
    size = f["size"]
    if "text" in f:
        out.write(base64.b64decode(f["text"])[:size])
        return
    if "real" in f:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
        with open(os.open(f["real"], flags), "rb") as g:
            s = os.fstat(g.fileno())
            if not stat.S_ISREG(s.st_mode) or [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns] != f["key"]:
                raise OSError(errno.ESTALE, "")
            for d in iter(lambda: g.read(MB), b""):
                out.write(d)
                tell(len(d))
        return
    v = f["runs"]
    s = Space(disk, list(zip(v[::2], v[1::2])))
    good, unit = min(size, f.get("full") or size), f.get("comp")
    if unit:                                                    # kept compressed: each group of pieces on its own
        for at in range(0, good, unit):
            real = sum(n for where, n in s.runs(at, unit) if where >= 0)
            want = min(unit, good - at)
            if 0 < real < unit:
                d = b"".join(disk.at(where, n) for where, n in s.runs(at, unit) if where >= 0)
                try:
                    d = _unpack(d, want)
                except (ValueError, IndexError):
                    d = bytes(want)
            else:
                d = s.at(at, want).ljust(want, b"\0")
            out.write(d)
            tell(want)
    else:
        for d in s.pieces(0, good):
            out.write(d)
            tell(len(d))
        good = min(good, s.size)
    while good < size:                                          # what was never written reads as zeros
        n = min(MB, size - good)
        out.write(bytes(n))
        tell(n)
        good += n


def _recall(args):
    """The search it talks about, and the files chosen from it."""
    scan, ids = args.get("scan"), args.get("ids")
    if not isinstance(scan, str) or not re.fullmatch(r"[0-9a-f]{16}", scan) or not isinstance(ids, list):
        raise Refused("err.unknown")
    try:
        with open(STATE / "undelete" / f"{scan}.json", encoding="utf-8") as f:
            book = json.load(f)
    except (OSError, ValueError) as e:
        raise Refused("err.oldscan") from e
    files = [book["files"][i] for i in dict.fromkeys(i for i in ids if type(i) is int) if 0 <= i < len(book["files"])]
    if not files:
        raise Refused("err.nothing")
    return book, files


@action("undelete", "root")
def save_action(ctx, args):
    """Saves the chosen ones in a folder of another disk. The disk they come from is only read."""
    book, files = _recall(args)
    d, p = disks.part(book["part"])
    if d["state"] == "bad":
        raise Refused("err.copyfirst")
    if d["id"] != book["disk"]:
        raise Refused("err.oldscan")
    _gentle()
    if any("runs" in f for f in files):
        _settle(p)              # what the system has put on top since the search has to be seen
    disk = _disk(d, p) if any("runs" in f for f in files) else None
    try:
        fs, _name, _ciphered, _copy, mark = system(disk) if disk else (None, "", False, False, b"")
        if disk and (disk.size != book["size"] or mark.hex() != book["mark"]):
            raise Refused("err.oldscan")                             # another disk took its place, or it was formatted
        with _as_user():
            place = Place(args.get("to"), d, p)
            try:
                return save(ctx, disk, files, place, fs)
            finally:
                place.close()
    finally:
        if disk:
            disk.close()


def _dated(f, when):
    with contextlib.suppress(OSError, OverflowError, ValueError, TypeError, NotImplementedError):
        os.utime(f, (when, when))


def save(ctx, disk, files, place, fs=None):
    """Writes them all. `hurt`: how many came out with something wrong that was not known before: the disk could not read a piece, or it was written over since the search."""
    need, free = sum(f["size"] for f in files) + 4096 * len(files), place.free()
    if need > free:
        raise Refused("err.space", need=need, free=free)
    paths = [_parts(f["path"]) if f.get("path") else () for f in files]
    same = os.path.commonprefix([p for p in paths if p]) if any(paths) else ()
    done, total, hurt, failed, last = 0, 0, 0, [], [0]

    def tell(n):
        nonlocal done
        done += n
        if ctx.stop.is_set():
            raise Refused("job.stopped")
        if time.monotonic() - last[0] > .3:
            last[0] = time.monotonic()
            ctx.bar(done / max(1, need))

    ctx.say("ud.saving", n=len(files))
    good = gone = 0
    for f, parts in sorted(zip(files, paths), key=lambda x: (x[0].get("runs") or [0])[0]):       # in the order of the disk
        bad, out, undo, v = disk.bad if disk else 0, None, None, f.get("runs") or ()
        start = done
        try:
            out, undo = place.new(parts[len(same):], _clean(f["name"]))
            with out:
                pour(disk, f, out, tell)
                out.flush()
                if len(files) <= 500:
                    os.fsync(out.fileno())
                when = f["key"][3] // 10**9 if "key" in f else f.get("when")
                if when and not WIN:
                    _dated(out.fileno(), when)
            if when and WIN:                                    # there, closing it would put today again
                _dated(out.name, when)
            good, total = good + 1, total + f["size"]
            hurt += bool(disk and disk.bad > bad or fs and f.get("whole") != "no" and any(at >= 0 and fs.used(at, n) for at, n in zip(v[::2], v[1::2])))
        except BaseException as e:
            if undo:
                with contextlib.suppress(OSError):
                    out.close()
                with contextlib.suppress(OSError):
                    undo()
            if not isinstance(e, OSError):
                raise
            if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)):
                raise Refused("err.space", need=need - start, free=place.free()) from e
            failed.append(f["name"])
            gone += e.errno in (errno.ESTALE, errno.ENOENT, errno.ELOOP)
        done = start + f["size"] + 4096
    if not good:                                                # what was in the trash is not there any more, or nothing could be written
        raise Refused("err.oldscan" if gone == len(files) else "err.nowrite")
    return {"n": good, "size": total, "to": place.path[4:] if WIN and place.path[5:6] == ":" else place.path, "failed": failed[:100], "hurt": hurt}
