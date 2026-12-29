# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Deleted files: small disks are made here, in memory, with things deleted the way each system does it. No real disk is touched
(only in GitHub, a test makes a disk inside a file, and there the system itself writes and deletes)."""
import io
import os
import random
import re
import shutil
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import core  # noqa: E402
import disks  # noqa: E402
import undelete as U  # noqa: E402

CI = bool(os.environ.get("GITHUB_ACTIONS"))
QUIET = core.Ctx(lambda e: None)
MB = 1 << 20
WHEN = 1750000000
p16, p32, p64 = (lambda x: struct.pack("<H", x & 0xFFFF)), (lambda x: struct.pack("<I", x & 0xFFFFFFFF)), (lambda x: struct.pack("<Q", x & (1 << 64) - 1))
q16, q32 = (lambda x: struct.pack(">H", x)), (lambda x: struct.pack(">I", x))
wtime = lambda t: p64((t + 11644473600) * 10**7)


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


# ------------------------------------------------------------------------------------------------------------------ things to lose
def noise(n, seed=1):
    r = random.Random(seed)
    return bytes(r.randrange(1, 255) for _ in range(n))


def png(n=20000, seed=1):
    piece = lambda k, d: q32(len(d)) + k + d + q32(zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + piece(b"IHDR", q32(100) + q32(n // 100) + b"\x08\0\0\0\0") + piece(b"IDAT", zlib.compress(b"".join(b"\0" + noise(100, seed + i) for i in range(n // 100)))) + piece(b"IEND", b"")


def jpg(n=30000, seed=2):
    part = lambda k, d: b"\xff" + bytes([k]) + q16(len(d) + 2) + d
    return b"\xff\xd8" + part(0xE1, b"Exif\0\0 2021:07:04 10:20:30\0") + part(0xDB, bytes([0]) + bytes([9] * 64)) + part(0xC0, b"\x08" + q16(300) + q16(400) + b"\x01\x01\x11\0") + part(0xC4, bytes([0]) + bytes(16)) + part(0xDA, b"\x01\x01\0\0\x3f\0") + noise(n, seed) + b"\xff\xd9"


def pdf():
    body = b"%PDF-1.4\n1 0 obj\n<</Length 9000>>\nstream\n" + noise(9000, 3).replace(b"%", b"x") + b"\nendstream\nendobj\n"
    return body + b"xref\n0 2\n0000000000 65535 f \n0000000009 00000 n \ntrailer\n<</Size 2/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % len(body)


def docx():
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>" * 20)
        z.writestr("word/document.xml", noise(15000, 4))
    return f.getvalue()


def wav():
    body = b"WAVEfmt " + p32(16) + p16(1) + p16(1) + p32(8000) + p32(8000) + p16(1) + p16(8) + b"data" + p32(24000) + noise(24000, 5) + b"LIST" + p32(4) + b"INFO"
    return b"RIFF" + p32(len(body)) + body


def mp4():
    box = lambda k, d: q32(len(d) + 8) + k + d
    return box(b"ftyp", b"isom\0\0\2\0isommp41") + box(b"mdat", noise(50000, 6)) + box(b"moov", box(b"mvhd", bytes(4) + q32(WHEN + 2082844800) * 2 + bytes(88)))


THINGS = {"photo one.png": png(), "IMG_0001.JPG": jpg(), "bill.pdf": pdf(), "My report.docx": docx(), "voice.wav": wav(), "party.mp4": mp4(), "notes ñandú.txt": noise(3000, 7)}


# ------------------------------------------------------------------------------------------------------------ small disks, by hand
class Paper:
    """A disk to be filled: its pieces are given one after another."""

    def __init__(self, size, unit, base, first):
        self.d, self.unit, self.base, self.next = bytearray(size), unit, base, first

    def take(self, n):
        self.next += n
        return list(range(self.next - n, self.next))

    def put(self, spots, data):
        for i, c in enumerate(spots):
            x = data[i * self.unit:(i + 1) * self.unit]
            self.d[self.base + c * self.unit:self.base + c * self.unit + len(x)] = x

    def many(self, data):
        return -(-len(data) // self.unit)


def fat(files, bits=16, size=4 * MB, wipe=False):
    """files: [(folder, name, data, deleted, its pieces or None)]. `wipe`: after deleting, it is formatted the quick way."""
    unit, keep, root = 1024 if bits == 32 else 512, 32, 0 if bits == 32 else 512
    each = -(-(size // unit) * bits // 8 // 512)
    v = Paper(size, unit, (keep + 2 * each) * 512 + root * 32 - 2 * unit, 3 if bits == 32 else 2)
    table, boxes = {0: 0xFFFFFF8, 1: 0xFFFFFFF, 2: 0xFFFFFFF} if bits == 32 else {0: 0xFFF8, 1: 0xFFFF}, {"": [[2] if bits == 32 else None, b""]}

    def short(name, attr, c, n, dead, i):
        stem, _, ext = name.upper().rpartition(".") if "." in name else (name.upper(), "", "")
        clean = "".join(x for x in stem if x.isascii() and x.isalnum() or x == "_")
        s = ((clean[:6] + "~" + str(i % 10)).ljust(8) + ext[:3].ljust(3)).encode()
        x = 0
        for b in s:
            x = ((x & 1) << 7) + (x >> 1) + b & 255
        u, out = name.encode("utf-16-le") + b"\0\0", []
        u += b"\xff" * (-len(u) % 26)
        for k in range(len(u) // 26):
            p = u[k * 26:k * 26 + 26]
            out.insert(0, bytes([k + 1 | (0x40 if k == len(u) // 26 - 1 else 0)]) + p[:10] + b"\x0f\0" + bytes([x]) + p[10:22] + b"\0\0" + p[22:])
        day = 45 << 9 | 6 << 5 | 15
        out.append(s + bytes([attr, 0, 0]) + p16(0) + p16(day) + p16(day) + p16(c >> 16) + p16(10 << 11) + p16(day) + p16(c) + p32(n))
        return b"".join(b"\xe5" + e[1:] if dead else e for e in out)

    for i, (folder, name, data, dead, spots) in enumerate(files, 1):
        if folder not in boxes:
            c = v.take(4 if unit == 512 else 1)
            boxes[folder] = [c, b".          \x10" + bytes(14) + p16(c[0]) + bytes(4) + b"..         \x10" + bytes(20)]
            boxes[""][1] += short(folder, 16, c[0], 0, False, i)
            table.update(zip(c, c[1:] + [0xFFFFFFF]))
        spots = spots or v.take(v.many(data))
        v.put(spots, data)
        if not dead:
            table.update(zip(spots, spots[1:] + [0xFFFFFFF]))
        boxes[folder][1] += short(name, 32, spots[0], len(data), dead, i)
    for spots, body in boxes.values():
        if spots:
            v.put(spots, body)
        else:
            v.d[(keep + 2 * each) * 512:(keep + 2 * each) * 512 + len(body)] = body
    if wipe:
        table = {k: x for k, x in table.items() if k < (3 if bits == 32 else 2)}
        v.d[(keep + 2 * each) * 512:v.base + (3 if bits == 32 else 2) * unit] = bytes(v.base + (3 if bits == 32 else 2) * unit - (keep + 2 * each) * 512)
    for c, x in table.items():
        for k in (0, each):
            at = (keep + k) * 512 + c * bits // 8
            v.d[at:at + bits // 8] = p32(x)[:bits // 8]
    b = bytearray(512)
    b[:11], b[11:13], b[13], b[14:16], b[16], b[17:19], b[21], b[32:36], b[510:] = b"\xeb\x58\x90MSDOS5.0", p16(512), unit // 512, p16(keep), 2, p16(root), 0xF8, p32(size // 512), b"\x55\xaa"
    b[22 if bits == 16 else 36:24 if bits == 16 else 40] = p16(each) if bits == 16 else p32(each)
    if bits == 32:
        b[44:48], b[67:71] = p32(2), b"QHRO"
        v.d[6 * 512:7 * 512] = b
    v.d[:512] = b
    return v.d


def exfat(files, size=4 * MB, unit=4096):
    many, heap = size // unit, 64
    v = Paper(size, unit, heap * 512 - 2 * unit, 5)
    many -= heap * 512 // unit
    table, busy, boxes = {0: 0xFFFFFFF8, 1: 0xFFFFFFFF}, {2, 3, 4}, {"": [[4], b"\x81" + bytes(19) + p32(2) + p64((many + 7) // 8)]}

    def entry(name, attr, c, n, straight, dead):
        u = name.encode("utf-16-le")
        e = bytearray(32 * (2 + -(-len(u) // 30)))
        e[0], e[1], e[4:6], e[12:16], e[23], e[32], e[33], e[35] = 0x85, len(e) // 32 - 1, p16(attr), p32(45 << 25 | 6 << 21 | 15 << 16 | 10 << 11), 0x88, 0xC0, 3 if straight else 1, len(u) // 2
        e[40:48] = e[56:64] = p64(n)
        e[52:56] = p32(c)
        for i in range(2, len(e) // 32):
            e[32 * i], x = 0xC1, u[30 * (i - 2):30 * (i - 1)]
            e[32 * i + 2:32 * i + 2 + len(x)] = x
        e[2:4] = p16(U._sum16(e))
        if dead:
            e[::32] = bytes(x & 0x7F for x in e[::32])
        return bytes(e)

    for folder, name, data, dead, spots in files:
        if folder not in boxes:
            c = v.take(1)
            boxes[folder], busy = [c, b""], busy | set(c)
            boxes[""][1] += entry(folder, 16, c[0], unit, True, False)
        straight, spots = not spots, spots or v.take(v.many(data))
        v.put(spots, data)
        if not straight:
            table.update(zip(spots, spots[1:] + [0xFFFFFFFF]))
        if not dead:
            busy |= set(spots)
        boxes[folder][1] += entry(name, 32, spots[0], len(data), straight, dead)
    for spots, body in boxes.values():
        v.put(spots, body)
    v.put([2], _map(busy, many, 2))
    for c, x in table.items():
        v.d[24 * 512 + c * 4:24 * 512 + c * 4 + 4] = p32(x)
    b = bytearray(512)
    b[:11], b[72:80], b[80:84], b[84:88], b[88:92], b[92:96], b[96:100], b[100:104] = b"\xeb\x76\x90EXFAT   ", p64(size // 512), p32(24), p32(16), p32(heap), p32(many), p32(4), b"QHRO"
    b[108], b[109], b[110], b[510:] = 9, 3, 1, b"\x55\xaa"
    v.d[:512] = v.d[12 * 512:13 * 512] = b
    return v.d


def _map(busy, many, first=0):
    m = bytearray((many + 7) // 8)
    for c in busy:
        m[(c - first) // 8] |= 1 << (c - first) % 8
    return m


class Ntfs(Paper):
    """An NTFS disk with what is needed to read it."""

    def __init__(self, size=6 * MB):
        super().__init__(size, 4096, 0, 40)
        self.recs, self.n, self.busy = {}, 23, set(range(36))

    def attr(self, kind, body, name=""):
        q = name.encode("utf-16-le")
        at = 24 + len(q) + 7 & ~7
        n = at + len(body) + 7 & ~7
        return ((p32(kind) + p32(n) + bytes([0, len(name)]) + p16(24) + bytes(4) + p32(len(body)) + p16(at) + b"\0\0" + q).ljust(at, b"\0") + body).ljust(n, b"\0")

    def far(self, kind, runs, size, first=0, comp=0):
        out, was = b"", 0
        for c, n in runs:
            out += bytes([(3 if c >= 0 else 0) << 4 | 2]) + p16(n) + ((c - was).to_bytes(3, "little", signed=True) if c >= 0 else b"")
            was = c if c >= 0 else was
        many, at = sum(n for _, n in runs), 72 if comp else 64
        n = at + len(out) + 8 & ~7
        h = p32(kind) + p32(n) + b"\1\0" + p16(at) + p16(1 if comp else 0) + p16(0) + p64(first) + p64(first + many - 1) + p16(at) + p16(comp) + bytes(4) + p64(0 if first else many * 4096) + p64(size) * 2
        return (h.ljust(at, b"\0") + out).ljust(n, b"\0")

    def name(self, up, name, turn=1):
        q = name.encode("utf-16-le")
        return self.attr(0x30, p64(up | turn << 48) + wtime(WHEN) * 4 + bytes(24) + bytes([len(q) // 2, 1]) + q)

    def rec(self, n, attrs, flags, turn=1, base=0):
        body = b"".join(attrs) + b"\xff\xff\xff\xff" + bytes(4)
        x = bytearray(((b"FILE" + p16(48) + p16(3) + p64(0) + p16(turn) + p16(1) + p16(56) + p16(flags) + p32(56 + len(body)) + p32(1024) + p64(base) + bytes(4) + p32(n)).ljust(56, b"\0") + body).ljust(1024, b"\0"))
        x[48:50] = b"\7\1"
        for i in (1, 2):
            x[48 + 2 * i:50 + 2 * i], x[i * 512 - 2:i * 512] = x[i * 512 - 2:i * 512], b"\7\1"
        self.recs[n] = x

    def new(self):
        self.n += 1
        return self.n

    def folder(self, up, name, dead=False, turn=1):
        n = self.new()
        self.rec(n, [self.attr(0x10, wtime(WHEN) * 4 + bytes(16)), self.name(up, name, turn)], 2 if dead else 3, 2 if dead else 1)
        return n

    def file(self, up, name, data, dead=True, runs=None, comp=0, inside=False, split=False):
        n, std = self.new(), self.attr(0x10, wtime(WHEN) * 4 + bytes(16))
        end = (0 if dead else 1, 2 if dead else 1)
        if inside:
            self.rec(n, [std, self.name(up, name), self.attr(0x80, data)], *end)
            return
        if not runs:
            c = self.take(self.many(data))
            runs = [(c[0], len(c))]
        if not comp:
            self.put([c + i for c, m in runs for i in range(m)], data)
        if not dead:
            self.busy |= {c + i for c, m in runs for i in range(m)}
        size = len(data) if not comp else comp
        if split:                                               # its map in two records, and a list of where they are
            half, other = len(runs) // 2, self.new()
            first = sum(m for _, m in runs[:half])
            row = lambda at, r: p32(0x80) + p16(32) + b"\0\x1a" + p64(at) + p64(r | 1 << 48) + bytes(8)
            self.rec(other, [self.far(0x80, runs[half:], 0, first)], 0, 1, n | 1 << 48)
            self.rec(n, [std, self.attr(0x20, row(0, n) + row(first, other)), self.name(up, name), self.far(0x80, runs[:half], size)], *end)
        else:
            self.rec(n, [std, self.name(up, name), self.far(0x80, runs, size, comp=4 if comp else 0)], *end)

    def done(self):
        self.rec(0, [self.name(5, "$MFT"), self.far(0x80, [(4, 32)], 128 << 10)], 1)
        self.rec(5, [self.name(5, ".")], 3, 5)
        self.rec(6, [self.name(5, "$Bitmap"), self.far(0x80, [(36, 1)], len(self.d) // 4096 // 8)], 1)
        for n, x in self.recs.items():
            self.d[4 * 4096 + n * 1024:4 * 4096 + n * 1024 + 1024] = x
        self.put([36], _map(self.busy | {36}, len(self.d) // 4096))
        b = bytearray(512)
        b[:11], b[11:13], b[13], b[21], b[40:48], b[48:56], b[56:64], b[64], b[68], b[72:80], b[510:] = b"\xeb\x52\x90NTFS    ", p16(512), 8, 0xF8, p64(len(self.d) // 512 - 1), p64(4), p64(2), 246, 1, b"QHRONTFS", b"\x55\xaa"
        self.d[:512] = self.d[-512:] = b
        return self.d


def ext(files, size=4 * MB):
    """An ext4 disk of blocks of 1 KB, after deleting: the inodes are empty and only its notebook remembers them."""
    v = Paper(size, 1024, 0, 300)
    inode = lambda mode, n, runs, links=1, gone=0: (p16(mode) + bytes(2) + p32(n) + p32(WHEN) * 3 + p32(gone) + p16(0) + p16(links) + p32(0) + p32(0x80000) + bytes(4) + p16(0xF30A) + p16(len(runs)) + p16(4) + bytes(6)
                                                    + b"".join(p32(sum(m for _, m in runs[:i])) + p16(m) + p16(0) + p32(c) for i, (c, m) in enumerate(runs))).ljust(100, b"\0") + p32(7) + bytes(24)
    entry = lambda n, name, kind, last=0: (p32(n) + p16(last or 8 + len(name) + 3 & ~3) + bytes([len(name), kind]) + name).ljust(last or 8 + len(name) + 3 & ~3, b"\0")
    was, now, names, at = {}, {}, b"", 24
    for i, (name, data, runs) in enumerate(files, 13):
        if not runs:
            c = v.take(v.many(data))
            runs = [(c[0], len(c))]
        v.put([c + k for c, m in runs for k in range(m)], data)
        was[i], now[i] = inode(0x81A4, len(data), runs), inode(0x81A4, 0, [], 0, WHEN + 9)
        names += entry(i, name.encode(), 1)
        at += len(entry(i, name.encode(), 1))
    last = files[-1][0].encode()
    names = names[:-len(entry(1, last, 1))] + entry(12 + len(files), last, 1, 1024 - at + len(entry(1, last, 1)))
    fixed = {2: inode(0x41ED, 1024, [(40, 1)], 3), 8: inode(0x8180, 64 * 1024, [(100, 64)]), 12: inode(0x41ED, 1024, [(41, 1)], 2)}
    table = lambda more: b"".join({**fixed, **more}.get(n, bytes(128)) for n in range(1, 65))
    old, new, room = table(was), table(now), entry(12, b".", 2) + entry(2, b"..", 2)
    v.put([40], entry(2, b".", 2) + entry(2, b"..", 2) + entry(12, b"holidays", 2, 1000))
    v.put([41], entry(12, b".", 2) + entry(2, b"..", 2, 1012))
    v.put(range(5, 13), new)
    spots = [5 + i for i in range(8)] + [41]                    # the note 9: the table of inodes and the folder, before deleting
    tags = b"".join(q32(b) + bytes(2) + q16((2 if i else 0) | (8 if b == 41 else 0)) + (b"" if i else bytes(16)) for i, b in enumerate(spots))
    head = lambda kind, turn: q32(0xC03B3998) + q32(kind) + q32(turn)
    v.put([100], head(4, 0) + q32(1024) + q32(64) + q32(1) + q32(10) + q32(0))
    v.put([101], head(1, 9) + tags)
    v.put(range(102, 110), old)
    v.put([110], room + names)
    v.put([111], head(2, 9))
    v.put([3], _map(set(range(42)) | set(range(99, 163)) | set(range(size // 1024 - 1, 8192)), 8192))
    v.put([2], p32(3) + p32(4) + p32(5))
    b = bytearray(1024)
    b[0:4], b[4:8], b[20:24], b[32:36], b[36:40], b[40:44], b[56:58], b[76:80], b[84:88], b[88:90] = p32(64), p32(size // 1024), p32(1), p32(8192), p32(8192), p32(64), b"\x53\xef", p32(1), p32(11), p16(128)
    b[92:96], b[96:100], b[104:120], b[224:228] = p32(4), p32(0x42), b"QHRO" * 4, p32(8)
    v.put([1], b)
    return v.d


# ----------------------------------------------------------------------------------------------------------------------- the tests
def look(image, deep=False, want=lambda name: True):
    """What it finds in a disk: ({name: (row, what is inside)}, the notes)."""
    fd, path = tempfile.mkstemp(dir=str(TMP), suffix=".img")
    with open(fd, "wb") as f:
        f.write(image)
    disk = U.Disk(path)
    try:
        files, notes, _name, _mark = U.search(disk, want, deep, QUIET)
        out = {}
        for f in files:
            row = U.json.loads(U.json.dumps({k: (U.base64.b64encode(v).decode() if k == "text" else [x for r in v for x in r] if k == "runs" else v) for k, v in f.items() if k != "text" or v}))
            to = io.BytesIO()
            U.pour(disk, row, to, lambda n: None)
            out[(f["path"] + "/" + f["name"]).strip("/")] = f, to.getvalue()
        return out, {n["k"]: n["a"] for n in notes}
    finally:
        disk.close()
        os.remove(path)


class Reading(unittest.TestCase):
    def same(self, got, names, where=""):
        for n in names:
            self.assertIn(where + n, sorted(got))
            self.assertTrue(got[where + n][1] == THINGS[n], n)

    def test_fat(self):
        photo = THINGS["photo one.png"]
        for bits, unit in ((16, 512), (32, 1024)):
            with self.subTest(bits=bits):
                torn = [900 + i + (4 if i > 4 else 0) for i in range(-(-len(photo) // unit))]
                files = [("DCIM", n, d, True, torn if d is photo else None) for n, d in THINGS.items()] + [("DCIM", "alive.pdf", THINGS["bill.pdf"], False, None), ("", "between.bin", noise(4 * unit, 9), False, [905, 906, 907, 908]), ("", "lost.txt", noise(2000, 8), True, [905, 906, 907, 908])]
                got, notes = look(fat(files, bits))
                self.same(got, THINGS, "DCIM/")
                self.assertEqual((got["DCIM/photo one.png"][0]["whole"], got["DCIM/bill.pdf"][0]["whole"], got["DCIM/notes ñandú.txt"][0]["whole"]), ("yes", "yes", "maybe"))
                self.assertNotIn("DCIM/alive.pdf", got)
                self.assertEqual(notes, {"ud.over": {"n": 1}})
                self.assertEqual(time.localtime(got["DCIM/bill.pdf"][0]["when"])[:4], (2025, 6, 15, 10))
                got, notes = look(fat(files, bits, wipe=True), True)          # formatted: the names of its folder are still there
                self.same(got, [n for n in THINGS if n != "photo one.png"], "?/")

    def test_half_of_the_place_is_erased(self):
        """Windows does it in the big FAT32 ones. What is in none of the places it could be is not in the list, and it is said."""
        photo, far = THINGS["photo one.png"], 65536
        many = -(-len(photo) // 1024)
        at = {n: [far + first + i for i in range(many)] for n, first in (("here.png", 1000), ("under.png", 2000), ("blank.png", 3000))}
        disk = fat([("DCIM", n, photo, True, x) for n, x in at.items()] + [("", "alive.bin", noise(many * 1024, 9), False, at["under.png"])], 32, 72 * MB)
        for name in at:
            e = disk.index(b"\xe5" + name[1:-4].upper().encode() + b"~")
            self.assertEqual(bytes(disk[e + 20:e + 22]), b"\1\0")
            disk[e + 20:e + 22] = b"\0\0"
        base = disk.index(photo, disk.index(photo) + 1)                          # the first is «here»; «under» has another one on it
        disk[base:base + len(photo)] = bytes(len(photo))
        got, notes = look(disk)
        self.assertEqual({n: d == photo for n, (_f, d) in got.items()}, {"DCIM/here.png": True})
        self.assertEqual(notes, {"ud.over": {"n": 1}, "ud.empty": {"n": 1}})

    def test_exfat(self):
        torn = [600, 601, 605, 606, 620, 621, 622, 640]
        files = [("Card", n, d, True, torn[:-(-len(d) // 4096)] if n.startswith("IMG") else None) for n, d in THINGS.items()] + [("Card", "alive.png", png(9000, 50), False, None)]
        got, notes = look(exfat(files))
        self.same(got, THINGS, "Card/")
        self.assertEqual((len(got), notes), (len(THINGS), {}))
        self.assertEqual(got["Card/voice.wav"][0]["whole"], "yes")
        self.assertEqual(time.gmtime(got["Card/bill.pdf"][0]["when"])[:4], (2025, 6, 15, 8))
        image = exfat(files)
        image[:512] = bytes(512)                                 # without its start, there is a copy
        got, notes = look(image)
        self.same(got, THINGS, "Card/")
        self.assertEqual(notes, {"ud.start": {}})

    def test_kinds(self):
        """Asking only for photos says the same of each photo, even if what was written over it is not a photo."""
        photos, _ = U._wanted({"kinds": ["photo"]})
        for over, whole in (([], "yes"), ([("", "b.txt", noise(5000, 9), True, [6, 7])], "maybe")):
            for make in (exfat, lambda x: fat([(*f[:4], f[4] and [f[4][0] * 2]) for f in x], 32)):
                got, _ = look(make([("", "a.png", png(), True, None)] + over), want=photos)
                self.assertEqual([(n, f["whole"]) for n, (f, _) in got.items()], [("a.png", whole)])
        files = [("Card", n, d, True, None) for n, d in THINGS.items()]
        for deep in (False, True):
            full, _ = look(exfat(files), deep)
            for kind in ("photo", "video", "audio", "doc"):
                some, _ = look(exfat(files), deep, U._wanted({"kinds": [kind]})[0])
                self.assertEqual({n: f["whole"] for n, (f, _) in some.items()}, {n: f["whole"] for n, (f, _) in full.items() if U.KIND[U._ext(n)] == kind})

    def ntfs(self):
        v = Ntfs()
        ana = v.folder(v.folder(5, "Users", turn=5), "Ana")
        gone = v.folder(ana, "Old work", dead=True)
        for n, d in THINGS.items():
            torn = n.startswith("IMG")
            v.file(gone, n, d, runs=[(1200 + 3 * i, 1) for i in range(8)] if torn else None, split=torn)
        v.file(ana, "alive.jpg", jpg(9000, 60), dead=False)
        v.file(ana, "tiny.txt", b"a small secret", inside=True)
        v.file(ana, "holes.bin", b"A" * 4096 + bytes(40960) + b"B" * 5000, runs=[(1300, 1), (-1, 10), (1301, 2)])
        v.put([1310], bytes.fromhex("0bb08041") + bytes(2) + bytes.fromhex("fc0f") + bytes(2) + b"\x00\x00")
        return v, ana

    def test_ntfs(self):
        v, ana = self.ntfs()
        box = v.folder(v.folder(5, "$Recycle.Bin", turn=5), "S-1-5-21-1")
        card = lambda to: p64(2) + p64(9) + wtime(WHEN) + p32(len(to) + 1) + (to + "\0").encode("utf-16-le")
        v.file(box, "$RABC123.png", png(9000, 70))
        v.file(box, "$IABC123.png", card("C:\\Users\\Ana\\Wedding.png"), inside=True)
        got, notes = look(v.done())
        self.same(got, THINGS, "Users/Ana/Old work/")
        self.assertEqual({f["whole"] for f, _ in got.values()}, {"yes"})
        self.assertEqual(got["Users/Ana/tiny.txt"][1], b"a small secret")
        self.assertEqual(got["Users/Ana/holes.bin"][1], b"A" * 4096 + bytes(40960) + b"B" * 5000)
        self.assertEqual(got["Users/Ana/Wedding.png"][1], png(9000, 70))
        self.assertEqual((len(got), notes), (len(THINGS) + 3, {}))
        self.assertEqual(got["Users/Ana/Wedding.png"][0]["when"], WHEN)
        got, _ = look(v.d, want=lambda n: n.endswith(".png"))
        self.assertEqual(sorted(got), ["Users/Ana/Old work/photo one.png", "Users/Ana/Wedding.png"])

    def test_formatted(self):
        """An NTFS disk that was formatted as FAT: names and folders come from the index that is still there, loose."""
        v, _ = self.ntfs()
        image, new = v.done(), fat([], 32, len(v.d))
        end = 16 * 1024
        image[:end] = new[:end]
        image[-512:] = bytes(512)
        got, _ = look(image, True)
        found = [d for _, d in got.values()]
        for n in ("photo one.png", "bill.pdf", "My report.docx", "voice.wav", "party.mp4"):
            self.assertTrue(THINGS[n] in found, n)

    def test_packed(self):
        """What NTFS keeps compressed."""
        text = b"F# F# G A A G F# E D D E F# F# E E F# F# G A A G F# E D D E F# E D D E E F# D E F# G F# D E F# G F# E D E A F# F# G A A G F# E D D E F# E D D\0"
        packed = bytes.fromhex("38b08846232000204720410010a24701a045204400084501507900c045200524138805b4024a44ef0358028c091601484500be009e000401189000")      # Microsoft's own example
        self.assertEqual(U._unpack(packed, len(text)), text)
        with self.subTest("whatever it is given, it never fails"):
            for d in (packed, packed[:9], b"", b"\xff" * 40, bytes(40)):
                try:
                    self.assertEqual(len(U._unpack(d, len(text))), len(text))
                except ValueError:
                    pass
        self.assertEqual(U._unpack(p16(0xB000 | 3) + b"\x02a" + p16(4096 - 4), 4096), b"a" * 4096)
        self.assertEqual(U._unpack(p16(0x3000 | 4) + b"hello", 5), b"hello")
        v = Ntfs()
        body = b"a" * 4096 * 16 + b"b" * 4096 * 3
        v.put([500], (p16(0xB000 | 3) + b"\x02a" + p16(4096 - 4)) * 16)
        v.put([501], (p16(0xB000 | 3) + b"\x02b" + p16(4096 - 4)) * 3)
        v.file(5, "log.bin", b"", runs=[(500, 1), (-1, 15), (501, 1), (-1, 15)], comp=len(body))
        got, _ = look(v.done())
        self.assertEqual(got["?/log.bin" if "?/log.bin" in got else "log.bin"][1], body)

    def test_ext(self):
        torn = "IMG_0001.JPG"
        files = [(n, d, [(700, 10), (720, 20)] if n == torn else None) for n, d in THINGS.items()]
        image = ext(files)
        got, notes = look(image)
        self.same(got, THINGS, "holidays/")
        self.assertEqual((len(got), notes, {f["whole"] for f, _ in got.values()}), (len(THINGS), {}, {"yes"}))
        image[100 * 1024:164 * 1024] = bytes(64 * 1024)          # with the notebook empty there are no names, and it says so
        got, notes = look(image)
        self.assertEqual((got, list(notes)), ({}, ["ud.nolog"]))
        got, notes = look(image, True)
        found = [d for _, d in got.values()]
        self.assertEqual([n for n, d in THINGS.items() if d not in found], [torn, "notes ñandú.txt"])

    def test_shape(self):
        image, at = bytearray(noise(4096, 90) * 512), {}
        for i, (n, d) in enumerate(THINGS.items()):
            at[n] = 65536 + i * 131072
            image[at[n]:at[n] + len(d) + -len(d) % 512] = d + bytes(-len(d) % 512)
        image[1536 * 1024:1536 * 1024 + 9000] = png(20000, 93)[:9000]            # and one that lost its end
        got, notes = look(image, True)
        found = {d: f for f, d in got.values()}
        for n, d in THINGS.items():
            if not n.endswith(".txt"):
                self.assertTrue(d in found, n)
                self.assertEqual(found[d]["whole"], "yes", n)
        self.assertEqual(set(notes), {"ud.fs", "ud.alive"})
        self.assertIn("2021-07-04 10.20.30.jpg", sorted(got))
        self.assertNotEqual([f["whole"] for f, d in got.values() if d[:9000] == png(20000, 93)[:9000]], ["yes"])
        got, _ = look(image, True, U._wanted({"kinds": ["audio"]})[0])
        self.assertEqual([f["name"][-4:] for f, _ in got.values()], [".wav"])

    def test_ciphered(self):
        for start in (b"LUKS\xba\xbe\0\2", b"\xeb\x58\x90-FVE-FS-"):
            got, notes = look(start + noise(200000), True)
            self.assertEqual((got, notes), ({}, {"ud.crypt": {}}))

    def test_map(self):
        r = random.Random(5)
        d = bytes(r.choice((0, 0, 255, 255, r.randrange(256))) for _ in range(5000))
        bits = [d[i // 8] >> i % 8 & 1 for i in range(40000)]
        s = U.Space(None, [])
        s.at, s.size, s.pieces = lambda p, n: d[p:p + n], len(d), lambda a, b, n: (d[i:min(b, i + n)] for i in range(a, b, n))
        m = U.Bits(s, 39990)
        for _ in range(300):
            a, n = r.randrange(39000), r.randrange(1, 990)
            self.assertEqual(m.used(a, n), sum(bits[a:a + n]))
        self.assertEqual(m.used(39985, 20), sum(bits[39985:39990]) + 15)
        free = {i for a, n in m.holes() for i in range(a, a + n)}
        self.assertEqual({i for i in free if i < 39990}, {i for i in range(39990) if not bits[i]})

    def test_lies(self):
        """A disk full of lies: it may find nothing, but it never fails, and what it gives has the size it says."""
        photo = [("DCIM", n, d, True, None) for n, d in THINGS.items()]
        images, start, turn = [fat(photo), fat(photo, 32), exfat(photo), self.ntfs()[0].done(), ext([(n, d, None) for n, d in THINGS.items()])], time.monotonic(), 0
        while time.monotonic() - start < 2:
            r = random.Random(turn)
            image = bytearray(images[turn % len(images)][:2 * MB])
            spots = [i for i in range(0, 200 * 1024, 512) if any(image[i:i + 512])]
            for _ in range(r.randrange(1, 40)):
                at = r.choice(spots) + r.randrange(508)
                image[at:at + 4] = r.choice((bytes(4), b"\xff" * 4, p32(r.getrandbits(32)), bytes([r.randrange(256)]) + bytes(image[at + 1:at + 4])))
            with self.subTest(turn=turn):
                for f, d in look(image, True, lambda n, r=r: r.random() < .5)[0].values():
                    self.assertEqual(len(d), f["size"])
            turn += 1


class Saving(unittest.TestCase):
    """From the look to the files saved, with a small disk inside a file instead of a real one."""

    @classmethod
    def setUpClass(cls):
        cls.usb, cls.image = TMP / "usb", TMP / "disk.img"
        files = [("Trip", n, d, True, None) for n, d in THINGS.items()]
        cls.image.write_bytes(fat(files))
        bad = cls.usb / "$RECYCLE.BIN" / "S-1-5-21-9"
        bad.mkdir(parents=True)
        (bad / "$IAAAAAA.png").write_bytes(p64(2) + p64(9) + wtime(WHEN) + p32(20) + "E:\\Música\\boda.png\0".encode("utf-16-le"))
        (bad / "$RAAAAAA.png").write_bytes(png(9000, 80))
        if core.LINUX:
            can = cls.usb / f".Trash-{core.who()[0]}"
            (can / "files" / "Work" / "in").mkdir(parents=True)
            (can / "info").mkdir()
            (can / "files" / "Work" / "in" / "a.pdf").write_bytes(THINGS["bill.pdf"])
            (can / "files" / "door.txt").symlink_to("/etc/hostname")
            (can / "info" / "Work.trashinfo").write_text("[Trash Info]\nPath=my%20things/Work\nDeletionDate=2025-13-41T10:00:00\n")
        cls.part = {"id": "Q" if core.WIN else "disk98s1" if core.MAC else "loop98", "at": str(cls.usb), "fs": "vfat", "size": 0}
        cls.disk = {"id": "disk98" if core.MAC else "98" if core.WIN else "loop98", "state": "ok", "ssd": False, "usb": True, "parts": [cls.part]}
        cls.fakes = [mock.patch.object(disks, "part", lambda pid: (cls.disk, cls.part)), mock.patch.object(U, "_disk", lambda d, p: U.Disk(str(cls.image))), mock.patch.object(U, "_settle", lambda p: None), mock.patch.object(U, "_gentle", lambda: None)]
        if core.WIN:
            real = U._win_disks
            cls.fakes.append(mock.patch.object(U, "_win_disks", lambda v: {98} if v == "\\\\.\\Q:" else real(v)))
        for x in cls.fakes:
            x.start()

    @classmethod
    def tearDownClass(cls):
        for x in cls.fakes:
            x.stop()

    def refused(self, key, **args):
        with self.assertRaises(core.Refused) as e:
            U.save_action(QUIET, args)
        self.assertEqual(e.exception.key, key)

    def save(self, ids, to, scan=None):
        try:
            return U.save_action(QUIET, {"scan": scan or self.scan, "ids": ids, "to": str(to)})
        except core.Refused as e:
            if e.key == "err.samedisk" and not core.WIN and not CI:
                self.skipTest("the temporary folder is in a disk that cannot be told apart")
            raise

    def test_all(self):
        got = U.look_action(QUIET, {"part": self.part["id"], "kinds": ["all"], "deep": False})
        rows, self.scan = got["rows"], got["scan"]
        self.assertEqual((len(rows), got["more"], got["note"]), (len(THINGS) + (2 if core.LINUX else 1), 0, []))
        self.assertEqual([(r["name"], r["path"], r["kind"], r["when"]) for r in rows if r["from"] == "trash" and r["name"] != "a.pdf"], [("boda.png", "Música", "photo", WHEN)])
        if core.LINUX:
            self.assertEqual([r["path"] for r in rows if r["name"] == "a.pdf"], ["my things/Work/in"])
        self.assertEqual({r["kind"] for r in U.look_action(QUIET, {"part": "x", "kinds": ["video", "audio"]})["rows"]}, {"video", "audio"})
        self.assertEqual([r["name"] for r in U.look_action(QUIET, {"part": "x", "name": "REPORT"})["rows"]], ["My report.docx"])
        to = TMP / "saved"
        to.mkdir()
        done = self.save([r["id"] for r in rows] + [0, 9999, -1, True, "0", None], to)
        self.assertEqual((done["n"], done["failed"], done["hurt"], done["size"]), (len(rows), [], 0, sum(r["size"] for r in rows)))
        self.assertEqual(Path(done["to"]), to)
        for n, d in THINGS.items():
            f = to / "Trip" / n
            self.assertEqual(f.read_bytes(), d)
            self.assertEqual(time.localtime(f.stat().st_mtime)[:3], (2025, 6, 15))
            if not core.WIN:
                self.assertEqual((stat.S_IMODE(f.stat().st_mode), f.stat().st_uid), (0o600, core.who()[0]))
        self.assertEqual((to / "Música" / "boda.png").read_bytes(), png(9000, 80))
        one = next(r["id"] for r in rows if r["name"] == "bill.pdf")
        (to / "bill.pdf").write_bytes(b"mine")
        self.assertEqual(self.save([one], to)["n"], 1)           # it never writes over anything
        self.assertEqual(((to / "bill.pdf").read_bytes(), (to / "bill (2).pdf").read_bytes()), (b"mine", THINGS["bill.pdf"]))
        for key, args in (("err.unknown", {"scan": "../../x"}), ("err.unknown", {"ids": "0"}), ("err.nothing", {"ids": []}), ("err.nothing", {"ids": [9999]}), ("err.oldscan", {"scan": "0" * 16}),
                          ("err.nofile", {"to": "saved"}), ("err.nofile", {"to": None}), ("err.nofile", {"to": str(to / "no")}), ("err.nowrite", {"to": str(to / "bill.pdf")})):
            with self.subTest(args=args):
                self.refused(key, **{"scan": self.scan, "ids": [one], "to": str(to), **args})
        with mock.patch.object(U.Place, "free", lambda _: 5):
            self.refused("err.space", scan=self.scan, ids=[one], to=str(to))
        with mock.patch.dict(self.disk, state="bad"):
            self.refused("err.copyfirst", scan=self.scan, ids=[one], to=str(to))
            with self.assertRaises(core.Refused):
                U.look_action(QUIET, {"part": "x"})
        if not core.WIN:
            self.assertEqual(stat.S_IMODE((core.STATE / "undelete").stat().st_mode), 0o700)
            here = os.stat(str(to)).st_dev                      # never to the same disk it comes from
            name = U._name_of(here, str(to)) if core.LINUX else next((n for n in os.listdir("/dev") if n.startswith("disk") and os.stat("/dev/" + n).st_rdev == here), "")
            if name:
                with mock.patch.dict(self.part, id=name):
                    self.refused("err.samedisk", scan=self.scan, ids=[one], to=str(to))
        image = bytearray(self.image.read_bytes())              # something new was written over it since the search
        try:
            c = next(f for f in U.json.loads((core.STATE / "undelete" / (self.scan + ".json")).read_text())["files"] if f["name"] == "bill.pdf")["runs"][0]
            base = U.Fat(U.Disk(str(self.image)), bytes(image[:512]))
            at = 32 * 512 + (c - base.base) // base.unit * 2
            image[at:at + 2] = b"\xff\xff"
            base.disk.close()
            self.image.write_bytes(image)
            self.assertEqual(self.save([one], to)["hurt"], 1)
            image[39:43] = image[67:71] = b"OTRO"                # and then it was formatted
            self.image.write_bytes(image)
            self.refused("err.oldscan", scan=self.scan, ids=[one], to=str(to))
        finally:
            self.image.write_bytes(fat([("Trip", n, d, True, None) for n, d in THINGS.items()]))

    @unittest.skipIf(core.WIN, "links there need permission")
    def test_links(self):
        """A folder changed for a door to another place while saving: it does not go through."""
        to, other = TMP / "to", TMP / "other"
        to.mkdir()
        other.mkdir()
        (to / "Trip").symlink_to(other)
        got = U.look_action(QUIET, {"part": "x", "kinds": ["doc"]})
        ids = [r["id"] for r in got["rows"] if r["path"] == "Trip"] + [r["id"] for r in got["rows"] if r["name"] == "a.pdf"]
        if len(ids) < 4:                                        # with only one folder there is nothing to make inside
            with open(core.STATE / "undelete" / (got["scan"] + ".json"), encoding="utf-8") as f:
                book = U.json.load(f)
            book["files"][ids[0]]["path"] = "Else"
            with open(core.STATE / "undelete" / (got["scan"] + ".json"), "w", encoding="utf-8") as f:
                U.json.dump(book, f)
        done = self.save(ids, to, got["scan"])
        self.assertEqual((done["n"], len(done["failed"]), os.listdir(str(other))), (1, len(ids) - 1, []))

    def test_this_pc_by_the_way_of_the_network(self):
        for name in ("localhost", "LOCALHOST", "127.0.0.1", "127.0.0.9" if not core.MAC else "127.0.0.1", socket.gethostname(), socket.gethostname().upper() + "@SSL"):
            self.assertTrue(U._ours(name), name)
        for name in ("192.0.2.7", "2001-db8--7.ipv6-literal.net", "nobody.invalid", "x" * 80):
            self.assertFalse(U._ours(name), name)

    def test_names(self):
        for name, good in (("a/b:c?.txt", "a_b_c_.txt"), ("CON.jpg", "_CON.jpg"), ("..", "_"), ("x. ", "x"), ("", "_"), ("\ud83d.png", "_.png"), (".bashrc", ".bashrc"), ("á" * 300 + ".jpg", "á" * 88 + ".jpg")):
            self.assertEqual(U._clean(name), good)
        self.assertEqual(U._parts("../a//./?/b"), ("a", "b"))
        self.assertEqual(U._card(p64(1) + p64(5) + wtime(WHEN) + "C:\\a b\\ñ.txt\0junk".encode("utf-16-le")), ("\\a b\\ñ.txt", WHEN))
        self.assertEqual([U._card(b""), U._card(b"\2" * 40), U._note(b"[Trash Info]\n")], [None] * 3)


@unittest.skipUnless(CI, "only in GitHub: the system writes and deletes for real in a disk that lives in a file")
class Real(unittest.TestCase):
    def fill(self, at):
        box = Path(at) / "Trip"
        box.mkdir()
        for n, d in THINGS.items():
            (box / n).write_bytes(d)
        (box / "alive.pdf").write_bytes(THINGS["bill.pdf"] + b"\n")
        return box

    def empty(self, box):
        for n in THINGS:
            (box / n).unlink()

    def named(self, want, got):
        """FAT writes over the first letter of a short name when it deletes it, and nobody knows it any more: «_oice.wav»."""
        self.assertEqual([n for n in want if n not in got and re.sub(r"(^|/)[^/]([^/]*)$", r"\1_\2", n) not in got], [], sorted(got))

    def order(self, *cmd):
        r = subprocess.run([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        if r.returncode:
            self.skipTest(f"{cmd[:3]}: {r.stdout[-300:]!r}")
        return r.stdout.decode("utf-8", "replace")

    def check(self, got, least):
        good = [d for _, d in got.values()]
        kept = [n for n, d in THINGS.items() if d in good]
        self.assertGreaterEqual(len(kept), least, (kept, [(n, f["size"], f["whole"], f.get("from")) for n, (f, _) in got.items()]))
        self.assertLessEqual({"Trip/" + n for n in kept}, set(got), sorted(got))

    @unittest.skipUnless(core.LINUX, "")
    def test_linux(self):
        for make in ("mkfs.ext4 -q -F", "mkfs.ext3 -q -F", "mkfs.vfat -F 32", "mkfs.vfat -F 16"):
            with self.subTest(make=make):
                image, at = TMP / "real.img", TMP / "at"
                at.mkdir(exist_ok=True)
                with open(image, "wb") as f:
                    f.truncate(48 * MB)
                self.order(*make.split(), image)
                self.order("sudo", "mount", "-o", "loop" + (f",uid={os.getuid()},utf8" if "vfat" in make else ""), image, at)
                try:
                    if "ext" in make:
                        self.order("sudo", "chmod", "777", at)
                    box = self.fill(at)
                    self.order("sync")
                    self.empty(box)
                    self.order("sync")
                finally:
                    subprocess.run(["sudo", "umount", str(at)])
                self.check(look(image.read_bytes())[0], len(THINGS))

    @unittest.skipUnless(core.WIN, "")
    def test_windows(self):
        def everything(size):
            disk_now = U.Disk("\\\\.\\Q:", size)
            try:
                return b"".join(disk_now.pull(at, U.MB) for at in range(0, disk_now.size, U.MB))
            finally:
                disk_now.close()
        for kind in ("ntfs", "fat32", "exfat"):
            with self.subTest(kind=kind):
                disk, orders = TMP / f"{kind}.vhd", TMP / "orders.txt"
                orders.write_text(f'create vdisk file="{disk}" maximum=64 type=fixed\nattach vdisk\ncreate partition primary\nformat fs={kind} quick\nassign letter=Q\n')
                self.order("diskpart", "/s", orders)
                try:
                    box = self.fill("Q:\\")
                    U._settle({"id": "Q", "at": "Q:\\"})
                    self.empty(box)
                    d, p = disks.part("Q")
                    got = U.look_action(QUIET, {"part": "Q"})
                    names, sure = ({r["name"]: r[k] for r in got["rows"] if r["path"] == "Trip"} for k in ("id", "whole"))
                    lost = [n for n in THINGS if n not in names and "_" + n[1:] not in names]
                    if lost:        # Windows wrote on all of it before anybody looked: it is not in the list, and it says how many
                        now = everything(p["size"])
                        cards = [now[at:at + 1024] for at in range(0, len(now), 1024) if now[at:at + 4] == b"FILE" and now[at + 28:at + 32] == (1024).to_bytes(4, "little")] if kind == "ntfs" else None      # the diary of the disk has the same word, by chance in the same place
                        named = {n: [c for c in cards or () if n.encode("utf-16-le") in c[:int.from_bytes(c[24:28], "little")]] for n in lost}      # only what the card uses: after it there is some of the one before
                        known = [n for n in lost if cards is None or named[n]]        # the rest, not even that: its card in the list of the disk is of another file now
                        over = sum(n["a"]["n"] for n in got["note"] if n["k"] in ("ud.over", "ud.empty"))
                        self.assertEqual([n for n in lost if kind != "ntfs" and THINGS[n] in now], [], "it is there, and it was not found")
                        self.assertTrue(len(known) <= over and len(lost) < len(THINGS), (lost, {n: [c[:512].hex() for c in x] for n, x in named.items()}, sorted(names), got["note"]))
                        print(f"  {kind}: Windows wrote over all of {known}, and over the cards of {[n for n in lost if n not in known]}")
                    to = TMP / f"to-{kind}"
                    to.mkdir()
                    out = U.save_action(QUIET, {"scan": got["scan"], "ids": list(names.values()), "to": str(to)})
                    self.assertEqual(out["n"], len(names))
                    other = [n for n, x in THINGS.items() if n not in lost and (to / (n if n in names else "_" + n[1:])).read_bytes() != x]
                    if other:       # Windows writes on its own disk when it wants, and may have used the hole: then the data is nowhere, and it was not promised
                        all_of_it = everything(p["size"])
                        self.assertEqual([n for n in other if THINGS[n] in all_of_it], [], f"{other} {sure}")
                        self.assertLessEqual(sum(sure.get(n) == "yes" for n in other), out["hurt"], f"{other} {sure} {out}")        # and it says so
                        self.assertLess(len(other), 3)
                        print(f"  {kind}: Windows wrote over {other}")
                    with self.assertRaises(core.Refused) as e:
                        U.save_action(QUIET, {"scan": got["scan"], "ids": [0], "to": "Q:\\"})
                    self.assertEqual(e.exception.key, "err.samedisk")
                    for name in ("localhost", socket.gethostbyname(socket.gethostname())):       # this same PC, by the way of the network
                        there = rf"\\{name}\C$\Users\Public"
                        if os.path.isdir(there):
                            with self.assertRaises(core.Refused) as e:
                                U.save_action(QUIET, {"scan": got["scan"], "ids": [0], "to": there})
                            self.assertEqual(e.exception.key, "err.samedisk", there)
                finally:
                    orders.write_text(f'select vdisk file="{disk}"\ndetach vdisk\n')
                    subprocess.run(["diskpart", "/s", str(orders)], stdout=subprocess.DEVNULL)

    @unittest.skipUnless(core.MAC, "")
    def test_mac(self):
        for kind in ("MS-DOS FAT32", "ExFAT"):
            with self.subTest(kind=kind):
                image, at = TMP / "real.dmg", TMP / "at"
                self.order("hdiutil", "create", "-ov", "-size", "48m", "-fs", kind, "-volname", "KERNICE", image)
                at.mkdir(exist_ok=True)
                text = self.order("hdiutil", "attach", "-nobrowse", "-mountpoint", at, image)
                name = next(x.split()[0] for x in text.splitlines() if str(at) in x)
                try:
                    box = self.fill(at)
                    self.order("sync")
                    self.empty(box)
                    self.order("sync")
                    self.order("diskutil", "unmount", name)
                    disk = U.Disk(name.replace("/dev/", "/dev/r"), int(disks._plist(["diskutil", "info", "-plist", name])["Size"]))
                    try:
                        files = U.search(disk, lambda n: True, False, QUIET)[0]
                        self.named({"Trip/" + n for n in THINGS if n.isascii()}, {f["path"] + "/" + f["name"] for f in files})
                    finally:
                        disk.close()
                finally:
                    subprocess.run(["hdiutil", "detach", "-force", name], stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
