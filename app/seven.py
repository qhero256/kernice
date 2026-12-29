# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Opens .7z without any other program. Windows 10 does not know how to, and the one of Windows 11 trips over names in another alphabet.

What it does not know (PPMd, BCJ2, a password) raises Unknown, and whoever called tries with the programs of the system."""
from __future__ import annotations

import bz2
import io
import lzma
import struct
import zlib

MB = 1 << 20
MAGIC = b"7z\xbc\xaf\x27\x1c"
HEAD = 256 * MB         # no true index is bigger: it is only the names
TURN = {b"\x03\x03\x01\x03": lzma.FILTER_X86, b"\x04": lzma.FILTER_X86, b"\x03\x03\x02\x05": lzma.FILTER_POWERPC, b"\x05": lzma.FILTER_POWERPC,
        b"\x03\x03\x04\x01": lzma.FILTER_IA64, b"\x06": lzma.FILTER_IA64, b"\x03\x03\x05\x01": lzma.FILTER_ARM, b"\x07": lzma.FILTER_ARM,
        b"\x03\x03\x07\x01": lzma.FILTER_ARMTHUMB, b"\x08": lzma.FILTER_ARMTHUMB, b"\x03\x03\x08\x05": lzma.FILTER_SPARC, b"\x09": lzma.FILTER_SPARC}


class Unknown(Exception):
    """It is a good .7z, made in a way that is not read here."""


class Broken(ValueError):
    pass


class _Bytes(io.BytesIO):
    """The index, piece by piece. Asking for more than there is means it is broken."""

    def take(self, n):
        got = self.read(n)
        if len(got) != n:
            raise Broken("cut")
        return got

    def byte(self):
        return self.take(1)[0]

    def number(self):
        """1 to 9 bytes: as many as ones there are at the front of the first."""
        first, mask, n = self.byte(), 0x80, 0
        for i in range(8):
            if not first & mask:
                return n | (first & (mask - 1)) << (8 * i)
            n |= self.byte() << (8 * i)
            mask >>= 1
        return n

    def count(self):
        """How many there are of something: each one takes some room in the index, or it is a lie."""
        n = self.number()
        if n > self.getbuffer().nbytes:
            raise Broken("count")
        return n

    def bits(self, n):
        raw = self.take((n + 7) // 8)
        return [bool(raw[i >> 3] & 0x80 >> (i & 7)) for i in range(n)]

    def some(self, n):
        """Which ones have it: a byte that is not 0 says that all of them."""
        return [True] * n if self.byte() else self.bits(n)

    def sums(self, n):
        return [struct.unpack("<I", self.take(4))[0] if x else None for x in self.some(n)]


def _folder(b):
    """How a block was made: ([(method, its settings)], from the one that reads the file to the one that gives the data)"""
    made, ins, outs = [], 0, 0
    for _ in range(b.count()):
        flag = b.byte()
        way = b.take(flag & 15)
        a, z = (b.count(), b.count()) if flag & 0x10 else (1, 1)
        made.append((way, b.take(b.count()) if flag & 0x20 else b"", a, z))
        ins, outs = ins + a, outs + z
        if len(made) > 32 or ins > 64 or outs > 64:
            raise Broken("methods")
    pairs = [(b.count(), b.count()) for _ in range(outs - 1)]
    packed = ins - len(pairs)
    if packed > 1:
        for _ in range(packed):
            b.count()
    if any(a != 1 or z != 1 for _, _, a, z in made):       # several streams that mix (BCJ2)
        return {"way": None, "packed": packed, "outs": outs, "last": next((o for o in range(outs) if o not in {x for _, x in pairs}), 0)}
    if packed != 1:
        raise Broken("pairs")
    fed = dict(pairs)                        # input → the output it takes from
    at = next((i for i in range(ins) if i not in fed), None)
    back, way = {o: i for i, o in fed.items()}, []
    while at is not None and len(way) < len(made):
        way.append(at)
        at = back.get(at)
    if len(way) != len(made) or max(way) >= len(made):
        raise Broken("pairs")
    return {"way": [(made[i][0], made[i][1], i) for i in way], "packed": 1, "outs": outs, "last": way[-1]}


def _streams(b):
    """What there is in the file: (where the data begins, [size of each piece], [block])"""
    start, sizes, folders, kind = 0, [], [], b.number()
    if kind == 6:
        start, n = b.number(), b.count()
        while (kind := b.number()) != 0:
            if kind == 9:
                sizes = [b.number() for _ in range(n)]
            elif kind == 10:
                b.sums(n)
            else:
                raise Broken("pack")
        kind = b.number()
    if kind == 7:
        if b.number() != 11:
            raise Broken("folder")
        n = b.count()
        if b.byte():
            raise Unknown("external")
        folders = [_folder(b) for _ in range(n)]
        if b.number() != 12:
            raise Broken("sizes")
        for f in folders:
            f["sizes"] = [b.number() for _ in range(f["outs"])]
            f["size"], f["sum"] = f["sizes"][f["last"]], None
        while (kind := b.number()) != 0:
            if kind != 10:
                raise Broken("unpack")
            for f, s in zip(folders, b.sums(len(folders))):
                f["sum"] = s
        kind = b.number()
    for f in folders:
        f["files"] = [f["size"]]
        f["sums"] = [f["sum"]]
    if kind == 8:
        kind = b.number()
        if kind == 13:
            many = [b.count() for _ in folders]
            if sum(many) > b.getbuffer().nbytes + len(many):
                raise Broken("count")
            for f, n in zip(folders, many):
                f["files"] = [None] * n
            kind = b.number()
        for f in folders:                    # the last size of each block is not written: it is what is left
            n = len(f["files"])
            if n:
                each = [b.number() for _ in range(n - 1)] if kind == 9 else []
                if len(each) != n - 1 or sum(each) > f["size"]:
                    raise Broken("sizes")
                f["files"] = [*each, f["size"] - sum(each)]
        if kind == 9:
            kind = b.number()
        lost = sum(len(f["files"]) for f in folders if len(f["files"]) != 1 or f["sum"] is None)
        while kind != 0:
            if kind != 10:
                raise Broken("substreams")
            got = iter(b.sums(lost))
            for f in folders:
                f["sums"] = [f["sum"]] if len(f["files"]) == 1 and f["sum"] is not None else [next(got) for _ in f["files"]]
            kind = b.number()
        for f in folders:
            if len(f["sums"]) != len(f["files"]):
                f["sums"] = [None] * len(f["files"])
        kind = b.number()
    if kind != 0:
        raise Broken("streams")
    return start, sizes, folders


def _filter(way, props, size):
    """The way liblzma calls it. The memory it takes is never more than what is going to come out."""
    if way == b"\x03\x01\x01" and len(props) == 5 and props[0] < 225:
        d, room = props[0], struct.unpack("<I", props[1:])[0]
        return {"id": lzma.FILTER_LZMA1, "lc": d % 9, "lp": d // 9 % 5, "pb": d // 45, "dict_size": max(4096, min(room, size))}
    if way == b"\x21" and len(props) == 1 and props[0] <= 40:
        room = 0xFFFFFFFF if props[0] == 40 else (2 | props[0] & 1) << (props[0] // 2 + 11)
        return {"id": lzma.FILTER_LZMA2, "dict_size": max(4096, min(room, size))}
    raise Broken("settings")


def _from(raw, left):
    """The pieces of the file, as they are."""
    while left:
        got = raw.read(min(MB, left))
        if not got:
            raise Broken("cut")
        left -= len(got)
        yield got


def _pulled(tool, pieces):
    """What comes out of a decompressor, in pieces that never grow without end."""
    for p in pieces:
        while True:
            try:
                got = tool.decompress(p, MB)
            except OSError as e:       # what bz2 says of something broken
                raise Broken(str(e)) from None
            p = b""
            if got:
                yield got
            if tool.eof:
                return
            if tool.needs_input:
                break
            if not got:
                raise Broken("stuck")


def _deflated(pieces):
    z = zlib.decompressobj(-15)
    for p in pieces:
        while p and not z.eof:
            try:
                yield z.decompress(p, MB)
            except zlib.error as e:
                raise Broken(str(e)) from None
            p = z.unconsumed_tail


def _dressed(pieces):
    """The same data as LZMA2 without compressing: this way the filters of liblzma can be used alone, and they know where the end is."""
    first = True
    for p in pieces:
        for i in range(0, len(p), 65536):
            q = p[i:i + 65536]
            yield (b"\x01" if first else b"\x02") + struct.pack(">H", len(q) - 1) + q
            first = False
    yield b"\0"


def _cut(pieces, size):
    """Exactly what it said it would give: no more, and no less."""
    for p in pieces:
        if len(p) > size:
            p = p[:size]
        size -= len(p)
        if p:
            yield p
        if not size:
            return
    if size:
        raise Broken("short")


def _flow(f, raw, packed):
    """The data of a block, in pieces."""
    if f["way"] is None:
        raise Unknown("bcj2")
    out = _from(raw, packed)
    for way, props, i in f["way"]:
        size = f["sizes"][i]
        if way in (b"\x03\x01\x01", b"\x21"):
            out = _pulled(lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[_filter(way, props, size)]), out)
        elif way in TURN or way == b"\x03":
            one = {"id": TURN[way]} if way in TURN else {"id": lzma.FILTER_DELTA, "dist": (props[0] if props else 0) + 1}
            out = _pulled(lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[one, {"id": lzma.FILTER_LZMA2, "dict_size": 65536}]), _dressed(out))
        elif way == b"\x04\x02\x02":
            out = _pulled(bz2.BZ2Decompressor(), out)
        elif way == b"\x04\x01\x08":
            out = _deflated(out)
        elif way == b"\x06\xf1\x07\x01":
            raise Unknown("password")
        elif way != b"\0":
            raise Unknown(way.hex())
        out = _cut(out, size)
    return out


class _File:
    """One of the files that come one after another in the same block. It reads like any other, and at the end it checks that it is right."""

    def __init__(self, block, size, total):
        self.block, self.left, self.total, self.sum = block, size, total, 0

    def read(self, n):
        if not self.left:
            return b""
        if not self.block.kept:
            self.block.kept = next(self.block.flow, b"")
            if not self.block.kept:
                raise Broken("short")
        n = min(n, self.left)
        got, self.block.kept = self.block.kept[:n], self.block.kept[n:]
        self.left -= len(got)
        self.sum = zlib.crc32(got, self.sum)
        if not self.left and self.total is not None and self.sum != self.total:
            raise Broken("sum")
        return got


class _Block:
    def __init__(self, flow):
        self.flow, self.kept = iter(flow), b""


def _index(raw):
    """Where the names are. It can be compressed too, more than once."""
    raw.seek(0, 2)
    whole = raw.tell()
    raw.seek(0)
    head = raw.read(32)
    if len(head) < 32 or head[:6] != MAGIC:
        raise Unknown("not one")
    want, at, size, total = struct.unpack("<IQQI", head[8:32])
    if zlib.crc32(head[12:32]) != want or at + size + 32 > whole or size > HEAD:
        raise Broken("start")
    if not size:
        return None
    raw.seek(32 + at)
    text = raw.read(size)
    if zlib.crc32(text) != total:
        raise Broken("index")
    for _ in range(4):
        b = _Bytes(text)
        kind = b.number()
        if kind == 1:
            return b
        if kind != 23:
            break
        start, sizes, folders = _streams(b)
        if len(folders) != 1 or not sizes or folders[0]["size"] > HEAD:
            raise Broken("index")
        raw.seek(32 + start)
        text = b"".join(_flow(folders[0], raw, sizes[0]))
        if folders[0]["sum"] is not None and zlib.crc32(text) != folders[0]["sum"]:
            raise Broken("index")
    raise Broken("index")


def _names(b, n):
    text = b.read().decode("utf-16-le", "surrogatepass").split("\0")
    if len(text) < n:
        raise Broken("names")
    return text[:n]


def _listed(b):
    """[{name, folder, size, when, mode, link}], in the order the data comes"""
    n = b.count()
    empty, blank, names, whens, marks = [False] * n, [], None, [0] * n, [0] * n
    while (kind := b.number()) != 0:
        p = _Bytes(b.take(b.count()))
        if kind == 14:
            empty = p.bits(n)
        elif kind == 15:
            blank = p.bits(sum(empty))
        elif kind == 17:
            if p.byte():
                raise Unknown("external")
            names = _names(p, n)
        elif kind in (20, 21):
            has = p.some(n)
            if p.byte():
                raise Unknown("external")
            for i in range(n):
                if has[i] and kind == 20:
                    whens[i] = max(0, struct.unpack("<Q", p.take(8))[0] / 1e7 - 11644473600)
                elif has[i]:
                    marks[i] = struct.unpack("<I", p.take(4))[0]
    if names is None:
        raise Broken("names")
    rows, k = [], 0
    for i in range(n):
        folder = False
        if empty[i]:
            folder = not (blank[k] if k < len(blank) else False)
            k += 1
        mode = marks[i] >> 16 if marks[i] & 0x8000 else 0
        rows.append({"name": names[i], "folder": folder, "empty": empty[i], "when": whens[i], "mode": mode, "link": mode & 0o170000 == 0o120000 or bool(marks[i] & 0x400)})
    return rows


def walk(raw):
    """Each thing of the packet with what reads it, in order: (row, reader or None). Every reader is used up before asking for the next one."""
    b = _index(raw)
    if b is None:
        return
    start, sizes, folders, rows, kind = 0, [], [], [], b.number()
    if kind == 2:
        while b.number():
            b.take(b.count())
        kind = b.number()
    if kind == 3:
        raise Unknown("more")
    if kind == 4:
        start, sizes, folders = _streams(b)
        kind = b.number()
    if kind == 5:
        rows = _listed(b)
    for f in folders:             # what is not known is said before writing anything
        if f["way"] is None:
            raise Unknown("bcj2")
        for way, _, _ in f["way"]:
            if way == b"\x06\xf1\x07\x01":
                raise Unknown("password")
            if way not in TURN and way not in (b"\0", b"\x03", b"\x21", b"\x03\x01\x01", b"\x04\x01\x08", b"\x04\x02\x02"):
                raise Unknown(way.hex())

    def data():
        at, k = 32 + start, 0
        for f in folders:
            if k + f["packed"] > len(sizes):
                raise Broken("pieces")
            raw.seek(at)
            block = _Block(_flow(f, raw, sizes[k]))
            for size, total in zip(f["files"], f["sums"]):
                yield _File(block, size, total)
            at, k = at + sum(sizes[k:k + f["packed"]]), k + f["packed"]
    given = data()
    for r in rows:
        r["size"], one = 0, None
        if not r["empty"]:
            one = next(given, None)
            if one is None:
                raise Broken("fewer")
            r["size"] = one.left
        yield r, one
        while one and one.left:       # whoever did not want it leaves the next one waiting behind it
            one.read(MB)
