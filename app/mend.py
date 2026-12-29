# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Files that do not open any more: what is broken in each one, and a repaired copy next to it. The original is never touched.

What a file is, is looked at inside, not in its name. Photos are read piece by piece like a viewer does, so the good part is kept in its
place and the rest is left grey; documents get back the parts they lost; a video without its index gets a new one, with the help of
another video of the same camera or with what it carries inside. The copy is opened again before it is given for good: if it is not
right, there is no copy. What is no longer in the file cannot come back, and that is said."""
from __future__ import annotations

import base64
import bisect
import bz2
import contextlib
import functools
import io
import json
import os
import re
import shutil
import struct
import time
import zlib
from array import array
from xml.parsers import expat

import reach
from core import HOME, Refused, action, language, text

MB = 1 << 20
PAGE = 128 << 10
WHOLE = 256 * MB        # what is worked on in memory is never bigger than this
ROOM = 64 << 30         # and nobody opens more than this from a compressed file: past it, it is a trap

u16 = lambda b, at=0: int.from_bytes(b[at:at + 2], "big")   # noqa: E731
u32 = lambda b, at=0: int.from_bytes(b[at:at + 4], "big")   # noqa: E731
u64 = lambda b, at=0: int.from_bytes(b[at:at + 8], "big")   # noqa: E731
l32 = lambda b, at=0: int.from_bytes(b[at:at + 4], "little")   # noqa: E731

GOOD = {  # kind → the names it goes with; the first one is what a copy gets
    "jpg": (".jpg", ".jpeg", ".jpe", ".jfif"), "png": (".png", ".apng"), "gif": (".gif",), "bmp": (".bmp", ".dib"), "webp": (".webp",),
    "docx": (".docx", ".docm", ".dotx", ".dotm"), "xlsx": (".xlsx", ".xlsm", ".xltx", ".xltm"), "pptx": (".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"),
    "odt": (".odt", ".ott"), "ods": (".ods", ".ots"), "odp": (".odp", ".otp"), "epub": (".epub",), "apk": (".apk",), "jar": (".jar",), "zip": (".zip",),
    "pdf": (".pdf",), "mp3": (".mp3",), "wav": (".wav", ".wave"), "flac": (".flac",), "mp4": (".mp4", ".m4v", ".mov", ".m4a", ".m4b", ".3gp", ".3g2", ".qt"),
    "mkv": (".mkv", ".webm", ".mka"), "json": (".json", ".geojson", ".webmanifest"), "csv": (".csv", ".tsv"), "text": (".txt", ".md", ".log", ".srt", ".vtt", ".ini", ".sql", ".lrc"),
    "avi": (".avi",), "heic": (".heic", ".heif", ".avif"), "ole": (".doc", ".xls", ".ppt", ".msg", ".msi"), "7z": (".7z",), "rar": (".rar",), "gz": (".gz", ".tgz"), "xz": (".xz",),
    "ogg": (".ogg", ".oga", ".opus"), "exe": (".exe", ".dll")}
KIND = {e: k for k, es in GOOD.items() for e in es}
ZIPS = {"zip", "docx", "xlsx", "pptx", "odt", "ods", "odp", "epub", "apk", "jar"}


class Src:
    """A file read in pieces. What the disk cannot read comes as zeros: it is tried once, because insisting is what finishes a disk off."""

    def __init__(self, f, size=None):
        self.f, self.lo, self.page, self.holes = f, 0, b"", 0
        self.size = f.seek(0, 2) if size is None else size

    def pull(self, pos, n):
        try:
            self.f.seek(pos)
            return self.f.read(n)
        except OSError:
            out = bytearray()
            for p in range(pos, pos + n, 4096):
                bit = min(4096, pos + n - p)
                try:
                    if self.holes > 16 * MB:
                        raise OSError
                    self.f.seek(p)
                    out += self.f.read(bit).ljust(bit, b"\0")
                except OSError:
                    out += bytes(bit)
                    self.holes += bit
            return bytes(out)

    def at(self, pos, n):
        """n bytes from there: fewer at the end, none outside."""
        n = min(n, self.size - pos)
        if n <= 0 or pos < 0:
            return b""
        at = pos - self.lo
        if at < 0 or at + n > len(self.page):
            if n > PAGE // 2:
                return self.pull(pos, n)
            self.lo, self.page, at = pos, self.pull(pos, min(PAGE, self.size - pos)), 0
        return self.page[at:at + n]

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
        """(where, match) of each place that looks like that; `keep` is the longest it can be."""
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


class Job:
    """One file: what it is, what is wrong with it and what is said of its copy."""

    def __init__(self, path, ctx, s=None, ext=None):
        self.path, self.ctx, self.s, self.notes, self.kind, self.start, self.plan = path, ctx, s, {}, "", 0, None
        self.ext = os.path.splitext(path)[1].lower() if ext is None else ext
        self.plain = False      # a zip is only a zip, whatever it has inside
        self.deep = True        # read it whole; when there are many files, the last ones are looked at from outside
        self.fine = False       # nothing is wrong inside: at most its name
        self.extra = False      # it opens, but the copy will do better

    def note(self, key, **a):
        self.notes[key] = a

    def told(self):
        return [{"k": k, "a": a} for k, a in self.notes.items()]

    def bar(self, x):
        if self.ctx.stop.is_set():
            raise Refused("job.stopped")
        self.ctx.bar(x)

    def others(self, exts, limit=40):
        """Other files like this one in its folder, the closest in time first: they may be of the same camera. Not the copies made here."""
        if not self.path:
            return []
        stem, word = os.path.splitext(os.path.basename(self.path))[0] + " (", " (" + text("md.suffix", language())
        out = []
        with contextlib.suppress(OSError):
            mine = os.stat(self.path).st_mtime
            with os.scandir(os.path.dirname(self.path) or ".") as it:
                for n, e in enumerate(it):
                    if n > 20000:
                        break
                    if os.path.splitext(e.name)[1].lower() in exts and not e.name.startswith(stem) and word not in e.name and e.name != os.path.basename(self.path) and e.is_file():
                        s = e.stat()
                        if s.st_size > 1024:
                            out.append((abs(s.st_mtime - mine), e.path))
        return [p for _, p in sorted(out)[:limit]]


def _drip(z, d):
    """Opens a piece of something squeezed. If it breaks in the middle, it also gives what came before that."""
    while d and not z.eof:
        safe = z.copy()
        try:
            x = z.decompress(d, MB)
        except zlib.error:
            for step in (4096, 64, 1):
                while d:
                    last = safe.copy()
                    try:
                        x = safe.decompress(d[:step])
                    except zlib.error:
                        safe = last
                        break
                    if x:
                        yield x
                    d = d[step:]
            raise
        if x:
            yield x
        d = z.unconsumed_tail


def _pad(out, n):
    for i in range(0, n, MB):
        out.write(bytes(min(MB, n - i)))


def _copy(s, out, start, end, job=None):
    done = 0
    for d in s.pieces(start, end):
        out.write(d)
        done += len(d)
        if job:
            job.bar(.1 + .8 * done / max(1, end - start))


# -------------------------------------------------------------------------------------------------------------------- what it is
def _magic(s, at=0):
    h = s.at(at, 64)
    if h[:3] == b"\xff\xd8\xff":
        return "jpg"
    if h[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h[:2] == b"BM" and l32(h, 14) in (12, 40, 52, 56, 64, 108, 124):
        return "bmp"
    if h[:4] in (b"RIFF", b"RF64"):
        return {b"WEBP": "webp", b"WAVE": "wav", b"AVI ": "avi"}.get(h[8:12], "")
    if h[:4] == b"PK\3\4" or h[:4] == b"PK\5\6" and s.size < 70000:
        return "zip"
    if h[:5] == b"%PDF-":
        return "pdf"
    if h[:4] == b"fLaC":
        return "flac"
    if h[4:8] == b"ftyp":
        return "heic" if h[8:12] in (b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1", b"avif", b"avis") else "mp4"
    if h[4:8] in (b"moov", b"mdat", b"wide", b"pnot") or h[4:8] in (b"free", b"skip") and l32(h[3::-1]) <= s.size:
        return "mp4"
    for sig, k in ((b"\x1aE\xdf\xa3", "mkv"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "ole"), (b"7z\xbc\xaf\x27\x1c", "7z"), (b"Rar!\x1a\7", "rar"), (b"\x1f\x8b\x08", "gz"), (b"\xfd7zXZ\0", "xz"), (b"OggS", "ogg")):
        if h.startswith(sig):
            return k
    if h[:2] == b"MZ" and l32(h, 60) < s.size and s.at(at + l32(h, 60), 4) == b"PE\0\0":
        return "exe"
    if h[:3] == b"ID3" and len(h) > 10:
        end = at + _tag(h)
        return "flac" if s.at(end, 4) == b"fLaC" else "mp3"
    if _mp3(h) and mp3_chain(s, at, 3):
        return "mp3"
    return ""


HEADS = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n", "gif": b"GIF8", "pdf": b"%PDF-", "zip": b"PK\3\4", "flac": b"fLaC", "mkv": b"\x1aE\xdf\xa3"}


def sniff(s, ext):
    """(what it is, where it starts). The name only counts when the head is damaged."""
    k = _magic(s)
    if k:
        return k, 0
    want = KIND.get(ext, "")
    sig = HEADS.get("zip" if want in ZIPS else want)
    if sig:
        at = s.find(sig, 1, MB)
        if at > 0:
            return "zip" if want in ZIPS else want, at
    if want == "mp4":
        m = re.search(rb"\0\0\0[\x08-\x80]ftyp", s.at(0, MB))
        if m:
            return want, m.start()
    if want in ("wav", "webp"):
        for m in re.finditer(b"RIFF(?=....(WAVE|WEBP))", s.at(1, MB), re.S):
            if m[1] == {"wav": b"WAVE", "webp": b"WEBP"}[want]:
                return want, m.start() + 1
    if want in ("", "text", "json", "csv") and _is_text(s):
        return want or "text", 0
    return "zip" if want in ZIPS else want, 0


def _is_text(s):
    d = s.at(0, 65536)
    return bool(d) and sum(d.count(bytes([c])) for c in (*range(1, 9), *range(14, 27), *range(28, 32), 127)) <= len(d) // 200 and d.count(0) < len(d) * .6


def _empty(s):
    """Is it only filler? A sample first; all of it only if the sample says so."""
    for p in (0, s.size // 2, max(0, s.size - 4096)):
        if s.at(p, 4096).strip(b"\0") and s.at(p, 4096).strip(b"\xff"):
            return False
    first = s.at(0, 1)
    return all(d.count(first) == len(d) for d in s.pieces(0, WHOLE))


def _noise(s):
    """Does it look encrypted or like pure noise from its first byte?"""
    d = s.at(0, 65536)
    return len(d) >= 4096 and len(zlib.compress(d, 1)) >= len(d)


# ---------------------------------------------------------------------------------------------------------------------------- jpg
@functools.lru_cache(maxsize=8)
def _huff(book, ac):
    """The table of a code for 16 bits at a time: one symbol, and as many as fit (bits | places << 8 | end << 16). None if it is not a code."""
    one, at = array("I"), 16
    for size in range(1, 17):
        for v in book[at:at + book[size - 1]]:
            r, n = v >> 4, v & 15
            if not ac:
                e = size | v << 8 if v < 12 else 0
            elif n:
                e = size + n | (r + 1) << 8 if n < 11 else 0
            else:
                e = size | 16 << 8 if r == 15 else size | 1 << 16 if r == 0 else 0
            one.extend([e] * (1 << (16 - size)))
        at += book[size - 1]
    if at != len(book) or len(one) > 65536 or not len(one):
        return None
    one.extend([0] * (65536 - len(one)))
    if not ac:
        return one, one
    many = array("I", bytes(4 * 65536))
    for w in range(65536):
        p = places = end = 0
        while p < 16 and not end:
            e = one[w << p & 65535]
            if not e or p + (e & 255) > 16:
                break
            p, places, end = p + (e & 255), places + (e >> 8 & 255), e >> 16
        many[w] = p | places << 8 | end << 16 if p else one[w]
    return one, many


def _mcus(d, p, end, blocks, total, tops, pred, marks, trace):
    """Reads units of the picture from the bit p on. Gives (how many good ones, where the last good one ended, where it failed or -1)."""
    for n in range(total):
        q = p
        for c, dc, one, many in blocks:
            i = p >> 3
            w = (d[i] << 16 | d[i + 1] << 8 | d[i + 2]) >> 8 - (p & 7) & 65535
            e = dc[w]
            if not e:
                return n, q, p
            p += e & 255
            size = e >> 8
            if size:
                i = p >> 3
                v = ((d[i] << 16 | d[i + 1] << 8 | d[i + 2]) >> 8 - (p & 7) & 65535) >> 16 - size
                p += size
                pred[c] += v if v >> size - 1 else v - (1 << size) + 1
                if not -tops[c] <= pred[c] <= tops[c]:
                    return n, q, p
            k = 1
            while k < 64:
                i = p >> 3
                w = (d[i] << 16 | d[i + 1] << 8 | d[i + 2]) >> 8 - (p & 7) & 65535
                e = many[w]
                a = k + (e >> 8 & 255)
                if a > 63 and (a > 64 or e >> 16):
                    e = one[w]
                    a = k + (e >> 8 & 255)
                    if a > 64:
                        return n, q, p
                if not e:
                    return n, q, p
                p += e & 255
                if e >> 16:
                    break
                k = a
        if p > end:
            return n, q, -1
        marks.append(q)
        trace.extend(pred)
    return total, p, -1


STD = [bytes.fromhex(x) for x in (  # the codes nearly every camera uses: they are in the standard
    "0000010501010101010100000000000000000102030405060708090a0b", "0100030101010101010101010000000000000102030405060708090a0b",
    "1000020103030204030505040400000" "17d01020300041105122131410613516107227114328191a1082342b1c11552d1f02433627282090a161718191a25262728292a3435363738393a434445464748494a535455565758595a636465666768696a737475767778797a838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae1e2e3e4e5e6e7e8e9eaf1f2f3f4f5f6f7f8f9fa",
    "1100020102040403040705040400010277000102031104052131061241510761711322328108144291a1b1c109233352f0156272d10a162434e125f11718191a262728292a35363738393a434445464748494a535455565758595a636465666768696a737475767778797a82838485868788898a92939495969798999aa2a3a4a5a6a7a8a9aab2b3b4b5b6b7b8b9bac2c3c4c5c6c7c8c9cad2d3d4d5d6d7d8d9dae2e3e4e5e6e7e8e9eaf2f3f4f5f6f7f8f9fa")]
SOF = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
SEGMENT = re.compile(rb"\xff\xd8\xff|\xff[\xc0-\xc3\xc4-\xc7\xc9-\xcb\xcd-\xcf\xda\xdb\xdd\xe0-\xef\xfe]")
PASS = re.compile(rb"\xff[^\0\xd0-\xd7\xff]")


def _books(d):
    """The codes inside a DHT: [(which, its table)], or None if it is not one."""
    out, at = [], 0
    while at < len(d):
        n = 17 + sum(d[at + 1:at + 17])
        if at + n > len(d) or d[at] & 0xEC or not _huff(d[at + 1:at + n], d[at] >> 4 == 1):
            return None
        out.append((d[at], d[at + 1:at + n]))
        at += n
    return out or None


def _segment(s, at, end):
    """How long is the piece that starts there, or 0 if it is not a sound one."""
    h = s.at(at, 4)
    if len(h) < 4 or h[0] != 255 or not 0xC0 <= h[1] <= 0xFE or 0xD0 <= h[1] <= 0xD9:
        return 0
    m, n = h[1], u16(h, 2)
    if n < 2 or at + 2 + n > end:
        return 0
    d = s.at(at + 4, n - 2)
    if m == 0xDB:
        i = 0
        while i < len(d) and d[i] & 0xEC == 0 and i + 65 + 64 * (d[i] >> 4) <= len(d):
            i += 65 + 64 * (d[i] >> 4)
        good = i == len(d) > 0
    elif m == 0xC4:
        good = bool(_books(d))
    elif m in SOF:
        good = len(d) >= 9 and 1 <= d[5] <= 4 and len(d) == 6 + 3 * d[5] and d[0] in (8, 12) and u16(d, 3) and all(1 <= x >> 4 <= 4 and 1 <= x & 15 <= 4 for x in d[7::3])
    elif m == 0xDA:
        good = len(d) >= 6 and 1 <= d[0] <= 4 and len(d) == 4 + 2 * d[0] and d[-3] <= 63 and d[-2] <= 63
    else:
        good = n == 4 if m == 0xDD else True
    return n + 2 if good else 0


def _parts(s, at, end):
    """What comes before the pixels: ([(mark, piece)], where the pixels start or -1, was anything unreadable)."""
    out, lost = [], False
    while at < end:
        h = s.at(at, 2)
        if h in (b"\xff\xff", b"\xff\xd8"):
            at += 1 if h[1] == 255 else 2
            continue
        n = _segment(s, at, end)
        if n and (h[1] == 0xDA or s.at(at + n, 1) == b"\xff"):
            out.append((h[1], s.at(at + 4, n - 4)))
            at += n
            if h[1] == 0xDA:
                return out, at, lost
            continue
        lost, skip, found = True, 0, -1
        for pos, m in s.scan(SEGMENT, at + 1, min(end, at + 32 * MB)):
            if pos < skip:
                continue
            if len(m[0]) == 3:      # a small picture inside the big one: over it
                skip = s.find(b"\xff\xd9", pos, end) + 2
                skip = pos + 3 if skip < 2 else skip
                continue
            n = _segment(s, pos, end)
            if n and (m[0][1] == 0xDA or s.at(pos + n, 1) == b"\xff") and not (0xE0 <= m[0][1] and n < 16):
                found = pos
                break
        if found < 0:
            break
        at = found
    return out, -1, lost


def _frame(parts):
    """What it takes to read the pixels: (blocks of a unit, ceilings, units in all, units in a row, every how many it starts again, codes)."""
    quant, books, sof, sos, every = {}, {}, None, None, 0
    for m, d in parts:
        if m == 0xDB:
            i = 0
            while i < len(d):
                wide = d[i] >> 4
                quant[d[i] & 15] = u16(d, i + 1) if wide else d[i + 1]
                i += 65 + 64 * wide
        elif m == 0xC4:
            books.update(_books(d) or [])
        elif m == 0xDD:
            every = u16(d)
        elif m in SOF:
            sof = (m, d)
        elif m == 0xDA:
            sos = d
    if not sof or not sos or sof[0] not in (0xC0, 0xC1) or sof[1][0] != 8 or not u16(sof[1], 1):
        return None
    d = sof[1]
    high, wide = u16(d, 1), u16(d, 3)
    comps = {d[6 + 3 * i]: (d[7 + 3 * i] >> 4, d[7 + 3 * i] & 15, d[8 + 3 * i]) for i in range(d[5])}
    if sos[0] != len(comps) or any(sos[1 + 2 * i] not in comps for i in range(sos[0])):
        return None
    alone = len(comps) == 1
    across, down = (1, 1) if alone else (max(c[0] for c in comps.values()), max(c[1] for c in comps.values()))
    blocks, codes, tops = [], [], []
    for n in range(sos[0]):
        h, v, q = comps[sos[1 + 2 * n]]
        t = sos[2 + 2 * n]
        dc, ac = books.get(t >> 4), books.get(16 | t & 15)
        if not dc or not ac:
            return None
        for _ in range(1 if alone else h * v):
            blocks.append((n, _huff(dc, False)[0], *_huff(ac, True)))
            codes.append((n, dc, ac))
        tops.append(1200 // max(1, quant.get(q, 1)) + 4)
    row = -(-wide // (8 * across))
    total = row * -(-high // (8 * down))
    return (blocks, tops, total, row, every, codes) if len(blocks) <= 10 and total <= 1 << 22 else None


def _code(book, want):
    code, at = 0, 16
    for size in range(1, 17):
        for v in book[at:at + book[size - 1]]:
            if v == want:
                return format(code, f"0{size}b")
            code += 1
        at += book[size - 1]
        code <<= 1
    return None


def _flat(codes, jump=()):
    """A unit of a plain colour, as text of ones and zeros. `jump`: how much each colour changes first."""
    out, jump = [], dict(enumerate(jump))
    for c, dc, ac in codes:
        v = jump.pop(c, 0)
        size = abs(v).bit_length()
        a, b = _code(dc, size), _code(ac, 0)
        if a is None or b is None:
            return None
        out += [a, format(v if v > 0 else v + (1 << size) - 1, f"0{size}b") if size else "", b]
    return "".join(out)


def _bits(d, a, b):
    """The bits a…b as a number."""
    if b <= a:
        return 0
    return (int.from_bytes(d[a >> 3:(b + 7) >> 3], "big") >> (-b & 7)) & ((1 << (b - a)) - 1)


def _join(d, head, fill, tail):
    """Pixels written again: what is good before, plain units, what is good after."""
    n = head + len(fill) + tail[1] - tail[0]
    x = _bits(d, 0, head) << len(fill) | (int(fill, 2) if fill else 0)
    x = x << (tail[1] - tail[0]) | _bits(d, *tail)
    pad = -n & 7
    return ((x << pad) | ((1 << pad) - 1)).to_bytes((n + pad) >> 3, "big").replace(b"\xff", b"\xff\0")


def _again(j, d, at, end, frame, wait=40):
    """Where the good part starts again after a damage: (first bit, last bit, units, colours). The proof is the end: its last unit has to
    finish exactly where the pixels finish."""
    blocks, tops, total = frame[0], [2 * t for t in frame[1]], frame[2]
    clock = time.monotonic() + wait
    while at < end and time.monotonic() < clock:
        if j.ctx.stop.is_set():
            raise Refused("job.stopped")
        marks, trace = array("Q"), array("h")
        n, q, bad = _mcus(d, at, end, blocks, total, tops, [0] * len(tops), marks, trace)
        if n >= 4 and 0 <= end - q < 8 and _bits(d, q, end) in (0, (1 << (end - q)) - 1):
            return at, q, n, trace
        at = bad if bad > at and n > 60 else at + 8
    return None


def _middle(x):
    return sorted(x)[len(x) // 2] if x else 0


def _pixels(j, frame, raw, fix, lost=False, wait=40):
    """(good units, units in all, the pixels written again or None if they are right). `lost`: the start of the pixels is not there."""
    blocks, tops, total, row, every, codes = frame
    none, c = [0] * len(tops), len(tops)
    if every:
        bits = re.split(rb"\xff([\xd0-\xd7])", raw)
        rows = [(None, bits[0])] + [(bits[k][0] - 0xD0, bits[k + 1]) for k in range(1, len(bits), 2)]
        good, out, same, plain = 0, [], True, _flat(codes)
        want = -(-total // every)
        if lost:
            del rows[0]
            rows = [(None, x) for _, x in rows[-want:]]

        def grey(size):
            return _join(b"", 0, plain * size, (0, 0)) if plain else b""
        if lost:
            same, out = False, [grey(every)] * (want - len(rows))
        for mark, data in rows:
            i = len(out)
            if i >= want:
                break
            gone = (mark - (i - 1)) % 8 if mark is not None else 0
            if 0 < gone < 4:
                same = False
                out += [grey(min(every, total - x * every)) for x in range(i, min(want, i + gone))]
                i = len(out)
                if i >= want:
                    break
            size = min(every, total - i * every)
            d = data.rstrip(b"\xff").replace(b"\xff\0", b"\xff")
            marks, trace = array("Q"), array("h")
            n, q, _bad = _mcus(d + bytes(4096), 0, len(d) * 8, blocks, size, tops, none[:], marks, trace)
            good += n
            if n == size:
                out.append(data)
                continue
            same = False
            if not fix:
                out.append(b"")
                continue
            first = _flat(codes, [-x for x in trace[(n - 1) * c:n * c]] if n else ())
            out.append(_join(d, q, first + plain * (size - n - 1), (0, 0)) if first and plain else _join(d, q, "", (0, 0)))
        if len(rows) > want:        # there is more picture than this size says
            good = good * want // len(rows)
        elif same and len(out) == want:
            return total, total, None
        out += [grey(min(every, total - x * every)) for x in range(len(out), want)] if fix else []
        return good, total, b"".join(p + (bytes([255, 0xD0 + n % 8]) if n < len(out) - 1 else b"") for n, p in enumerate(out))
    d = re.sub(rb"\xff[\xd0-\xd7]", b"", raw).rstrip(b"\xff").replace(b"\xff\0", b"\xff")
    end, d = len(d) * 8, d + bytes(4096)
    marks, trace = array("Q"), array("h")
    n, q, bad = (0, 0, 0) if lost else _mcus(d, 0, end, blocks, total, tops, none[:], marks, trace)
    if n == total and end - q < 512 and not lost:
        return total, total, None
    if not fix:
        return min(n, total - 1), total, b""
    from_ = max(bad, 0)
    hole = re.search(rb"\0{64,}|\xff{64,}", d[:end >> 3])
    if hole and (hole.start() * 8 < q or n == total):
        while n and marks[n - 1] > hole.start() * 8 - 1:
            n -= 1
        n = max(0, n - 1)
        q, from_ = marks[n] if n < len(marks) else q, hole.end() * 8
    elif n == total:
        n -= 1
        q = marks[n]
        bad = -1
    tail = _again(j, d, from_, end, frame, wait) if bad >= 0 or hole else None
    plain = _flat(codes)
    if tail and tail[2] < total:
        a, b, k, late = tail
        while n and n + k > total - 1:
            n -= 1
            q = marks[n]
        jump = []
        for x in range(c):
            diffs = []
            for i in range(min(row, k)):
                up = total - k + i
                up -= row * -(-(up - n + 1) // row)
                if 0 <= up < n:
                    diffs.append(trace[up * c + x] - late[i * c + x])
            jump.append(_middle(diffs) if diffs else -_middle(late[x:4 * row * c:c]))
        gap = total - n - k
        old = trace[(n - 1) * c:n * c] if n else none
        if gap == 1:
            fill = _flat(codes, [y - x for x, y in zip(old, jump)])
        else:
            one, last = _flat(codes, [-x for x in old]), _flat(codes, jump)
            fill = one + plain * (gap - 2) + last if one and last and plain else None
        if fill:
            return n + k, total, _join(d, q, fill, (a, b))
    first = _flat(codes, [-x for x in trace[(n - 1) * c:n * c]] if n else ())
    fill = first + plain * (total - n - 1) if first and plain and n < total else ""
    return n, total, _join(d, q, fill, (0, 0))


def _picture(s, start, end=None):
    """A whole JPEG that is right from there: (its end, its pixels), or None."""
    end = end or s.size
    parts, pix, lost = _parts(s, start, end)
    if pix < 0 or lost:
        return None
    sof = next((d for m, d in parts if m in SOF), None)
    stop = s.find(b"\xff\xd9", pix, end)
    if not sof or stop < 0:
        return None
    return stop + 2, u16(sof, 1) * u16(sof, 3), _frame(parts), pix


def _preview(j, after):
    """The biggest whole picture among the small ones a photo carries inside."""
    best, skip = None, 0
    for n, (pos, _m) in enumerate(j.s.scan(re.compile(rb"\xff\xd8\xff"), after)):
        if n > 60:
            break
        if pos < skip:
            continue
        p = _picture(j.s, pos)
        if p and p[2] and p[1] >= 64 * 64 and (not best or p[1] > best[2]):
            raw = j.s.at(p[3], min(WHOLE, p[0] - 2 - p[3]))
            good, total, _ = _pixels(j, p[2], raw, False)
            if good == total:
                best = (pos, p[0], p[1])
                skip = p[0]
    return best


def _donor(j, parts, pix, last):
    """The pieces that are missing, from another photo of the same camera. It is proved: the pixels have to be readable with them."""
    s, seen = j.s, 0
    start = pix if pix >= 0 else last
    stop = s.find(b"\xff\xd9", start)
    raw = s.at(start, min(WHOLE, (stop if stop > 0 else s.size) - start))
    best = None
    mine = {m for m, _ in parts}
    for path in j.others(GOOD["jpg"]):
        with contextlib.suppress(OSError, Refused):
            with open(path, "rb") as f:
                theirs, at, lost = _parts(Src(f), 0, os.path.getsize(path))
            if at < 0 or lost or not _frame(theirs):
                continue
            seen += 1
            sized = any(m in SOF for m in mine)
            merged = [p for p in parts if p[0] != 0xDA] + [p for p in theirs if (p[0] in (0xDB, 0xC4, 0xDD, 0xEE) and p[0] not in mine) or (p[0] in SOF and not sized)] + ([p for p in parts if p[0] == 0xDA] or [p for p in theirs if p[0] == 0xDA])
            frame = _frame(merged)
            if not frame or any(b[1] is None for b in frame[0]):
                continue
            good, total, _ = _pixels(j, frame, raw, pix < 0, pix < 0, 2)
            if good == total:
                return merged, good, seen
            if good > total * .02 and (not best or good / total > best[1]):
                best = merged, good / total
            if seen >= 12:
                break
    return (best[0], best[1], seen) if best else (None, 0, seen)


def look_jpg(j):
    s, start = j.s, j.start
    if start:       # the picture found first may be only the small one inside a big one that lost its head
        p = _picture(s, start)
        if p and s.size - p[0] > 2 * (p[0] - start) and _parts(s, p[0], s.size)[0]:
            start = p[0]
        elif s.at(0, start).strip(b"\0"):
            j.note("md.junk")
        else:
            j.note("md.head")
    parts, pix, lost = _parts(s, start, s.size)
    have, sof = {m for m, _ in parts}, next((p for p in parts if p[0] in SOF), None)
    headless = s.at(start, 3) != b"\xff\xd8\xff"
    if lost or headless:
        j.note("md.head")
    plan = j.plan = {"parts": parts, "pix": pix, "start": start, "donor": False}
    if sof and pix >= 0 and 0xDB in have and 0xC4 not in have and sof[0] != 0xC2:
        parts[-1:-1] = [(0xC4, b"".join(STD))]
        j.note("md.head")
        have.add(0xC4)
    if not sof or pix < 0 or 0xDB not in have or 0xC4 not in have:
        j.note("md.head")
        if not s.at(max(0, start), MB).strip(b"\0") and _empty(s):
            return "hopeless"
        after = start
        for m, d in parts:
            at = s.find(bytes([255, m]) + (len(d) + 2).to_bytes(2, "big") + d[:16], start)
            after = max(after, at + 4 + len(d))
        while s.at(after, 4096) and not s.at(after, 4096).strip(b"\0"):
            after += 4096
        merged, _share, seen = _donor(j, parts, pix, after)
        if merged:
            plan.update(parts=merged, donor=True, pix=pix if pix >= 0 else after, lost=pix < 0)
            return "broken"
        plan["small"] = _preview(j, 0)
        if plan["small"]:
            j.note("md.onlysmall")
            return "broken"
        j.note("md.needphoto" if not seen else "md.nophoto")
        return "hopeless"
    if sof[0] not in (0xC0, 0xC1) or not _frame(parts):
        return _look_passes(j, sof)
    stop = s.find(b"\xff\xd9", pix)
    plan["stop"] = stop
    if stop < 0:
        j.note("md.cut")
    if j.deep and s.size - pix < WHOLE:
        raw = s.at(pix, (stop if stop > 0 else s.size) - pix)
        good, total, _ = _pixels(j, _frame(parts), raw, False)
        if good < total and stop > 0:       # those two bytes may be there by chance, inside the damage
            more = s.find(b"\xff\xd9", stop + 2)
            if more > 0 and s.at(stop + 2, 2)[:1] != b"\xff" and s.at(stop + 2, 64).strip(b"\0"):
                g2, _, _ = _pixels(j, _frame(parts), s.at(pix, more - pix), False)
                if g2 > good:
                    good, plan["stop"] = g2, more
        if good < total and stop > 0:
            j.note("md.inside")
        plan["good"] = good / total
        if good == total and stop < 0:
            return "broken"
        if good < total * .02:
            plan["small"] = _preview(j, start + 2)
    return "broken" if j.notes else "ok"


def _look_passes(j, sof):
    """A photo that is drawn in several passes: which ones are whole."""
    s, plan = j.s, j.plan
    at, comps = plan["pix"], sof[1][5]
    cover, last = [p[1][0] * (p[1][-2] - p[1][-3] + 1) for p in plan["parts"] if p[0] == 0xDA][0], plan["pix"]
    plan["stop"], plan["passes"], done = -1, True, 0
    for pos, m in s.scan(PASS, plan["pix"]):
        if pos < at:
            continue
        done += cover
        cover = 0
        if m[0][1] == 0xD9:
            plan["stop"] = last = pos
            break
        n = _segment(s, pos, s.size)
        if not n:
            last = pos
            break
        at = last = pos + n
        if m[0][1] == 0xDA:
            d = s.at(pos + 4, n - 4)
            cover = d[0] * (d[-2] - d[-3] + 1) if d[-1] < 16 else 0
    else:
        last = s.size
        done += cover // 2
    plan["last"], plan["good"] = last, min(1, done / (64 * comps))
    hole = next((p for p, _ in s.scan(re.compile(rb"\0{512,}"), plan["pix"], last, 1024)), -1) if j.deep else -1
    if hole >= 0:
        j.note("md.inside")
        plan["last"], plan["stop"], plan["good"] = hole, -1, min(.9, plan["good"] * (hole - plan["pix"]) / max(1, last - plan["pix"]))
    elif plan["stop"] < 0:
        j.note("md.cut")
    return "broken" if j.notes else "ok"


def fix_jpg(j, out):
    s, plan = j.s, j.plan
    if plan.get("small") and plan.get("good", 0) < .02:
        a, b, _ = plan["small"]
        _copy(s, out, a, b)
        j.note("md.small")
        return 5
    out.write(b"\xff\xd8")
    for m, d in plan["parts"]:
        out.write(bytes([255, m]) + (len(d) + 2).to_bytes(2, "big") + d)
    if plan.get("passes"):
        last = plan["last"]
        _copy(s, out, plan["pix"], last)
        out.write(b"\xff\xd9")
        if plan["stop"] < 0:
            j.note("md.detail")
        return max(1, min(99, round(plan["good"] * 100))) if plan["stop"] < 0 else 100
    stop = plan["stop"] if "stop" in plan else s.find(b"\xff\xd9", plan["pix"])
    raw = s.at(plan["pix"], min(WHOLE, (stop if stop > 0 else s.size) - plan["pix"]))
    good, total, new = _pixels(j, _frame(plan["parts"]), raw, True, plan.get("lost", False))
    out.write(raw if new is None else new)
    out.write(b"\xff\xd9")
    if stop > 0 and good == total:
        _copy(s, out, stop + 2, s.size)      # what some cameras put after the photo
    if plan["donor"]:
        j.note("md.fromphoto")
    if good < total:
        j.note("md.grey")
    return max(0, min(100 if good == total else 99, round(good * 100 / total)))


# ----------------------------------------------------------------------------------------------------------- png, gif, bmp, webp
PNGS = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"tEXt", b"zTXt", b"iTXt", b"bKGD", b"pHYs", b"sBIT", b"sPLT", b"hIST", b"tIME", b"eXIf",
        b"acTL", b"fcTL", b"fdAT", b"cICP", b"mDCV", b"cLLI", b"iDOT", b"vpAg", b"orNT"}
SAMPLES = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}


def _head_ok(d):
    return len(d) == 13 and 0 < u32(d) < 1 << 24 and 0 < u32(d, 4) < 1 << 24 and d[9] in SAMPLES and d[8] in ((1, 2, 4, 8, 16) if d[9] == 0 else (1, 2, 4, 8) if d[9] == 3 else (8, 16)) \
        and d[10] == d[11] == 0 and d[12] < 2


def _head(d, crc):
    """A header with one byte wrong: its own sum says which one."""
    if zlib.crc32(b"IHDR" + d) == crc and _head_ok(d):
        return d, True
    for i in range(13):
        for v in range(256):
            t = d[:i] + bytes([v]) + d[i + 1:]
            if zlib.crc32(b"IHDR" + t) == crc and _head_ok(t):
                return t, True
    return (d, False) if _head_ok(d) else (None, False)


def _sum(s, at, n):
    c = 0
    for d in s.pieces(at, at + n):
        c = zlib.crc32(d, c)
    return c


def look_png(j):
    s, at = j.s, j.start
    if at:
        j.note("md.junk")
    if s.at(at, 8) != HEADS["png"]:
        j.note("md.head")
        at = max(0, s.find(b"IHDR", at, at + 4096) - 4)        # a byte may be missing before: some programs change the ends of the lines
    else:
        at += 8
    marks = re.compile(b"|".join(sorted(PNGS)))
    chunks, head, ended, twist = [], None, False, 0     # (name, where, how many, is it right; None if it is cut)
    while at < s.size:
        n, name = u32(s.at(at, 4)), s.at(at + 4, 4)
        known = name in PNGS or name.isalpha() and name.isascii() and name[2:3].isupper()
        whole = known and at + 12 + n <= s.size and n < 1 << 31
        good = whole and (not j.deep and name not in (b"IHDR", b"PLTE") or _sum(s, at + 4, n + 4) == u32(s.at(at + 8 + n, 4)))
        if name == b"IHDR" and not head:
            head = _head(s.at(at + 8, 13), u32(s.at(at + 21, 4)))
            if not head[0]:
                break
            good, n = good and n == 13, 13
        if good:
            chunks.append((name, at + 8, n, True))
            at += 12 + n
            if name == b"IEND":
                ended = True
                break
            continue
        if whole and (at + 12 + n >= s.size - 12 or s.at(at + 16 + n, 4) in PNGS):      # only its sum or its bytes are wrong
            j.note("md.inside")
            chunks.append((name, at + 8, n, False))
            at += 12 + n
            ended = ended or name == b"IEND"
            if ended:
                break
            continue
        follow = -1
        for pos, _m in s.scan(marks, at + 8):
            n2 = u32(s.at(pos - 4, 4))
            if pos - 4 + 12 + n2 <= s.size and _sum(s, pos, n2 + 4) == u32(s.at(pos + 4 + n2, 4)):
                follow = pos - 4
                break
            twist += 1
            if twist > 2000:
                break
        stop = follow if follow >= 0 else s.size
        if follow >= 0:
            j.note("md.inside")
        if known and stop - at > 8:
            chunks.append((name, at + 8, max(0, stop - at - 8 - (4 if follow >= 0 else 0)), False if follow >= 0 else None))
        elif chunks and chunks[-1][0] == b"IDAT" and stop > at:
            chunks.append((b"IDAT", at, stop - at, False))
        if follow < 0:
            break
        at = follow
    if not ended:
        j.note("md.cut")
    if not head or not head[0]:
        if j.kind == "png":
            j.note("md.head")
        return "hopeless"
    data = [c for c in chunks if c[0] == b"IDAT"]
    if not data:
        j.note("md.cut")
        return "hopeless"
    j.plan = {"head": head[0], "chunks": chunks, "data": data, "ended": ended}
    if j.deep and not j.notes:
        rows, high, clean, _, _ = _rows(j, None)
        if not rows:
            j.note("md.gone")
            return "hopeless"
        if rows < high or not clean:
            j.note("md.inside")
    return "broken" if j.notes else "ok"


def _line(head):
    """Bytes of each row of a PNG, its filter included. When it is drawn in passes, all of them."""
    wide, high, bits = u32(head), u32(head, 4), head[8] * SAMPLES[head[9]]
    if not head[12]:
        return [1 + (wide * bits + 7) // 8] * high if high < 1 << 20 else None
    out = []
    for x, y, dx, dy in ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2)):
        w, h = (wide - x + dx - 1) // dx, (high - y + dy - 1) // dy
        if w > 0 and h > 0:
            out += [1 + (w * bits + 7) // 8] * h
    return out


def _rows(j, out):
    """Opens the pixels up to where they can be read. Gives (rows, rows in all, were they right, bytes,
    rows before the first damage); writes them again if `out`."""
    s, plan = j.s, j.plan
    lines = _line(plan["head"])
    if not lines or sum(lines) > ROOM >> 4:
        raise Refused("err.big")
    need, got, row, left, clean = sum(lines), 0, 0, bytearray(), True
    z, first, pack, sure, check = zlib.decompressobj(-15), True, zlib.compressobj(6), None, 1

    def take(d):
        nonlocal row, got, clean, check
        check = zlib.adler32(d, check)
        left.extend(d)
        got += len(d)
        i = 0
        while row < len(lines) and i + lines[row] <= len(left):
            if left[i] > 4:
                clean = False
                left[i] = 0
            i += lines[row]
            row += 1
        if out and i:
            out.put(pack.compress(bytes(left[:i])))
        del left[:i]
    total, seen = sum(c[2] for c in plan["data"]), 0
    try:
        for _name, at, n, good in plan["data"]:
            hole = next((p for p, _ in s.scan(re.compile(rb"\0{48,}"), at, at + n)), at + n // 2) if good is False else 0
            for d in s.pieces(at, at + n, 256 << 10):
                if first:
                    if len(d) < 2:
                        continue
                    d, first = d[2:], False
                j.bar(min(.9, seen / max(1, total)))
                if hole and sure is None:       # half a step at most: the damage is somewhere in here
                    if hole - at > len(d):
                        hole -= len(d)
                    else:
                        d, rest = d[:hole - at], d[hole - at:]
                        for x in _drip(z, d):
                            if got < need:
                                take(x)
                        sure, d = row, rest
                for x in _drip(z, d):
                    if got >= need:
                        break
                    take(x)
                seen += 256 << 10
            if z.eof or got >= need:
                break
    except zlib.error:
        clean = False
    done = row
    if z.eof and got == need and len(z.unused_data) >= 4 and u32(z.unused_data) == check:
        sure = None         # its own sum says everything is right: only the outside was damaged
    elif z.eof and sure is None and got == need and len(z.unused_data) >= 4:
        clean, sure = False, row // 2
    if out:
        if row < len(lines) and left:       # the row it was cut in: what there is of it
            take(bytes(lines[row] - len(left)))
        while row < len(lines):
            size = 0
            while row < len(lines) and size < MB:
                size += lines[row]
                row += 1
            out.put(pack.compress(bytes(size)))
        out.put(pack.flush(), True)
    return done, len(lines), clean and (z.eof or got >= need) and sure is None, got, done if sure is None else min(sure, done)


class _Idat:
    def __init__(self, out):
        self.out, self.d = out, bytearray()

    def put(self, d, last=False):
        self.d += d
        while len(self.d) > MB or last and self.d:
            _chunk(self.out, b"IDAT", bytes(self.d[:MB]))
            del self.d[:MB]


def _chunk(out, name, d):
    out.write(len(d).to_bytes(4, "big") + name + d + zlib.crc32(name + d).to_bytes(4, "big"))


def fix_png(j, out):
    s, plan = j.s, j.plan
    rows, high, clean, got, sure = _rows(j, None)
    head = plan["head"]
    out.write(HEADS["png"])
    _chunk(out, b"IHDR", head)
    before = {c[0]: c for c in plan["chunks"] if c[3]}
    moves = b"acTL" in before and clean and rows == high and all(c[3] for c in plan["chunks"])
    if b"acTL" in before and not moves:
        j.note("md.still")
    if head[9] == 3 and b"PLTE" not in before:
        near = next((c for c in plan["chunks"] if c[0] == b"PLTE" and c[2] % 3 == 0 and c[2] <= 768), None)
        n = 1 << head[8]
        _chunk(out, b"PLTE", s.at(near[1], near[2]) if near else bytes(v for i in range(n) for v in [i * 255 // (n - 1)] * 3))
        j.note("md.colors")
    past = same = False
    for name, at, n, good in plan["chunks"]:
        if name in (b"IHDR", b"IEND") or not good and name != b"IDAT" or name in (b"acTL", b"fcTL", b"fdAT") and not moves:
            continue
        if name == b"IDAT":
            if clean and rows == high:      # the pixels are right: as they were, with their sums done again
                for d in s.pieces(at, at + n):
                    _chunk(out, b"IDAT", d)
            elif not past:
                _rows(j, _Idat(out))
            past = same = True
        elif n < 64 * MB and not (past and name in (b"PLTE", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT")):
            _chunk(out, name, s.at(at, n))
    _chunk(out, b"IEND", b"")
    if sure < rows:
        j.note("md.after")
    elif rows < high:
        j.note("md.rows")
    return 0 if not same or not got else 100 if clean and rows == high and "md.still" not in j.notes else max(1, min(99, sure * 100 // high))


def _lzw(d, least, want):
    """Goes over the codes of a frame without drawing it: (pixels there are, where the bits end, size of the next code)."""
    clear = 1 << least
    first = [1] * clear + [0, 0]
    sizes, size, last, got, p, end = first[:], least + 1, 0, 0, 0, len(d) * 8
    x, have, i = 0, 0, 0
    while got < want:
        if have < size:
            if p + size > end:
                break
            x |= int.from_bytes(d[i:i + 4], "little") << have
            i, have = i + 4, have + 32
        code = x & (1 << size) - 1
        if code == clear:
            sizes, last = first[:], 0
        elif code == clear + 1:
            break
        else:
            n = sizes[code] if code < len(sizes) else last + 1 if code == len(sizes) and last else 0
            if not n:
                break
            got += n
            if last and len(sizes) < 4096:
                sizes.append(last + 1)
            last = n
        x, have, p = x >> size, have - size, p + size
        size = least + 1 if code == clear else size + 1 if len(sizes) == 1 << size and size < 12 else size
    return got, p, size


def _filled(d, least, want):
    """The codes of a frame up to where they are right, and the rest in one plain colour."""
    got, p, size = _lzw(d, least, want)
    x, clear = int.from_bytes(d[:(p + 7) // 8], "little") & (1 << p) - 1, 1 << least
    x, p, step, bits = x | clear << p, p + size, least + 1, bytearray()
    bits += x.to_bytes(p // 8 + 1, "little")
    x, have = bits.pop(), p % 8
    for n in range(max(0, want - got)):
        for code in (clear, 0) if n and n % (clear - 2 or 1) == 0 else (0,):
            x |= code << have
            have += step
        while have > 7:
            bits.append(x & 255)
            x, have = x >> 8, have - 8
    x |= clear + 1 << have
    bits += x.to_bytes((have + step + 7) // 8, "little")
    return min(got, want), bytes(bits)


def _blocks(s, at, end):
    """The pieces of 255 a GIF is made of: (the data in one, where they end or -1)."""
    out, size = [], 0
    while at < end and size < 64 * MB:
        n = s.at(at, 1)[0]
        if not n:
            return b"".join(out), at + 1
        out.append(s.at(at + 1, n))
        at, size = at + 1 + n, size + n
    return b"".join(out), -1


def look_gif(j):
    """Goes over the frames one by one. The plan is what to copy, or [where, where its codes start, pixels] for a frame to redo."""
    s, at = j.s, j.start
    if at:
        j.note("md.junk")
    h = s.at(at, 13)
    if h[:6] not in (b"GIF87a", b"GIF89a"):
        j.note("md.head")
        if len(h) < 13 or not (u16(h[7:5:-1]) and u16(h[9:7:-1])):
            return "hopeless"
    if len(h) < 13:
        j.note("md.cut")
        return "hopeless"
    deep = j.deep and s.size < 12 * MB
    start = at + 13
    at = start + (3 << (h[10] & 7) + 1 if h[10] & 128 else 0)
    steps, frames, lost, lead, ended = [(start, at)], 0, 0, at, False
    while True:
        b = s.at(at, 10)
        if b[:1] == b";":
            ended = True
            steps.append((lead, at))
            break
        frame = b[:1] == b"," and len(b) == 10
        if not frame and (b[:1] != b"!" or len(b) < 2):
            j.note("md.cut" if at + 10 >= s.size else "md.inside")
            break
        body = at + 10 + (3 << (b[9] & 7) + 1 if b[9] & 128 else 0) if frame else at + 1
        least, want = s.at(body, 1)[0] if s.at(body, 1) else 0, (b[5] | b[6] << 8) * (b[7] | b[8] << 8) if frame else 0
        if frame and (not 2 <= least <= 8 or not 0 < want < 1 << 25):
            j.note("md.cut" if body + 1 >= s.size else "md.inside")
            break
        d, end = _blocks(s, body + 1, s.size)
        if end < 0:
            j.note("md.cut")
        if frame:
            frames += 1
            if end < 0 or deep and _lzw(d, least, want)[0] < want:
                j.note("md.inside" if end > 0 else "md.cut")
                lost += 1
                if end > 0 or frames == 1:
                    steps += [(lead, body + 1), [body + 1, least, want]]
                    lead = end if end > 0 else s.size
                else:
                    frames -= 1
        if end < 0:
            break
        at = end
        if frame and lead < at:
            steps.append((lead, at))
            lead = at
        if frames % 16 == 0:
            j.bar(at / s.size)
    j.plan = {"head": b"GIF89a" + h[6:], "steps": steps, "frames": frames, "lost": lost, "ended": ended}
    return "ok" if not j.notes else "broken" if frames else "hopeless"


def fix_gif(j, out):
    s, plan, there, want = j.s, j.plan, 0, 0
    out.write(plan["head"])
    for step in plan["steps"]:
        if isinstance(step, tuple):
            _copy(s, out, *step)
            continue
        got, d = _filled(_blocks(s, step[0], s.size)[0], *step[1:])
        there, want = there + got, want + step[2]
        out.write(b"".join(bytes([len(d[i:i + 255])]) + d[i:i + 255] for i in range(0, len(d), 255)) + b"\0")
        j.note("md.rows")
    out.write(b";")
    if not want:
        if plan["lost"]:
            j.note("md.frames", n=plan["frames"])
        return min(99, plan["steps"][-1][1] * 100 // s.size) if plan["lost"] else 100
    whole = plan["frames"] - sum(isinstance(x, list) for x in plan["steps"])
    return min(99, max(1, round(100 * (whole + there / want * (plan["frames"] - whole)) / plan["frames"])))


def look_bmp(j):
    s, at = j.s, j.start
    h = s.at(at, 138)
    size = l32(h, 14)
    if len(h) < 54 or size not in (40, 52, 56, 108, 124):
        j.note("md.head")
        return "unknown" if size == 12 and len(h) > 26 else "hopeless"
    wide, high, bits, how = l32(h, 18), int.from_bytes(h[22:26], "little", signed=True), h[28], l32(h, 30)
    if not 0 < wide < 1 << 20 or not 0 < abs(high) < 1 << 20 or bits not in (1, 4, 8, 16, 24, 32) or how not in (0, 3, 1, 2, 6):
        j.note("md.head")
        return "hopeless"
    colors = min(l32(h, 46) or 1 << bits, 1 << bits) if bits <= 8 else 0
    first = 14 + size + 4 * colors + ((16 if how == 6 else 12) if how in (3, 6) and size == 40 else 0)
    pixels = l32(h, 10)
    data = (wide * bits + 31) // 32 * 4 * abs(high) if how in (0, 3, 6) else max(0, s.size - at - first)
    right = first <= pixels <= first + 65536 and (pixels + data <= s.size - at or pixels == first)
    pixels = pixels if right else first
    if h[:2] != b"BM" or not right:
        j.note("md.head")
    if pixels + data > s.size - at:
        j.note("md.cut")
    j.plan = {"head": b"BM" + (pixels + data).to_bytes(4, "little") + h[6:10] + pixels.to_bytes(4, "little"), "pixels": pixels, "data": data}
    return "broken" if j.notes else "ok"


def fix_bmp(j, out):
    s, at, p = j.s, j.start, j.plan
    out.write(p["head"])
    end = min(s.size, at + p["pixels"] + p["data"])
    _copy(s, out, at + 14, end, j)
    miss = p["pixels"] + p["data"] - (end - at)
    if miss > 0:
        _pad(out, miss)
        j.note("md.rows")
    return max(0, min(99 if miss > 0 else 100, 100 - miss * 100 // max(1, p["data"])))


def look_webp(j):
    s, at = j.s, j.start
    if s.at(at, 4) != b"RIFF" or s.at(at + 8, 4) != b"WEBP":
        j.note("md.head")
    if at:
        j.note("md.junk")
    end, size, at, parts, found = j.start + 8 + l32(s.at(j.start + 4, 4)), s.size, at + 12, [], set()
    while at + 8 <= size:
        name, n = s.at(at, 4), l32(s.at(at + 4, 4))
        if name not in (b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP", b"EXIF", b"XMP "):
            if parts and at >= end:     # something else glued behind
                break
            j.note("md.inside" if parts else "md.head")
            break
        parts.append((name, at + 8, n))
        found.add(name)
        at += 8 + n + (n & 1)
        if at > size + 1:
            j.note("md.cut")
    if not found & {b"VP8 ", b"VP8L", b"ANMF"}:
        j.note("md.cut")
        return "hopeless"
    if end != at and not j.notes and end + 1 != at:
        j.note("md.sizes")
    j.plan = parts
    return "broken" if j.notes else "ok"


def fix_webp(j, out):
    s, parts, frames = j.s, j.plan, sum(p[0] == b"ANMF" for p in j.plan)
    name, at, n = parts[-1]
    miss = max(0, at + n - s.size)
    if miss > 60 * s.size:                      # that size is a lie
        return 0
    if miss and (frames > 1 or name in (b"EXIF", b"XMP ", b"ICCP")):        # the last frame is not whole: without it
        parts = parts[:-1]
        if name == b"ANMF":
            j.note("md.frames", n=frames - 1)
    elif miss:
        j.note("md.rows")
    out.write(b"RIFF" + (4 + sum(8 + n + (n & 1) for _, _, n in parts)).to_bytes(4, "little") + b"WEBP")
    for name, at, n in parts:
        d = s.at(at, min(64, n))
        if name == b"VP8X" and len(d) >= 10:
            have = {p[0] for p in parts}
            d = bytes([d[0] & ~((0 if b"EXIF" in have else 8) | (0 if b"XMP " in have else 4) | (0 if b"ICCP" in have else 32))]) + d[1:]
            out.write(name + n.to_bytes(4, "little") + d[:n])
        else:
            out.write(name + n.to_bytes(4, "little"))
            _copy(s, out, at, at + n)
            _pad(out, at + n - s.size)
        if n & 1:
            out.write(b"\0")
    return max(1, 99 - miss * 100 // max(1, s.size + miss)) if miss else 100


# ------------------------------------------------------------------------------------------------------------------------- zip
def _plain(name):
    return 0 < len(name) < 4096 and not re.search(rb"[\0-\x1f\x7f]", name)


def _wide(extra, size, more, at=None):
    """Sizes over 4 GB go apart, in the extra field."""
    i = 0
    while i + 4 <= len(extra):
        n = extra[i + 2] | extra[i + 3] << 8
        if extra[i:i + 2] == b"\1\0":
            d, k = extra[i + 4:i + 4 + n], 0
            vals = []
            for v in (more, size, at):
                if v == 0xFFFFFFFF and k + 8 <= len(d):
                    v, k = int.from_bytes(d[k:k + 8], "little"), k + 8
                vals.append(v)
            return vals[1], vals[0], vals[2]
        i += 4 + n
    return size, more, at


def _local(s, at):
    """The label in front of each file in a zip."""
    h = s.at(at, 30)
    if len(h) < 30 or h[:4] != b"PK\3\4":
        return None
    _, flags, how, when, crc, size, more, nl, xl = struct.unpack("<HHH4sIIIHH", h[4:])
    name, extra = s.at(at + 30, nl), s.at(at + 30 + nl, xl)
    if how not in (0, 8, 9, 12, 14, 93, 95, 97, 98, 99) or not _plain(name) or len(name) < nl:
        return None
    size, more, _ = _wide(extra, size, more)
    return {"name": name, "flags": flags, "how": how, "when": when, "crc": crc, "size": size, "more": more, "at": at, "data": at + 30 + nl + xl, "attr": 0, "by": 20}


def _index(s, start):
    """The list at the end of a zip: (its files, was all of it there)."""
    tail = max(start, s.size - 66000)
    d = s.at(tail, s.size - tail)
    i = d.rfind(b"PK\5\6")
    if i < 0 or i + 22 > len(d):
        return [], False
    count, size, at = struct.unpack("<HII", d[i + 10:i + 20])
    end = tail + i
    if 0xFFFF == count or 0xFFFFFFFF in (size, at):
        w = d[i - 20:i] if i >= 20 else s.at(end - 20, 20)
        if w[:4] == b"PK\6\7":
            z = s.at(start + int.from_bytes(w[8:16], "little"), 56)
            if z[:4] == b"PK\6\6":
                count, size, at = struct.unpack("<QQQ", z[32:56])
    shift = start if s.at(start + at, 4) == b"PK\1\2" else end - size - at if s.at(end - size, 4) == b"PK\1\2" else None
    if shift is None:
        return [], count == 0 and size == 0
    out, p = [], at + shift
    while len(out) < min(count, 2000000):
        h = s.at(p, 46)
        if len(h) < 46 or h[:4] != b"PK\1\2":
            return out, False
        by, _, flags, how, when, crc, size, more, nl, xl, cl, _, _, attr, lh = struct.unpack("<HHHH4sIIIHHHHHII", h[4:])
        name = s.at(p + 46, nl)
        size, more, lh = _wide(s.at(p + 46 + nl, xl), size, more, lh)
        if not _plain(name):
            return out, False
        out.append({"name": name, "flags": flags, "how": how, "when": when, "crc": crc, "size": size, "more": more, "at": lh + shift, "data": -1, "attr": attr, "by": by, "extra": xl})
        p += 46 + nl + xl + cl
    return out, True


def _drop(z, d):
    """The same with bzip2, that cannot go back."""
    while True:
        x = z.decompress(d, MB)
        if x:
            yield x
        d = b""
        if z.eof or z.needs_input:
            break


def _inflate(s, e, stop, room):
    """Opens a file of a zip piece by piece. Its last call leaves in `e`: got, there (bytes used), sum and whole."""
    z = zlib.decompressobj(-15) if e["how"] == 8 else bz2.BZ2Decompressor() if e["how"] == 12 else None
    size = stop - e["data"] if z and (e["flags"] & 8 or not e["size"]) else min(e["size"], stop - e["data"])
    e.update(got=0, there=0, sum=0, whole=False)
    try:
        for d in s.pieces(e["data"], e["data"] + size, 256 << 10):
            if z is None:
                e["got"], e["there"], e["sum"] = e["got"] + len(d), e["there"] + len(d), zlib.crc32(d, e["sum"])
                yield d
                continue
            n = len(d)
            for x in _drip(z, d) if e["how"] == 8 else _drop(z, d):
                e["got"], e["sum"] = e["got"] + len(x), zlib.crc32(x, e["sum"])
                if e["got"] > room:
                    raise Refused("err.big")
                yield x
            e["there"] += n - (len(z.unused_data) if z.eof else 0)
            if z.eof:
                break
    except (zlib.error, OSError, ValueError, EOFError):
        return
    e["whole"] = z.eof if z else e["there"] == e["size"] or e["size"] == 0 and not e["there"]


def _probe(j, e, stop, room):
    """Is this file of the zip right? Leaves what there is of it written down."""
    s = j.s
    if e["flags"] & 1 or e["how"] not in (0, 8, 12):
        there = min(e["size"], max(0, stop - e["data"]))
        e.update(got=e["more"], there=there, sum=e["crc"], whole=there == e["size"], state="shut" if there == e["size"] else "lost")
        return
    for n, _ in enumerate(_inflate(s, e, stop, room)):
        if n % 16 == 0:
            j.bar(min(.9, e["data"] / s.size))
    if e["whole"] and e["flags"] & 8 and not e["crc"]:       # its label comes behind
        t = s.at(e["data"] + e["there"], 16)
        t = t[4:] if t[:4] == b"PK\7\x08" else t
        e["crc"] = l32(t) if len(t) >= 4 else e["sum"]
    e["state"] = "good" if e["whole"] and e["sum"] == e["crc"] else "part" if e["got"] else "good" if not (e["more"] or e["crc"] or e["size"] or e["flags"] & 8) else "lost"


def _seek(j):
    """Every file there is in a zip, whether its list knows it or not."""
    s, listed = j.s, j.plan["list"]
    known, out, at, last = {e["at"]: e for e in listed}, [], j.start, j.start
    while True:
        at = s.find(b"PK\3\4", at)
        if at < 0:
            break
        e = _local(s, at)
        if not e:
            at += 4
            continue
        c = known.pop(at, None)
        if c:
            e.update({k: c[k] for k in ("size", "more", "crc", "attr", "by")}, name=c["name"])
        end = e["data"] + e["size"]
        sure = e["size"] and end <= s.size and s.at(end, 2) == b"PK"
        if not sure and not e["flags"] & 9 and e["how"] == 0 and e["more"] == e["size"] and end > s.size:
            sure = True     # cut in the middle of this one
        if not sure and e["how"] != 8:
            end = min(p for p in (s.find(b"PK\3\4", e["data"]), s.find(b"PK\1\2", e["data"]), s.find(b"PK\7\x08", e["data"]), s.size) if p >= 0)
            e["size"], e["more"] = end - e["data"], end - e["data"] if e["how"] == 0 else e["more"]
        e["sure"] = sure
        out.append(e)
        if not sure and e["how"] == 8 and not e["flags"] & 1:
            for _ in _inflate(s, e, s.size, ROOM):
                pass
            end = e["data"] + max(1, e["there"]) if e["whole"] else e["data"]
        last = at = max(at + 4, min(end, s.size))
        j.bar(min(.4, at / s.size / 2))
    for e in known.values():        # its own label is damaged, but the list knows where it is
        for x in (e["extra"], 0, 28, 20, 36, 24, 32, 9, 13, 17):
            e["data"] = e["at"] + 30 + len(e["name"]) + x
            if e["data"] < s.size and e["how"] in (0, 8) and not e["flags"] & 1:
                for _ in _inflate(s, e, s.size, ROOM):
                    pass
                if e["whole"] and e["sum"] == e["crc"]:
                    out.append(e)
                    break
        else:
            e.update(data=s.size, got=0, there=0, whole=False, sum=0)
            out.append(e)
    j.plan["last"] = last
    return sorted(out, key=lambda e: e["at"])


def look_zip(j):
    s = j.s
    if j.start:
        j.note("md.junk")
    listed, whole = _index(s, j.start)
    j.plan = {"list": listed, "new": {}, "gone": set(), "kept": {}}
    bad = not whole
    for e in listed if whole else ():
        h = _local(s, e["at"])
        if not h or h["how"] != e["how"] or h["data"] + e["size"] > s.size:
            bad = True
            break
        e["data"] = h["data"]
    if bad:
        j.note("md.index" if s.size > 22 else "md.cut")
        listed = _seek(j)
    j.plan["files"], room = listed, ROOM
    if not listed:
        return "ok" if whole and not bad else "hopeless"
    starts = sorted(e["at"] for e in listed) + [s.size]
    for n, e in enumerate(listed):
        e["state"] = "good"
        if j.deep or bad:
            stop = s.size if e.get("sure", True) and not bad else next((p for p in starts[n + 1:] if p > e["data"]), s.size)
            _probe(j, e, stop, room)
            room -= e["got"] if e["state"] != "shut" else 0
    seen = {}
    for e in listed:        # the same name twice: the last good one counts
        old = seen.get(e["name"])
        if not old or e["state"] in ("good", "shut") or old["state"] == "lost":
            seen[e["name"]] = e
    if bad:
        j.plan["files"] = listed = [e for e in listed if seen[e["name"]] is e]
    j.kind = _zipkind(j)
    states = [e["state"] for e in listed]
    if "part" in states or "lost" in states:
        j.note("md.pieces", n=states.count("part") + states.count("lost"))
    if "shut" in states and j.notes:
        j.note("md.shut")
    if not {"good", "part", "shut"} & set(states):
        return "hopeless"
    if (j.deep or bad) and not j.plain:
        try:
            {"docx": _office, "xlsx": _office, "pptx": _office, "odt": _odf, "ods": _odf, "odp": _odf, "epub": _epub}.get(j.kind, lambda j: None)(j)
        except Hopeless:        # the text is gone: the pictures that were in it can still be saved
            if not any(e["state"] == "good" and re.search(r"\.(?:jpe?g|png|gif|mp4|mp3|wav)$", _text(e), re.I) for e in listed):
                return "hopeless"
            j.kind = "zip"
            j.plan.update(new={}, gone={_text(e) for e in listed if _text(e).lower().endswith((".rels", ".xml"))}, less=True)
            j.notes.pop("md.gone", None)
            j.note("md.onlymedia")
    return "broken" if j.notes else "ok"


class Hopeless(Exception):
    """The part that matters is not there."""


def _text(e):
    return e["name"].decode("utf-8" if e["flags"] & 0x800 else "cp437", "replace")


def _zipkind(j):
    names = {_text(e).lstrip("/") for e in j.plan["files"]}
    for e in j.plan["files"]:
        if e["name"] == b"mimetype" and e["more"] < 200:
            m = _read(j, e)
            for k, t in (("odt", b"opendocument.text"), ("ods", b"opendocument.spreadsheet"), ("odp", b"opendocument.presentation"), ("epub", b"epub+zip")):
                if t in m:
                    return k
    for k, sign in (("docx", "word/"), ("xlsx", "xl/"), ("pptx", "ppt/")):
        if any(n.startswith(sign) for n in names) and ("[Content_Types].xml" in names or "_rels/.rels" in names or KIND.get(j.ext) == k or any(n.startswith("docProps/") for n in names)):
            return k
    if "AndroidManifest.xml" in names:
        return "apk"
    if "META-INF/container.xml" in names:
        return "epub"
    if "META-INF/MANIFEST.MF" in names:
        return "jar"
    ours = KIND.get(j.ext, "zip")
    return ours if ours in ("epub", "odt", "ods", "odp") and names & {"content.xml", "OEBPS/content.opf", "content.opf"} else "zip"


def _read(j, e, most=WHOLE):
    """What there is of a file of the zip, in memory."""
    if e["state"] == "lost" or e["state"] == "shut":
        return b""
    out, n, keep = [], 0, {k: e.get(k) for k in ("got", "there", "sum", "whole")}
    for d in _inflate(j.s, e, j.s.size, most):
        out.append(d)
        n += len(d)
    e.update(keep)
    return b"".join(out)


class _Zip:
    """Writes a zip in order, knowing the sizes beforehand or going back to put them."""

    def __init__(self, out):
        self.out, self.list = out, []

    def label(self, e, crc, size, more):
        at, big = self.out.tell(), max(size, more) >= 0xFFFFFFFF
        extra = struct.pack("<HHQQ", 1, 16, more, size) if big else b""
        flags = e["flags"] & ~8
        with contextlib.suppress(UnicodeDecodeError):
            e["name"].decode()
            flags |= 0x800 << 16
        flags = flags & 0xFFFF if flags >> 16 else flags & ~0x800         # it says its name is in new letters, and they are not
        self.out.write(struct.pack("<4sHHH4sIIIHH", b"PK\3\4", 45 if big else 20, flags, e["how"], e["when"], crc, 0xFFFFFFFF if big else size, 0xFFFFFFFF if big else more, len(e["name"]), len(extra)) + e["name"] + extra)
        self.list.append((e, flags, crc, size, more, at))

    def put(self, name, d, e=None, how=8):
        """A file made here."""
        e = {"name": name.encode() if isinstance(name, str) else name, "flags": (e["flags"] & 0x800 if e else 0) or (0 if isinstance(name, str) and name.isascii() else 0x800), "when": e["when"] if e else b"\0\0\x21\0",
             "attr": e["attr"] if e else 0, "by": e["by"] if e else 20, "how": how}
        z = zlib.compressobj(6, zlib.DEFLATED, -15)
        c = z.compress(d) + z.flush() if how else d
        self.label(e, zlib.crc32(d), len(c), len(d))
        self.out.write(c)

    def end(self):
        at = self.out.tell()
        for e, flags, crc, size, more, lh in self.list:
            big = [v for v in (more, size, lh) if v >= 0xFFFFFFFF]
            extra = struct.pack(f"<HH{len(big)}Q", 1, 8 * len(big), *big) if big else b""
            cap = [min(v, 0xFFFFFFFF) for v in (size, more, lh)]
            self.out.write(struct.pack("<4sHHHH4sIIIHHHHHII", b"PK\1\2", e["by"] & 0xFF00 | 45, 45 if big else 20, flags, e["how"], e["when"], crc, cap[0], cap[1], len(e["name"]), len(extra), 0, 0, 0, e["attr"], cap[2]) + e["name"] + extra)
        n, end = len(self.list), self.out.tell()
        if n >= 0xFFFF or end >= 0xFFFFFFFF:
            self.out.write(struct.pack("<4sQHHIIQQQQ", b"PK\6\6", 44, 45, 45, 0, 0, n, n, end - at, at) + struct.pack("<4sIQI", b"PK\6\7", 0, end, 1))
        self.out.write(struct.pack("<4sHHHHIIH", b"PK\5\6", 0, 0, min(n, 0xFFFF), min(n, 0xFFFF), min(end - at, 0xFFFFFFFF), min(at, 0xFFFFFFFF), 0))


MAIN = re.compile(r"word/document\d*\.xml|xl/worksheets/[^/]+\.xml|ppt/slides/[^/]+\.xml|content\.xml|.*\.x?html?")     # what people wrote: what counts most


def fix_zip(j, out):
    s, plan = j.s, j.plan
    new, gone, z = dict(plan["new"]), plan["gone"], _Zip(out)
    files, want, got = plan["files"], 0, 0
    if any(e["name"] == b"mimetype" for e in files) or "mimetype" in new:      # it has to be the first one, as it is
        e = next((e for e in files if e["name"] == b"mimetype"), None)
        z.put("mimetype", new.pop("mimetype", None) or _read(j, e), e, 0)
        gone = gone | {"mimetype"}
    lead = [n for n in ("[Content_Types].xml", "_rels/.rels") if n in new]
    for n in lead:
        z.put(n, new.pop(n), next((e for e in files if _text(e) == n), None))
    for k, e in enumerate(files):
        name, weight = _text(e), max(1, e["size"], e.get("there", 0)) + 30
        want += weight
        if name in lead or name in gone and name == "mimetype":
            got += weight if e["state"] == "good" else 0
            continue
        if name in new:
            z.put(e["name"], new.pop(name), e)
            if name in plan["kept"]:
                got += weight * plan["kept"][name]
                continue
        elif name in gone or e["state"] == "lost":
            continue
        elif e["state"] in ("good", "shut"):
            size = e.get("there", e["size"]) if e["state"] == "good" else e["size"]
            z.label(e, e["crc"], size, e.get("got", e["more"]) if e["state"] == "good" else e["more"])
            _copy(s, out, e["data"], e["data"] + size)
        else:       # what there is of it, with a new label
            mark = len(z.list)
            z.label(dict(e, how=8, flags=e["flags"] & ~9), 0, 0, 0) if e["got"] < 0xF0000000 else z.label(dict(e, how=8, flags=e["flags"] & ~9), 0, 1 << 32, 1 << 32)
            at, pack = out.tell(), zlib.compressobj(6, zlib.DEFLATED, -15)
            for d in _inflate(s, e, s.size if e["how"] != 0 else e["data"] + e["there"], ROOM):
                out.write(pack.compress(d))
            out.write(pack.flush())
            end, (x, flags, *_rest, lh) = out.tell(), z.list[mark]
            out.seek(lh + 14)
            if e["got"] < 0xF0000000:
                out.write(struct.pack("<III", e["sum"], end - at, e["got"]))
            else:
                out.write(struct.pack("<I", e["sum"]))
                out.seek(lh + 30 + len(e["name"]) + 4)
                out.write(struct.pack("<QQ", e["got"], end - at))
            out.seek(end)
            z.list[mark] = (x, flags, e["sum"], end - at, e["got"], lh)
        share = 1 if e["state"] in ("good", "shut") else .99 if e["whole"] else min(.99, e["got"] / e["more"]) if e["more"] >= e["got"] > 0 else .5
        got += weight * share
        j.bar(.1 + .8 * k / len(files))
    for name, d in new.items():
        z.put(name, d)
    z.end()
    if j.kind == "apk":
        j.note("md.sign")
    whole = all(e["state"] in ("good", "shut") for e in files) and not plan["gone"] and not plan.get("less")
    cut = plan.get("last", 0) if not plan["list"] else 0        # without its list nobody knows how many there were
    if whole and not (cut and "md.cut" in j.notes):
        return 100
    body = [(e["more"] or e.get("got", 0) * (1 if e.get("whole") else 2), plan["kept"].get(_text(e), 0 if e["state"] == "lost" or _text(e) in plan["gone"] else 1)) for e in files if MAIN.fullmatch(_text(e))]
    share = min(got / max(1, want), sum(a * b for a, b in body) / max(1, sum(a for a, _ in body)) if body else 1)
    return max(1, min(99, int(100 * share)))


# ------------------------------------------------------------------------------------------------------- documents that are a zip
TAG = re.compile(rb"<[^>\"']*(?:\"[^\"]*\"[^>\"']*|'[^']*'[^>\"']*)*>")
ATTR = re.compile(rb"([\w:.-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
XML = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
BOXES = {  # by the outermost tag: what can be closed by hand, how far down the pieces hang, and how a piece starts
    "word": ({"document", "body", "tbl", "tr", "tc", "sdt", "sdtContent", "hdr", "ftr", "footnotes", "footnote", "endnotes", "endnote", "comments", "comment", "p", "hyperlink", "ins", "styles", "numbering"},
             ("body",), re.compile(rb"<w:(?:p|tbl|sectPr|style|footnote|endnote|comment)[ >]")),
    "worksheet": ({"worksheet", "sheetData", "row"}, ("sheetData",), re.compile(rb"<(?:\w+:)?row[ >]")),
    "sst": ({"sst"}, (), re.compile(rb"<(?:\w+:)?si>")),
    "sld": ({"sld", "sldLayout", "sldMaster", "notes", "cSld", "spTree", "grpSp", "sp", "txBody", "p"}, ("cSld", "spTree"), re.compile(rb"<p:(?:sp|pic|graphicFrame|cxnSp)>")),
    "odf": ({"document-content", "document-styles", "document", "body", "text", "spreadsheet", "presentation", "drawing", "table", "table-row", "table-cell", "p", "h", "span", "a", "list", "list-item", "section", "page",
             "automatic-styles", "styles", "master-styles", "font-face-decls"}, (), None),
    "html": ({"html", "body", "head", "div", "section", "article", "p", "ul", "ol", "li", "blockquote", "table", "tbody", "tr", "td", "span", "package", "metadata", "manifest", "spine", "ncx", "navMap", "navPoint"}, (), None)}
NEEDS = {"tc": ("p", "tbl", "sdt"), "tr": ("tc", "sdt", "td", "th"), "tbl": ("tr", "sdt"), "sdt": ("sdtContent",), "sdtContent": ("p", "tbl", "r", "tr", "tc", "sdt"), "txBody": ("p",), "sp": ("txBody",), "navPoint": ("content", "navPoint"),
         "footnote": ("p",), "endnote": ("p",), "comment": ("p",), "document": ("body",)}
MS, RELS = "application/vnd.openxmlformats-officedocument.", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
PARTS = [(re.compile(a), b if "/" in b or not b else MS + b + "+xml", c) for a, b, c in (
    (r"word/document\d*\.xml", "wordprocessingml.document.main", "officeDocument"), (r"xl/workbook\d*\.xml", "spreadsheetml.sheet.main", "officeDocument"), (r"ppt/presentation\d*\.xml", "presentationml.presentation.main", "officeDocument"),
    (r"docProps/core\.xml", "application/vnd.openxmlformats-package.core-properties+xml", "core"), (r"docProps/app\.xml", "extended-properties", "extended-properties"), (r"docProps/custom\.xml", "custom-properties", "custom-properties"),
    *((rf"word/{n}\d*\.xml", "wordprocessingml." + n, n) for n in ("styles", "settings", "webSettings", "fontTable", "numbering", "footnotes", "endnotes", "comments", "header", "footer")),
    (r"xl/worksheets/[^/]+\.xml", "spreadsheetml.worksheet", "worksheet"), (r"xl/chartsheets/[^/]+\.xml", "spreadsheetml.chartsheet", "chartsheet"), (r"xl/tables/[^/]+\.xml", "spreadsheetml.table", "table"),
    *((rf"xl/{n}\.xml", "spreadsheetml." + n, n) for n in ("styles", "sharedStrings", "calcChain")), (r"xl/comments[^/]*\.xml", "spreadsheetml.comments", "comments"), (r"xl/externalLinks/[^/]+\.xml", "spreadsheetml.externalLink", "externalLink"),
    (r"xl/pivotCache/[^/]*Definition\d*\.xml", "spreadsheetml.pivotCacheDefinition", "pivotCacheDefinition"), (r"xl/pivotCache/[^/]*Records\d*\.xml", "spreadsheetml.pivotCacheRecords", "pivotCacheRecords"),
    (r"xl/pivotTables/[^/]+\.xml", "spreadsheetml.pivotTable", "pivotTable"),
    *((rf"ppt/{n}s/[^/]+\.xml", "presentationml." + n, n) for n in ("slide", "slideLayout", "slideMaster", "notesSlide", "notesMaster", "handoutMaster")), *((rf"ppt/{n}\.xml", "presentationml." + n, n) for n in ("presProps", "viewProps", "tableStyles", "commentAuthors")),
    (r"\w+/theme/[^/]+\.xml", "theme", "theme"), (r"\w+/drawings/drawing\d*\.xml", "drawing", "drawing"), (r"\w+/charts/chart\d*\.xml", "drawingml.chart", "chart"), (r"\w+/drawings/vml[^/]+\.vml", MS + "vmlDrawing", "vmlDrawing"),
    *((rf"\w+/diagrams/{a}\d*\.xml", "drawingml.diagram" + b, "diagram" + c) for a, b, c in (("data", "Data", "Data"), ("layout", "Layout", "Layout"), ("quickStyle", "Style", "QuickStyle"), ("colors", "Colors", "Colors"))),
    (r"\w+/vbaProject\.bin", "application/vnd.ms-office.vbaProject", "vbaProject"), (r"\w+/printerSettings/[^/]+", MS + "spreadsheetml.printerSettings", "printerSettings"), (r"\w+/embeddings/[^/]+\.bin", MS + "oleObject", "oleObject"),
    (r"\w+/media/[^/]+\.(?:png|jpe?g|gif|bmp|emf|wmf|tiff?|svg|wdp)", "", "image"))]
EXTS = {"rels": "application/vnd.openxmlformats-package.relationships+xml", "xml": "application/xml", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "bmp": "image/bmp", "emf": "image/x-emf", "wmf": "image/x-wmf",
        "tif": "image/tiff", "tiff": "image/tiff", "svg": "image/svg+xml", "wdp": "image/vnd.ms-photo", "vml": MS + "vmlDrawing", "bin": MS + "oleObject", "mp4": "video/mp4", "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4",
        "xhtml": "application/xhtml+xml", "html": "application/xhtml+xml", "htm": "application/xhtml+xml", "css": "text/css", "ncx": "application/x-dtbncx+xml", "otf": "font/otf", "ttf": "font/ttf", "woff": "font/woff", "js": "text/javascript",
        "xlsx": MS + "spreadsheetml.sheet", "docx": MS + "wordprocessingml.document", "pptx": MS + "presentationml.presentation"}
USES = {"blip": "image", "svgBlip": "image", "imagedata": "image", "headerReference": "header", "footerReference": "footer", "hyperlink": "hyperlink", "hlinkClick": "hyperlink", "hlinkHover": "hyperlink", "chart": "chart", "sheet": "worksheet",
        "sldId": "slide", "sldMasterId": "slideMaster", "sldLayoutId": "slideLayout", "notesMasterId": "notesMaster", "handoutMasterId": "handoutMaster", "drawing": "drawing", "legacyDrawing": "vmlDrawing", "legacyDrawingHF": "vmlDrawing",
        "tablePart": "table", "OLEObject": "oleObject", "oleObject": "oleObject", "externalReference": "externalLink", "pivotCache": "pivotCacheDefinition", "pageSetup": "printerSettings", "dm": "diagramData", "lo": "diagramLayout",
        "qs": "diagramQuickStyle", "cs": "diagramColors"}
GAP = b"<!--kernice-->"     # here there were more texts, and those that follow have to keep their number
ALONG = {  # what each part has without naming it
    "officeDocument": ("styles", "settings", "webSettings", "fontTable", "numbering", "footnotes", "endnotes", "comments", "theme", "sharedStrings", "presProps", "viewProps", "tableStyles", "commentAuthors", "vbaProject")}
short = lambda x: x.rpartition(":")[2]    # noqa: E731
number = lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n)]     # noqa: E731


def _walk(d, boxes=(), start=0, head=b""):
    """Goes over an XML up to where it stops making sense: (where it could be closed, what was open there with its tags, where it broke or None).
    Files can be made to do harm: one that brings definitions of its own is not opened."""
    p, stack, best, odd = expat.ParserCreate(), [], [0, 0, ()], 0
    p.buffer_text = False

    def begin(name, _attrs):
        nonlocal odd
        stack.append((name, p.CurrentByteIndex))
        odd += short(name) not in boxes

    def end(name):
        nonlocal odd
        since = stack.pop()[1]
        name = short(name)
        odd -= name not in boxes
        if stack and not odd:
            top = short(stack[-1][0])
            if name in NEEDS.get(top, (name,)):
                best[:] = since, p.CurrentByteIndex, tuple(stack)

    def doctype(_name, _system, _public, inside):
        if inside:
            raise Refused("err.unknown")
    p.StartElementHandler, p.EndElementHandler, p.StartDoctypeDeclHandler = begin, end, doctype
    broke, view = None, memoryview(d)
    try:
        p.Parse(head, False)
        for i in range(start, len(d), MB):
            p.Parse(view[i:i + MB], False)
        p.Parse(b"", True)
    except expat.ExpatError:
        broke = max(0, p.ErrorByteIndex - len(head)) + start
    if not best[2]:
        return 0, (), broke

    def tag(at):
        m = TAG.match(head, at) if at < len(head) else TAG.match(d, at - len(head) + start)
        return m[0] if m else b""
    at = best[0] if tag(best[0])[-2:] == b"/>" else best[1]
    at += len(tag(at)) - len(head) + start
    return (at, tuple((n, tag(i)) for n, i in best[2]), broke) if at > start else (0, (), broke)


def _sane(d):
    try:
        return _walk(d)[2] is None
    except Refused:
        return True         # it is not ours to judge: it goes as it is


def _mend_xml(d, kind):
    """The text of a document closed properly: what is before the damage and the pieces that are right after it. None if nothing is left."""
    boxes, path, again = BOXES[kind]
    try:
        at, stack, broke = _walk(d, boxes)
    except Refused:
        return None
    if broke is None:
        return d
    if not stack:
        return None
    out, clock, close = [d[:at]], time.monotonic() + 20, lambda xs: b"".join(b"</" + n.encode() + b">" for n, _ in reversed(xs))
    if again:
        pre = stack[0][0].rpartition(":")[0]
        level = [stack[0]]
        for n in path if short(stack[0][0]) in ("document", "worksheet", "sld", "sldLayout", "sldMaster") else ():
            full = f"{pre}:{n}" if pre else n
            level.append(next((x for x in stack if x[0] == full), (full, f"<{full}>".encode())))
        head, pos = b"".join(t for _, t in level), broke
        while time.monotonic() < clock:
            m = again.search(d, pos)
            if not m:
                break
            at, st, broke = _walk(d, boxes, m.start(), head)
            if at > m.start():
                same = 0
                while same < min(len(level), len(stack)) and level[same][0] == stack[same][0]:
                    same += 1
                out += [GAP if kind == "sst" else b"", close(stack[same:]), b"".join(t for _, t in level[same:]), d[m.start():at if broke is not None else len(d)]]
                if broke is None:
                    return b"".join(out)
                stack, pos = st, max(broke, at)
            else:
                pos = m.end()
    return b"".join(out) + close(stack)


def _attrs(tag):
    return {a.decode(): (b or c).decode("utf-8", "replace").replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&") for a, b, c in ATTR.findall(tag)}


def _esc(x):
    return x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _dot():
    """The grey square that goes where a picture was lost."""
    o = io.BytesIO()
    o.write(HEADS["png"])
    _chunk(o, b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 0, 0, 0, 0))
    _chunk(o, b"IDAT", zlib.compress((b"\0" + b"\xc8" * 64) * 64))
    _chunk(o, b"IEND", b"")
    return o.getvalue()


class _Pack:
    """The parts of a document: the good ones, the ones made again and the ones that are gone."""

    def __init__(self, j):
        self.j, self.files = j, {_text(e).lstrip("/"): e for e in j.plan["files"]}
        self.new, self.gone = j.plan["new"], j.plan["gone"]
        self.bad = {n for n, e in self.files.items() if e["state"] in ("part", "lost")}

    def has(self, n):
        return n in self.new or n in self.files and n not in self.gone and self.files[n]["state"] != "lost"

    def get(self, n):
        return self.new[n] if n in self.new else _read(self.j, self.files[n]) if self.has(n) else b""

    def names(self):
        return sorted((n for n in {*self.files, *self.new} if self.has(n) and not n.endswith("/")), key=number)

    def put(self, n, d):
        self.new[n] = d
        self.gone.discard(n)

    def drop(self, n):
        self.new.pop(n, None)
        self.gone.add(n)

    def text(self, n, kind):
        """Sees if a part made of text is right, and closes it if it is not."""
        old = self.get(n)
        if n not in self.bad and (not old or _sane(old)):
            return True
        d, e = _mend_xml(old, kind) if old and kind else None, self.files[n]
        self.j.plan["less"] = True
        self.j.plan["kept"][n] = min(.99, len(d or b"") / max(1, len(old), e["more"] or e.get("got", 0) * (1 if e.get("whole") else 2)))
        if d:
            self.put(n, d)
        else:
            self.drop(n)
        self.j.note("md.text" if d else "md.lostparts")
        return bool(d)


def _picture_in(p, n):
    """A photo inside a document, repaired like one outside. False if there is nothing to save."""
    d, j = p.get(n), p.j
    if not d:
        return False
    k = Job("", j.ctx, Src(io.BytesIO(d)), os.path.splitext(n)[1].lower())
    k.kind, k.start = sniff(k.s, k.ext)
    if k.kind in ("jpg", "png", "gif", "bmp") and _tool("look_", k.kind)(k) == "broken":
        out = io.BytesIO()
        if globals()["fix_" + k.kind](k, out):
            p.put(n, out.getvalue())
            return True
    return k.kind in ("jpg", "png", "gif", "bmp") and not k.notes


def _type(n):
    return next(((t, r) for x, t, r in PARTS if x.fullmatch(n)), ("", ""))


def _beside(n):
    a, _, b = n.rpartition("/")
    return f"{a}/_rels/{b}.rels" if a else f"_rels/{b}.rels"


def _reach(n, target):
    return os.path.normpath(target.lstrip("/") if target.startswith("/") else (n.rpartition("/")[0] + "/" + target).lstrip("/")).replace("\\", "/")


def _links(p, n):
    """What a part points to: {id: [kind of link, where, is it outside]}."""
    out = {}
    for t in re.findall(rb"<(?:\w+:)?Relationship\s[^>]*>", p.get(_beside(n))):
        a = _attrs(t)
        if a.get("Id") and a.get("Type") and "Target" in a:
            out[a["Id"]] = [a["Type"], a["Target"], a.get("TargetMode") == "External"]
    return out


def _put_links(p, n, links):
    p.put(_beside(n), XML + b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(
        f'<Relationship Id="{_esc(i)}" Type="{_esc(t)}" Target="{_esc(w)}"{" TargetMode=" + chr(34) + "External" + chr(34) if out else ""}/>' for i, (t, w, out) in links.items()).encode() + b"</Relationships>")


def _office(j):
    """Word, Excel and PowerPoint: closes the texts that were cut, makes again the parts that hold it together and links everything."""
    p, kind = _Pack(j), j.kind
    base = {"docx": "word", "xlsx": "xl", "pptx": "ppt"}[kind]
    if not any(n.startswith(base + "/") for n in p.files):
        j.note("md.gone")
        raise Hopeless
    names, before = p.names(), len(j.notes)
    for k, n in enumerate(names):
        j.bar(.4 + .3 * k / len(names))
        what, low = _type(n)[1], n.lower()
        if low.endswith((".xml", ".vml", ".rels")):
            if n == "[Content_Types].xml" or low.endswith(".rels"):
                continue        # they are read even when they are cut, and written again
            box = "word" if n.startswith("word/") and what not in ("theme", "chart", "drawing") else {"worksheet": "worksheet", "sharedStrings": "sst", "slide": "sld", "slideLayout": "sld", "slideMaster": "sld", "notesSlide": "sld"}.get(what)
            p.text(n, box if what else None)
        elif n in p.bad:
            j.plan["less"] = True
            if what != "image" or not _picture_in(p, n):
                p.drop(n)
    if {n for n in p.gone if not n.endswith((".rels", "[Content_Types].xml"))} | {n for n in p.bad if not p.has(n)}:
        j.plan["less"] = True
    if kind == "pptx":
        _stage(p)
    main = next((n for n in p.names() if _type(n)[1] == "officeDocument"), None)
    if not main:
        main = _new_main(p, kind)
    if kind == "docx" and b"<w:t" not in p.get(main) and p.j.plan.get("less") and not re.search(rb"r:(?:embed|id)=", p.get(main)):
        j.note("md.gone")
        raise Hopeless
    if kind == "xlsx":
        _cells(p, base)
    was = _links(p, "")
    root = {i: x for i, x in was.items() if x[2] or p.has(_reach("", x[1]))}
    if not any(x[0].endswith("/officeDocument") and _reach("", x[1]) == main for x in root.values()) or not _sane(p.get("_rels/.rels")) or len(root) < len(was) and j.notes:
        root = {i: x for i, x in root.items() if not x[0].endswith("/officeDocument")}
        root["rIdK1"] = [RELS + "officeDocument", main, False]
        for n, t in (("docProps/core.xml", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"), ("docProps/app.xml", RELS + "extended-properties")):
            if p.has(n) and not any(_reach("", x[1]) == n for x in root.values()):
                root["rIdK" + str(len(root) + 1)] = [t, n, False]
        _put_links(p, "", root)
        j.note("md.parts")
    links = {n: _links(p, n) for n in p.names() if n.endswith(".xml")}
    taken = {_reach(n, x[1]) for n, ls in links.items() for x in ls.values() if not x[2]} | {_reach("", x[1]) for x in root.values()}
    order = sorted(links, key=lambda n: (n != main, number(n)))
    for k, n in enumerate(order):
        j.bar(.7 + .2 * k / len(order))
        _relink(p, n, links, taken, main)
    _kinds(p, main, kind)
    if len(j.notes) == before and (p.new or p.gone):
        j.note("md.parts")


def _stage(p):
    """No slide opens without a layout, no layout without a master and no master without a theme: a plain one where there is none."""
    kinds = {n: _type(n)[1] for n in p.names()}
    lost = {_type(t)[1]: t for n in kinds if n.endswith(".xml") for t in (_reach(n, x[1]) for x in _links(p, n).values() if not x[2]) if not p.has(t)}
    have = lambda k: [n for n in p.names() if _type(n)[1] == k]       # noqa: E731
    ns = f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="{RELS[:-1]}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    tree = '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/></p:spTree></p:cSld>'
    new = []
    if not have("slideLayout") and have("slide"):
        new.append(lost.get("slideLayout", "ppt/slideLayouts/slideLayout1.xml"))
        p.put(new[-1], XML + f'<p:sldLayout {ns} type="blank" preserve="1"><p:cSld name="Blank">{tree}<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'.encode())
    if not have("slideMaster") and have("slideLayout"):
        new.append(lost.get("slideMaster", "ppt/slideMasters/slideMaster1.xml"))
        links = {f"rId{i}": [RELS + "slideLayout", "/" + n, False] for i, n in enumerate(have("slideLayout"), 1)}
        ids = "".join(f'<p:sldLayoutId id="{2147483700 + i}" r:id="{r}"/>' for i, r in enumerate(links))
        tones = " ".join(f'{x}="{y}"' for x, y in [("bg1", "lt1"), ("tx1", "dk1"), ("bg2", "lt2"), ("tx2", "dk2"), *[(f"accent{i}",) * 2 for i in range(1, 7)], ("hlink",) * 2, ("folHlink",) * 2])
        p.put(new[-1], XML + (f'<p:sldMaster {ns}><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>{tree}<p:clrMap {tones}/><p:sldLayoutIdLst>{ids}</p:sldLayoutIdLst></p:sldMaster>').encode())
        _put_links(p, new[-1], links)
    for m in have("slideMaster"):
        mine = _links(p, m)
        t = next((_reach(m, x[1]) for x in mine.values() if x[0].endswith("/theme")), None)
        if not have("theme") or t and not p.has(t):
            t = t or lost.get("theme") or next(f"ppt/theme/theme{i}.xml" for i in range(1, 9999) if not p.has(f"ppt/theme/theme{i}.xml"))
            new.append(t)
            tone = "".join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k, v in zip(("dk1", "lt1", "dk2", "lt2", *(f"accent{i}" for i in range(1, 7)), "hlink", "folHlink"), "000000 FFFFFF 44546A E7E6E6 4472C4 ED7D31 A5A5A5 FFC000 5B9BD5 70AD47 0563C1 954F72".split()))
            font = '<a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/>'
            fill = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
            line = f'<a:ln w="6350">{fill}</a:ln>'
            p.put(t, XML + (f'<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Kernice"><a:themeElements><a:clrScheme name="Kernice">{tone}</a:clrScheme><a:fontScheme name="Kernice"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>'
                            f'<a:fmtScheme name="Kernice"><a:fillStyleLst>{fill * 3}</a:fillStyleLst><a:lnStyleLst>{line * 3}</a:lnStyleLst><a:effectStyleLst>{"<a:effectStyle><a:effectLst/></a:effectStyle>" * 3}</a:effectStyleLst><a:bgFillStyleLst>{fill * 3}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>').encode())
            _put_links(p, m, {**{i: x for i, x in mine.items() if not x[0].endswith("/theme")}, "rIdT1": [RELS + "theme", "/" + t, False]})
    if new:
        p.j.note("md.design")


def _new_main(p, kind):
    """The part that says which sheets or slides there are, made again from the sheets and slides."""
    ns = 'xmlns:r="' + RELS[:-1] + '"'
    if kind == "xlsx":
        sheets = [n for n in p.names() if _type(n)[1] == "worksheet"]
        if sheets:
            body = "".join(f'<sheet name="Sheet{i}" sheetId="{i}" r:id="rId{i}"/>' for i in range(1, len(sheets) + 1))
            p.put("xl/workbook.xml", XML + f'<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" {ns}><sheets>{body}</sheets></workbook>'.encode())
            _put_links(p, "xl/workbook.xml", {f"rId{i}": [RELS + "worksheet", n[3:], False] for i, n in enumerate(sheets, 1)})
            p.j.note("md.names")
            return "xl/workbook.xml"
    if kind == "pptx":
        slides, masters = ([n for n in p.names() if _type(n)[1] == t] for t in ("slide", "slideMaster"))
        if slides and masters:
            a = "".join(f'<p:sldMasterId id="{2147483648 + 100 * i}" r:id="rIdM{i}"/>' for i in range(len(masters)))
            b = "".join(f'<p:sldId id="{256 + i}" r:id="rId{i}"/>' for i in range(len(slides)))
            p.put("ppt/presentation.xml", XML + (f'<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" {ns}><p:sldMasterIdLst>{a}</p:sldMasterIdLst>'
                  f'<p:sldIdLst>{b}</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>').encode())
            _put_links(p, "ppt/presentation.xml", {**{f"rIdM{i}": [RELS + "slideMaster", n[4:], False] for i, n in enumerate(masters)}, **{f"rId{i}": [RELS + "slide", n[4:], False] for i, n in enumerate(slides)}})
            return "ppt/presentation.xml"
    p.j.note("md.gone")
    raise Hopeless


def _cells(p, base):
    """The texts and the looks of the cells live apart: there have to be at least as many as the cells ask for."""
    text = style = -1
    for n in p.names():
        if _type(n)[1] == "worksheet":
            d = p.get(n)
            text = max(text, max(map(int, re.findall(rb'<c [^>]*?t="s"[^>]*>\s*<v>(\d{1,9})</v>', d)), default=-1))
            style = max(style, max(map(int, re.findall(rb'<(?:c|row) [^>]*?\bs="(\d{1,5})"', d)), default=-1), max(map(int, re.findall(rb'<col [^>]*?\bstyle="(\d{1,5})"', d)), default=-1))
    if p.new or p.gone or p.bad:
        if p.has("xl/calcChain.xml"):       # Excel makes it again; if it is not right, it complains
            p.drop("xl/calcChain.xml")
    ns, d = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"', p.get("xl/sharedStrings.xml")
    pre = (re.search(rb"<(\w+:)?sst[ />]", d) or [b"", b""])[1] or b""
    blank = b"<" + pre + b"si><" + pre + b"t>?</" + pre + b"t></" + pre + b"si>"
    if GAP in d:
        a, _, b = d.partition(GAP)
        total, si = re.search(rb'<(?:\w+:)?sst[^>]*?\suniqueCount="(\d{1,8})"', a), re.compile(rb"<(?:\w+:)?si[ />]")
        miss = int(total[1]) - len(si.findall(a)) - len(si.findall(b)) if total else -1
        if miss >= 0 and GAP not in b:
            d = a + blank * miss + b
            p.j.note("md.cells", n=miss)
        else:       # nobody knows which number each one had: better none than the wrong one
            d = a + b"</" + pre + b"sst>"
        p.put("xl/sharedStrings.xml", d)
    have = len(re.findall(rb"<(?:\w+:)?si[ />]", d))
    if text >= have and text < 5000000:
        d = d or XML + f"<sst {ns}></sst>".encode()
        m = re.search(rb"</(?:\w+:)?sst>\s*$|<(?:\w+:)?sst([^>]*)/>\s*$", d)
        if m:
            d = d[:m.start()] + (b"<" + pre + b"sst" + m[1] + b">" if m[1] is not None else b"") + blank * (text + 1 - have) + b"</" + pre + b"sst>"
            p.put("xl/sharedStrings.xml", re.sub(rb'\s(?:uniqueCount|count)="\d+"', b"", d, count=2))
            p.j.plan["less"] = True
            p.j.note("md.cells", n=text + 1 - have)
    d = p.get("xl/styles.xml")
    m = re.search(rb"<(?:\w+:)?cellXfs[ >].*?</(?:\w+:)?cellXfs>", d, re.S)
    if style >= (len(re.findall(rb"<(?:\w+:)?xf[ />]", m[0])) if m else 0):
        xf = '<xf numFmtId="0" fontId="0" fillId="0" borderId="0"'
        p.put("xl/styles.xml", XML + (f'<styleSheet {ns}><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              f'<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1">{xf}/></cellStyleXfs><cellXfs count="{style + 1}">' + f'{xf} xfId="0"/>' * (style + 1) + "</cellXfs></styleSheet>").encode())
        p.j.plan["less"] = True
        p.j.note("md.looks")


def _relink(p, n, links, taken, main):
    """Every number a part uses has to lead somewhere: to what it led to, to what nobody claims, or to a stand-in."""
    mine, d, j = links[n], p.get(n), p.j
    was, rels = dict(mine), _beside(n)
    m = re.search(rb'xmlns:(\w+)="http://(?:schemas\.openxmlformats\.org/officeDocument/2006|purl\.oclc\.org/ooxml/officeDocument)/relationships"', d)
    uses = []
    if m:
        for x in re.finditer(rb'\s' + m[1] + rb':(\w+)="([^"]*)"', d):
            a = d.rfind(b"<", 0, x.start())
            tag = re.match(rb"<(?:\w+:)?(\w+)", d[a:a + 80])
            if tag and x[2]:
                uses.append((USES.get(x[1].decode()) or USES.get(tag[1].decode(), ""), x[2].decode("utf-8", "replace"), a))
    folder = n.rpartition("/")[0]
    path = lambda t: os.path.relpath(t, folder or ".").replace("\\", "/")      # noqa: E731
    for i, (t, w, out) in list(mine.items()):
        if not out and not p.has(_reach(n, w)) and not w.startswith("#"):
            del mine[i]
            if t.rpartition("/")[2] in ("image", "header", "footer", "worksheet", "slide") or _reach(n, w) in p.files:
                j.plan["less"] = True
    free, cut, blind = {}, [], False
    whole = p.has(rels) and _sane(p.get(rels))

    def next_free(kind):
        if kind not in free:
            free[kind] = [x for x in p.names() if _type(x)[1] == kind and x not in taken]
        return free[kind].pop(0) if free[kind] else None
    for kind, i, a in uses:
        if i in mine:
            continue
        t = next_free(kind) if not whole and kind else None
        if kind == "image" and not whole and not t:
            all_ = [x for x in p.names() if _type(x)[1] == kind and "kernice" not in x]
            t = all_[0] if len(all_) == 1 else None
        if t:
            blind = blind or kind in ("image", "chart")
        elif kind == "image":
            t = n.partition("/")[0] + "/media/kernice.png"
            if not p.has(t):
                p.put(t, _dot())
            j.note("md.images")
        elif kind == "hyperlink":
            mine[i] = [RELS + kind, "about:blank", True]
            j.note("md.links")
            continue
        elif kind in ("header", "footer"):
            t = f"word/{kind}Kernice.xml"
            tag = "hdr" if kind == "header" else "ftr"
            p.put(t, XML + f'<w:{tag} xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p/></w:{tag}>'.encode())
        elif kind == "worksheet":
            t = next(f"xl/worksheets/kernice{k}.xml" for k in range(1, 9999) if not p.has(f"xl/worksheets/kernice{k}.xml"))
            p.put(t, XML + b'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>')
            j.note("md.sheet")
        else:
            cut.append((a, kind))
            if kind == "slide":
                j.note("md.slide")
            continue
        taken.add(t)
        mine[i] = [RELS + kind, path(t), False]
    if blind:
        j.note("md.order")
    for a, kind in sorted(cut, reverse=True):       # nothing to put there: without that piece
        x = TAG.match(d, a)
        if x and kind == "printerSettings":
            d = d[:a] + re.sub(rb'\s\w+:id="[^"]*"', b"", x[0]) + d[x.end():]
        elif x and x[0].endswith(b"/>"):
            d = d[:a] + d[x.end():]
    if cut:
        d = re.sub(rb"<(\w+:)?(tableParts|sldLayoutIdLst|externalReferences|pivotCaches|notesMasterIdLst|handoutMasterIdLst|oleObjects)[^>]*></(\w+:)?\2>", b"", d)
        p.put(n, d)
    kinds = {x[0].rpartition("/")[2] for x in mine.values()}
    along = ALONG["officeDocument"] if n == main else ()
    if not whole:
        for kind in along:
            t = None if kind in kinds else next((x for x in p.names() if _type(x)[1] == kind and (x not in taken or kind == "theme")), None)
            if t:
                taken.add(t)
                mine[f"rIdK{len(mine) + 1}"] = ["http://schemas.microsoft.com/office/2006/relationships/vbaProject" if kind == "vbaProject" else RELS + kind, path(t), False]
    elif n == main:
        for kind in ("styles", "sharedStrings"):        # the ones just made
            t = f"{n.partition('/')[0]}/{kind}.xml"
            if t in p.new and kind not in kinds:
                mine[f"rIdK{len(mine) + 1}"] = [RELS + kind, path(t), False]
    need = {"slide": "slideLayout", "slideLayout": "slideMaster", "slideMaster": "theme"}.get(_type(n)[1])
    if need and need not in kinds:
        t = next((x for x, ls in links.items() if _type(x)[1] == need and any(_reach(x, y[1]) == n for y in ls.values())), None) or next((x for x in p.names() if _type(x)[1] == need), None)
        if t:
            mine[f"rIdK{len(mine) + 1}"] = [RELS + need, path(t), False]
            if need == "slideLayout":
                j.note("md.design")
    if mine != was or p.has(rels) and not whole:
        _put_links(p, n, mine)
        if mine or was:
            j.note("md.parts")


def _kinds(p, main, kind):
    """[Content_Types].xml: what each part is. Without it nothing opens."""
    d, name = p.get("[Content_Types].xml"), "[Content_Types].xml"
    exts = {a["Extension"].lower(): a["ContentType"] for a in map(_attrs, re.findall(rb"<(?:\w+:)?Default\s[^>]*>", d)) if len(a) >= 2 and "Extension" in a and "ContentType" in a}
    ones = {a["PartName"].lstrip("/"): a["ContentType"] for a in map(_attrs, re.findall(rb"<(?:\w+:)?Override\s[^>]*>", d)) if "PartName" in a and "ContentType" in a}
    was, here = (dict(exts), dict(ones)), set(p.names()) - {name}
    low = {n.lower() for n in here}
    ones = {n: t for n, t in ones.items() if n.lower() in low}
    had = {n.lower() for n in ones}
    for n in sorted(here, key=number):
        t, ext = _type(n)[0], n.rpartition(".")[2].lower()
        if n.lower() not in had and t and exts.get(ext) != t:
            if n == main:
                t = _main_type(p, kind, t)
            ones[n] = t
        elif n.lower() not in had and ext not in exts:
            exts[ext] = EXTS.get(ext, "application/octet-stream")
    for ext in ("rels", "xml"):
        exts.setdefault(ext, EXTS[ext])
    if (exts, ones) != was or not _sane(d):
        p.put(name, XML + b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' + ("".join(f'<Default Extension="{_esc(a)}" ContentType="{_esc(b)}"/>' for a, b in exts.items()) + "".join(
            f'<Override PartName="/{_esc(a)}" ContentType="{_esc(b)}"/>' for a, b in ones.items())).encode() + b"</Types>")
        p.j.note("md.parts")


def _main_type(p, kind, plain):
    """Templates, shows and files with macros say so here, and it has to agree with the name."""
    ext, app = p.j.ext, {"docx": "word.document", "xlsx": "excel.sheet", "pptx": "powerpoint.presentation"}[kind]
    if ext in (".docm", ".xlsm", ".pptm"):
        return f"application/vnd.ms-{app}.macroEnabled.main+xml"
    if ext in (".dotx", ".xltx", ".potx"):
        return plain.replace("document.main", "template.main").replace("sheet.main", "template.main").replace("presentation.main", "template.main")
    return plain.replace("presentation.main", "slideshow.main") if ext == ".ppsx" else plain


def _odf(j):
    """OpenDocument: the text, the list of parts and the word that says what it is."""
    p, first = _Pack(j), {"odt": "text", "ods": "spreadsheet", "odp": "presentation"}[j.kind]
    listed = p.get("META-INF/manifest.xml")
    if b"encryption-data" in listed:
        j.note("md.locked")
        return
    for n in p.names():
        if n.endswith(".xml") and n not in ("META-INF/manifest.xml", "content.xml"):
            p.text(n, "odf" if n.endswith("styles.xml") else None)
        elif n in p.bad and n != "META-INF/manifest.xml" and n != "content.xml" and not (_type("x/media/" + n.rpartition("/")[2])[1] and _picture_in(p, n)):
            p.drop(n)
    if not j.notes and p.has("styles.xml") and not p.has("content.xml"):
        return      # a template that only has styles
    if not p.has("content.xml") or not p.text("content.xml", "odf"):
        j.note("md.gone")
        raise Hopeless
    if p.gone:
        j.plan["less"] = True
    mime = "application/vnd.oasis.opendocument." + first
    if p.get("mimetype").strip() != mime.encode() and not p.get("mimetype").startswith(b"application/vnd.oasis"):
        p.put("mimetype", mime.encode())
        j.note("md.parts")
    names = [n for n in p.names() if n not in ("mimetype", "META-INF/manifest.xml")]
    if p.gone or not listed or not _sane(listed) or "META-INF/manifest.xml" in p.bad:
        v = (re.search(rb'office:version="(\d\.\d)"', p.get("content.xml")[:PAGE]) or [b"", b"1.2"])[1].decode()
        rows = "".join(f'<manifest:file-entry manifest:full-path="{_esc(n)}" manifest:media-type="{"text/xml" if n.endswith(".xml") else EXTS.get(n.rpartition(".")[2].lower(), "")}"/>' for n in names)
        p.put("META-INF/manifest.xml", XML.replace(b' standalone="yes"', b"") + (f'<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="{v}"><manifest:file-entry manifest:full-path="/" '
              f'manifest:version="{v}" manifest:media-type="{mime}"/>{rows}</manifest:manifest>').encode())
        j.note("md.parts")


def _epub(j):
    p = _Pack(j)
    for n in p.names():
        low = n.lower()
        if low.endswith((".xhtml", ".html", ".htm", ".opf", ".ncx")):
            p.text(n, "html")
        elif n in p.bad and not (_type("x/media/" + n.rpartition("/")[2])[1] and _picture_in(p, n)):
            p.drop(n)
    pages = [n for n in p.names() if n.lower().endswith((".xhtml", ".html", ".htm"))]
    if not pages:
        j.note("md.gone")
        raise Hopeless
    if p.gone:
        j.plan["less"] = True
    if p.get("mimetype").strip() != b"application/epub+zip":
        p.put("mimetype", b"application/epub+zip")
        j.note("md.parts")
    opf = next((n for n in p.names() if n.endswith(".opf")), None)
    if not opf or b"<spine" not in p.get(opf) and b":spine" not in p.get(opf):
        opf, files = opf or "kernice.opf", [n for n in p.names() if n != "mimetype" and not n.startswith("META-INF/") and not n.endswith(".opf")]
        here = opf.rpartition("/")[0] or "."
        items = "".join(f'<item id="i{k}" href="{_esc(os.path.relpath(n, here).replace(os.sep, "/"))}" media-type="{EXTS.get(n.rpartition(".")[2].lower(), "application/octet-stream")}"/>' for k, n in enumerate(files))
        spine = "".join(f'<itemref idref="i{k}"/>' for k, n in enumerate(files) if n in pages)
        title = _esc(os.path.splitext(os.path.basename(j.path))[0] or "book")
        p.put(opf, XML + (f'<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title><dc:language>und</dc:language>'
              f'<dc:identifier id="id">kernice-{zlib.crc32(title.encode()):08x}</dc:identifier></metadata><manifest>{items}</manifest><spine>{spine}</spine></package>').encode())
        j.note("md.chapters")
    box = p.get("META-INF/container.xml")
    if f'"{opf}"'.encode() not in box or not _sane(box):
        p.put("META-INF/container.xml", XML + f'<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="{_esc(opf)}" media-type="application/oebps-package+xml"/></rootfiles></container>'.encode())
        j.note("md.parts")


# ---------------------------------------------------------------------------------------------------------------------------- pdf
WS = rb"[\0\t\n\f\r ]"
OBJ = re.compile(rb"(?<!\d)(\d{1,7})" + WS + rb"+(\d{1,5})" + WS + rb"+obj(?![a-zA-Z])|trailer(?=" + WS + rb"*<<)")
TOKEN = re.compile(WS + rb"*(?:%[^\r\n]*[\r\n]" + WS + rb"*)*(?:(<<)|(>>)|(\[)|(\])|(\d{1,10})" + WS + rb"+(\d{1,5})" + WS + rb"+R(?!\w)|(/[^\0\t\n\f\r ()<>\[\]{}/%]*)|(\()|(<[0-9A-Fa-f\0\t\n\f\r ]*>)|([^\0\t\n\f\r ()<>\[\]{}/%]+))")
QUOTE = re.compile(rb"[^()\\]+|\\.|[()]", re.S)
DATA, ENDS, LAST = re.compile(WS + rb"*stream(?:\r\n|\n|\r)?"), re.compile(WS + rb"*endstream"), re.compile(WS + rb"*endobj")
NEXT = re.compile(rb"[\r\n]\d{1,7} \d{1,5} obj" + WS + rb"*<<")
ENTRY = re.compile(rb"(\d{10})" + WS + rb"+(\d{5})" + WS + rb"+([nf])")


def _value(b, i=0):
    """Reads one thing of a PDF from there: (what it is, where it ends). Names, numbers and texts stay as they are written."""
    stack = []
    while True:
        m = TOKEN.match(b, i)
        if not m:
            raise ValueError
        i, k = m.end(), m.lastindex
        if k in (1, 3):
            if len(stack) > 90:
                raise ValueError
            stack.append([{} if k == 1 else [], None])
            continue
        if k in (2, 4):
            if not stack or isinstance(stack[-1][0], dict) != (k == 2):
                raise ValueError
            v = stack.pop()[0]
        elif k == 6:
            v = int(m[5]), int(m[6])
        elif k == 8:
            a, deep = i - 1, 1
            while deep:
                q = QUOTE.match(b, i)
                if not q:
                    raise ValueError
                i = q.end()
                deep += (q[0] == b"(") - (q[0] == b")")
            v = b[a:i]
        else:
            v = m[k]
            if v in (b"endobj", b"stream", b"obj", b"endstream"):
                raise ValueError
        if not stack:
            return v, i
        box = stack[-1]
        if isinstance(box[0], list):
            box[0].append(v)
        elif box[1] is None:
            if not isinstance(v, bytes) or v[:1] != b"/":
                raise ValueError
            box[1] = v
        else:
            box[0][box[1]], box[1] = v, None


def _dump(v):
    if isinstance(v, dict):
        return b"<<" + b"".join(k + b" " + _dump(x) for k, x in v.items()) + b">>"
    if isinstance(v, list):
        return b"[" + b" ".join(map(_dump, v)) + b"]"
    return b"%d %d R" % v if isinstance(v, tuple) else v


def _refs(v):
    out, todo = [], [v]
    while todo:
        v = todo.pop()
        if isinstance(v, tuple):
            out.append(v[0])
        elif isinstance(v, (dict, list)):
            todo += [x for k, x in v.items() if k != b"/Parent"] if isinstance(v, dict) else v
    return out


def _unrow(d, wide):
    """Undoes the way rows of numbers are written in the indexes of a PDF."""
    out, prev = bytearray(), bytes(wide)
    for i in range(0, len(d) - wide, wide + 1):
        k, row, a, c = d[i], bytearray(d[i + 1:i + 1 + wide]), 0, 0
        for x in range(wide if 0 < k < 5 else 0):
            b = prev[x]
            if k == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                p = a if pa <= pb and pa <= pc else b if pb <= pc else c
            else:
                p = a if k == 1 else b if k == 2 else (a + b) // 2
            row[x] = a = (row[x] + p) & 255
            c = b
        out += row
        prev = row
    return bytes(out)


class _Pdf:
    """The parts of a PDF. at: number → (where, generation) or (0, the pack it is in, its place there)."""

    def __init__(self, j):
        self.j, self.s, self.at, self.ends, self.bad, self.loose, self.hurt = j, j.s, {}, [], [], {}, {}
        self.packs, self.memo, self.span, self.heavy, self.raw, self.key, self.need, self.said = {}, {}, {}, 0, False, None, {}, 0
        self.root, self.pages, self.count, self.tree = None, [], 0, False

    # what is written in one place
    def part(self, at):
        """(number, generation, what it is, where its data starts or 0, where it ends)."""
        for n in (4096, 65536, MB, 4 * MB):
            b = self.s.at(at, n)
            m = OBJ.match(b)
            if not m or not m[1]:
                return None
            try:
                v, i = _value(b, m.end())
            except ValueError:
                if LAST.match(b, m.end()):
                    v, i = b"null", m.end()
                elif len(b) < n:
                    return None
                else:
                    continue
            if i + 64 > len(b) and len(b) == n:
                continue
            d = DATA.match(b, i) if isinstance(v, dict) else None
            return int(m[1]), int(m[2]), v, at + d.end() if d else 0, at + i
        return None

    def tail(self, v, data):
        """(where the data of a part ends, is its length the one it says)."""
        s, n = self.s, self.number(v.get(b"/Length"))
        if n is not None and data + n <= s.size and ENDS.match(s.at(data + n, 32)):
            return data + n, True
        end = s.find(b"endstream", data)
        end = s.size if end < 0 else end
        for at, _ in s.scan(NEXT, data, end):       # its end was lost and this is the next one
            return at, False
        if end < s.size:
            t = s.at(end - 2, 2)
            end -= 2 if t == b"\r\n" else 1 if t[1:] in (b"\r", b"\n") else 0
        return max(data, end), n is not None and 0 <= end - data - n <= 2

    def number(self, v):
        if isinstance(v, tuple):
            v = self.get(v[0])
        return int(v) if isinstance(v, bytes) and v.isdigit() and len(v) < 12 else None

    def get(self, n):
        """What the part number n is, or None."""
        if n in self.memo:
            return self.memo[n]
        v, x = None, self.at.get(n)
        if n in self.loose:
            v = self.loose[n]
        elif x and x[0]:
            p = self.part(x[0])
            v = p[2] if p and p[0] == n else None
            self.heavy += p[4] - x[0] if p else 0
        elif x:
            v = self.unpack(x[1])[0].get(n)
        if len(self.memo) > 50000 or self.heavy > 32 * MB:
            self.memo, self.packs, self.heavy = {}, {}, 0
        self.memo[n] = v
        return v

    def open(self, v, data, end, room=16 * MB):
        """(what the data says, is it whole); (None, True) if it is written in a way that is not looked into."""
        how, more = v.get(b"/Filter"), v.get(b"/DecodeParms")
        how, more = how if isinstance(how, list) else [how] if how else [], more[0] if isinstance(more, list) and more else more
        if len(how) > 1 or how and how[0] not in (b"/FlateDecode", b"/Fl") or end - data > WHOLE:
            return None, True
        d, fine = _flate(self.s, data, end, room) if how else (self.s.at(data, min(end - data, room)), True)
        if isinstance(more, dict) and (self.number(more.get(b"/Predictor")) or 1) >= 10:
            d = _unrow(d, max(1, min(self.number(more.get(b"/Columns")) or 1, 1 << 20)))
        return d, fine

    def unpack(self, n, part=None):
        """The parts that go inside another one: ({number: what it is}, is it whole)."""
        if n in self.packs:
            return self.packs[n]
        out, fine = {}, False
        self.packs[n] = out, fine       # one that needs itself to be read goes no further
        x = self.at.get(n)
        p = part or (self.part(x[0]) if x and x[0] else None)
        if p and p[3] and p[2].get(b"/Type") == b"/ObjStm":
            d, fine = self.open(p[2], p[3], self.tail(p[2], p[3])[0])
            self.heavy += len(d or b"")
            first, many = self.number(p[2].get(b"/First")) or 0, self.number(p[2].get(b"/N")) or 0
            heads = re.findall(rb"\d+", (d or b"")[:first])[:2 * min(many, 1 << 20)]
            fine = fine and d is not None and len(heads) == 2 * many
            for a, b in zip(heads[::2], heads[1::2]):
                with contextlib.suppress(ValueError, IndexError):
                    if len(a) < 8 and len(b) < 10 and first + int(b) < len(d):
                        out[int(a)] = _value(d, first + int(b))[0]
            fine = fine and len(out) >= many * .9
        self.packs[n] = out, fine
        return out, fine

    def rows(self, v, data):
        """The index a PDF keeps in one of its parts: (number, 0 free / 1 loose / 2 packed, a, b)."""
        d, fine = self.open(v, data, self.tail(v, data)[0])
        w = [self.number(x) or 0 for x in v.get(b"/W") or []]
        if d is None or len(w) < 3 or not 0 < sum(w[:3]) < 40:
            raise ValueError
        where = [self.number(x) or 0 for x in v.get(b"/Index") or [b"0", v.get(b"/Size")]]
        p, step = 0, sum(w)
        for a, n in zip(where[::2], where[1::2]):
            for k in range(a, a + min(n, len(d) // step + 1)):
                if p + step > len(d) or p > 2000000 * step:
                    if fine:
                        return
                    raise ValueError
                r = d[p:p + step]
                yield k, int.from_bytes(r[:w[0]], "big") if w[0] else 1, int.from_bytes(r[w[0]:w[0] + w[1]], "big"), int.from_bytes(r[w[0] + w[1]:sum(w[:3])], "big")
                p += step

    # what its index says
    def index(self):
        s, base, seen = self.s, self.j.start, set()
        t = s.at(max(0, s.size - 4096), 4096)
        m = re.search(rb"startxref" + WS + rb"+(\d{1,12})(?!.*startxref)", t, re.S)
        if not m:
            raise ValueError
        todo = [int(m[1])]
        while todo:
            at = todo.pop(0)
            if at in seen:
                continue
            seen.add(at)
            b = s.at(base + at, 4096)
            if len(seen) > 4096 or not b:
                raise ValueError
            lead = len(b) - len(b.lstrip(b"\0\t\n\f\r "))
            if b[lead:lead + 4] == b"xref":
                at = base + at + lead + 4
                while True:
                    b = s.at(at, 64)
                    m = re.match(WS + rb"*(\d{1,8})" + WS + rb"+(\d{1,8})" + WS + rb"+", b)
                    if not m:
                        break
                    a, n, at = int(m[1]), int(m[2]), at + m.end()
                    if n > min(2000000, s.size // 18):
                        raise ValueError
                    b = s.at(at, n * 21 + 2)
                    k = 0
                    for k, e in enumerate(ENTRY.finditer(b), 1):
                        if k == 1 and a == 1 and e[3] == b"f" and e[2] == b"65535":
                            a = 0
                        if e[3] == b"n" and int(e[1]):
                            self.at.setdefault(a + k - 1, (base + int(e[1]), int(e[2])))
                        else:
                            self.at.setdefault(a + k - 1, None)
                        if k == n:
                            at += e.end()
                            break
                    if k < n:
                        raise ValueError
                m = re.match(WS + rb"*trailer", b)
                if not m:
                    raise ValueError
                v = _value(s.at(at, 65536), m.end())[0]
            else:
                p = self.part(base + at + lead)
                if not p or not p[3] or p[2].get(b"/Type") != b"/XRef":
                    raise ValueError
                v = p[2]
                for n, kind, x, y in self.rows(v, p[3]):
                    self.at.setdefault(n, (base + x, y) if kind == 1 else (0, x, y) if kind == 2 else None)
            if not isinstance(v, dict):
                raise ValueError
            self.ends.append(v)
            todo += [n for n in (self.number(v.get(b"/XRefStm")), self.number(v.get(b"/Prev"))) if n]
        self.at = {n: x for n, x in self.at.items() if x}
        self.bad = [n for n, x in sorted(((n, x) for n, x in self.at.items() if x[0]), key=lambda i: i[1]) if not self.right(n, x)]
        self.bad += [n for n, x in self.at.items() if not x[0] and not (self.at.get(x[1]) or (0,))[0]]

    def right(self, n, x):
        b = self.s.at(x[0], 64)
        m = OBJ.match(b, len(b) - len(b.lstrip(b"\0\t\n\f\r ")))
        if m and m[1] and int(m[1]) == n:
            if m.start():
                self.at[n] = x[0] + m.start(), x[1]
            return True
        return False

    # what there really is
    def scan(self):
        """Looks at the whole file, part by part, without trusting its index."""
        s, pos, told, packed, real = self.s, self.j.start, 0, {}, {}
        self.at, self.ends, self.memo, self.packs, self.raw, many = {}, [self.key] if self.key else [], {}, {}, True, 0
        while pos < s.size and many < 500000:
            b = s.at(pos, 32768)
            m = OBJ.search(b)
            if not m or m.end() + 8 > len(b) and pos + len(b) < s.size:
                pos += (m.start() or 1) if m else max(1, len(b) - 32)
                continue
            at, pos, many = pos + m.start(), pos + m.end(), many + 1
            if at - told > 4 * MB:
                told = at
                self.j.bar(.8 * at / s.size)
            if not m[1]:
                with contextlib.suppress(ValueError):
                    v = _value(s.at(at, 65536), 7)[0]
                    self.ends.append(v if isinstance(v, dict) else {})
                continue
            p = self.part(at)
            if not p:
                continue
            n, gen, v, data, end = p
            old, fine = self.at.get(n), True
            if data:
                end, fine = self.tail(v, data)
                self.span[at] = end, fine
                if end >= s.size and old and old[0]:
                    pos = end       # it was cut, but there is an older one
                    continue
                t = ENDS.match(s.at(end, 32))
                end += t.end() if t else 0
            pos = end
            self.at[n] = real[n] = at, gen
            if isinstance(v, dict) and b"/Linearized" in v:
                self.said = min(self.number(v.get(b"/N")) or 0, 1 << 20)
            self.memo.pop(n, None)
            self.packs.pop(n, None)
            kind = v.get(b"/Type") if data else None
            if kind == b"/XRef":
                self.ends.append(v)
                if b"/Encrypt" in v:
                    with contextlib.suppress(ValueError):
                        for k, what, x, y in self.rows(v, data):
                            if what == 2:
                                packed[k] = 0, x, y
                del self.at[n], real[n]
            elif kind == b"/ObjStm" and len(self.at) < 2000000 and not self.locked():
                inside, fine = self.unpack(n, p)
                for i, (k, x) in enumerate(inside.items()):
                    if k != n:
                        self.at[k] = 0, n, i
                        self.loose.pop(k, None)
                        self.memo.pop(k, None)
                        if not fine:
                            self.loose[k] = x
                if not fine:
                    self.hurt[n] = 0
        if self.locked():       # what is inside the packs cannot be read; an index that is still whole says what there is
            self.at, self.hurt, self.loose = {**packed, **real}, {}, {}
        for at, (end, fine) in self.span.items():       # now that the lengths kept apart are known
            if not fine and end < s.size:
                p = self.part(at)
                self.span[at] = self.tail(p[2], p[3]) if p and p[3] and isinstance(p[2].get(b"/Length"), tuple) else (end, fine)

    def sealed(self):
        """Is the list of pages inside a pack that is locked, and in its place? Then the rest is taken on trust."""
        r = next((v[b"/Root"] for v in (reversed(self.ends) if self.raw else self.ends) if isinstance(v.get(b"/Root"), tuple)), (None,))[0]
        x, v = self.at.get(r), self.get(r)
        top = v.get(b"/Pages") if isinstance(v, dict) else None
        x = self.at.get(top[0]) if isinstance(top, tuple) else x if v is None else None
        self.root = r
        return bool(x and not x[0] and (self.at.get(x[1]) or (0,))[0])

    def locked(self):
        return any(b"/Encrypt" in v for v in self.ends)

    def leaves(self):
        """Finds the first part and follows the pages from it: self.tree says if every one was there."""
        kinds = lambda v: v.get(b"/Type") if isinstance(v, dict) else None      # noqa: E731
        self.root, self.pages, self.count, self.tree, seen = None, [], 0, False, set()
        for v in reversed(self.ends) if self.raw else self.ends:
            r = v.get(b"/Root")
            if isinstance(r, tuple) and isinstance(self.get(r[0]), dict) and b"/Pages" in self.get(r[0]):
                self.root = r[0]
                break
        top = self.get(self.root).get(b"/Pages") if self.root is not None else None
        if not isinstance(top, tuple) or not isinstance(self.get(top[0]), dict):
            return
        self.count, self.tree, todo = min(self.number(self.get(top[0]).get(b"/Count")) or 0, 1 << 20), True, [(top[0], {})]
        while todo:
            n, had = todo.pop()
            v = self.get(n)
            if n in seen or not isinstance(v, dict):
                self.tree = False
                continue
            seen.add(n)
            kids = self.get(v[b"/Kids"][0]) if isinstance(v.get(b"/Kids"), tuple) else v.get(b"/Kids")
            had = {**had, **{k: v[k] for k in (b"/MediaBox", b"/CropBox", b"/Resources", b"/Rotate") if k in v}}
            if isinstance(kids, list) and kinds(v) != b"/Page":
                todo += [(k[0], had) for k in reversed(kids) if isinstance(k, tuple)]
            else:
                self.pages.append((n, had))

    def missing(self, page):
        """How much of a page is not there, from 0 (nothing) to 1."""
        seen, todo, lost, fonts, v = {page}, [page], 0, set(), self.get(page)
        text = _refs(v.get(b"/Contents")) if isinstance(v, dict) else [page]
        while todo and len(seen) < 3000:
            n = todo.pop()
            v = self.get(n)
            if v is None or n in self.hurt:
                lost += 1
                if v is None:
                    self.need[n] = b"<</Length 0>>\nstream\n\nendstream" if n in text else b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>" if n in fonts else b"null"
            f = v.get(b"/Font") if isinstance(v, dict) else None
            fonts.update(_refs(self.get(f[0]) if isinstance(f, tuple) else f))
            for k in _refs(v):
                if k not in seen:
                    seen.add(k)
                    w = self.get(k)
                    if not isinstance(w, dict) or w.get(b"/Type") not in (b"/Page", b"/Pages", b"/Catalog", b"/StructElem", b"/StructTreeRoot"):
                        todo.append(k)
        return (.7 if any(self.get(n) is None or n in self.hurt for n in text) else min(.5, lost / len(seen))) if lost else 0

    def weigh(self):
        """Opens every part that is squeezed: the ones that fail are written down with what comes out of them."""
        if self.locked():
            return
        for n, x in sorted(((n, x) for n, x in self.at.items() if x[0]), key=lambda i: i[1]):
            p = self.part(x[0])
            if not p or not p[3]:
                continue
            if x[0] not in self.span:
                self.span[x[0]] = self.tail(p[2], p[3])
            end = self.span[x[0]][0]
            if n not in self.hurt and p[2].get(b"/Type") != b"/XRef":
                how = p[2].get(b"/Filter")
                if (how[0] if isinstance(how, list) and how else how) in (b"/FlateDecode", b"/Fl") and not self.flows(p[3], end):
                    self.hurt[n] = 0
                elif end >= self.s.size:
                    self.hurt[n] = 0
            self.j.bar(min(.95, end / self.s.size))

    def flows(self, data, end):
        un, room = zlib.decompressobj(), ROOM // 16
        for d in self.s.pieces(data, end):
            while d and not un.eof:
                try:
                    room -= len(un.decompress(d, MB))
                except zlib.error:
                    return False
                d = un.unconsumed_tail
                if room < 0:
                    return True
            if un.eof:
                break
        return True


def look_pdf(j):
    s = j.s
    if j.start:
        j.note("md.junk")
    elif s.at(0, 5) != b"%PDF-":
        j.note("md.head")
    p = j.plan = _Pdf(j)
    try:
        p.index()
        p.leaves()
        fine = p.tree and p.pages or p.locked() and p.sealed()
        if fine and not p.bad and j.deep:
            p.weigh()
        if fine and p.bad and not any(p.missing(n) for n, _ in p.pages[:500]):
            for n in p.bad:     # an index with some lines too many: nobody uses them
                p.at.pop(n, None)
            p.bad = []
        if fine and not p.bad and not p.hurt:
            return "broken" if j.notes else "ok"
        if not fine or p.bad:
            j.note("md.index")
    except (ValueError, IndexError, TypeError, AttributeError, KeyError):
        t = s.at(max(0, s.size - 4096), 4096)
        j.note("md.index" if b"%%EOF" in t else "md.cut")
    if not p.hurt or p.bad:
        p.loose, p.hurt, p.span = {}, {}, {}
        p.scan()
        p.weigh()
        p.leaves()
        if len(p.hurt) > 2 and not p.locked():      # everything looks broken: it was locked, and what said so is lost
            key = next((n for n, x in p.at.items() if x[0] and isinstance(p.get(n), dict) and {b"/O", b"/U", b"/R"} <= set(p.get(n))), None)
            if key is not None and (p.number(p.get(key)[b"/R"]) or 0) > 4:
                p.key, p.loose, p.hurt, p.span = {b"/Encrypt": (key, p.at[key][1])}, {}, {}, {}
                p.scan()
                p.leaves()
            if len(p.hurt) > 2 and len(p.hurt) > .8 * sum(b"/Filter" in (p.get(n) or {}) for n, x in p.at.items() if x[0] and isinstance(p.get(n), dict)):
                j.note("md.locked")
                return "hopeless"
    if p.locked() and not p.pages and p.sealed():
        return "broken"
    have = {n for n, _ in p.pages}
    if not p.tree or not have or p.root is None:       # the list of pages is broken: every page there is, in its order
        more = [n for n, x in sorted(p.at.items(), key=lambda i: i[1] if i[1][0] else (p.at.get(i[1][1], (0,))[0], i[1][2])) if n not in have and isinstance(p.get(n), dict) and p.get(n).get(b"/Type") == b"/Page"]
        p.pages += [(n, {}) for n in more]
        p.tree = False
    if not p.pages:
        j.note("md.locked" if p.locked() else "md.gone")
        return "hopeless"
    if p.hurt:
        j.note("md.pieces", n=len(p.hurt))
    return "broken"


def fix_pdf(j, out):
    s, p, where, new, locked = j.s, j.plan, {}, {}, j.plan.locked()
    top = max(p.at, default=0) + 1
    root = p.root
    if not p.tree and p.pages:
        sizes = [v for v in (p.get(n).get(b"/MediaBox") or h.get(b"/MediaBox") for n, h in p.pages if isinstance(p.get(n), dict)) if v]
        for n, had in p.pages:
            v = {**had, **p.get(n), b"/Type": b"/Page", b"/Parent": (top, 0)}
            v.setdefault(b"/MediaBox", sizes[0] if sizes else [b"0", b"0", b"595", b"842"])
            v.setdefault(b"/Resources", {})
            new[n] = v
        new[top] = {b"/Type": b"/Pages", b"/Count": b"%d" % len(p.pages), b"/Kids": [(n, p.at[n][1] if p.at[n][0] and n not in p.loose else 0) for n, _ in p.pages]}
        if root is None:
            root = next((n for n in p.at if isinstance(p.get(n), dict) and p.get(n).get(b"/Type") == b"/Catalog"), top + 1)
        new[root] = {**(p.get(root) or {}), b"/Type": b"/Catalog", b"/Pages": (top, 0)}
        j.note("md.order")
    m = re.match(rb"%PDF-(\d\.\d)", s.at(j.start, 16))
    out.write(b"%PDF-" + max(m[1] if m else b"1.5", b"1.5") + b"\n%\xe2\xe3\xcf\xd3\n")
    old = {n for n, x in p.at.items() if x[0]}
    for k, n in enumerate(sorted(old, key=lambda n: p.at[n])):
        at, gen = p.at[n]
        if n in new or n in p.loose:
            continue
        q = p.part(at)
        if not q or q[0] != n or q[3] and q[2].get(b"/Type") == b"/XRef" or isinstance(q[2], dict) and b"/Linearized" in q[2]:
            continue
        if q[3] and q[2].get(b"/Type") == b"/ObjStm" and n in p.hurt:
            continue
        where[n] = out.tell(), gen
        if not q[3]:
            _copy(s, out, at, q[4])
        else:
            end, right = p.span.get(at) or p.tail(q[2], q[3])
            if n in p.hurt and not locked:
                v, d, how = dict(q[2]), None, q[2].get(b"/Filter")
                if (how[0] if isinstance(how, list) and how else how) in (b"/FlateDecode", b"/Fl"):
                    d = zlib.compress(_flate(s, q[3], end)[0])
                v[b"/Length"] = b"%d" % (len(d) if d is not None else end - q[3])
                out.write(b"%d %d obj\n" % (n, gen) + _dump(v) + b"\nstream\n")
                if d is None:
                    _copy(s, out, q[3], end)
                else:
                    out.write(d)
            elif right:
                _copy(s, out, at, end)
            else:
                out.write(b"%d %d obj\n" % (n, gen) + _dump({**q[2], b"/Length": b"%d" % (end - q[3])}) + b"\nstream\n")
                _copy(s, out, q[3], end)
            out.write(b"\nendstream")
        out.write(b"\nendobj\n")
        if k % 256 == 0:
            j.bar(.1 + .8 * k / len(old))
    for n, v in list(p.loose.items()) + list(new.items()):
        if n in new and v is not new[n]:
            continue
        gen = p.at[n][1] if n in old and n not in p.loose else 0
        where[n] = out.tell(), gen
        out.write(b"%d %d obj\n" % (n, gen) + _dump(v) + b"\nendobj\n")
    total, good, until, p.need = max(p.count, p.said, len(p.pages)), 0, time.monotonic() + 20, {}
    for n, _ in p.pages:
        good += 1 - p.missing(n) if time.monotonic() < until else 1
    for n, v in p.need.items():      # an empty place instead of a hole: some viewers stop at a hole
        if n not in where and n not in p.at and n < 1 << 23:
            where[n] = out.tell(), 0
            out.write(b"%d 0 obj\n" % n + v + b"\nendobj\n")
    packed = {n: x for n, x in p.at.items() if not x[0] and n not in where and x[1] in where}
    end = {b"/Root": (root, where[root][1] if root in where else 0)}
    for v in reversed(p.ends) if p.raw else p.ends:
        for k in (b"/Info", b"/ID", b"/Encrypt"):
            if k in v and (not isinstance(v[k], tuple) or v[k][0] in where or v[k][0] in packed):
                end.setdefault(k, v[k])
    here, last = out.tell(), max([top + 1, *where, *packed])
    if last < 100000 + 4 * len(p.at):       # the ones that are not there are said to be free: some viewers get lost if they are not
        gaps = {n for n in range(last + 1) if n not in where and n not in packed}
    else:
        gaps = {0}
    if packed:
        last += 1
        where[last] = here, 0
        rows = sorted([(n, b"\1" + x[0].to_bytes(6, "big") + x[1].to_bytes(3, "big")) for n, x in where.items()] + [(n, b"\2" + x[1].to_bytes(6, "big") + x[2].to_bytes(3, "big")) for n, x in packed.items()] + [(n, bytes(8) + b"\xff\xff") for n in gaps])
        d = zlib.compress(b"".join(r for _, r in rows))
        end.update({b"/Type": b"/XRef", b"/W": [b"1", b"6", b"3"], b"/Index": [b"%d" % x for a in _runs([n for n, _ in rows]) for x in a], b"/Filter": b"/FlateDecode", b"/Length": b"%d" % len(d)})
    end[b"/Size"] = b"%d" % (last + 1)
    if packed:
        out.write(b"%d 0 obj\n" % last + _dump(end) + b"\nstream\n" + d + b"\nendstream\nendobj\n")
    else:
        out.write(b"xref\n")
        for a, n in _runs(sorted({*gaps, *where})):
            out.write(b"%d %d\n" % (a, n) + b"".join(b"%010d %05d n \n" % where[k] if k in where else b"0000000000 65535 f \n" for k in range(a, a + n)))
        out.write(b"trailer\n" + _dump(end) + b"\n")
    out.write(b"startxref\n%d\n%%%%EOF\n" % here)
    if not total:
        return 99       # it is locked: how much there is of it is not known
    if good < total or p.hurt or not p.tree:
        if len(p.pages) < total:
            j.note("md.pages", n=len(p.pages), all=total)
        elif good < total and "md.pieces" not in j.notes:
            j.note("md.lostparts")
        return max(1, min(99, int(100 * good / max(1, total))))
    return 100


def _runs(ns):
    """Numbers in order → the groups that go together: (first, how many)."""
    out = []
    for n in ns:
        if out and n == out[-1][0] + out[-1][1]:
            out[-1][1] += 1
        else:
            out.append([n, 1])
    return out


def _flate(s, data, end, room=WHOLE):
    """(what comes out of a squeezed part until it breaks, did it get to the end without breaking)."""
    un, out = zlib.decompressobj(), bytearray()
    for d in s.pieces(data, end, 8192):
        safe = un.copy()
        try:
            out += un.decompress(d, room - len(out) + 1)
        except zlib.error:
            with contextlib.suppress(zlib.error):
                for i in range(0, len(d), 32):
                    out += safe.decompress(d[i:i + 32])
            return bytes(out[:room]), False
        if un.eof or len(out) > room:
            break
    return bytes(out[:room]), True


# -------------------------------------------------------------------------------------------------------------------------- sound
RATES = {(3, 1): (32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448), (3, 2): (32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
         (3, 3): (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), (2, 1): (32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
         (2, 2): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)}


def _tag(h):
    """How long the label at the head of a song is, if there is one."""
    if h[:3] != b"ID3" or len(h) < 10 or max(h[6:10]) > 127:
        return 0
    return 10 + (h[6] << 21 | h[7] << 14 | h[8] << 7 | h[9]) + (10 if h[5] & 16 else 0)


def _mp3(h):
    """A frame of MP3: (its length, samples, what it cannot change from one to the next, where its index would be) or None."""
    if len(h) < 4 or h[0] != 255 or h[1] < 224:
        return None
    ver, layer, k, r = h[1] >> 3 & 3, 4 - (h[1] >> 1 & 3), h[2] >> 4, h[2] >> 2 & 3
    if ver == 1 or layer == 4 or k in (0, 15) or r == 3 or h[3] & 3 == 2:
        return None
    v = 3 if ver == 3 else 2
    kbps, rate = RATES[v, layer if v == 3 or layer == 1 else 2][k - 1], (44100, 48000, 32000)[r] // (1 if ver == 3 else 2 if ver == 2 else 4)
    if layer == 1:
        size, samples = (12000 * kbps // rate + (h[2] >> 1 & 1)) * 4, 384
    else:
        samples = 576 if layer == 3 and v == 2 else 1152
        size = samples // 8 * 1000 * kbps // rate + (h[2] >> 1 & 1)
    one = h[3] >> 6 == 3
    return size, samples, (h[1] & 0xFE, r), 4 + ((17 if one else 32) if v == 3 else 9 if one else 17)


def mp3_chain(s, at, n, like=None):
    """Are there n frames in a row from there?"""
    for _ in range(n):
        f = _mp3(s.at(at, 4))
        if not f or like and f[2] != like:
            return False
        at, like = at + f[0], f[2]
        if at >= s.size:
            return True
    return True


def _mp3_next(s, at, end, n=4, like=None):
    """Where the sound goes on: the next place with several frames in a row."""
    while at < end:
        at = s.find(b"\xff", at, end)
        if at < 0:
            break
        if s.at(at + 1, 1) >= b"\xe0" and mp3_chain(s, at, n, like):
            return at
        at += 1
    return end


def look_mp3(j):
    s, h = j.s, j.s.at(0, 10)
    tag, end = _tag(h), s.size
    tail = 128 if s.at(end - 128, 3) == b"TAG" else 0
    end -= tail
    at = tag
    while at < min(end, tag + 65536) and not s.at(at, 4096).strip(b"\0"):       # room left on purpose behind the label
        at += 4096
    d = s.at(at, 4096)
    at += len(d) - len(d.lstrip(b"\0"))
    if not mp3_chain(s, at, 3):
        at = _mp3_next(s, 10 if tag else 0, end)
        if tag and (at < tag or at > tag + 8192):
            j.note("md.sizes")
        elif at < end and at > 4096 and not tag:
            j.note("md.junk")
    if at >= end:
        j.note("md.gone")
        return "hopeless"
    p = j.plan = {"tag": at if tag else 0, "runs": [], "tail": tail, "frames": array("Q"), "said": 0, "xing": 0, "samples": 0, "lost": 0}
    first, start, like, where, foreign = at, at, None, p["frames"], False
    f = _mp3(s.at(at, 4))
    d = s.at(at + f[3], 12)
    if d[:4] in (b"Xing", b"Info") and d[7] & 1:
        p["xing"], p["said"] = at, u32(d, 8)
    while at < end:
        f = _mp3(s.at(at, 4))
        if f and (like is None or f[2] == like or mp3_chain(s, at, 3)):
            if at + f[0] > end:
                break           # nearly every song ends in the middle of one
            where.append(at)
            like, at = f[2], at + f[0]
            if len(where) % 4096 == 0:
                j.bar(at / end)
            continue
        d = s.at(at, 32)
        if d[:8] == b"APETAGEX" or d[:11] == b"LYRICSBEGIN" or d[:3] in (b"TAG", b"ID3") or _dull(s, at, end):
            break
        go = _mp3_next(s, at + 1, end, like=like)
        if go >= end:
            if end - at > 8192:
                foreign = True
            break
        p["runs"].append((start, at))
        p["lost"] += go - at
        start = at = go
    p["runs"].append((start, at))
    p["rest"] = end if foreign else at
    if p["lost"]:
        j.note("md.pieces", n=len(p["runs"]) - 1)
    n = len(where) - (1 if p["xing"] else 0)
    n += p["lost"] * len(where) // max(1, sum(b - a for a, b in p["runs"]))
    if p["said"] and n < p["said"] * .98 and p["said"] - n > 20:
        j.note("md.cut")
    if foreign:
        j.note("md.junk")
    if first and not tag and "md.junk" not in j.notes and first > 4096:
        j.note("md.junk")
    return "broken" if j.notes else "ok"


def _dull(s, at, end):
    """From there on there is only filler."""
    return end - at < 1 << 20 and all(not d.strip(d[:1]) for d in s.pieces(at, end))


def fix_mp3(j, out):
    s, p = j.s, j.plan
    if p["tag"]:
        n = p["tag"] - 10
        out.write(s.at(0, 6) + bytes((n >> 21 & 127, n >> 14 & 127, n >> 7 & 127, n & 127)))
        _copy(s, out, 10, p["tag"])
    base = out.tell()
    for a, b in p["runs"]:
        _copy(s, out, a, b, j)
    if p["rest"] < s.size and s.size - p["rest"] < 16 * MB:
        _copy(s, out, p["rest"], s.size)
    elif p["tail"]:
        _copy(s, out, s.size - 128, s.size)
    where, size = p["frames"], sum(b - a for a, b in p["runs"])
    if p["xing"]:
        f = _mp3(s.at(p["xing"], 4))
        flags = s.at(p["xing"] + f[3] + 7, 1)[0]
        at = base + f[3] + 8
        out.seek(at)
        out.write(u32bytes(len(where) - 1))
        at += 4
        if flags & 2:
            out.write(u32bytes(size))
            at += 4
        if flags & 4 and len(where) > 100:
            lost, moved, runs = 0, [], iter(p["runs"])
            a, b = next(runs)
            for w in where:
                while w >= b:
                    n, was = next(runs, (w, 1 << 62)), b
                    a, b = n
                    lost += a - was
                moved.append(w - lost - p["runs"][0][0])
            out.seek(at)
            out.write(bytes(min(255, 256 * moved[k * len(moved) // 100] // max(1, size)) for k in range(100)))
        out.seek(0, 2)
    good = min(1, (len(where) - 1) / p["said"]) if p["said"] and p["xing"] else 1
    share = min(good, size / max(1, size + p["lost"]))
    return 100 if share == 1 else max(1, min(99, int(100 * share)))


def u32bytes(n):
    return min(n, 0xFFFFFFFF).to_bytes(4, "big")


def _wave(d):
    """Is this a description of sound that makes sense?"""
    if len(d) < 16:
        return False
    code, n, rate, _, block, bits = struct.unpack("<HHIIHH", d[:16])
    if not (code and 0 < n < 65 and 1000 <= rate <= 768000 and block and bits <= 64):
        return False
    return code not in (1, 3, 0xFFFE) or 0 < bits and block == n * ((bits + 7) // 8)


def _chunks(s, at, end, most=1000):
    while at + 8 <= end and most:
        h, most = s.at(at, 8), most - 1
        n = l32(h, 4)
        yield h[:4], at + 8, n
        at += 8 + n + (n & 1)


def _rough(d, w, n):
    """How much the sound jumps from one point to the next, if it is read this way: noise gives more than 1."""
    v = [int.from_bytes(d[i:i + w], "little", signed=True) for i in range(0, len(d) - w + 1, w)]
    return sum(abs(v[i] - v[i - n]) for i in range(n, len(v))) / max(1, sum(map(abs, v)))


def _guess_wave(s, at):
    """How the sound is kept, by how smooth it is when it is read each way: (bytes, channels, where it starts)."""
    d = s.at(at + (s.size - at) // 24 * 12, 24000)
    return min((_rough(d[o:], w, n) * (1 if n == 1 else 1.05), w, n, o) for w in (2, 3) for o in range(w) for n in (1, 2))[1:]


def look_wav(j):
    s = j.s
    if j.start:
        j.note("md.junk")
    h = s.at(j.start, 12)
    p = j.plan = {"fmt": None, "at": 0, "size": 0, "said": 0, "before": [], "after": [], "big": 0}
    known = re.compile(rb"[ -~]{4}")
    if h[:4] in (b"RIFF", b"RF64") and h[8:12] == b"WAVE":
        for k, at, n in _chunks(s, j.start + 12, s.size):
            if not known.fullmatch(k):
                break
            if k == b"ds64" and h[:4] == b"RF64":
                p["big"] = struct.unpack("<Q", s.at(at + 8, 8).ljust(8, b"\0"))[0]
            elif k == b"fmt " and _wave(s.at(at, 16)) and n < 4096:
                p["fmt"] = s.at(at, n)
            elif k == b"data" and not p["at"]:
                n = p["big"] if n == 0xFFFFFFFF and p["big"] else n
                p["at"], p["said"] = at, n
                p["size"] = min(n, s.size - at)
                if n > s.size - at:
                    break
                for k2, at2, n2 in _chunks(s, at + n + (n & 1), s.size):
                    if known.fullmatch(k2) and at2 + n2 <= s.size:
                        p["after"].append((k2, at2, n2))
                break
            elif at + n <= s.size and n < 64 * MB and k != b"fmt ":
                p["before"].append((k, at, n))
    if not p["at"]:
        at = s.find(b"data", 0, MB)
        p["at"] = at + 8 if at >= 0 else 44
        p["said"] = l32(s.at(at + 4, 4)) if at >= 0 else 0
        p["size"] = 0 if at < 0 or not p["said"] else min(p["said"], s.size - p["at"])
        p["before"] = []
        j.note("md.head")
    left = s.size - p["at"]
    if h[:4] == b"RIFX":
        j.notes = {"md.nokind": {}}
        return "unknown"
    if left < 100 and (j.notes or not p["fmt"] or p["said"] > left):
        j.note("md.gone")
        return "hopeless"
    odd = not p["said"] or p["said"] >= 0x7FFFFF00 and not p["big"]
    if odd and p["size"] < left or p["said"] > left + 1 or p["said"] == 0:       # the recorder was turned off before it wrote how long it was
        p["size"], p["after"] = left, []
        j.note("md.sizes" if odd else "md.cut")
    elif left - p["size"] > 4096 and not p["after"] and p["fmt"] and p["fmt"][0] in (1, 0xFE):       # does the sound go on behind its end?
        w, n = p["fmt"][14] // 8, p["fmt"][2]
        if w in (2, 3) and _rough(s.at(p["at"] + p["size"], 24000), w, n) < 1:
            p["size"] = left
            j.note("md.sizes")
    if h[:4] == b"RIFF" and l32(h, 4) > s.size - j.start - 8 + 1 and "md.cut" not in j.notes:
        j.note("md.sizes")
    if not p["fmt"]:
        i = s.find(b"fmt ", 0, 65536)
        if i >= 0 and _wave(s.at(i + 8, 16)):
            n = l32(s.at(i + 4, 4))
            p["fmt"] = s.at(i + 8, n if 16 <= n < 4096 and i + 8 + n <= p["at"] else 16)
    if not p["fmt"]:
        j.note("md.head")
        for f in j.others(GOOD["wav"], 10):
            with contextlib.suppress(OSError), open(f, "rb") as x:
                o = Src(x)
                if o.at(0, 4) == b"RIFF":
                    p["fmt"] = next((o.at(at, n) for k, at, n in _chunks(o, 12, o.size) if k == b"fmt " and 16 <= n < 4096 and _wave(o.at(at, 16))), None)
            if p["fmt"]:
                break
        else:
            w, n, o = _guess_wave(s, p["at"])
            rate, p["at"], p["size"] = 44100 if w == 2 else 48000, p["at"] + o, p["size"] - o
            p["fmt"] = struct.pack("<HHIIHH", 1, n, rate, rate * n * w, n * w, w * 8)
            j.note("md.guess")
    return "broken" if j.notes else "ok"


def fix_wav(j, out):
    s, p = j.s, j.plan
    block = struct.unpack_from("<H", p["fmt"], 12)[0]
    size = p["size"] - p["size"] % block or p["size"]
    parts = [(k, at, n) for k, at, n in p["before"] if k not in (b"ds64", b"JUNK")]
    extra = sum(8 + n + (n & 1) for _, _, n in parts + p["after"])
    whole = 4 + 8 + len(p["fmt"]) + (len(p["fmt"]) & 1) + 8 + size + (size & 1) + extra
    huge = whole + 36 > 0xFFFFFFF0
    out.write((b"RF64\xff\xff\xff\xff" if huge else b"RIFF" + struct.pack("<I", whole)) + b"WAVE")
    if huge:
        out.write(b"ds64" + struct.pack("<IQQQI", 28, whole + 36, size, size // block, 0))
    out.write(b"fmt " + struct.pack("<I", len(p["fmt"])) + p["fmt"] + bytes(len(p["fmt"]) & 1))

    def put(k, at, n):
        out.write(k + struct.pack("<I", min(n, 0xFFFFFFFF)))
        _copy(s, out, at, at + n, j if n > MB else None)
        out.write(bytes(n & 1))

    for x in parts:
        put(*x)
    put(b"data", p["at"], size)
    for x in p["after"]:
        put(*x)
    if "md.cut" in j.notes:
        return max(1, min(99, 100 * size // max(1, p["said"])))
    return 99 if "md.guess" in j.notes else 100


@functools.lru_cache(maxsize=2)
def _crc(poly, bits):
    out = []
    for n in range(256):
        c = n << bits - 8
        for _ in range(8):
            c = c << 1 ^ (poly if c >> bits - 1 else 0)
            c &= (1 << bits) - 1
        out.append(c)
    return out


def _flac(h):
    """The head of a FLAC frame: (its number, samples, rate, channels, bits, does the number count samples) or None."""
    if len(h) < 6 or h[0] != 255 or h[1] & 0xFE != 0xF8 or h[3] & 1:
        return None
    size, rate, ch, bits = h[2] >> 4, h[2] & 15, h[3] >> 4, h[3] >> 1 & 7
    if not size or rate == 15 or ch > 10 or bits in (3, 7):
        return None
    n, i = h[4], 5
    if n > 127:
        k = 8 - (n ^ 255).bit_length()
        if k < 2 or k > 7 or len(h) < 5 + k:
            return None
        n &= (1 << 7 - k) - 1
        for b in h[5:4 + k]:
            if b >> 6 != 2:
                return None
            n = n << 6 | b & 63
        i = 4 + k
    if size in (6, 7):
        many = int.from_bytes(h[i:i + size - 5], "big") + 1
        i += size - 5
    else:
        many = 192 if size == 1 else 576 << size - 2 if size < 6 else 256 << size - 8
    if rate > 11:
        k = 1 if rate == 12 else 2
        rate, i = int.from_bytes(h[i:i + k], "big") * {12: 1000, 13: 1, 14: 10}[rate], i + k
    else:
        rate = (0, 88200, 176400, 192000, 8000, 16000, 22050, 24000, 32000, 44100, 48000, 96000)[rate]
    c, t = 0, _crc(7, 8)
    for b in h[:i]:
        c = t[c ^ b]
    if len(h) <= i or c != h[i]:
        return None
    return n, many, rate, ch + 1 if ch < 8 else 2, (0, 8, 12, 0, 16, 20, 24, 0)[bits], h[1] & 1


def look_flac(j):
    s, t = j.s, _crc(0x8005, 16)
    at = _tag(s.at(0, 10))
    at = at if at and s.at(at, 4) == b"fLaC" else j.start
    p = j.plan = {"info": None, "blocks": [], "runs": [], "total": 0, "lost": 0, "end": 0, "first": None}
    if j.start:
        j.note("md.junk")
    p["head"] = at
    if s.at(at, 4) == b"fLaC":
        at += 4
        while at + 4 < s.size:
            h = s.at(at, 4)
            n = int.from_bytes(h[1:], "big")
            if h[0] & 127 > 6 or at + 4 + n > s.size or not h[0] & 127 and n != 34:
                break
            if not h[0] & 127:
                p["info"] = s.at(at + 4, 34)
            else:
                p["blocks"].append((h[0] & 127, at + 4, n))
            at += 4 + n
            if h[0] & 128:
                break
    info = p["info"]
    if info and not (u16(info) >= 16 and int.from_bytes(info[10:13], "big") >> 4):
        info = p["info"] = None
    if not info:
        j.note("md.head")
        at, p["blocks"] = 0, []
    else:
        p["total"] = u64(info, 10) & 0xFFFFFFFFF
    slow, until, like, begin = j.deep, time.monotonic() + 60, None, at
    p["from"] = begin
    sync = re.compile(b"\xff[\xf8\xf9]")
    prev = None     # (where, what its head says)
    for w, _ in s.scan(sync, at, keep=16):
        f = _flac(s.at(w, 16))
        if not f or like and f[2:4] != like[2:4]:
            continue
        if prev is None and w != begin and info:
            j.note("md.pieces", n=1)
        if prev is not None:
            slow = slow and time.monotonic() < until
            after = f[0] == prev[1][0] + (prev[1][1] if f[5] else 1)
            good = _flac_ok(s, prev[0], w, t) if slow or w - prev[0] > 65536 else after
            if not good and not after and not any(g and g[0] == f[0] + (f[1] if f[5] else 1) for g in (_flac(s.at(x, 16)) for x, _ in s.scan(sync, w + 1, w + 131072, 16))):
                continue        # it only looked like one: it is inside the frame before
            _flac_run(p, prev, w, good)
            j.bar(w / s.size)
        prev, like = (w, f), like or f
    if prev is None:
        j.note("md.gone")
        return "hopeless"
    end = s.size
    if s.at(end - 128, 3) == b"TAG":
        end -= 128
    good = _flac_ok(s, prev[0], end, t)
    _flac_run(p, prev, end, good)
    if p["lost"]:
        j.note("md.pieces", n=p["lost"])
    if not p["runs"]:
        j.note("md.gone")
        return "hopeless"
    if p["total"] and p["end"] < p["total"]:
        j.note("md.cut")
    p["first"] = like
    return "broken" if j.notes else "ok"


def _flac_ok(s, a, b, t):
    c = 0
    for d in s.pieces(a, b):
        for x in d:
            c = c << 8 & 0xFFFF ^ t[c >> 8 ^ x]
    return not c


def _flac_run(p, prev, end, good):
    if not good:
        p["lost"] += 1
        return
    at, f = prev
    if p["runs"] and p["runs"][-1][1] == at:
        p["runs"][-1][1] = end
    else:
        p["runs"].append([at, end])
    p["n"] = p.get("n", 0) + f[1]
    p["block"] = max(p.get("block", 16), f[1])
    p["end"] = (f[0] if f[5] else f[0] * p["block"]) + f[1]


def fix_flac(j, out):
    s, p, f = j.s, j.plan, j.plan["first"]
    if p["info"] and not p["lost"] and len(p["runs"]) == 1 and p["runs"][0][0] == p["from"] and p["end"] == p["total"]:
        _copy(s, out, p["head"], p["runs"][0][1], j)            # all of it is there: as it was
        return 100
    if p["info"]:
        d = bytearray(p["info"])
    else:
        d = bytearray(34)
        d[:4] = struct.pack(">HH", p["block"], p["block"])
        d[10:14] = ((f[2] or 44100) << 12 | f[3] - 1 << 9 | (f[4] or 16) - 1 << 4).to_bytes(4, "big")
    d[4:10] = bytes(6)
    d[13] = d[13] & 0xF0 | p["end"] >> 32 & 15
    d[14:18] = (p["end"] & 0xFFFFFFFF).to_bytes(4, "big")
    d[18:] = bytes(16)      # the seal of the whole sound is no longer that one
    keep = [(k, at, n) for k, at, n in p["blocks"] if k not in (3, 1)]
    out.write(b"fLaC" + bytes([0 if keep else 128, 0, 0, 34]) + d)
    for i, (k, at, n) in enumerate(keep):
        out.write(bytes([k | (128 if i == len(keep) - 1 else 0)]) + n.to_bytes(3, "big"))
        _copy(s, out, at, at + n)
    for a, b in p["runs"]:
        _copy(s, out, a, b, j)
    total = max(p["total"], p["end"])
    return 100 if p["n"] >= total else max(1, min(99, 100 * p["n"] // total))


# -------------------------------------------------------------------------------------------------------------------- mp4 · mov
TOPS = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"uuid", b"udta", b"meta", b"moof", b"mfra", b"sidx", b"styp", b"pnot", b"PICT", b"junk", b"ssix", b"prft", b"emsg", b"pdin"}
AAC = "c-pm8$xg#S47F!GOO_@D3WQTRA*xDLhyw>chX4Ny?6}EHmR90WC(3wves(;P5db1|(8Vp>NDxEUJ~TI@2O#6EYui{@>kQXJG$PhmvQ`W$k7b2lc9Gb`3OlVt#YbXTQCKwsVnq;Kqx4Wb#-=h-kOYMWqy!p7NwAriOr#g034*kS#+8dX38=2?`;u-nr2@8__#Ek0cVH06l}&rD(BDA%oM)i}GZV+E#RM)SHqbo4_1wgnvyT=-wLcrH-Tv*hp)38(SSAXNo@wVPI2SZoYwMxaylfC)V{`YiKRiVp#8_MpSd7tJGxJ_>#XswI9fGTAI7yRUec1kd{~o<wVU4(`GG_`RCNLuO`q|kB_|qRjJq!uTb`A{`mzvK_KOEPme|dHn;CPh^vl$^Kr@nx)ha7qDU8G>c#{nmzJ55)V4@I?2a#|vF%Q(--av`5HR^?^5;6q$W_x0ZlmJ=?L#=If1D9WndZ2G@Anki~r$8G?Z0&ZHyzULd)>WUQ{0~0MHclB7GLeUJm=CrA~{$JYEE!)nu`8?VF1LDILLI"


class _Bits:
    """The first bits of a piece of picture, read one after another."""

    def __init__(self, d):
        d = d.replace(b"\0\0\3", b"\0\0")
        self.v, self.left = int.from_bytes(d, "big"), len(d) * 8

    def u(self, n=1):
        self.left -= n
        if self.left < 0:
            raise ValueError
        return self.v >> self.left & (1 << n) - 1

    def ue(self):
        n = 0
        while not self.u():
            n += 1
            if n > 31:
                raise ValueError
        return (1 << n) - 1 + self.u(n) if n else 0

    def se(self):
        n = self.ue()
        return (n + 1) // 2 if n & 1 else -(n // 2)


def _avc_sps(d):
    """What the settings of H.264 say that is needed here: its id, size, the bits its counters use and the pictures per second."""
    b = _Bits(d[1:])
    profile = b.u(8)
    b.u(16)
    r = {"id": b.ue(), "chroma": 1, "plane": 0, "raw": d}
    if profile in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
        r["chroma"] = b.ue()
        if r["chroma"] == 3:
            r["plane"] = b.u()
        b.ue(), b.ue(), b.u()
        if b.u():
            for i in range(8 if r["chroma"] != 3 else 12):
                if b.u():
                    last = nxt = 8
                    for _ in range(16 if i < 6 else 64):
                        if nxt:
                            nxt = (last + b.se()) % 256
                        last = nxt or last
    r["count"] = b.ue() + 4
    r["order"] = b.ue()
    r["poc"] = b.ue() + 4 if r["order"] == 0 else 0
    if r["order"] == 1:
        b.u(), b.se(), b.se()
        for _ in range(min(255, b.ue())):
            b.se()
    b.ue(), b.u()
    w, h = b.ue() + 1, b.ue() + 1
    r["frames"] = b.u()
    h *= 2 - r["frames"]
    if not r["frames"]:
        b.u()
    b.u()
    r["blocks"], crop = w * h, [0] * 4
    if b.u():
        crop = [b.ue() for _ in range(4)]
    x, y = (2 if r["chroma"] in (1, 2) else 1), (2 if r["chroma"] == 1 else 1) * (2 - r["frames"])
    r["w"], r["h"], r["fps"] = w * 16 - (crop[0] + crop[1]) * x, h * 16 - (crop[2] + crop[3]) * y, 0
    if not (16 <= r["w"] <= 16384 and 16 <= r["h"] <= 16384 and r["count"] <= 16 and r["poc"] <= 16):
        raise ValueError
    with contextlib.suppress(ValueError):
        if b.u():
            if b.u() and b.u(8) == 255:
                b.u(32)
            if b.u():
                b.u()
            if b.u():
                b.u(4)
                if b.u():
                    b.u(24)
            if b.u():
                b.ue(), b.ue()
            if b.u():
                one, all_ = b.u(32), b.u(32)
                r["fps"] = all_ / (2 * one) if one and 5 < all_ / (2 * one) < 250 else 0
    return r


def _hevc_sps(d):
    b = _Bits(d[2:])
    b.u(4)
    subs = b.u(3)
    b.u()
    r = {"level": b.u(88) << 8 | b.u(8), "raw": d, "order": 0, "plane": 0, "frames": 1, "fps": 0, "count": 0, "subs": subs + 1}
    if subs:
        has = [(b.u(), b.u()) for _ in range(subs)]
        b.u(2 * (8 - subs))
        for p, lv in has:
            b.u(88 * p + 8 * lv)
    r["id"], r["chroma"] = b.ue(), b.ue()
    if r["chroma"] == 3:
        r["plane"] = b.u()
    r["w"], r["h"] = b.ue(), b.ue()
    r["blocks"] = (r["w"] // 8 + 1) * (r["h"] // 8 + 1)
    if b.u():
        x, y = (2 if r["chroma"] in (1, 2) else 1), 2 if r["chroma"] == 1 else 1
        r["w"], r["h"] = r["w"] - (b.ue() + b.ue()) * x, r["h"] - (b.ue() + b.ue()) * y
    r["bits"] = (b.ue(), b.ue())
    r["poc"] = b.ue() + 4
    if not (16 <= r["w"] <= 16384 and 16 <= r["h"] <= 16384 and r["poc"] <= 16):
        raise ValueError
    return r


class _Eye:
    """What is needed to know the pictures of H.264 and HEVC when they are seen."""

    def __init__(self, hevc, wide=4):
        self.hevc, self.wide, self.sps, self.pps, self.raw = hevc, wide, {}, {}, {}

    def learn(self, d):
        """The settings of the picture: they come in the index of the video and, in some cameras, in the video too."""
        with contextlib.suppress(ValueError, IndexError):
            k = d[0] >> 1 & 63 if self.hevc else d[0] & 31
            if k == (33 if self.hevc else 7):
                r = (_hevc_sps if self.hevc else _avc_sps)(d)
                self.sps[r["id"]] = r
            elif k == (34 if self.hevc else 8):
                b = _Bits(d[2 if self.hevc else 1:][:64])
                i, of = b.ue(), b.ue()
                if i < 256 and of < 32:
                    self.pps[i] = (of, b.u(), b.u(), b.u(3) if self.hevc else 0)
            self.raw.setdefault(k, d)

    def piece(self, s, p, end):
        """The piece at p: (its size, its kind, where its picture goes, is it whole on its own, does it start a picture, its count), or None."""
        wide = self.wide
        h = s.at(p, 48)
        n = int.from_bytes(h[:wide], "big")
        if n < 2 or n > 64 * MB or p + wide + n > end or len(h) < wide + 2:
            return None
        a, b = h[wide], h[wide + 1]
        if self.hevc:
            k = a >> 1
            if a & 129 or not 0 < b < 8 or k not in HEVC:
                return None
            other = {39: 6, 40: 6, 35: 9, 32: 7, 33: 7, 34: 7}.get(k, 0)
            b = h[wide + 2] if n > 2 else 0
        else:
            k = a & 31
            if a & 128 or k not in (1, 5, 6, 7, 8, 9, 12) or (a & 96 == 0) != (k in (6, 9, 12)) and k != 1:
                return None
            other = {6: 6, 7: 7, 8: 7, 9: 9, 12: 12}.get(k, 0)
        if other:
            if other == 9 and (n > 3 or b & 31 != 16) or other == 7 and n > 4096 or other == 12 and b != 255:
                return None
            if other == 6 and (n > 65536 or h[wide + 2 + self.hevc] < 255 and h[wide + 2 + self.hevc] + 2 > n):
                return None
            return wide + n, k, None, False, False, 0
        try:
            r = _Bits(h[wide + 1 + self.hevc:wide + n])
            if self.hevc:
                first = r.u()
                if k > 15:
                    r.u()
                i = r.ue()
                if i not in self.pps:
                    return None
                of, slices, shown, more = self.pps[i]
                q = self.sps.get(of)
                if not first or q is None:
                    return (wide + n, k, None, 15 < k < 22, bool(first), 0) if q else None
                r.u(more)
                if r.ue() > 2:
                    return None
                r.u(shown + 2 * q["plane"])
                return wide + n, k, 0 if k in (19, 20) else r.u(q["poc"]), 15 < k < 22, True, 0
            first, kind, i = r.ue(), r.ue(), r.ue()
            if kind > 9 or i not in self.pps or k == 5 and kind % 5 not in (2, 4):
                return None
            q = self.sps.get(self.pps[i][0])
            if q is None or first >= q["blocks"]:
                return None
            r.u(2 * q["plane"])
            count, field = r.u(q["count"]), 0
            if not q["frames"] and r.u():
                field = 1 + r.u()
            if k == 5 and r.ue() > 65535:
                return None
            return wide + n, k, r.u(q["poc"]) if q["order"] == 0 else None, k == 5, first == 0 and field != 2, count
        except ValueError:
            return None


HEVC = {*range(10), *range(16, 22), 32, 33, 34, 35, 39, 40}
_VCL = lambda e, k: k < 32 if e.hevc else k in (1, 5)       # noqa: E731


@functools.lru_cache(maxsize=1)
def _aac_books():
    d = zlib.decompress(base64.b85decode(AAC))
    books, at = [None], 0
    for n in (81, 81, 81, 81, 81, 81, 64, 64, 169, 169, 289):
        books.append((d[at:at + 16], d[at + 16:at + 16 + n]))
        at += 16 + n
    steps = b"".join(bytes([k + 1]) * (c << 18 - k) for k, c in enumerate(d[at:at + 19]))       # the 19 bits that come → how many are of this one
    at, bands = at + 19, []
    for _ in range(12):
        line, x = [0], 0
        for v in d[at + 1:at + 1 + d[at]]:
            x += v * 4
            line.append(x)
        bands.append(line)
        at += 1 + d[at]
    return books, steps.ljust(1 << 19, b"\0"), bands


@functools.lru_cache(maxsize=12)
def _aac_book(k):
    """The table of a code for the 16 bits that come: one number (bits | bits of its code << 8 | long ones << 16), and as many as fit (bits | how many << 8)."""
    counts, leaves = _aac_books()[0][k]
    one, at = array("I"), 0
    for size, c in enumerate(counts, 1):
        for v in leaves[at:at + c]:
            one.extend([size + v % 5 | size << 8 | v // 5 << 16] * (1 << 16 - size))
        at += c
    one.extend([0] * (65536 - len(one)))
    fits = [[0]]                                                # the same for 0, 1, 2… 16 bits: a code, and then what fits in the rest
    for r in range(1, 17):
        t, at = [], 0
        for size, c in enumerate(counts[:r], 1):
            for v in leaves[at:at + c]:
                rest, signs = r - size - v % 5, v % 5
                t += [0] * (1 << r - size) if v > 4 else [x + size + signs + 256 for x in fits[rest]] * (1 << signs) if rest > 0 else [size + signs + 256] * (1 << r - size)
            at += c
        fits.append(t + [0] * ((1 << r) - len(t)))
    many = array("I", fits[16])
    return one, many


def _aac(d, rate, channels):
    """How many bytes the piece of AAC sound at the start of d takes: 0 if it is not one. Nothing says it in the file: it has to be read whole."""
    end = len(d) * 8
    if end < 16:
        return 0
    _, steps, bands = _aac_books()
    longs, shorts = bands[(0, 0, 1, 2, 2, 3, 4, 4, 5, 5, 5, 6, 6)[rate]], bands[(7, 7, 7, 8, 8, 8, 9, 9, 10, 10, 10, 11, 11)[rate]]
    d = d + bytes(16)
    p = 0

    def u(n):
        nonlocal p
        i = p >> 3
        v = int.from_bytes(d[i:i + 4], "big") >> 32 - (p & 7) - n & (1 << n) - 1
        p += n
        return v

    def windows():
        if u(1):
            return None
        kind = u(2)
        u(1)
        if kind == 2:
            top, bits, groups = u(4), u(7), [1]
            for i in range(6, -1, -1):
                if bits >> i & 1:
                    groups[-1] += 1
                else:
                    groups.append(1)
            return (shorts, top, groups) if top < len(shorts) else None
        top = u(6)
        return None if u(1) or top >= len(longs) else (longs, top, [1])

    def channel(w):
        nonlocal p
        u(8)
        w = w or windows()
        if not w:
            return False
        line, top, groups = w
        short = line is shorts
        size, parts, noise = 3 if short else 5, [], False
        for g in groups:
            k = 0
            while k < top:
                book, n = u(4), 0
                if book == 12:
                    return False
                while True:
                    x = u(size)
                    n += x
                    if x != (1 << size) - 1:
                        break
                    if n > top:
                        return False
                if not n or k + n > top:
                    return False
                parts.append((book, line[k + n] - line[k], g, n))
                k += n
            if p > end:
                return False
        for book, _, _, n in parts:
            if not book:
                continue
            for _ in range(n):
                if book == 13 and not noise:
                    noise = True
                    p += 9
                    continue
                i = p >> 3
                x = steps[int.from_bytes(d[i:i + 4], "big") >> 13 - (p & 7) & 0x7FFFF] if i < len(d) - 4 else 0
                if not x:
                    return False
                p += x
        if u(1):
            if short:
                return False
            n = u(2) + 1
            if u(6) >= len(longs):
                return False
            p += 9 * n
        if u(1):
            for _ in range(8 if short else 1):
                n = u(1 if short else 2)
                fine = u(1) if n else 0
                for _ in range(n):
                    u(4 if short else 6)
                    order = u(3 if short else 5)
                    if order > (7 if short else 12):
                        return False
                    if order:
                        u(1)
                        skip = order * (3 + fine - u(1))
                        p += skip
        if u(1) or p > end:
            return False
        for book, lines, g, _ in parts:
            if not book or book > 12:
                continue
            n = lines * g // (4 if book < 5 else 2)
            one, many = _aac_book(book)
            while n:
                i = p >> 3
                x = (d[i] << 16 | d[i + 1] << 8 | d[i + 2]) >> 8 - (p & 7) & 65535
                e = many[x]
                if e and e >> 8 <= n:
                    p += e & 255
                    n -= e >> 8
                else:
                    e = one[x]
                    if not e:
                        return False
                    p += e & 255
                    for _ in range(e >> 16):
                        k = 4
                        while u(1):
                            k += 1
                            if k > 12:
                                return False
                        p += k
                    n -= 1
                if p > end:
                    return False
        return True

    got = low = 0
    for _ in range(40):
        kind = u(3)
        if kind == 7:
            p = p + 7 & ~7
            return p >> 3 if got == channels - (channels in (6, 7)) + (channels == 7) and p <= end else 0
        if kind == 6:
            n = u(4)
            n = n + u(8) - 1 if n == 15 else n
            p += 8 * n
        elif kind == 4:
            u(4)
            align, n = u(1), u(8)
            n += u(8) if n == 255 else 0
            p = (p + 7 & ~7 if align else p) + 8 * n
        elif kind in (0, 3):
            u(4)
            if not channel(None):
                return 0
            got, low = got + (kind == 0), low + (kind == 3)
        elif kind == 1:
            u(4)
            w = None
            if u(1):
                w = windows()
                if not w:
                    return 0
                n = u(2)
                if n == 3:
                    return 0
                if n == 1:
                    p += w[1] * len(w[2])
            if not channel(w) or not channel(w):
                return 0
            got += 2
        else:
            return 0
        if p > end or got > channels or low > 1:
            return 0
    return 0


def _box(kind, *parts):
    d = b"".join(parts)
    return struct.pack(">I", len(d) + 8) + kind + d


def _kids(b, at, end):
    """The boxes in a box, in memory: (kind, where, where what it holds starts, where it ends). The last one may be cut."""
    while at + 8 <= end:
        n, k, body = u32(b, at), b[at + 4:at + 8], at + 8
        if n == 1 and at + 16 <= end:
            n, body = u64(b, body), at + 16
        elif n == 0:
            n = end - at
        if n < body - at:
            return
        yield k, at, body, min(end, at + n)
        at += n


def _numbers(b, kind="I"):
    a = array(kind)
    a.frombytes(b[:len(b) - len(b) % a.itemsize])
    if struct.pack("=H", 1) == b"\1\0":
        a.byteswap()
    return a


def _raw(a):
    if struct.pack("=H", 1) == b"\1\0":
        a = array(a.typecode, a)
        a.byteswap()
    return a.tobytes()


class _Track:
    """The pictures or the sound of a video, piece by piece: where each one is, its size, how long it lasts and when it is shown."""

    def __init__(self, at=0):
        self.at, self.kind, self.code, self.scale, self.each, self.eye, self.ear = at, b"", b"", 0, 0, None, None
        self.outside, self.late, self.tables, self.short, self.const = False, 0, {}, False, 0
        self.fill([], [])

    def fill(self, off, size, n=None, dur=1, shift=None, key=None):
        self.off, self.size = array("Q", off), array("I", size)
        self.n = n
        self.dur = dur if isinstance(dur, array) else array("I", [dur]) * len(self.off)
        self.shift, self.key, self.of = shift, key, None
        self.keep = bytearray(b"\1") * len(self.off)

    def many(self, i):
        return self.n[i] if self.n else 1

    def time(self, only=False):
        """How long it lasts, in seconds."""
        return sum(self.many(i) * d for i, d in enumerate(self.dur) if not only or self.keep[i]) / max(1, self.scale)

    def load(self, b, at, end):
        """Reads it from the index of a video, as far as it goes."""
        for k, _, body, stop in _kids(b, at, end):
            if k in (b"mdia", b"minf", b"stbl", b"dinf"):
                self.load(b, body, stop)
            elif k == b"mdhd":
                self.scale = u32(b, body + (20 if b[body:body + 1] == b"\1" else 12))
            elif k == b"hdlr" and not self.kind:
                self.kind = b[body + 8:body + 12]
            elif k == b"dref":
                self.outside = any(not b[c + 3] & 1 for kk, _, c, d in _kids(b, body + 8, stop) if d >= c + 4)
            elif k in (b"stsd", b"stts", b"ctts", b"stss", b"stsz", b"stz2", b"stsc", b"stco", b"co64"):
                self.tables[k] = b[body + 4:stop]
                if k == b"ctts":
                    self.tables[b"sign"] = b[body:body + 1]
                if k == b"stsd":
                    self.codec(b[body + 8:stop])
        return self

    def to_key(self, i):
        """After a hole the pictures need what is gone: from the next one that is whole on its own, unless it is far."""
        if self.key:
            k = self.key.find(1, i)
            if k > i and sum(self.dur[i:k]) < 4 * self.scale:
                self.keep[i:k] = bytes(k - i)

    def codec(self, d):
        """How its pieces can be known, from what the index says of them."""
        self.code, n = d[4:8], u32(d)
        d = d[:n]
        if self.code in (b"avc1", b"avc3", b"hvc1", b"hev1", b"dvh1", b"dvhe"):
            hevc = self.code[:1] != b"a"
            for k, _, a, end in _kids(d, 86, len(d)):
                c = d[a:end]
                if k == (b"hvcC" if hevc else b"avcC") and len(c) > (22 if hevc else 6):
                    e = self.eye = _Eye(hevc, (c[21 if hevc else 4] & 3) + 1)
                    p = 23 if hevc else 5
                    for _ in range(c[22] if hevc else 2):
                        many = u16(c, p + 1) if hevc else c[p] & 31 if p == 5 else c[p] if p < len(c) else 0
                        p += 3 if hevc else 1
                        for _ in range(many):
                            e.learn(c[p + 2:p + 2 + u16(c, p)])
                            p += 2 + u16(c, p)
        elif len(d) > 36 and (self.kind == b"soun" or self.code == b"mp4a"):
            v, channels, bits = u16(d, 16), u16(d, 24), u16(d, 26)
            if self.code == b"mp4a":
                i = d.find(b"esds", 36)
                self.ear = _aac_kind(d[i + 8:]) if i > 0 else None
            elif self.code in (b"samr", b"sawb"):
                self.ear = ("amr", self.code == b"sawb")
            elif self.code in (b"twos", b"sowt", b"raw ", b"in24", b"in32", b"fl32", b"lpcm", b"ulaw", b"alaw", b"ipcm"):
                block = u32(d, 44) if v == 1 and len(d) > 64 else channels * {b"in24": 3, b"in32": 4, b"fl32": 4, b"ulaw": 1, b"alaw": 1}.get(self.code, max(8, bits) // 8)
                if v == 2 and len(d) > 72:
                    block = u32(d, 48) * u32(d, 56) // 8
                self.ear = ("pcm", block) if 0 < block < 4096 else None
            if v == 1 and len(d) > 64:
                self.each = (u32(d, 36), u32(d, 44))
        elif self.code[:2] == b"ap" and self.kind == b"vide":
            self.eye = "prores"

    def spread(self):
        """From the tables of the index to a list of pieces. Sound without compression is counted by whole chunks: it would be millions."""
        t, zero = self.tables, bytes(12)
        places = _numbers(t[b"co64"][4:], "Q") if b"co64" in t else _numbers(t.get(b"stco", b"")[4:])
        z = t.get(b"stsz", zero)
        const, sizes = u32(z), None
        if b"stz2" in t and b"stsz" not in t:
            z = t[b"stz2"]
            const, bits = 0, z[3] if len(z) > 8 else 8
            d = z[8:]
            sizes = _numbers(d, "H") if bits == 16 else d if bits == 8 else bytes(x for v in d for x in (v >> 4, v & 15))
        elif not const:
            sizes = _numbers(z[8:])
        total = u32(z, 4)
        if sizes is not None:
            total = min(total, len(sizes))
        plan = _numbers(t.get(b"stsc", b"")[4:])
        plan = [tuple(plan[i:i + 3]) for i in range(0, len(plan) - 2, 3)]
        real = const
        if const and self.each and self.each[0] and self.each[1]:
            real = 0                    # an old way of QuickTime: the size is of a packet, not of each one
        elif const == 1 and self.ear and self.ear[0] == "pcm":
            real = self.ear[1]
        off, size, n, of, i, r = array("Q"), array("I"), array("I"), array("I"), 0, 0
        for c, at in enumerate(places, 1):
            while r + 1 < len(plan) and plan[r + 1][0] <= c:
                r += 1
            if r >= len(plan) or i >= total:
                break
            many = min(plan[r][1], total - i)
            if const:
                x = many * real if real else many * self.each[1] // self.each[0]
                if x >= 1 << 32:
                    break
                off.append(at), size.append(x), n.append(many), of.append(plan[r][2])
            else:
                for x in sizes[i:i + many]:
                    off.append(at), size.append(x)
                    at += x
                of.extend([plan[r][2]] * many)
            i += many
        times = _numbers(t.get(b"stts", b"")[4:])
        shifts = _numbers(t.get(b"ctts", b"")[4:], "i" if t.get(b"sign") == b"\1" else "I")
        dur, k, left = array("I"), 0, times[0] if times else 0
        for many in (n if const else [1] * len(off)):
            while left <= 0 and k + 3 < len(times):
                k += 2
                left += times[k]
            dur.append(times[k + 1] if k + 1 < len(times) else 1)
            left -= many
        shift = None
        if shifts and not const:
            shift = array("q")
            for k in range(0, len(shifts) - 1, 2):
                shift.extend([shifts[k + 1]] * min(shifts[k], len(off) - len(shift)))
            shift.extend([shift[-1] if shift else 0] * (len(off) - len(shift)))
        key = None
        if b"stss" in t and not const:
            key = bytearray(len(off))
            for k in _numbers(t[b"stss"][4:]):
                if 0 < k <= len(key):
                    key[k - 1] = 1
        self.fill(off, size, n if const else None, dur, shift, key)
        self.of, self.const = of if of and max(of) != 1 else None, const
        self.short = i < u32(z, 4)          # the index was cut before its end
        return self

    def right(self, s, i, move=0, full=False):
        """Is this piece what it should be? None if there is no way to know."""
        at, n = self.off[i] + move, self.size[i]
        if at < 0 or at + n > s.size:
            return False
        if not n:
            return None
        if isinstance(self.eye, _Eye):
            e, end = self.eye, at + n
            while at < end:
                h = s.at(at, e.wide + 2)
                x = int.from_bytes(h[:e.wide], "big")
                if not x:
                    return end - at < 16
                if x < 1 or at + e.wide + x > end or h[e.wide] & 128 or e.hevc and len(h) == e.wide + 2 and not h[-1] & 7:
                    return False
                if full and _VCL(e, h[e.wide] >> 1 & 63 if e.hevc else h[e.wide] & 31):
                    d = s.at(at + e.wide, x)
                    real = len(d.rstrip(b"\0"))
                    if x - real > 8 or d.find(b"\0\0\0", 0, real) >= 0:       # this never comes inside a picture: the disk lost a piece of it
                        return False
                at += e.wide + x
            return True
        if self.eye == "prores":
            return s.at(at + 4, 4) == b"icpf"
        if self.ear and self.ear[0] == "aac":
            d = s.at(at, n)
            return n - 8 <= _aac(d, *self.ear[1:]) <= n if n > 1 else None
        if self.ear and self.ear[0] == "amr":
            end = at + n
            while at < end:
                n = _heard(s, at, end, self.ear)
                if not n:
                    return False
                at += n
            return at == end
        return None


def _aac_kind(d):
    """From the card of the sound: ("aac", speed, channels), or ("mp3",)."""
    p = 0
    with contextlib.suppress(IndexError, ValueError):
        while p < len(d):
            tag, p, n = d[p], p + 1, 0
            while True:
                c, p = d[p], p + 1
                n = n << 7 | c & 127
                if c < 128:
                    break
            if tag == 3:
                flags, p = d[p + 2], p + 3
                p += (2 if flags & 128 else 0) + (d[p] + 1 if flags & 64 else 0) + (2 if flags & 32 else 0)
            elif tag == 4:
                if d[p] in (0x69, 0x6B):
                    return ("mp3",)
                if d[p] not in (0x40, 0x66, 0x67, 0x68):
                    return None
                p += 13
            elif tag == 5:
                b = _Bits(d[p:p + n] + bytes(4))
                kind, rate = b.u(5), b.u(4)
                if rate == 15:
                    b.u(24)
                channels = b.u(4)
                if kind in (5, 29):
                    if b.u(4) == 15:
                        b.u(24)
                    kind = b.u(5)
                return ("aac", rate, channels) if kind == 2 and rate < 13 and 0 < channels < 8 and not b.u() else None
            else:
                p += n
    return None


def _tops(s, at=0):
    """The big boxes of a video: (kind, where, where what it holds starts, where it ends). It stops at the first thing that is not one."""
    out = []
    while at + 8 <= s.size and len(out) < 1000000:
        h = s.at(at, 16)
        n, k, body = u32(h), h[4:8], at + 8
        if n == 1:
            n, body = u64(h, 8), at + 16
        elif n == 0:
            n = s.size - at
        if n < body - at or k not in TOPS and (at + n > s.size or not re.fullmatch(rb"[ -~\xa9]{4}", k)):
            break
        out.append((k, at, body, at + n))
        at += n
    return out


def _index_of(s, tops):
    """The index of the video: (where it starts, its bytes), also when nothing leads to it any more."""
    for k, at, _, end in tops:
        if k == b"moov":
            return at, s.at(at, min(end - at, WHOLE))
    rx, best = re.compile(rb"moov[\s\S]{4}(?:mvhd|trak|iods|udta|cmov)"), None
    for a, b in ((0, min(s.size, 64 * MB)), (max(64 * MB, s.size - 64 * MB), s.size)):
        for at, _ in s.scan(rx, a, b):
            n = u32(s.at(at - 4, 4)) if at > 3 else 0
            if n > 100:
                best = at - 4, s.at(at - 4, min(n, s.size - at + 4, WHOLE))
    return best


def _tracks(b):
    out = []
    for k, _, body, end in _kids(b, 0, len(b)):
        if k == b"moov":
            for k2, at, body2, end2 in _kids(b, body, end):
                if k2 == b"trak" and len(out) < 100:
                    with contextlib.suppress(ValueError, IndexError, struct.error, OverflowError):
                        out.append(_Track(at).load(b, body2, end2).spread())
    return out


def _steps(s, t, first, final):
    """Where pieces are missing or there are some that are not its own: [(from this byte on, how much it all moved)]."""
    n, tries = len(t.off), 24

    def holds(i, m):
        return t.right(s, i, m) and (i + 1 >= n or sum(bool(t.right(s, k, m)) for k in range(i, min(n, i + 4))) > 1)

    def hunt(i, stop, known):
        """The first piece from i on whose place is known: (which one, how much it moved)."""
        nonlocal tries
        for k in range(i, min(stop, i + 40)):
            for m in known:
                if holds(k, m):
                    return k, m
        tries -= 1
        if not isinstance(t.eye, _Eye) or tries < 0:
            return None
        for m in known:
            at = max(0, t.off[i] + m - 4 * MB)
            d = s.at(at, 8 * MB)
            for k in range(i, min(stop, i + 40)):
                for less in (0, 6):                 # each picture carries its size in front; some, a mark of 6 bytes before
                    x = t.size[k] - t.eye.wide - less
                    p = d.find(x.to_bytes(t.eye.wide, "big")) if x > 255 else -1
                    while p >= 0:
                        m = at + p - less - t.off[k]
                        if holds(k, m):
                            return k, m
                        p = d.find(x.to_bytes(t.eye.wide, "big"), p + 1)
        return None

    def between(lo, a, hi, z):
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if holds(mid, a):
                lo = mid
            elif holds(mid, z):
                hi = mid
            else:
                found = hunt(mid, hi, (a, z))
                if not found:
                    hi = mid
                elif found[1] == a:
                    lo = found[0]
                elif found[1] == z:
                    while mid > lo + 1 and not holds(mid - 1, a) and not holds(mid - 1, z):     # what is broken in between belongs to nobody
                        mid -= 1
                    hi = mid
                    if holds(mid - 1, a):
                        break
                else:
                    between(lo, a, *found)
                    lo, a = found
        if a != z:
            out.append((t.off[hi], z))

    out, last, now = [(0, first)], 0, first
    for i in sorted({*range(0, n, max(1, n // 60)), n - 1}):
        if i <= last or holds(i, now):
            last = max(i, last)
            continue
        found = hunt(i, n, (now, final))
        if found:
            if found[1] != now:
                between(last, now, *found)
            last, now = found
    return out


def look_mp4(j):
    s = j.s
    tops = _tops(s, j.start)
    whole = bool(tops) and tops[-1][3] == s.size
    where, b = _index_of(s, tops) or (0, b"")
    told = any(k == b"moov" for k, *_ in tops)
    if b[12:16] == b"cmov":
        return "ok" if told else "unknown"
    tracks = _tracks(b)
    if any(k == b"moof" for k, *_ in tops) or not any(len(t.off) for t in tracks) and s.find(b"moof", 0, 64 * MB) > 0:
        return _look_parts(j, tops, whole)
    mine = [t for t in tracks if len(t.off) and not t.outside]
    if not mine:
        if b and whole and not any(k == b"mdat" and end - body > 4096 for k, _, body, end in tops):
            return "ok"         # it has nothing inside, but it is not broken
        return _look_scan(j, tops, tracks, b)
    if not told or where + u32(b) > s.size and u32(b) != 1:
        j.note("md.index")
        if any(t.short for t in mine) or len(mine) < len(tracks) or where + len(b) == s.size and not any(t.ear for t in mine):
            j.notes.clear()
            return _look_scan(j, tops, tracks, b)
    last = max(t.off[i] + t.size[i] for t in mine for i in (len(t.off) - 1, max(range(len(t.off)), key=t.off.__getitem__)))
    judge = next((t for t in sorted(mine, key=lambda t: t.kind != b"vide") if any(t.right(s, i, m) for m in (0, j.start) for i in range(min(40, len(t.off))))), None)
    if judge is None:
        judge = next((t for t in mine if t.eye or t.ear and t.ear[0] == "aac"), None)
    # Has everything moved? What it says is compared with what there is in those places, at the beginning and at the end.
    moves = [0] + [m for m in {j.start, where - last if where > min(mine[0].off) else 0} if m]
    for k, _, _, end in tops:
        if k == b"mdat" and end < where:
            moves.append(where - end)
    for k, at, body, end in tops:
        if k == b"mdat" and end != s.size and whole is False and at > where:
            moves.append(s.size - end)
        if k == b"mdat":
            moves.append(body - min(t.off[0] for t in mine))
    moves = list(dict.fromkeys(moves))[:12]
    first = final = j.start
    steps = [(0, final)]                            # (from this byte on, everything moved this much)
    proof = 0
    if judge:
        n = len(judge.off)
        good = lambda m, some: sum(bool(judge.right(s, i, m)) for i in some)      # noqa: E731
        first = max(moves, key=lambda m: good(m, range(min(8, n))))
        final = max(moves, key=lambda m: good(m, range(max(0, n - 8), n)))
        a, z = good(first, range(min(8, n))), good(final, range(max(0, n - 8), n))
        first, final = first if a else final, final if z else first
        if not a and not z and good(0, range(0, n, max(1, n // 40))) < 2:
            j.notes.pop("md.index", None)
            return _look_scan(j, tops, tracks, b)
        steps, proof = _steps(s, judge, first, final), a + z
    if steps[0][1] > 0:
        j.note("md.junk")
    elif steps[0][1] < 0:
        j.note("md.head")
    at = lambda x: next(m for y, m in reversed(steps) if x >= y)       # noqa: E731
    if judge and (len(steps) > 1 or j.notes or proof > 11):
        some = range(0, n, max(1, n // 200))
        if sum(judge.right(s, i, at(judge.off[i])) is False for i in some) * 2 > len(some):         # nothing is where it says: better look for it
            j.notes.clear()
            return _look_scan(j, tops, tracks, b)
    bad = cut = 0
    for t in mine:
        moved = array("Q", bytes(8 * len(t.off)))
        for i, x in enumerate(t.off):
            y, z = x + at(x), x + t.size[i]
            if y < 0 or y + t.size[i] > s.size or len(steps) > 1 and any(x < b < z for b, _ in steps):
                t.keep[i], y = 0, 0
                cut += 1
            moved[i] = y
        t.off = moved
    if len(steps) == 1 and cut and not steps[0][1]:
        j.note("md.cut")
    # And now each picture is looked at: a piece that the disk lost stops the player there.
    spots = [(x + m - 65536, x + m + 65536) for x, m in steps[1:]]
    for t in sorted(mine, key=lambda t: t is not judge):
        n, exact = len(t.off), isinstance(t.eye, _Eye)
        full = j.deep and s.size < 2048 * MB
        if t is judge:
            seen = range(0, n, 1 if full and (exact or n < 20000) else max(1, n // 200))
        elif t.ear and t.ear[0] in ("aac", "amr") and spots:
            seen = sorted({*(i for i, at in enumerate(t.off) if any(a <= at < z for a, z in spots[:50])), *range(0, n, max(1, n // 100))})
        else:
            seen = range(0, n, max(1, n // 100))
        wrong = [i for i in seen if t.keep[i] and t.right(s, i, 0, full) is False]
        if len(wrong) * 2 > len(seen) and t is judge:
            wrong = []                      # this is not damage: it is a way of keeping it that is not known here
        if wrong and len(seen) < n:             # its neighbours too
            done, jump = set(seen), n // 100
            wrong = sorted({*wrong, *(i for x in wrong[:60] for i in range(max(0, x - jump), min(n, x + jump + 1)) if i not in done and t.keep[i] and t.right(s, i, 0, full) is False)})
        for k, i in enumerate(wrong):
            t.keep[i] = 0
            bad += t is judge and (not k or wrong[k - 1] != i - 1)
            if t is judge and exact:
                spots.append((t.off[i] - 65536, t.off[i] + t.size[i] + 65536))
        if t is judge and exact:
            for i in range(1, n):
                if t.keep[i] and not t.keep[i - 1]:
                    t.to_key(i)
        elif wrong and not bad:
            bad = 1
        j.bar(.1)
    if bad or len(steps) > 1:
        j.note("md.pieces", n=max(len(steps) - 1, bad))
    if any(k == b"mdat" and end > s.size for k, _, _, end in tops) and not j.notes:
        j.note("md.sizes")
    if not j.notes:
        return "ok"
    if not any(any(t.keep) for t in mine):
        j.note("md.gone")
        return "hopeless"
    j.plan = ("keep", tops, b, mine, tracks)
    return "broken"


def _look_parts(j, tops, whole):
    """A video written in parts, each one with its own index: the ones that are whole are good."""
    s, keep, at, holes = j.s, [], j.start, 0
    if j.start:
        j.note("md.junk")
    elif whole and tops[-1][3] <= s.size:
        return "ok"
    rx = re.compile(rb"moof[\s\S]{4}mfhd")
    init, wait, back = False, None, 0
    while at < s.size:
        for k, a, body, end in (tops if at == j.start else _tops(s, at)):
            if end > s.size:
                back = body
                break
            if k == b"moof":
                wait = a
            elif k == b"mdat" and wait is not None:
                keep.append((wait, end))
                wait, back = None, body
            elif k in (b"ftyp", b"moov"):
                keep.append((a, end))
                init |= k == b"moov"
            at = end
        if at >= s.size:
            break
        nxt = next((p - 4 for p, _ in s.scan(rx, max(back, j.start) + 8) if p - 4 > max(back, j.start)), None)
        if nxt is None:
            break
        if keep and nxt < keep[-1][1]:                  # that part said it was longer than it is: a piece of it is gone
            keep.pop()
        at, wait, back = nxt, None, nxt
        holes += 1
        j.bar(.1 * at / s.size)
    if not init or len(keep) < 2:
        j.note("md.gone")
        return "hopeless"
    if holes:
        j.note("md.pieces", n=holes)
    if at < s.size:
        j.note("md.cut")
    j.plan = ("parts", keep)
    return "broken" if j.notes else "ok"


# ---- a video without its index: each picture and each bit of sound is found by its shape
_AMR = (13, 14, 16, 18, 20, 21, 27, 32, 6), (18, 24, 33, 37, 41, 47, 51, 59, 61, 6)


def _heard(s, p, end, ear):
    """How many bytes the bit of sound at p takes, or 0."""
    if ear[0] == "aac":
        d = s.at(p, min(end - p, 768 * ear[2] + 64))
        return _aac(d, ear[1], ear[2])
    h = s.at(p, 4)
    if ear[0] == "amr":
        sizes = _AMR[ear[1]]
        return sizes[h[0] >> 3] if h and not h[0] & 131 and h[0] >> 3 < len(sizes) and h[0] & 4 else 0
    if ear[0] == "mp3":
        x = _mp3(h) if len(h) == 4 else None
        return x[0] if x else 0
    return 0


class _Reel:
    """Walks over what the video holds and writes down what it finds."""

    def __init__(self, s, eye, ear, at, end):
        self.s, self.eye, self.ear, self.at, self.end = s, eye, ear if ear else None, at, end
        self.pcm, self.runs = ear[1] if ear and ear[0] == "pcm" else 0, []
        self.pics, self.keys, self.show, self.sounds, self.long = array("Q"), bytearray(), array("q"), array("Q"), array("I")
        self.cuts, self.sizes, self.lost, self.holes, self.steps, self.group = [], array("I"), 0, 0, 0, 0
        self.mark = re.compile(rb"\0(?=[\s\S]{3}[" + (b"\\x00\\x02\\x04\\x06\\x08\\x0a\\x0c\\x0e\\x10\\x12\\x20-\\x2a\\x40\\x42\\x44\\x46\\x4e][\\x01-\\x07" if eye and eye.hevc else b"\\x01\\x21\\x41\\x61\\x25\\x45\\x65\\x06\\x27\\x47\\x67\\x28\\x48\\x68\\x09") + b"])")

    def any(self, p):
        if p >= self.end:
            return True
        return bool(self.eye and self.eye.piece(self.s, p, self.end) or self.ear and _heard(self.s, p, self.end, self.ear)) or not self.s.at(p, 32).strip(b"\0")

    def over(self, p):
        """Sound without compression has no shape: with the sizes of the other video, is there a picture on its other side?"""
        for n in self.runs:
            if p + n == self.end or p + n < self.end and self.eye.piece(self.s, p + n, self.end):
                return n
        return 0

    def sync(self, p):
        """The next place where a picture, or a run of sound, starts for sure."""
        if self.eye:
            for q, _ in self.s.scan(self.mark, p, self.end):
                x = self.eye.piece(self.s, q, self.end)
                if x and (self.any(q + x[0]) or self.pcm and self.over(q + x[0])):
                    return q
            return self.end
        while p < self.end:
            q = p
            for _ in range(4):
                n = _heard(self.s, q, self.end, self.ear)
                q += n
                if not n or q >= self.end:
                    break
            if n:
                return p
            p += 1
        return self.end

    def run(self, bar=None, most=1 << 62):
        s, eye, ear, end, p = self.s, self.eye, self.ear, self.end, self.at
        mono = ear and ear[0] == "aac" and ear[2] != 2
        was, start, begun, shown, key, low, high, count, torn, seen = "", 0, False, None, False, 0, 0, None, False, False
        half = 0

        def close(to):
            nonlocal begun, low, high, torn
            if not begun:
                return
            begun = False
            if key and (shown == 0 or shown is None or not half) and k0 in ((19, 20) if eye.hevc else (5,)):
                self.group += 1
                low = high = 0
            when = shown
            if shown is not None and half:
                if shown < low and low - shown >= half:
                    high += 2 * half
                elif shown > low and shown - low > half:
                    high -= 2 * half
                when = high + shown
                if refer:
                    low = shown
                else:
                    high = when - shown if abs(when - low) < half else high
            self.pics.append(start), self.sizes.append(to - start), self.keys.append(key)
            self.show.append(self.group << 40 | (when if when is not None else len(self.pics)) + (1 << 30))

        k0, refer = 0, True
        while p < end and self.steps < most:
            self.steps += 1
            if bar and not self.steps & 255:
                bar((p - self.at) / max(1, end - self.at))
            x = eye.piece(s, p, end) if eye else None
            n = 0
            if ear and not self.pcm and (not x or mono and s.at(p, 1) == b"\0"):
                n = _heard(s, p, end, ear)
                if x and n and (not self.any(p + n) or self.any(p + x[0]) and was != "a"):
                    n = 0
                if n and not x and was != "a" and not self.any(p + n):
                    n = 0
            if n:
                close(p)
                self.sounds.append(p), self.long.append(n)
                was, p = "a", p + n
                continue
            if x:
                size, k, when, whole, first, no = x
                picture = _VCL(eye, k)
                if was == "v" and begun and (picture and first and seen or not picture and seen and k not in (12, 40)):
                    close(p)
                if was != "v":
                    close(p)
                if not begun:
                    begun, start, seen, key, shown, refer = True, p, False, False, None, True
                if picture and not seen:
                    seen, k0, key, shown = True, k, whole, when
                    half = (1 << eye.sps[next(iter(eye.sps))]["poc"]) // 2 if when is not None else 0
                    refer = (k > 9 or k & 1 == 1) if eye.hevc else s.at(p + eye.wide, 1)[0] & 96 > 0
                    if torn and (eye.hevc or count is not None and (no - count) % (1 << (eye.sps[next(iter(eye.sps))]["count"] or 8)) > 1):
                        self.cuts.append(len(self.pics))
                    count, torn = no, False
                if not picture and not eye.hevc and k in (7, 8) or eye.hevc and k in (32, 33, 34):
                    eye.learn(s.at(p + eye.wide, size - eye.wide))
                was, p = "v", p + size
                continue
            # Nothing known here: filler, sound without compression, another kind of data or damage
            close(p)
            q = p
            for d in s.pieces(p, end, 65536):
                rest = d.lstrip(b"\0")
                q += len(d) - len(rest)
                if rest:
                    break
            if q - p >= 64:
                q -= eye.wide - 1 if eye and q < end else 0
                p, was = (q if eye else q), ""
                continue
            n = self.over(p) if self.pcm else 0
            q = p + n if n else self.sync(p + 1)
            if self.pcm:
                n = (q - p) // self.pcm * self.pcm
                if n:
                    self.sounds.append(p), self.long.append(n)
            else:
                self.lost += q - p
                self.holes += 1
                torn = True
            was, p = "", q
        close(p)
        self.at_end = p
        return self


def _guess_ears(s, starts, end, eye=None):
    """How the sound is, if only the sound is left to know it: the way of reading it that goes from one picture to the next, or on and on."""
    for rate, channels in ((4, 2), (4, 1), (8, 1), (8, 2), (11, 1), (7, 1), (6, 2), (5, 2), (5, 1)):
        ear, good = ("aac", rate, channels), 0
        for at in starts:
            p, n = at, 0
            while n < 30:
                x = _heard(s, p, end, ear)
                if not x:
                    break
                p, n = p + x, n + 1
            good += n == 30 or n > 0 and eye is not None and eye.piece(s, p, end) is not None
        if good * 5 > len(starts) * 4:
            return ear
    return None


def _chunks_of(t):
    """The usual sizes of the runs of sound without compression, in the index of a video."""
    seen = {}
    for n in t.size[:5000]:
        seen[n] = seen.get(n, 0) + 1
    usual = sorted(seen, key=seen.get, reverse=True)[:6]
    return [n for n in dict.fromkeys(usual + [2 * n for n in usual[:3]]) if n]


def _look_scan(j, tops, own, b):
    """No index: is there a way to make it again? With what is left of its own, with another video of the same camera or with what it carries inside."""
    s, tried, strange = j.s, [], []
    at, end = j.start, s.size
    for k, _, body, stop in tops:
        if k == b"mdat":
            at, end = body, min(stop, s.size)
            if stop < s.size and not any(k2 == b"moov" for k2, *_ in tops) or s.size - stop < 0:
                end = s.size
            break
        if k != b"moov":
            at = min(stop, s.size)
    if end - at < 1024 or _empty(s):
        j.note("md.gone")
        return "hopeless"

    def attempt(tracks, moov, name, head):
        eye = next((t for t in tracks if isinstance(t.eye, _Eye) and t.eye.sps and t.eye.pps), None)
        ear = next((t for t in tracks if t.ear), None)
        if not eye and (not ear or ear.ear[0] == "pcm" or any(t.kind == b"vide" for t in tracks)):
            strange.extend(t.code for t in tracks if t.code)
            return
        most = 400
        runs = _chunks_of(ear) if ear and ear.ear[0] == "pcm" else []
        r = _Reel(s, eye and eye.eye, ear and ear.ear, at, min(end, at + 48 * MB))
        r.runs = runs
        lead = 0 if r.any(at) or runs and r.over(at) else r.sync(at) - at
        r.at += lead
        r.run(None, most)
        got = sum(r.sizes) + sum(r.long)
        span = max(1, r.at_end - r.at)
        fit = got / span if len(r.pics) + len(r.sounds) > 3 else 0
        if eye and not len(r.pics) or lead > 32 * MB:
            fit = 0
        if fit > .5:
            size = lambda a: sum(a) / max(1, len(a))        # noqa: E731
            near = abs(size(r.sizes) / max(1, size(eye.size[:400])) - 1) if eye and len(eye.off) else 0
            tried.append((-round(fit, 2), round(min(near, 9)), len(tried), eye, ear, moov, name, head, lead))

    if own:
        attempt(own, b, "", b"")
    if not tried or not tried[0][4]:
        head = s.at(j.start, 64) if tops and tops[0][0] == b"ftyp" else b""
        head = head[:u32(head)] if head else b""
        for f in j.others(GOOD["mp4"], 12):
            with contextlib.suppress(OSError), open(f, "rb") as x:
                o = Src(x)
                tops2 = _tops(o)
                m = next(((a, e) for k, a, _, e in tops2 if k == b"moov" and e <= o.size and e - a < 32 * MB), None)
                if not m:
                    continue
                h2 = o.at(0, 64)[:min(64, u32(o.at(0, 4)))] if tops2[0][0] == b"ftyp" else b""
                m = o.at(m[0], m[1] - m[0])
                attempt(_tracks(m), m, os.path.basename(f), h2)
                if tried and head and h2 == head and tried[-1][1] == 0 and tried[-1][0] <= -.97:
                    break
        if head and any(t[7] == head for t in tried):
            tried = [t for t in tried if t[7] == head]
    if not tried:                       # some cameras repeat the settings of the picture inside the video
        for hevc in (False, True):
            eye = _Eye(hevc)
            rx = re.compile(rb"\0\0[\0-\x02][\s\S][\x40\x42\x44]\x01" if hevc else rb"\0\0[\0-\x02][\s\S][\x27\x47\x67][\x42\x4d\x58\x64\x6e\x7a\xf4]")
            for p, _ in s.scan(rx, at, min(end, at + 32 * MB)):
                n = u32(s.at(p, 4))
                q = p
                for _ in range(4):
                    n = u32(s.at(q, 4))
                    if not 3 < n < 4096:
                        break
                    eye.learn(s.at(q + 4, n))
                    q += 4 + n
                if eye.sps and eye.pps:
                    break
                eye.sps, eye.pps, eye.raw = {}, {}, {}
            if eye.sps and eye.pps:
                t = _Track(1)
                t.kind, t.eye, t.code = b"vide", eye, b"hvc1" if hevc else b"avc1"
                r = _Reel(s, eye, None, p, min(end, p + 16 * MB)).run(None, 60)
                holes = [a + z for a, z in zip(r.pics, r.sizes) if a + z < end and not eye.piece(s, a + z, end)][:12]
                ear = _guess_ears(s, holes, end, eye) if holes else None
                if ear or len(r.pics) > 9:
                    u = _Track(2)
                    u.kind, u.ear, u.code = b"soun", ear, b"mp4a"
                    attempt([t, u] if ear else [t], b"", "", b"")
                break
        if not tried:
            ear = _guess_ears(s, [at], end)
            if ear:
                u = _Track(2)
                u.kind, u.ear, u.code = b"soun", ear, b"mp4a"
                attempt([u], b"", "", b"")
                if tried:
                    j.note("md.guess")
    if not tried:
        j.notes = {"md.noindex": {}, "md.nokind" if strange else "md.needvideo": {}}
        return "hopeless"
    best = min(tried, key=lambda x: x[:3])
    j.note("md.noindex")
    if best[6]:
        j.note("md.model", name=best[6])
    j.plan = ("scan", tops, best, at + best[8], end)
    return "broken"


def _order(show):
    """From the count of each picture to when it is shown: how many places later than it comes, never less than 0; and the delay that takes."""
    n = len(show)
    late, i = array("q", bytes(8 * n)), 0
    while i < n:
        k = i
        while k < n and show[k] >> 40 == show[i] >> 40:
            k += 1
        for place, at in enumerate(sorted(range(i, k), key=show.__getitem__), i):
            late[at] = place - at
        i = k
    delay = -min(late, default=0)
    return (array("q", (x + delay for x in late)), delay) if delay and delay < 33 else (None, 0)


def _runs_of(values):
    """(how many, which) for each run of equal numbers, the way the index keeps them."""
    out, last, n = array("I"), None, 0
    for v in values:
        if v == last:
            n += 1
            continue
        if n:
            out.append(n), out.append(last & 0xFFFFFFFF)
        last, n = v, 1
    if n:
        out.append(n), out.append(last & 0xFFFFFFFF)
    return out


class _Fresh(_Track):
    """What of a track goes to the copy, already in its order."""

    def __init__(self, t, spans, changed, quiet=None):
        super().__init__(t.at)
        self.scale, self.changed, self.late = t.scale, changed, t.late
        off, size, n, dur, shift, key, of = array("Q"), array("I"), array("I"), array("Q"), array("q"), bytearray(), array("I")
        starts, gone, still = [a for a, _, _ in spans], 0, []
        for i, keep in enumerate(t.keep):
            long = t.dur[i] * t.many(i)
            if not keep:                    # what is missing leaves its time to the one before: the sound and the picture go on together
                if quiet and t.n and dur:       # sound without compression: silence, that takes nothing
                    still.append(i)
                else:
                    gone += long
                continue
            for k in still:
                off.append(quiet[0]), size.append(t.size[k]), n.append(t.n[k]), dur.append(t.dur[k] * t.n[k]), of.append(t.of[k] if t.of else 1)
            if gone and dur:
                dur[-1] += gone
            gone, still = 0, []
            a, _, to = spans[bisect.bisect_right(starts, t.off[i]) - 1]
            off.append(t.off[i] - a + to), size.append(t.size[i]), n.append(t.many(i)), dur.append(long)
            shift.append(t.shift[i] if t.shift else 0), key.append(t.key[i] if t.key else 0), of.append(t.of[i] if t.of else 1)
        self.off, self.size, self.n, self.long, self.shift, self.key, self.of = off, size, n, dur, shift if t.shift else None, key if t.key else None, of
        self.const, self.each1 = t.const if t.n else 0, t.dur[0] if len(t.dur) else 1
        self.total = sum(dur)

    def table(self, base):
        """The tables of the index, made again."""
        if self.const:
            times = []
            for n, long in zip(self.n, self.long):
                times.append((n - 1, self.each1)) if n > 1 else None
                times.append((1, max(0, long - self.each1 * (n - 1))))
            stts, last = array("I"), None
            for n, v in times:
                if v == last:
                    stts[-2] += n
                else:
                    stts.append(n), stts.append(min(v, 0xFFFFFFFF))
                    last = v
        else:
            stts = _runs_of(min(x, 0xFFFFFFFF) for x in self.long)
        out = [_box(b"stts", bytes(4), struct.pack(">I", len(stts) // 2), _raw(stts))]
        if self.shift:
            x = _runs_of(self.shift)
            out.append(_box(b"ctts", b"\1\0\0\0" if min(self.shift) < 0 else bytes(4), struct.pack(">I", len(x) // 2), _raw(x)))
        if self.key is not None:
            x = array("I", (i + 1 for i, k in enumerate(self.key) if k))
            out.append(_box(b"stss", bytes(4), struct.pack(">I", len(x)), _raw(x)))
        chunks, per, i, total = array("Q"), [], 0, len(self.off)
        while i < total:
            at, n, room = self.off[i], self.n[i], self.size[i]
            chunks.append(at + base)
            of, i = self.of[i], i + 1
            while not self.const and i < total and self.off[i] == at + room and self.of[i] == of and n < 100 and room < 2 * MB:
                room, n, i = room + self.size[i], n + self.n[i], i + 1
            per.append((n, of))
        plan, last = array("I"), None
        for i, x in enumerate(per, 1):
            if x != last:
                plan.extend((i, *x))
                last = x
        out.append(_box(b"stsc", bytes(4), struct.pack(">I", len(plan) // 3), _raw(plan)))
        if self.const:
            out.append(_box(b"stsz", bytes(4), struct.pack(">II", self.const, min(sum(self.n), 0xFFFFFFFF))))
        else:
            out.append(_box(b"stsz", bytes(8), struct.pack(">I", total), _raw(self.size)))
        big = len(chunks) and max(chunks) >= 1 << 32
        out.append(_box(b"co64" if big else b"stco", bytes(4), struct.pack(">I", len(chunks)), _raw(chunks if big else array("I", chunks))))
        return b"".join(out)


def _moov(b, tracks, base, scan, date):
    """The index again. `b` is the old one, or the one of another video, and only what tells of the pieces changes."""
    head = next((b[x:y] for _, _, a, z in _kids(b, 0, 16) for k, _, x, y in _kids(b, a, len(b)) if k == b"mvhd"), b"")
    clock = u32(head, 20 if head[:1] == b"\1" else 12) or 600
    longest = max([int(t.total * clock / max(1, t.scale)) for t in tracks] or [0])

    def stamp(d, at, long):
        """The dates and the length, in a box that has them."""
        wide = d[:1] == b"\1"
        d = bytearray(d)
        if scan:
            d[4:20 if wide else 12] = struct.pack(">QQ" if wide else ">II", date, date)
        at += 8 if wide else 0
        d[at:at + (8 if wide else 4)] = struct.pack(">Q", long) if wide else struct.pack(">I", min(long, 0xFFFFFFFF))
        return bytes(d)

    def redo(at, end, t, depth=0):
        out = []
        for k, a, body, stop in _kids(b, at, end):
            d = b[body:stop]
            if k == b"trak":
                t = next((x for x in tracks if x.at == a), None)
                if t is None:
                    continue
            if k in (b"trak", b"mdia", b"minf", b"stbl") and depth < 8:
                inside = redo(body, stop, t, depth + 1)
                out.append(_box(k, inside, t.table(base) if k == b"stbl" else b""))
            elif k == b"mvhd" and len(d) > 99:
                out.append(_box(k, stamp(d, 16, longest)))
            elif k == b"tkhd" and t and len(d) > 79:
                out.append(_box(k, stamp(d, 20, int(t.total * clock / max(1, t.scale)))))
            elif k == b"mdhd" and t and len(d) > 23:
                out.append(_box(k, stamp(d, 16, t.total)))
            elif k == b"edts" and t and t.changed:
                out.append(_edits(d, t, clock))
            elif k in (b"stts", b"ctts", b"stss", b"stsz", b"stz2", b"stsc", b"stco", b"co64"):
                pass
            elif t and t.changed and k in (b"sdtp", b"sbgp", b"sgpd", b"subs", b"stps", b"cslg", b"saio", b"saiz", b"tref") or scan and k in (b"udta", b"meta", b"iods", b"mvex", b"tref"):
                pass
            else:
                out.append(b[a:stop] if stop - a == u32(b, a) else _box(k, d))
        return b"".join(out)

    body = next((x for k, _, x, _ in _kids(b, 0, len(b)) if k == b"moov"), 8)
    return _box(b"moov", redo(body, len(b), None))


def _edits(d, t, clock):
    """When it starts: the silence it had at the beginning and the delay of its pictures, with its new length."""
    keep = []
    for k, _, a, end in _kids(d, 0, len(d)):
        if k == b"elst" and end - a >= 8:
            wide = d[a] == 1
            step = 20 if wide else 12
            for i in range(a + 8, min(end, a + 8 + step * 4) - step + 1, step):
                long, start = struct.unpack_from(">Qq" if wide else ">Ii", d, i)
                if start == -1 and not keep:
                    keep.append((long, start))
                elif start >= 0:
                    keep.append((int(t.total * clock / max(1, t.scale)), t.late if t.late >= 0 else start))
                    break
    return _box(b"edts", _box(b"elst", b"\1\0\0\0", struct.pack(">I", len(keep)), *(struct.pack(">QqI", *x, 65536) for x in keep))) if keep else b""


def _plain_moov(tracks, eye, ear):
    """An index to start from when there is no other: what the picture and the sound say of themselves is enough."""
    one = struct.pack(">9I", 65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
    out = [_box(b"mvhd", bytes(12), struct.pack(">IIIH", 1000, 0, 65536, 256), bytes(10), one, bytes(24), struct.pack(">I", 3))]
    at = 8 + len(out[0])
    for t in tracks:
        t.at, w, h = at, 0, 0
        if t.kind == b"vide":
            e = t.eye
            q = next(iter(e.sps.values()))
            w, h, t.scale = q["w"], q["h"], 90000
            sets = [e.raw.get(k) for k in ((32, 33, 34) if e.hevc else (7, 8))]
            if e.hevc:
                level = q["level"].to_bytes(12, "big")
                card = _box(b"hvcC", b"\1", level, b"\xf0\0\xfc", bytes([252 | q["chroma"], 248 | q["bits"][0], 248 | q["bits"][1]]), bytes(2), bytes([q["subs"] << 3 | 4 | e.wide - 1, sum(x is not None for x in sets)]),
                            *(bytes([160 | k, 0, 1]) + struct.pack(">H", len(x)) + x for k, x in zip((32, 33, 34), sets) if x is not None))
            else:
                card = _box(b"avcC", b"\1", sets[0][1:4], bytes([252 | e.wide - 1, 225]), struct.pack(">H", len(sets[0])), sets[0], b"\1", struct.pack(">H", len(sets[1])), sets[1])
            entry = _box(t.code, bytes(6), b"\0\1", bytes(16), struct.pack(">HHIIIH", w, h, 72 << 16, 72 << 16, 0, 1), bytes(32), b"\0\x18\xff\xff", card)
            info = _box(b"vmhd", b"\0\0\0\1", bytes(8))
        else:
            rate = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)[t.ear[1]]
            t.scale = rate
            deep = struct.pack(">H", 2 << 11 | t.ear[1] << 7 | t.ear[2] << 3)
            card = b"\3\x19\0\0\0\4\x11\x40\x15" + bytes(11) + b"\5\2" + deep + b"\6\1\2"
            entry = _box(b"mp4a", bytes(6), b"\0\1", bytes(8), struct.pack(">HHIHH", t.ear[2], 16, 0, rate, 0), _box(b"esds", bytes(4), card))
            info = _box(b"smhd", bytes(8))
        head = _box(b"tkhd", b"\0\0\0\7", bytes(8), struct.pack(">I", len(out)), bytes(16), bytes(4), b"\0\0" if w else b"\1\0", bytes(2), one, struct.pack(">II", w << 16, h << 16))
        table = _box(b"stbl", _box(b"stsd", bytes(4), b"\0\0\0\1", entry))
        out.append(_box(b"trak", head, _box(b"edts", _box(b"elst", bytes(4), b"\0\0\0\1", bytes(8), b"\0\1\0\0")), _box(b"mdia", _box(b"mdhd", bytes(12), struct.pack(">II", t.scale, 0), b"\x55\xc4\0\0"),
                        _box(b"hdlr", bytes(8), t.kind, bytes(13)), _box(b"minf", info, _box(b"dinf", _box(b"dref", bytes(4), b"\0\0\0\1", _box(b"url ", b"\0\0\0\1"))), table))))
        at += len(out[-1])
    return _box(b"moov", *out)


def _found(j):
    """Walks the whole video without index and gives (the index to start from, the tracks that were found, how much was saved)."""
    s, (_, _, best, at, end) = j.s, j.plan
    _, _, _, eye, ear, b, name, _, _ = best
    r = _Reel(s, eye and eye.eye, ear and ear.ear, at, end)
    r.runs = _chunks_of(ear) if r.pcm else []
    r.run(lambda x: j.bar(.05 + .6 * x))
    out = []
    sound = 0
    if ear and len(r.sounds):
        t = _Track(ear.at)
        t.kind, t.ear, t.code, t.scale, t.const, step = ear.kind, ear.ear, ear.code, ear.scale, ear.const, 1024
        if t.ear[0] == "amr":
            step = ear.scale // 50
        elif t.ear[0] == "mp3":
            step = 1152
        if t.ear[0] == "pcm":
            t.fill(r.sounds, r.long, array("I", (x // t.ear[1] for x in r.long)), 1)
            t.const = t.const or t.ear[1]
        else:
            if len(ear.dur) and ear.ear[0] != "amr":
                step = max(set(ear.dur[:200]), key=list(ear.dur[:200]).count)       # the clock of the other video may not be the one of the sound
            t.fill(r.sounds, r.long, None, step)
        out.append(t)
    if eye and len(r.pics):
        t = _Track(eye.at)
        t.kind, t.eye, t.code, t.scale = eye.kind, eye.eye, eye.code, eye.scale
        fps = next(iter(t.eye.sps.values()))["fps"]
        usual = eye.time() / len(eye.off) if len(eye.off) else 1 / fps if fps else 0
        if not b:
            t.scale = 90000
            if out:
                out[0].scale = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)[ear.ear[1]]
                if ear.ear[1] == 4 and _odd(r, 48000, usual) < _odd(r, 44100, usual):
                    out[0].ear, out[0].scale = ("aac", 3, ear.ear[2]), 48000
        if out:
            sound = out[0].time()
        real = sound / len(r.pics)
        step = real if real and (not usual or .5 < real / usual < 2) else usual or 1 / 30
        if usual and abs(step / usual - 1) < .02:
            step = usual                    # the sound is always a little longer or shorter than the picture
        ticks = max(1, round(step * t.scale))
        late, delay = _order(r.show)
        t.fill(r.pics, r.sizes, None, ticks, array("q", (x * ticks for x in late)) if late else None, r.keys if any(r.keys) and not all(r.keys) else None)
        t.late = delay * ticks
        for i in r.cuts:
            t.to_key(i)
        out.insert(0, t)
    if not out:
        return None
    if not b:
        b = _plain_moov(out, eye, ear)
    if r.holes and r.lost > (end - at) // 200:
        j.note("md.pieces", n=r.holes)
    got = sum(r.sizes) + sum(r.long)
    return b, out, max(1, min(99, 100 * got // max(1, end - at)))


def _odd(r, rate, usual):
    """How strange the pictures per second would be if the sound had this speed."""
    fps = len(r.pics) / max(.001, len(r.sounds) * 1024 / rate)
    return min(abs(fps / x - 1) for x in ([1 / usual] if usual else [24, 25, 30, 50, 60]))


def fix_mp4(j, out):
    s, saved = j.s, 100
    if j.plan[0] == "parts":
        total = to = 0
        gap = None
        for a, b in j.plan[1]:
            total += b - a
            n = u32(s.at(a, 4))
            if s.at(a + 4, 4) == b"moof" and n < 16 * MB:       # some say inside where they are in the file: now they are in another place
                d = bytearray(s.at(a, n))
                for k, _, x, y in _kids(d, 8, n):
                    for k2, _, x2, y2 in _kids(d, x, y) if k == b"traf" else ():
                        if k2 == b"tfhd" and d[x2 + 3] & 1 and y2 - x2 >= 16:
                            gap = u64(d, x2 + 8) - a + j.start if gap is None else gap
                            d[x2 + 8:x2 + 16] = struct.pack(">Q", max(0, to + gap))
                out.write(d)
                a += n
                to += n
            _copy(s, out, a, b)
            to += b - a
            j.bar(.1 + .8 * b / s.size)
        return 100 if set(j.notes) == {"md.junk"} else max(1, min(99, 100 * total // s.size))
    scan = j.plan[0] == "scan"
    if scan:
        r = _found(j)
        if not r:
            return 0
        b, tracks, saved = r
        tops, head = j.plan[1], j.plan[2][7]
    else:
        _, tops, b, tracks, _ = j.plan
        head = b""
        lead = next((t for t in tracks if t.kind == b"vide" and any(t.keep)), None)
        full = lead or max(tracks, key=lambda t: t.time())
        saved = max(1, min(99 if "md.cut" in j.notes or "md.pieces" in j.notes or "md.head" in j.notes else 100, round(100 * full.time(True) / max(.001, full.time()))))
        if lead and not lead.keep[0]:           # its beginning is lost: from the first picture that is whole on its own, and the sound from there too
            i = lead.keep.index(1)
            if lead.key:
                i = next((k for k in range(i, len(lead.keep)) if lead.key[k] and lead.keep[k]), i)
                lead.keep[:i] = bytes(i)
            when = sum(lead.dur[:i]) / max(1, lead.scale)
            for t in tracks:
                x = 0
                for k in range(len(t.off) if t is not lead else 0):
                    long = t.many(k) * t.dur[k]
                    if x + long > when * t.scale:
                        many = int((when * t.scale - x) / max(1, t.dur[k]))
                        if t.n and many > 0:                    # a run of sound is cut in the middle
                            each = t.size[k] // t.n[k]
                            t.off[k], t.size[k], t.n[k] = t.off[k] + many * each, t.size[k] - many * each, t.n[k] - many
                        break
                    t.keep[k] = 0
                    x += long
        for t in tracks:
            t.late = -1
    spans = []
    for a, e in sorted((t.off[i], t.off[i] + t.size[i]) for t in tracks for i in range(len(t.off)) if t.keep[i] and t.size[i]):
        if spans and a <= spans[-1][1] + (0 if scan else 65536) and a - spans[-1][1] < 65536:
            spans[-1][1] = max(e, spans[-1][1])
        else:
            spans.append([a, e])
    to = 0
    for x in spans:
        x.append(to)
        to += x[1] - x[0]
    quiet = max([t.size[i] for t in tracks if t.n for i in range(len(t.off)) if not t.keep[i]] or [0])
    mute = next((t for t in tracks if t.n), None)
    quiet = (to, quiet, mute.code, mute.size[0] // max(1, mute.n[0])) if 0 < quiet <= 4 * MB else None
    to += quiet[1] if quiet else 0
    first = next(((a, e) for k, a, _, e in tops if k == b"ftyp" and e - a < 4096 and e <= s.size), None)
    head = s.at(first[0], first[1] - first[0]) if first else head or _box(b"ftyp", b"isom\0\0\2\0isomiso2mp41")
    fresh = [_Fresh(t, spans, scan or not all(t.keep), quiet) for t in tracks if any(t.keep)]
    date = int(max(0, (os.path.getmtime(j.path) if j.path and os.path.exists(j.path) else time.time()) + 2082844800)) & 0xFFFFFFFF
    wide = to + 8 >= 1 << 32
    base = 0
    for _ in range(3):                          # where the pictures go depends on what the index takes, and it on where they go
        index = _moov(b, fresh, base, scan, date)
        if base == len(head) + len(index) + (16 if wide else 8):
            break
        base = len(head) + len(index) + (16 if wide else 8)
    out.write(head)
    out.write(index)
    out.write(struct.pack(">I4sQ", 1, b"mdat", to + 16) if wide else struct.pack(">I4s", to + 8, b"mdat"))
    done = 0
    for a, e, _ in spans:
        for d in s.pieces(a, e):
            out.write(d)
            done += len(d)
            j.bar(.65 + .3 * done / max(1, to))
    if quiet:
        code, each = quiet[2:]
        d = {b"raw ": b"\x80", b"ulaw": b"\xff", b"alaw": b"\xd5"}.get(code, b"\0")
        sizes = _AMR[code == b"sawb"]
        if code in (b"samr", b"sawb") and each in sizes:        # each bit says how it is kept, and these ones say nothing
            k = sizes.index(each)
            d = bytes([k << 3 | 4]) + (b"\xff" if k in (1, 2) and code == b"samr" else b"\0") * (each - 1)
        out.write((d * (quiet[1] // len(d) + 1))[:quiet[1]])
    return saved


# ---------------------------------------------------------------------------------------------------------------------- mkv, webm
LEVEL = {0x114D9B74: "seek", 0x1549A966: "info", 0x1654AE6B: "tracks", 0x1F43B675: "cluster", 0x1C53BB6B: "cues", 0x1043A770: "chapters", 0x1941A469: "files", 0x1254C367: "tags"}
CALM = {0xE7, 0xA7, 0xAB, 0xEC, 0xBF, 0x5854}      # what else there can be between the pictures
_LEVEL = rb"\x11\x4D\x9B\x74|\x15\x49\xA9\x66|\x16\x54\xAE\x6B|\x1F\x43\xB6\x75|\x1C\x53\xBB\x6B|\x10\x43\xA7\x70|\x19\x41\xA4\x69|\x12\x54\xC3\x67"
_LONG = rb"(?:[\x80-\xfe]|[\x40-\x7f].|[\x20-\x3f]..|[\x10-\x1f]...)"


def _ebml(d, p=0):
    """(what it is, where its content starts, its size or -1 if it does not say it). None if that is not an element."""
    if p >= len(d) or not d[p] or d[p] < 16:
        return None
    a = p + 9 - d[p].bit_length()
    if a >= len(d) or not d[a]:
        return None
    n = 9 - d[a].bit_length()
    if a + n > len(d):
        return None
    v, top = int.from_bytes(d[a:a + n], "big"), 1 << 7 * n
    return int.from_bytes(d[p:a], "big"), a + n, -1 if v & top - 1 == top - 1 else v & top - 1


def _inside(d):
    """The elements of a piece in memory: (what, where it starts, its content)."""
    p = 0
    while p < len(d):
        e = _ebml(d, p)
        if not e or e[2] < 0 or e[1] + e[2] > len(d):
            return
        yield e[0], p, d[e[1]:e[1] + e[2]]
        p = e[1] + e[2]


def _el(what, body, wide=False):
    n = body if isinstance(body, int) else len(body)
    k = 8 if wide else next(k for k in range(1, 9) if n < (1 << 7 * k) - 1)
    return what.to_bytes(what.bit_length() + 7 >> 3, "big") + (n | 1 << 7 * k).to_bytes(k, "big") + (b"" if isinstance(body, int) else body)


def _uint(b):
    return int.from_bytes(b[:8], "big")


def _tracks_mkv(d):
    """{its number: (picture, sound…, codec, bytes that say how long each piece is or 0, how long each picture lasts)}."""
    out = {}
    for what, _, t in _inside(d):
        if what != 0xAE:
            continue
        f = {k: v for k, _, v in _inside(t)}
        codec, extra = f.get(0x86, b"").rstrip(b"\0").decode("latin-1"), f.get(0x63A2, b"")
        wide = 0
        if 0x6D80 not in f:
            wide = (extra[4] & 3) + 1 if codec == "V_MPEG4/ISO/AVC" and len(extra) > 6 else (extra[21] & 3) + 1 if codec == "V_MPEGH/ISO/HEVC" and len(extra) > 22 else 0
        if f.get(0xD7):
            out[_uint(f[0xD7])] = (_uint(f.get(0x83, b"")), codec, wide, _uint(f.get(0x23E383, b"")))
    return out


class _Film:
    """What a mkv has: its parts and each picture or bit of sound, one after another, skipping what is not one."""

    def __init__(self, j):
        self.j, self.s, self.at, self.head, self.end, self.scale, self.long = j, j.s, {}, b"", 0, 1000000, 0
        self.info = self.raw = b""
        self.tracks, self.groups = {}, []                       # a group: [its time or None, the first piece it has, where it was]
        self.pos, self.size, self.when, self.of, self.key, self.after = array("Q"), array("I"), array("h"), bytearray(), bytearray(), bytearray()
        self.lost = self.holes = 0
        self.sizes = self.cut = False

    def piece(self, e, p):
        """(track, its time inside the group, whole on its own, where its data starts) if that is a piece of one of the tracks."""
        d = self.s.at(e[1], 64)
        key = e[0] == 0xA3
        x = 0
        if not key:                                             # a group: the piece is its first part
            b = _ebml(d)
            if not b or b[0] != 0xA1 or b[2] < 4 or b[1] + b[2] > e[2]:
                return None
            x, n = b[1], b[2]
            rest = self.s.at(e[1] + b[1] + n, min(64, e[2] - b[1] - n))
            key = not any(k == 0xFB for k, _, _ in _inside(rest))
        t = _ebml(b"\x81" + d[x:x + 8]) if len(d) > x + 4 else None     # the number of the track is written like a size
        if not t or t[2] < 1 or t[2] > 255 or self.tracks and t[2] not in self.tracks or d[x + t[1] + 1] & 0x70:
            return None
        k = x + t[1] - 1
        flags = d[k + 2]
        return t[2], int.from_bytes(d[k:k + 2], "big", signed=True), int(flags >> 7 if e[0] == 0xA3 else key), e[1] + k + 3

    def element(self, p):
        e = _ebml(self.s.at(p, 12))
        return e and (e[0], p + e[1], e[2])

    def fine(self, p, more=2):
        """Do several pieces follow one another from there?"""
        for n in range(more + 1):
            e = self.element(p)
            if not e:
                return n > 0 and p >= self.s.size
            if e[0] in LEVEL:
                return n > 0 or self.level(e, p)
            if e[0] in (0xA3, 0xA0):
                if e[2] < 5 or e[1] + e[2] > self.s.size or not self.piece(e, p):
                    return False
            elif e[0] not in CALM or not 0 <= e[2] < 1 << 20:
                return False
            p = e[1] + e[2]
        return True

    def level(self, e, p):
        """Is that really the start of a part, and not bytes that look like it?"""
        b = _ebml(self.s.at(e[1], 12))
        if e[0] == 0x1F43B675:
            return bool(b and b[0] in (*CALM, 0xA3, 0xA0) and 0 <= b[2] < 1 << 26)
        return bool(b and b[2] >= 0 and 0 <= e[2] and b[1] + b[2] <= e[2] and e[1] + e[2] <= self.s.size)

    def next(self, p):
        nums = b"".join(re.escape(bytes([128 | t])) for t in self.tracks if t < 127) or rb"\x81-\x88"
        rx = re.compile(b"(?:" + _LEVEL + b")|\\xa3" + _LONG + b"[" + nums + b"]..[\\x00-\\x0f\\x80-\\x8f]|\\xa0" + _LONG + b"\\xa1" + _LONG + b"[" + nums + b"]..[\\x00-\\x0f]", re.S)
        while p < self.s.size:
            for at, _ in self.s.scan(rx, p, min(self.s.size, p + 8 * MB), 16):
                if self.fine(at):
                    return at
            p += 8 * MB
            self.j.bar(.6 * min(1, p / self.s.size))
        return self.s.size

    def whole(self, a, end, wide, kind):
        """Is this picture all right? Only what can be told without drawing it."""
        if wide:
            if end - a > 64 * MB:
                return False
            d = self.s.at(a, end - a)
            p = 0
            while p < len(d):
                n = int.from_bytes(d[p:p + wide], "big")
                if not n or p + wide + n > len(d) or d[p + wide] & 128:
                    return False
                p += wide + n
            return p == len(d) and b"\0\0\0\0" not in d[wide:] if wide < 4 else p == len(d) and not self.gap(d)
        return bytes(1024) not in self.s.at(a, min(end - a, 64 * MB)) if kind in ("V_VP8", "V_VP9", "V_AV1") else True

    @staticmethod
    def gap(d):
        """Four zeros in a row do not happen inside a picture, only in the sizes."""
        p = d.find(b"\0\0\0\0")
        if p < 0:
            return False
        q = 0
        while q < len(d):
            n = u32(d, q)
            if d.find(b"\0\0\0\0", q + 4, q + 4 + n) >= 0:
                return True
            q += 4 + n
        return False

    def read(self):
        s, j = self.s, self.j
        p, shut, last, hole, ghost, since = j.start, 0, {}, False, False, 0        # shut: where the group says it ends
        while p < s.size:
            e = self.element(p)
            ok = bool(e)
            if ok:
                what, a, n = e
                if what == 0x1A45DFA3 and n >= 0 and not self.head and not self.pos:
                    self.head = s.at(p, min(a + n - p, 4096))
                    p = a + n
                    continue
                if what == 0x18538067 and not self.end:
                    self.end = a + n if n >= 0 else -1
                    p = a
                    continue
                if what in (0x1A45DFA3, 0x18538067) and self.pos:       # another film behind this one
                    break
                if what in LEVEL and (what == 0x1F43B675 or n >= 0) and (self.level(e, p) or a + n > s.size):
                    if shut and shut != p:
                        self.sizes = True
                    if what == 0x1F43B675:
                        self.groups.append([None, len(self.pos), p])
                        shut, last, ghost = a + n if n >= 0 else 0, {}, False
                        if not j.deep and n > 0 and a + n <= s.size:
                            b = _ebml(s.at(a, 24))
                            self.long = max(self.long, _uint(s.at(a + b[1], b[2])) if b[0] == 0xE7 else 0)
                            p = a + n
                            continue
                        p = a
                        continue
                    if a + n > s.size:
                        self.cut = True
                        break
                    kind = LEVEL[what]
                    self.at.setdefault(kind, (p, a, a + n))
                    if kind == "info":
                        self.info = s.at(a, min(n, MB))
                        self.scale = next((_uint(v) for k, _, v in _inside(self.info) if k == 0x2AD7B1), 0) or 1000000
                    elif kind == "tracks" and not self.tracks:
                        self.raw = s.at(p, min(a + n - p, 8 * MB))
                        self.tracks = _tracks_mkv(self.raw[a - p:])
                    p, shut = a + n, 0
                    continue
                if what in CALM and 0 <= n <= 1 << 26 and a + n <= s.size:
                    if what == 0xE7 and self.groups and n <= 8:
                        self.groups[-1][0] = _uint(s.at(a, n))
                    p, hole = a + n, False if what == 0xE7 else hole
                    continue
                if what in (0xA3, 0xA0) and n > 4:
                    if a + n > s.size:
                        ok = False
                    else:
                        x = self.piece(e, p)
                        ok = bool(x) and (not hole or self.fine(p))
                        if ok:
                            t, when, key, data = x
                            kind = self.tracks.get(t, (0, "", 0, 0))
                            if not self.groups or ghost and when < last.get(t, -40000) - (0 if kind[0] == 2 else 5e8 / self.scale):
                                self.groups.append([None, since if self.groups else len(self.pos), p])      # the start of this group is in the hole
                                last, ghost = {}, False
                            last[t] = when
                            if self.whole(data, self.end_of(e, data), kind[2], kind[1]):
                                self.pos.append(p)
                                self.size.append(a + n - p)
                                self.when.append(when)
                                self.of.append(t)
                                self.key.append(key)
                                self.after.append(1 if hole else 0)
                                hole = False
                            else:
                                self.lost += a + n - p
                                self.holes += 1
                                hole = True
                            p = a + n
                            if len(self.pos) & 1023 == 0:
                                j.bar(.6 * p / s.size)
                            continue
                else:
                    ok = False
            q = self.next(p + 1)
            if q >= s.size:
                if s.size - p > 1024 and s.at(p, MB).strip(b"\0") == b"" and _blank(s, p):
                    self.lost += 0 if p == self.end else s.size - p
                    self.cut = self.cut or p < self.end
                elif self.end != p:         # what goes behind the end harms nobody
                    self.cut = True
                    self.lost += s.size - p
                break
            self.lost += q - p
            self.holes += 1
            p, hole, ghost, since = q, True, True, len(self.pos)

    def end_of(self, e, data):
        """Where the picture ends: in a group there may be more things behind it."""
        if e[0] == 0xA3:
            return e[1] + e[2]
        b = _ebml(self.s.at(e[1], 16))
        return e[1] + b[1] + b[2]

    def guess(self, i, a, b):
        """The time of a group that lost it: each track goes on where the next group starts, or where the one before ends."""
        found = []
        for t in set(self.of[a:b]):
            mine = [self.when[x] for x in range(a, b) if self.of[x] == t]
            gaps = sorted(y - x for x, y in zip(sorted(mine), sorted(mine)[1:]))
            step = gaps[len(gaps) // 2] if gaps else 0
            for side, m in ((0, i + 1), (1, i - 1)):
                if 0 <= m < len(self.groups) and self.groups[m][0] is not None:
                    more = [self.when[x] for x in range(self.groups[m][1], self.groups[m + 1][1] if m + 1 < len(self.groups) else len(self.pos)) if self.of[x] == t]
                    if more:
                        at = self.groups[m][0] + (max(more) + step - min(mine) if side else min(more) - step - max(mine))
                        found.append((side, self.tracks.get(t, (0,))[0] != 2, -len(mine), at))
        return max(0, min(found)[3]) if found else 0

    def tidy(self):
        """The time of the groups that lost their start, and the pictures that need others that are gone."""
        n, end = len(self.groups), len(self.pos)
        for i, g in enumerate(self.groups):
            b = self.groups[i + 1][1] if i + 1 < n else end
            if g[0] is None and b > g[1]:
                g[0] = self.guess(i, g[1], b)
        keep = bytearray(b"\1") * end
        rows = {}
        for i, t in enumerate(self.of):
            if self.tracks.get(t, (0,))[0] == 1:
                rows.setdefault(t, []).append(i)
        time_of = array("q", bytes(8 * end))
        for i, g in enumerate(self.groups):
            for x in range(g[1], self.groups[i + 1][1] if i + 1 < n else end):
                time_of[x] = (g[0] or 0) + self.when[x]
        spots = [i for i in range(end) if self.after[i]]
        for r in rows.values():
            for i in spots:
                a = bisect.bisect_left(r, i)
                b = next((k for k in range(a, min(len(r), a + 2000)) if self.key[r[k]]), None)
                if b is not None and b > a and 0 <= (time_of[r[b]] - time_of[r[a]]) * self.scale < 4e9:
                    for k in range(a, b):
                        keep[r[k]] = 0
            if r and not self.key[r[0]]:                        # it does not start with a picture that is whole on its own
                b = next((k for k in range(len(r)) if self.key[r[k]]), 0)
                for k in range(b):
                    keep[r[k]] = 0
        return keep, time_of


def _blank(s, p):
    return all(not d.strip(b"\0") for d in s.pieces(p))


def look_mkv(j):
    k = _Film(j)
    k.read()
    if not j.deep and (k.holes or k.cut or k.sizes or k.lost):
        j.deep = True
        k = _Film(j)
        k.read()
    if not j.deep and k.groups and k.raw:
        if j.start:
            j.note("md.junk")
        elif k.end > j.s.size:
            j.note("md.cut")
        elif "cues" in k.at or len(k.groups) < 3:
            return "ok"
        j.notes = {}
        j.deep = True
        k = _Film(j)
        k.read()
    if not k.pos:
        j.note("md.gone")
        return "hopeless"
    if not k.tracks:
        j.note("md.noindex")
        name = _donor_mkv(j, k)
        if not name:
            j.note("md.needvideo")
            return "hopeless"
        j.note("md.model", name=name)
    if j.start:
        j.note("md.junk")
    if k.cut or k.end > j.s.size and not k.holes:
        j.note("md.cut")
    if k.holes:
        j.note("md.pieces", n=k.holes)
    if k.sizes and not k.holes and not k.cut or 0 < k.end < k.pos[-1]:
        j.note("md.sizes")
    if not k.head and k.raw:
        j.note("md.head")
    if not j.notes:
        many = len(k.groups) > 2
        good = "cues" in k.at and many
        if good:                                                # does its index point where it says?
            d = j.s.at(k.at["cues"][1], min(MB, k.at["cues"][2] - k.at["cues"][1]))
            base = next((p + e[1] for p in range(j.start, j.start + 5000) for e in (_ebml(j.s.at(p, 12)),) if e and e[0] == 0x18538067), 0)
            at = [_uint(z) for w, _, v in _inside(d) if w == 0xBB for x, _, y in _inside(v) if x == 0xB7 for q, _, z in _inside(y) if q == 0xF1]
            good = bool(at) and all(j.s.at(base + x, 4) == b"\x1f\x43\xb6\x75" for x in at[:: max(1, len(at) // 50)])
        if many and not good:                                   # it plays, but you cannot jump inside it
            j.note("md.noseek")
            j.extra = True
    j.plan = k
    return "broken" if set(j.notes) - {"md.noseek"} else "ok"


def _donor_mkv(j, k):
    used = set(k.of)
    for p in j.others(GOOD["mkv"]):
        with contextlib.suppress(OSError, Refused), open(p, "rb") as f:
            o = _Film(Job(p, j.ctx, Src(f, min(os.path.getsize(p), 8 * MB))))
            o.read()
            if o.tracks and used <= set(o.tracks):
                k.tracks = o.tracks
                if all(k.whole(k.piece(k.element(k.pos[i]), k.pos[i])[3], k.end_of(k.element(k.pos[i]), 0), o.tracks[k.of[i]][2], "") for i in range(min(40, len(k.pos)))):
                    k.raw, k.head, k.info, k.scale = o.raw, k.head or o.head, k.info or o.info, k.scale if k.info else o.scale
                    return os.path.basename(p)
                k.tracks = {}
    return ""


def fix_mkv(j, out):
    k = j.plan
    s = j.s
    keep, when = k.tidy()
    end = len(k.pos)
    groups = []
    for i, g in enumerate(k.groups):
        rows = [x for x in range(g[1], k.groups[i + 1][1] if i + 1 < len(k.groups) else end) if keep[x]]
        if rows:
            groups.append([g[0] or 0, rows, sum(k.size[x] for x in rows)])
    if not groups:
        return 0
    first = min(when[x] for x in groups[0][1])
    shift = groups[0][0] if first * k.scale > 1e9 and "chapters" not in k.at else 0         # the start is lost: it plays from what there is
    if any(g[0] < shift for g in groups):
        shift = 0
    last = max(range(end), key=lambda x: when[x] if keep[x] else -1)
    seen = [when[x] for x in range(max(0, last - 200), last) if k.of[x] == k.of[last] and keep[x] and when[x] < when[last]]
    each = k.tracks.get(k.of[last], (0, "", 0, 0))[3] / k.scale or (when[last] - max(seen) if seen else 0)
    if any(w == 0x4489 for w, _, _ in _inside(k.info)) and not k.cut and not k.holes and not shift:
        info = b"".join(_el(w, v) for w, _, v in _inside(k.info) if w not in (0xBF, 0xEC))
    else:
        info = b"".join(_el(w, v) for w, _, v in _inside(k.info) if w not in (0xBF, 0xEC, 0x4489)) or _el(0x2AD7B1, k.scale.to_bytes(4, "big")) + _el(0x4D80, b"Kernice") + _el(0x5741, b"Kernice")
        info += _el(0x4489, struct.pack(">d", when[last] - shift + each))
    body = [(0x1549A966, _el(0x1549A966, info)), (0x1654AE6B, k.raw)]
    for w, name in LEVEL.items():
        if name in ("chapters", "files", "tags") and name in k.at and k.at[name][2] - k.at[name][0] <= 64 * MB:
            body.append((w, s.at(k.at[name][0], k.at[name][2] - k.at[name][0])))
    look = 4 + 8 + 21 * (len(body) + 1)                         # the list of where each part is; each line takes the same
    at = look
    seek = b""
    for w, d in body:
        seek += _el(0x4DBB, _el(0x53AB, w.to_bytes(4, "big")) + _el(0x53AC, at.to_bytes(8, "big")))
        at += len(d)
    lead = next((t for t in sorted(k.tracks) if k.tracks[t][0] == 1), None)
    cues, heads, mark = [], [], -1e18
    for g in groups:
        time_ = _el(0xE7, (g[0] - shift).to_bytes(8, "big").lstrip(b"\0") or b"\0")
        h = _el(0x1F43B675, len(time_) + g[2]) + time_
        rel = len(time_)
        for x in g[1]:
            if k.key[x] and (k.of[x] == lead or lead is None) and (when[x] - mark) * k.scale >= 4e8:
                mark = when[x]
                cues.append(_el(0xBB, _el(0xB3, (when[x] - shift).to_bytes(8, "big", signed=False).lstrip(b"\0") or b"\0") + _el(0xB7, _el(0xF7, bytes([k.of[x]])) + _el(0xF1, at.to_bytes(8, "big")) + _el(0xF0, rel.to_bytes(4, "big")))))
            rel += k.size[x]
        heads.append(h)
        at += len(h) + g[2]
    index = _el(0x1C53BB6B, b"".join(cues)) if cues else b""
    seek += _el(0x4DBB, _el(0x53AB, b"\x1c\x53\xbb\x6b") + _el(0x53AC, at.to_bytes(8, "big"))) if cues else _el(0xEC, bytes(19))
    kind = b"webm" if j.ext == ".webm" else b"matroska"
    out.write(k.head if any(w == 0x4282 for w, _, _ in _inside(k.head[_ebml(k.head)[1]:] if k.head else b"")) else _el(0x1A45DFA3, _el(0x4286, b"\1") + _el(0x42F7, b"\1") + _el(0x42F2, b"\4") + _el(0x42F3, b"\x08") + _el(0x4282, kind) + _el(0x4287, b"\4") + _el(0x4285, b"\2")))
    out.write(_el(0x18538067, at + len(index), True))
    out.write(_el(0x114D9B74, seek, True))
    for _, d in body:
        out.write(d)
    done, total = 0, max(1, sum(g[2] for g in groups))
    for g, h in zip(groups, heads):
        out.write(h)
        a = b = -1
        for x in g[1]:
            if k.pos[x] != b:
                if b > a:
                    _copy(s, out, a, b)
                a = k.pos[x]
            b = k.pos[x] + k.size[x]
        _copy(s, out, a, b)
        done += g[2]
        j.bar(.62 + .34 * done / total)
    out.write(index)
    all_ = sum(k.size) + k.lost + max(0, k.end - s.size)
    saved = round(100 * done / max(1, all_))
    return max(1, min(saved, 99 if k.cut or k.holes else 100))


# ------------------------------------------------------------------------------------------------------------------- text, json, csv
LETTERS = "áéíóúñüçàèìòùâêîôûäëïöÿœæøåßãõýšžþðÁÉÍÓÚÑÜÇÀÈÌÒÙÂÊÎÔÛÄËÏÖŸŒÆØÅÃÕÝŠŽÞÐ"
MARKS = LETTERS + "¿¡ºª«»°·€£©®±²³½¼×“”‘’„…–—•´¨§\xa0"
WINDOWS = {}


def _table():
    """The number of each letter of old Windows. The ones that are not letters count too: some programs leave them as they are."""
    if not WINDOWS:
        WINDOWS.update((chr(i), i) for i in range(128, 160))
        for i in range(128, 256):
            WINDOWS[bytes([i]).decode("cp1252", "ignore") or chr(i)] = i
    return WINDOWS


def _twice(t):
    """Text that was turned into bytes and back with the wrong letters («Ã±»). Gives it right, or None if it is not surely that."""
    table = _table()
    runs = good = 0

    def one(m):
        nonlocal runs, good
        runs += 1
        with contextlib.suppress(ValueError):
            new = bytes(table[c] for c in m[0]).decode("utf-8")
            if len(new) > 2 or all(c in MARKS or c > "\u2000" for c in new):       # «CAFÉ»» would also turn into something, but not into a letter
                good += 1
                return new
        return m[0]
    new = re.sub("[" + re.escape("".join(table)) + "]{2,}", one, t)
    return new if good and good * 10 >= runs * 9 else None


def _letters(d):
    """(text, what was wrong: "", "old", "wide", "twice", "bits", "cut") or (None, "") if nobody can tell the letters it uses."""
    for bom, code in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe\0\0", "utf-32-le"), (b"\0\0\xfe\xff", "utf-32-be"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if d.startswith(bom):
            body = d[len(bom):]
            try:
                return body.decode(code), ""
            except UnicodeDecodeError as e:
                return body.decode(code, "ignore"), "cut" if e.start > len(body) - 8 else "bits"
    for odd, code in ((1, "utf-16-le"), (0, "utf-16-be")):
        a, b = d[odd::2], d[1 - odd::2]
        if len(a) > 3 and a.count(0) > len(a) * .7 and b.count(0) < len(b) * .05 + 1:
            with contextlib.suppress(UnicodeDecodeError):
                return d[:len(d) & ~1].decode(code), "wide"
    zeros = d.count(0)
    d = d.replace(b"\0", b"") if zeros else d
    try:
        t = d.decode("utf-8")
        was = t
        for _ in range(0 if d.isascii() else 3):                # it may have happened more than once
            t = _twice(t) or t
        return t, "bits" if zeros else "twice" if t != was else ""
    except UnicodeDecodeError as e:
        if e.start >= len(d) - 3 and "end" in e.reason:
            return d[:e.start].decode("utf-8"), "cut"
    t = d.decode("latin-1").translate({i: c for c, i in _table().items()})
    high = [m.start() for m in re.finditer("[^\0-\x7f]", t[:MB * 4])]
    odd = sum(t[i] not in MARKS for i in high)
    alone = sum((t[i - 1:i] in LETTERS or not t[i - 1:i].isascii()) and i > 0 for i in high)
    if odd * 50 <= len(high) and alone * 5 <= len(high):       # letters of the West among plain ones, and never many together
        return t, "old"
    t = d.decode("utf-8", "ignore")                             # mostly right, with some bytes that do not belong
    bad = len(d) - len(t.encode("utf-8"))
    if bad * 50 < len(d) and sum(c > 127 for c in d[:MB]) > 4 * bad:
        return t, "bits"
    return None, ""


def _json(t):
    """(right or not, the text put right or None, the line where it goes wrong)."""
    t = t.lstrip("\ufeff")
    try:
        json.loads(t)
        return True, t, 0
    except RecursionError:
        return True, t, 0
    except ValueError as e:
        line = getattr(e, "lineno", 0)
    try:                                                        # one value after another: that is how lists of events are kept
        d, p, n = json.JSONDecoder(), 0, 0
        while p < len(t):
            m = re.compile(r"\s*").match(t, p)
            if m.end() == len(t):
                break
            _, p = d.raw_decode(t, m.end())
            n += 1
        if n > 1:
            return True, t, 0
    except (ValueError, RecursionError):
        pass
    rx = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*"|-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|true|false|null|[\[\]{},:]|\s+')
    deep, p, safe, want = [], 0, None, "v"                      # want: v a value, k a name, : , or e the end
    while p < len(t):
        m = rx.match(t, p)
        if not m:
            break
        x, p = m[0], m.end()
        if x.isspace():
            continue
        c = x[0]
        if want in ("v", "v]") and c in "[{":
            deep.append(c)
            want = "v]" if c == "[" else "k}"
            safe = p, "".join("]" if k == "[" else "}" for k in reversed(deep))
        elif c in "]}" and deep and "[{"["]}".index(c)] == deep[-1] and (want == "," or want in ("v]", "k}")):
            deep.pop()
            want = "," if deep else "e"
            safe = p, "".join("]" if k == "[" else "}" for k in reversed(deep))
        elif want in ("k", "k}") and c == '"':
            want = ":"
        elif want == ":" and c == ":":
            want = "v"
        elif want == "," and c == ",":
            want = "v" if deep[-1] == "[" else "k"
        elif want in ("v", "v]") and c not in "]}:,":
            if p == len(t) and c in "-0123456789":              # the number may go on: half a number is a lie
                break
            want = "," if deep else "e"
            safe = p, "".join("]" if k == "[" else "}" for k in reversed(deep))
        else:
            break
        if want == "e":
            break
    rest = t[p:].strip()
    if safe and (not rest or re.fullmatch(r'"(?:[^"\\\x00-\x1f]|\\.)*\\?|[-+.\w]{1,24}', rest)):       # it stops there: it is cut, not badly written
        new = t[:safe[0]] + safe[1]
        with contextlib.suppress(ValueError, RecursionError):
            json.loads(new)
            return False, new, line
    return False, None, line


def look_text(j):
    s = j.s
    if s.size > 32 * MB:
        return "ok"
    d = s.at(0, s.size)
    t, why = _letters(d)
    if t is None:
        j.note("md.letters")
        return "unknown"
    if not t.strip():
        j.note("md.gone")
        return "hopeless"
    known = KIND.get(j.ext) in ("text", "json", "csv")
    if why in ("old", "wide", "twice") and not known:           # a program or a page may say inside which letters it uses
        return "ok"
    j.extra = why == "old" and j.kind != "json"                 # most programs open it; the copy opens well in all of them
    if why:
        j.note({"old": "md.oldtext", "wide": "md.oldtext", "twice": "md.twice", "bits": "md.inside", "cut": "md.cut"}[why])
    if j.kind == "json":
        good, new, line = _json(t)
        if not good:
            tidy = re.sub(r'("(?:[^"\\]|\\.)*")|,(?=\s*[\]}])', lambda m: m[1] or "", t)     # a comma too many before closing
            if tidy != t and _json(tidy)[0]:
                j.note("md.comma")
                new = tidy
            elif new is None:
                j.note("md.line", n=line)
                return "unknown"
            else:
                j.note("md.cut")
            t = new
    j.plan = t
    return "broken" if j.notes and not (j.extra and len(j.notes) == 1) else "ok"


look_json = look_csv = look_text


def fix_text(j, out):
    d = j.plan.encode("utf-8", "replace")
    out.write((b"\xef\xbb\xbf" if j.kind == "csv" and not d.isascii() else b"") + d)      # a sheet only reads the accents well with that mark
    there = sum(len(x) - x.count(0) for x in j.s.pieces())
    return min(99, max(1, round(100 * len(d) / max(1, there)))) if "md.cut" in j.notes or "md.inside" in j.notes else 100


fix_json = fix_csv = fix_text


# ------------------------------------------------------------------------------------------------------------------- the whole of it
FEW = 500               # files at a time
BUDGET = 60             # seconds reading files from end to end; the rest are looked at from outside


class _Slice:
    """The progress of one file inside the progress of all. It never goes back."""

    def __init__(self, ctx, a, b):
        self.ctx, self.a, self.b, self.stop, self.top = ctx, a, b, ctx.stop, 0

    def bar(self, x):
        self.top = max(self.top, min(1, x))
        self.ctx.bar(self.a + (self.b - self.a) * self.top)


def _tool(what, kind):
    return globals().get(what + ("zip" if kind in ZIPS else kind))


def _long(p):
    p = os.path.abspath(p)
    return reach.long(p) if len(p) > 180 else p                 # the copy has a longer name than the file


def _proper(j):
    """The ending its name should have, by what it is inside."""
    if j.kind == "mp4":
        m = re.search(b"ftyp(....)", j.s.at(j.start, 64), re.S)
        return {b"qt  ": ".mov", b"M4A ": ".m4a", b"M4B ": ".m4b"}.get(m[1] if m else b"", ".mp4")
    if j.kind == "mkv":
        return ".webm" if b"webm" in j.s.at(j.start, 128) else ".mkv"
    return GOOD[j.kind][0]


def examine(j):
    """What state a file is in: ok, broken, hopeless or unknown. The notes and the plan stay in the job."""
    s = j.s
    if not s.size:
        j.note("md.empty")
        return "hopeless"
    if _empty(s):
        j.note("md.zeros")
        return "hopeless"
    j.kind, j.start = sniff(s, j.ext)
    was, seen = KIND.get(j.ext, ""), bool(_magic(s, j.start))
    if j.kind == "exe" and was != "exe":
        j.note("md.program")
        return "unknown"
    if not seen and was not in ("text", "json", "csv", "ole") and j.kind not in ("text", "json", "csv") and re.match(rb"\s*(<!doctype html|<html|<\?xml|[{\[]\s*\")", s.at(j.start, 200), re.I):
        j.note("md.page")                                       # the download went wrong and what came was a message
        return "hopeless"
    if j.kind == "ole" and was in ZIPS and s.find("EncryptedPackage".encode("utf-16-le"), 0, 4 * MB) >= 0:
        j.note("md.locked")
        return "unknown"
    if not j.kind or not _tool("look_", j.kind):
        if not j.kind and _noise(s):
            j.note("md.scrambled")
            return "hopeless"
        if j.kind and was != j.kind and was:
            j.fine = True
            j.note("md.wrongname", name=GOOD[j.kind][0])
            return "broken"
        j.note("md.nokind")
        return "unknown"
    state = _tool("look_", j.kind)(j)
    j.fine, j.plain = state == "ok", j.plain or "md.onlymedia" in j.notes
    if state == "hopeless" and not seen and _noise(s) and not {"md.needphoto", "md.needvideo"} & set(j.notes):
        j.notes = {}
        j.note("md.scrambled")
    if s.holes:
        j.note("md.disk")
    if state in ("ok", "broken") and (was or not j.ext) and j.kind != was and j.kind not in ("text", "json", "csv") and not j.plain and not (was == "zip" and j.kind in ("jar", "apk")):
        j.note("md.wrongname", name=_proper(j))
        state = "broken"
    return state


def _try(path, ctx, deep=True):
    """(job, state) of a file. A file made to do harm, or odd enough, does not stop the rest."""
    j = Job(path, ctx)
    j.deep = deep
    try:
        if not os.path.isfile(path):
            raise Refused("err.nofile", name=os.path.basename(path))
        j.s = Src(open(path, "rb"))
        return j, examine(j)
    except Refused as e:
        if e.key == "job.stopped":
            raise
        j.notes = {e.key: e.args_}
    except OSError as e:
        j.notes = {"err.failed": {"why": e.strerror or str(e)}}
    except Exception:
        j.notes = {"md.nokind": {}}
    return j, "unknown"


def _forget():
    for f in (_huff, _crc, _aac_book, _aac_books):
        f.cache_clear()


def _paths(args):
    paths = args.get("paths") if isinstance(args, dict) else None
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p and "\0" not in p for p in paths):
        raise Refused("err.nothing")
    return [_long(p) for p in dict.fromkeys(paths[:FEW])]


@action("mend_look", "user")
def look_action(ctx, args):
    """Which of these files are broken, and which can be put right."""
    paths, rows = _paths(args), []
    until = time.monotonic() + BUDGET
    ctx.say("md.looking")
    try:
        for i, p in enumerate(paths):
            deep = time.monotonic() < until
            j, state = _try(p, _Slice(ctx, i / len(paths), (i + 1) / len(paths)), deep)
            if j.s:
                j.s.f.close()
            if state == "ok" and not deep and not j.deep:
                j.note("md.quick")
            rows.append({"path": reach.plain(p), "name": os.path.basename(p), "kind": j.kind, "state": state, "what": j.told(), "can": state == "broken" or j.extra})
            ctx.bar((i + 1) / len(paths))
            if ctx.stop.is_set():
                raise Refused("job.stopped")
    finally:
        _forget()
    return {"rows": rows, "more": max(0, len(args["paths"]) - FEW)}


def _name(folder, stem, ext):
    word = text("md.suffix", language())
    word = "" if word == "md.suffix" else re.sub(r'[\x00-\x1f<>:"/\\|?*]', "", word).strip()
    for n in range(1, 1000):
        tail = " (" + " ".join(x for x in (word, str(n) if n > 1 or not word else "") if x) + ")" + ext
        s = stem
        while len(os.fsencode(s + tail + ".part")) > 255:
            s = s[:-1]
        out = os.path.join(folder, s + tail)
        if not os.path.lexists(out) and not os.path.lexists(out + ".part"):
            return out
    raise Refused("err.nowrite")


class _Pen:
    """Writes the copy, and stops if a file that lies about its sizes wants to fill the disk with it."""

    def __init__(self, f, most, free):
        self.f, self.n, self.most, self.free, self.tell, self.seek, self.read = f, 0, most, free, f.tell, f.seek, f.read

    def write(self, d):
        self.n += len(d)
        if self.n > self.free:
            raise Refused("err.space", need=self.n, free=self.free)
        if self.n > self.most:
            raise Refused("err.big")
        return self.f.write(d)


def _open(j, ext):
    """(where the copy will be, the file open to write it, how much may be written). Next to the broken one, or in the user's folder if there it cannot be."""
    stem = os.path.splitext(os.path.basename(j.path))[0]
    for folder in (os.path.dirname(j.path), str(HOME)):
        try:
            free = shutil.disk_usage(folder).free
            out = _name(folder, stem, ext)
            f = open(out + ".part", "xb+")
        except OSError:
            continue
        need = int(j.s.size * 1.05) + 16 * MB
        if free < need:
            f.close()
            os.remove(out + ".part")
            raise Refused("err.space", need=need, free=free)
        if folder != os.path.dirname(j.path):
            j.note("md.elsewhere", name=folder)
        return out, f, free - 8 * MB
    raise Refused("err.nowrite")


def _mend(j):
    """Writes the copy and opens it again. (its path, how much was saved)."""
    ext = _proper(j) if "md.wrongname" in j.notes else ".zip" if j.plain else j.ext or GOOD[j.kind][0]
    out, f, free = _open(j, ext)
    part, done, saved, src = out + ".part", False, 100, j
    try:
        for n in range(3):                                      # what one round puts right can uncover something else
            with f:
                if src.fine and "md.wrongname" in src.notes:
                    _copy(src.s, f, src.start, src.s.size, src)
                else:
                    saved = min(saved, _tool("fix_", src.kind)(src, _Pen(f, 8 * j.s.size + 64 * MB, free)))
                f.flush()
                os.fsync(f.fileno())
            if src is not j:
                src.s.f.close()
                os.replace(part + "2", part)
            if saved < 1:
                j.note("md.gone")
                return "", 0
            src = Job(part, j.ctx, Src(open(part, "rb")), ext)
            src.plain = j.plain
            state = examine(src) if _tool("look_", j.kind) else "ok"
            if state == "ok" or n == 2 and state == "broken" and not set(src.notes) - {"md.pieces", "md.inside"}:
                src.s.f.close()
                if state != "ok":                               # it opens, and some small piece of it is still wrong: better than nothing, and it is said
                    j.note("md.inside")
                    saved = min(saved, 99)
                with contextlib.suppress(OSError):
                    old = os.stat(j.path)
                    os.utime(part, ns=(old.st_atime_ns, old.st_mtime_ns))
                    if os.name != "nt":
                        os.chmod(part, old.st_mode & 0o666 | 0o600)
                os.rename(part, out)
                done = True
                return out, min(100, max(1, int(saved)))
            if state != "broken":
                break
            f = open(part + "2", "wb+")
        j.note("md.failed")
        return "", 0
    finally:
        if src is not j:
            src.s.f.close()
        for p in () if done else (part, part + "2"):
            with contextlib.suppress(OSError):
                os.remove(p)


@action("mend", "user")
def mend_action(ctx, args):
    """A repaired copy of each one, next to it. The original stays as it is."""
    paths, rows = _paths(args), []
    ctx.say("md.mending")
    try:
        for i, p in enumerate(paths):
            a, b = i / len(paths), (i + 1) / len(paths)
            j, state = _try(p, _Slice(ctx, a, (a + b) / 2))
            out, saved = "", 0
            try:
                if state == "broken" or j.extra:
                    j.ctx = _Slice(ctx, (a + b) / 2, b)
                    out, saved = _mend(j)
                elif state == "ok":
                    j.note("md.fine")
                    saved = 100
            except Refused as e:
                if e.key == "job.stopped" or e.key == "err.space" and len(paths) == 1:
                    raise
                j.note(e.key, **e.args_)
            except OSError as e:
                j.note("err.failed", why=e.strerror or str(e))
            except Exception:
                j.note("md.failed")
            finally:
                if j.s:
                    j.s.f.close()
            rows.append({"path": reach.plain(p), "out": reach.plain(out), "saved": saved, "notes": j.told()})
            ctx.bar(b)
    finally:
        _forget()
    return {"rows": rows, "more": max(0, len(args["paths"]) - FEW)}
