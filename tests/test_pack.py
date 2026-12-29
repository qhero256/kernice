# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What is packed comes out the same, nothing is left out without saying it, and what is opened never gets out of its folder."""
import base64
import bz2
import contextlib
import gzip
import io
import lzma
import os
import re
import struct
import sys
import tarfile
import tempfile
import threading
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

os.environ.setdefault("KERNICE_STATE", os.path.join(tempfile.gettempdir(), "kernice-tests"))      # never the folders of the person
sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
import core
import pack
import seven
import shred
from core import MAC, WIN, Ctx, Refused, tool


def ctx(stop=None):
    return Ctx(lambda _e: None, stop)


def tree(at):
    """{name inside: what it has}"""
    out = {}
    for d, dirs, names in os.walk(at):
        for n in dirs + names:
            p = Path(d, n)
            out[p.relative_to(at).as_posix()] = "-> " + os.readlink(p) if p.is_symlink() else p.read_bytes() if p.is_file() else None
    return out


class Packing(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.at = Path(os.path.realpath(t.name))

    def write(self, name, data=b"x"):
        p = self.at / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return p

    def test_there_and_back(self):
        self.write("game/run.exe", os.urandom(300_000))
        self.write("game/data/one.pak", b"level " * 200_000)
        self.write("game/data/same.pak", b"level " * 200_000)
        self.write("game/sound/a.wav", bytes(range(256)) * 900)
        self.write("game/ñandú 日本.txt", b"hola")
        self.write("game/nothing.txt", b"")
        (self.at / "game/empty").mkdir()
        if not WIN:
            os.symlink("data", self.at / "game/link")
            os.symlink("run.exe", self.at / "game/again")
            os.link(self.at / "game/run.exe", self.at / "game/other name")
        for power in ("fast", "good"):
            got = pack.pack(ctx(), {"paths": [str(self.at / "game")], "power": power})
            self.assertEqual(got["skipped"], [])
            back = pack.unpack(ctx(), {"path": got["to"], "to": str(self.at / ("back " + power))})
            self.assertEqual(back["left"], [])
            self.assertEqual(tree(self.at / ("back " + power) / "game"), tree(self.at / "game"))

    def test_two_with_the_same_name(self):
        a, b = self.write("a/photos/1.jpg", b"one"), self.write("b/photos/1.jpg", b"two")
        got = pack.pack(ctx(), {"paths": [str(a.parent), str(b.parent), str(a.parent)], "to": str(self.at / "p.tar.xz")})
        pack.unpack(ctx(), {"path": got["to"], "to": str(self.at / "out")})
        self.assertEqual(tree(self.at / "out"), {"photos": None, "photos/1.jpg": b"one", "photos (2)": None, "photos (2)/1.jpg": b"two"})

    @unittest.skipIf(WIN or not hasattr(os, "geteuid") or os.geteuid() == 0, "permissions")
    def test_says_what_it_could_not_read(self):
        shut, f = self.write("d/shut/x").parent, self.write("d/mine.key")
        self.write("d/ok.txt")
        shut.chmod(0)
        f.chmod(0)
        self.addCleanup(shut.chmod, 0o700)
        got = pack.pack(ctx(), {"paths": [str(self.at / "d")], "to": str(self.at / "d.tar.xz")})
        self.assertEqual(sorted(got["skipped"]), sorted([str(shut), str(f)]))

    def test_a_disk_that_fails_makes_nothing(self):
        f = self.write("d/a.bin", b"1" * 5000)
        with mock.patch.object(pack.tarfile, "copyfileobj", side_effect=lambda src, *_a, **_k: src.read(9999)), self.assertRaises(Refused) as e:      # shorter than it said
            pack.pack(ctx(), {"paths": [str(f)], "to": str(self.at / "a.tar.xz")})
        self.assertEqual(e.exception.key, "err.changed")
        self.assertEqual(os.listdir(self.at), ["d"])

    def test_stopped_in_the_middle(self):
        self.write("d/a.bin", os.urandom(200_000))
        stop = threading.Event()
        stop.set()
        with self.assertRaises(Refused):
            pack.pack(ctx(stop), {"paths": [str(self.at / "d")]})
        with zipfile.ZipFile(self.at / "z.zip", "w") as z:
            z.write(self.at / "d/a.bin", "a.bin")
        with self.assertRaises(Refused):
            pack.unpack(ctx(stop), {"path": str(self.at / "z.zip")})
        self.assertEqual(sorted(os.listdir(self.at)), ["d", "z.zip"])      # neither half a packet nor half a folder


class Opening(unittest.TestCase):
    setUp, write = Packing.setUp, Packing.write

    def tar(self, *rows):
        """A packet made by hand: (name, bytes) a file · (name, "link") a link · (name, ("hard", name)) another name · (name, None) a folder"""
        f = self.at / "in/evil.tar"
        f.parent.mkdir(exist_ok=True)
        with tarfile.open(f, "w") as t:
            for name, what in rows:
                i = tarfile.TarInfo(name)
                if isinstance(what, bytes):
                    i.size = len(what)
                elif isinstance(what, tuple):
                    i.type, i.linkname = tarfile.LNKTYPE, what[1]
                elif what is None:
                    i.type, i.mode = tarfile.DIRTYPE, 0o755
                else:
                    i.type, i.linkname = tarfile.SYMTYPE, what
                t.addfile(i, io.BytesIO(what) if isinstance(what, bytes) else None)
        return pack.unpack(ctx(), {"path": str(f), "to": str(self.at / "in/out")})

    def inside(self):
        """Nothing out of its folder, and no link that leads out of it."""
        self.assertEqual(sorted(os.listdir(self.at)), ["in"])
        self.assertEqual(sorted(os.listdir(self.at / "in")), ["evil.tar", "out"])
        base = os.path.realpath(self.at / "in/out")
        for d, dirs, names in os.walk(base):
            for n in dirs + names:
                self.assertTrue((os.path.realpath(os.path.join(d, n)) + os.sep).startswith(base + os.sep), n)

    def test_nothing_gets_out(self):
        got = self.tar(("../out1", b"1"), ("/tmp/kernice-evil", b"1"), ("a/../../out2", b"1"), ("good.txt", b"yes"))
        self.inside()
        self.assertFalse(os.path.exists("/tmp/kernice-evil"))
        self.assertEqual((got["files"], len(got["left"])), (1, 3))

    @unittest.skipIf(WIN, "links")
    def test_links_that_lead_out(self):
        got = self.tar(("a", None), ("a/one", "../../.."), ("two", "/etc"), ("three", ".."), ("a/fine", "../good.txt"), ("a/up", ".."), ("good.txt", b"yes"))
        self.inside()
        self.assertEqual(sorted(got["left"]), ["a/one", "three", "two"])
        self.assertEqual((self.at / "in/out/a/fine").read_bytes(), b"yes")
        self.assertEqual(os.readlink(self.at / "in/out/a/up"), "..")

    @unittest.skipIf(WIN, "links")
    def test_links_through_links(self):
        self.tar(("x", "."), ("x/b", None), ("x/b/c", "../.."), ("x/b/c/new", None), ("x/b/c/d", "good.txt"), ("p", "x/b/c"), ("good.txt", b"yes"))
        self.inside()

    @unittest.skipIf(WIN, "links")
    def test_a_file_through_a_link(self):
        self.tar(("way", "/tmp"), ("way/kernice-evil2", b"1"))
        self.inside()
        self.assertFalse(os.path.exists("/tmp/kernice-evil2"))

    def test_other_names(self):
        self.tar(("one", b"same"), ("two", ("hard", "one")), ("three", ("hard", "../../secret")))
        self.assertEqual(tree(self.at / "in/out"), {"one": b"same", "two": b"same"})

    def test_names_of_old_zips(self):
        """They do not say in which letters the names are written: a Mac writes them in its way, and each old Windows in that of its country."""
        was = pack.core.language
        try:
            for lang, how, name in (("es", "utf-8", "año/Canción.txt"), ("es", "cp850", "Índice año.txt"), ("ru", "cp866", "Привет.txt"), ("ja", "cp932", "ソフト表.txt"), ("ja", "utf-8", "写真.txt")):
                if WIN and how != "utf-8":
                    continue       # there it is what that Windows says
                pack.core.language = lambda lang=lang: lang
                raw = name.encode(how)
                at = self.at / f"{lang}-{how}.zip"
                with zipfile.ZipFile(at, "w") as z:
                    z.writestr("~" * len(raw), b"yes")
                at.write_bytes(at.read_bytes().replace(b"~" * len(raw), raw))
                pack.unpack(ctx(), {"path": str(at), "to": str(self.at / f"{lang}-{how}")})
                self.assertEqual({k: v for k, v in tree(self.at / f"{lang}-{how}").items() if v}, {name: b"yes"})
        finally:
            pack.core.language = was

    def test_one_file_alone(self):
        text = b"a line of the log\n" * 9000
        for ext, how in ((".gz", gzip.compress), (".bz2", bz2.compress), (".xz", lzma.compress)):
            f = self.write("notes.log" + ext, how(text))
            got = pack.unpack(ctx(), {"path": str(f)})
            self.assertEqual((got["files"], tree(got["to"])), (1, {"notes.log": text}))
            f.write_bytes(how(os.urandom(90000))[:-9000])
            with self.assertRaises(Refused) as e:
                pack.unpack(ctx(), {"path": str(f)})
            self.assertEqual(e.exception.key, "err.mendpack", ext)

    @unittest.skipUnless(WIN or MAC, "Linux has no such mark")
    def test_what_came_from_the_internet_is_still_marked(self):
        import reach
        f = self.at / "web.zip"
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("in/setup.exe", b"MZ")
        self.assertIsNone(reach.origin(f))
        clean = pack.unpack(ctx(), {"path": str(f)})["to"]
        self.assertIsNone(reach.origin(Path(clean, "in/setup.exe")))
        reach.brand(f)
        got = Path(pack.unpack(ctx(), {"path": str(f)})["to"], "in", "setup.exe")
        self.assertTrue(reach.origin(got))
        self.assertEqual(got.read_bytes(), b"MZ")

    def test_a_broken_zip_says_so(self):
        made = io.BytesIO()
        with zipfile.ZipFile(made, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(zipfile.ZipInfo("old.txt", (1980, 0, 0, 0, 0, 0)), b"no date")
            z.writestr("a.txt", os.urandom(300) * 300, zipfile.ZIP_DEFLATED)
        good = made.getvalue()
        self.assertEqual(pack.unpack(ctx(), {"path": str(self.write("good.zip", good))})["files"], 2)
        at = good.index(b"a.txt") + 200
        with self.assertRaises(Refused) as e, mock.patch.object(pack, "tool", return_value=""):
            pack.unpack(ctx(), {"path": str(self.write("bad.zip", good[:at] + b"\xff" * 60 + good[at + 60:]))})
        self.assertEqual(e.exception.key, "err.mendpack")

    def test_a_bomb_stops(self):
        with zipfile.ZipFile(self.at / "bomb.zip", "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("zeros", bytes(30 << 20))
        free = mock.Mock(free=(200 << 20) + (5 << 20))
        with mock.patch.object(pack.shutil, "disk_usage", return_value=free), self.assertRaises(Refused) as e:
            pack.unpack(ctx(), {"path": str(self.at / "bomb.zip")})
        self.assertEqual(e.exception.key, "err.space")
        self.assertEqual(os.listdir(self.at), ["bomb.zip"])

    def test_names_that_windows_reads_as_something_else(self):
        with mock.patch.object(pack, "WIN", True):
            base = os.path.realpath(self.at)
            for bad in ("..\\x", "a/.. /x", "a/.../x", "C:x", "\\\\pc\\x"):
                self.assertIsNone(pack._inside(base, bad), bad)
            for name, good in (("a/b.txt:hidden", "a/b.txt_hidden"), ("nul", "_nul"), ("a/con.txt", "a/_con.txt"), ("console.txt", "console.txt"), ("what?.txt", "what_.txt")):
                self.assertEqual(pack._inside(base, name), os.path.normpath(os.path.join(base, good)))


class Seven(unittest.TestCase):
    """The .7z that Kernice opens by itself. Made with 7-Zip."""
    setUp = Packing.setUp
    ONE = base64.b85decode("H+sCUCma9-=!=%|i30!t00000BLDyZ00000w`a7$02mBHl4@tX4$(6-5<3j&lL4<}=o;9jc-A(O>2lQeulF)@=NFxL1k|Ik^m41SU7Y7L6EF%_gpz(5$yE88EcP_R6M!_!3gC)S3)$Y-AL&0&|GfJ+"
                          "C`jgzym|sG#!c_UkJS%f#M)4)o(855j@(1lfj)5SS>myH2M_<QWJn(M1@?xppRsI)O()`S&n;h(EzaUAmH^-W_1h>@ahM(ki)72t;YE98+OD2`ysje%he74!YbdnG@UzhVnrNO~64RJw=_?x#SOzgL"
                          "cp8TF@A{NJ7@SL)>p#v$jW=WBU-Q6?zAHC(X2lbz6^ow6w#B~o6mk@_YN1XTh`<!^*h;pBT*_O`AwKK|4;B<rUnJe9Puh-*%8n9Usk0|<I0cR$MgUJm0cby-|H?7O2<(avg1E$6TxN-k*#RBnS166s"
                          "v<RLZFcbp}P93`+o9PRB`|VCfSKpt<x_PkPSYoJWGA)5Q$kUpre2dBNQn?&v(yiDJ=P_~g68zqhlAV4*)`XnKd?W{7=M^9G@z2K=b~<FU|JShKk{y?M-XS^+SkLv9AY$3foDh5@Y&e|qKGe%c&pbv!"
                          "!~jt*1!BfwN_9Jo3XwR8Q(Mh_+ZEXLQ8s5{Dzj9ST;E4<afcuQOT-5ZK`;drWL)wfoY;V_?C`juG9O&jLzp0M1vnk6R3A>DU@b+2&Koxx2#W{?thwQvWlLKV)RA#cSrH+qI*Dcj>hUgZ?35A2=z}Lr"
                          "n;>hcwOlhR`d#b2t*Xjz3hKo_0&c8VBm;OUf!A!${Spzb)Y*$47oTK(_lmfp$7Txa?$Y-%)N{!Zs8j4mn?&mY$&Ay_=3;4Qqd8%Ly=H3i#rPx~HS)mr2~wx2e>{8_81%r9$S?oc)ViI)GT+lN>{Uy<"
                          "_YJ0Iwzm&@DTv{#%~uY1ZMMUC|5hY^v=C)AmmqUIRrJYT&5&9GJOBWJGY75@)kmRIS0vHT<Nj+oIlNf+8*8k6tHOOtg44u`n4S^79FH*eZqlF>>bOt-=#Nb=GxCrq&k6&hTB909=@bx`jGSdT7m-fO"
                          "yJ03Pm!oEQ#x>u4eXye`T1;PE^E?dRrzUp2rRY;j8PTQ3VB=ThnqdPV>d=7|?%5p<{8y3h0Do4j2o=q88J0>3Gs)Ft_#w-rq+-Z~!2_3)n=^Huf|cyD?~76Z02c;=*#QZFumA@O0RRCb0|5aAT>uaO"
                          "01SZ=3IVLI0Wtsp")
    SHUT = base64.b85decode("H+sCUCma9-_%p(ME&%`l00000A^-pY00000r$4m5N{il~P@mK?kojY`b^I5ekmdKOKZJ7|xn;svRCA-S%FRa2FFEpQl9dp5od^EV{R^&WgGH3tiGJzZHuUnDkFs>@q)wMw=Ct8ivQqhmwA{)y@|782"
                          "*-1uvy;4Y6cwCa`!Y*JJa=&jw5z{*M004nA2d)p)URV7>5c(pDwFOGQ+D1|KeL;asil<pDueOc7VtQrKLBScB4@4p_-HaemJ-t7^r(XyTreNLCLXms2N3AW4)%X)B{lM;Udf-%xeD8UQo+SQ;6|x|M"
                          "^I8p`O&qJ}7rg$;<bPR?)|7qe934<qerHXN`Yf<|?-!X;`F_rpEFn6D4map4jJ5QRJ^Cwj;w?5O^HG2uSn)zO<l7DXVh~3jUE$IUOT2%wXNuK|h?V7#000*TZ~+N`z5oXc0RRCb0|5aAT>uaO01Sa5"
                          "3IWXruPXom")
    STRANGE = base64.b85decode("H+sCUCma9-^y_a0;s5{u00000A^-pY00000!v^y_05AkE5+Oj!C4n))uXB(900000000000000000000000000000000000000003KoDY-*S7!vkm9~000000D&_Ht`E`U*@U2wpm(tT`u$Piw0Ja_"
                          "M$Fn2PxbU7B^eQEXHliG41p6Rb<Fw<8Wc-hxE}!c%BAA{0<Sd|9(qMN*vysL<f&h9&ZW3p-fc~n7{twRdz&1#N=m-LR)npCh2jWu2flT-F8Qv%j&X;3o628h<sXpsZZWOp6H;rnv*wppMuK)9ZSS~P"
                          "8hRQ2>`i*k^7n%ES-gD!000*TKLH7VqW}jB0RRCb0|5aAT>uaO01SZw3IVC^-ctYo")

    def open(self, data, tools=False):
        f = self.at / "a.7z"
        f.write_bytes(data)
        with mock.patch.object(pack, "tool", tool if tools else lambda _: None):
            return pack.unpack(ctx(), {"path": str(f), "to": str(self.at / "out")})

    def test_without_any_other_program(self):
        got, out = self.open(self.ONE), self.at / "out"
        self.assertEqual((got["files"], got["left"]), (3, []))
        self.assertEqual((out / "in side/año 日本.txt").read_bytes(), b"0123456789" * 9000)
        self.assertEqual((out / "prog.exe").read_bytes(), b"\xe8\x10\x00\x00\x00\x90" * 700)
        self.assertEqual((out / "zero.txt").read_bytes(), b"")
        self.assertTrue((out / "in side/vacía").is_dir())
        if not WIN:
            self.assertTrue(os.access(out / "prog.exe", os.X_OK))

    def test_what_it_says_when_it_cannot(self):
        for data, why in ((self.SHUT, "err.password"), (self.STRANGE, "err.format"), (self.ONE[:500], "err.mendpack"), (self.ONE[:60] + b"0123" + self.ONE[64:], "err.mendpack")):
            with self.assertRaises(Refused) as e:
                self.open(data)
            self.assertEqual(e.exception.key, why)
            self.assertFalse((self.at / "out").exists() and any(f.stat().st_size > 5000 for f in (self.at / "out").rglob("*.txt")))

    def test_a_liar(self):
        """Broken at every place of its index: it says so, and it neither hangs nor eats the memory."""
        at, size = struct.unpack("<QQ", self.ONE[12:28])
        for i in range(size):
            for v in (0, 255):
                x = bytearray(self.ONE[32 + at:32 + at + size])
                x[i] = v
                tail = struct.pack("<QQI", at, size, zlib.crc32(x))
                raw = io.BytesIO(self.ONE[:8] + struct.pack("<I", zlib.crc32(tail)) + tail + self.ONE[32:32 + at] + bytes(x))
                with contextlib.suppress(ValueError, lzma.LZMAError, seven.Unknown):
                    for _, one in seven.walk(raw):
                        while one and one.read(1 << 20):
                            pass


class Smaller(unittest.TestCase):
    setUp, write = Packing.setUp, Packing.write

    def test_what_is_shared_in_btrfs(self):
        head = "     Total   Exclusive  Set shared  Filename\n"
        self.assertEqual(pack._shared(head + "  8192  4096  4096  /home/a b/game\n"), 4096)
        self.assertEqual(pack._shared(head + "  8192  8192  0  /home/game"), 0)
        self.assertEqual(pack._shared("ERROR: not a btrfs filesystem"), 0)

    def test_the_light_went_out(self):
        for left, expect in ((("game.kernice-old", "game.kernice-new"), b"mine"), (("game", "game.kernice-new"), b"mine"), (("game", "game.kernice-old"), b"mine")):
            for n in left:
                self.write(f"{n}/a", b"mine" if n in ("game", left[0]) else b"half")
            pack._mended(str(self.at / "game"))
            self.assertEqual(tree(self.at), {"game": None, "game/a": expect})


class Destroying(unittest.TestCase):
    setUp, write = Packing.setUp, Packing.write

    def test_not_into_another_disk(self):
        self.write("d/usb/photo.jpg")
        with mock.patch.object(shred.reach, "doors", return_value=[str(self.at / "d/usb")]):
            self.assertEqual(shred.look(ctx(), {"paths": [str(self.at / "d")]})["no"], [str(self.at / "d")])
            with contextlib.suppress(Refused):
                shred.shred(ctx(), {"paths": [str(self.at / "d")], "sure": True})
        self.assertTrue((self.at / "d/usb/photo.jpg").exists())

    def destroy(self, *paths):
        return shred.shred(ctx(), {"paths": [str(p) for p in paths], "sure": True})

    def test_all_of_it_and_nothing_else(self):
        f, near = self.write("d/deep/a.txt", b"secret" * 50000), self.write("near/b.txt", b"mine")
        self.write("d/empty.txt", b"")
        twin = self.at / "twin.txt"
        os.link(f, twin)
        if not WIN:
            os.symlink(near.parent, self.at / "d/door")
        got = self.destroy(self.at / "d", f, self.at / "d/not here")
        self.assertEqual((got["files"], got["failed"], len(got["shared"])), (2, [], 1))
        self.assertEqual((twin.read_bytes()[:6], near.read_bytes(), sorted(os.listdir(self.at))), (b"secret", b"mine", ["near", "twin.txt"]))

    def test_what_was_there_is_covered(self):
        f = self.write("a.bin", b"secret" * 500000)
        with open(f, "rb") as still, mock.patch.object(shred.os, "ftruncate"), mock.patch.object(shred, "_gone"):
            self.destroy(f)
            self.assertFalse(re.search(b"secret", still.read()))
        self.assertEqual(f.stat().st_size, 3000000)

    @unittest.skipUnless(hasattr(os, "SEEK_DATA"), "holes")
    def test_the_holes_are_not_filled(self):
        """The disk of a virtual machine that says 40 GB and takes 1 MB."""
        f = self.write("disk.img", b"1" * shred.MB)
        os.truncate(f, 40 << 30)
        if f.stat().st_blocks * 512 > 64 * shred.MB:
            self.skipTest("this disk has no holes")
        wrote = []
        shred.one(str(f), os.lstat(f), told=wrote.append)
        self.assertFalse(f.exists())
        self.assertTrue(shred.MB <= sum(wrote) <= 8 * shred.MB, sum(wrote))

    def test_no_room_to_cover_it(self):
        f = self.write("a.bin", b"1" * 5000)
        with mock.patch.object(shred.os, "write", side_effect=OSError(28, "full")):
            self.assertEqual(self.destroy(f)["failed"], [])
        self.assertFalse(f.exists())

    def test_nobody_destroys_these(self):
        """The system, the big drawers and Kernice itself, in whatever way they are written."""
        home, own = str(shred.HOME), str(core.ROOT_DIR)
        no = [home, os.path.dirname(home), os.path.join(home, "Documents"), os.path.join(home, "Downloads", "..", "Documents"), own, os.path.join(own, "app")]
        if WIN:
            c = str(core.WINDIR)
            no += ["C:\\", c, c.upper(), c + "\\System32\\drivers\\etc\\hosts", "C:/Windows/System32", "\\\\?\\" + c, "\\\\.\\" + c, "\\\\localhost\\" + c.replace(":", "$", 1), "\\\\localhost\\c$", "\\\\?\\UNC\\localhost\\C$\\Windows",
                   "\\\\.\\PhysicalDrive0", "\\\\?\\GLOBALROOT\\Device\\HarddiskVolume1\\x", "\\\\localhost\\" + home.replace(":", "$", 1), "C:\\Progra~1", "C:\\Program Files\\x",
                   "C:\\bootmgr", "C:\\Boot\\BCD", "C:\\Recovery", "C:\\EFI\\x", "C:\\pagefile.sys", "C:\\System Volume Information\\x", "C:\\Users\\Kernice-other", home + "\\NTUSER.DAT", home + "\\AppData\\Local", home + "\\AppData\\LocalLow"]
        elif MAC:
            no += ["/", "/usr/bin/true", "/applications", "/LIBRARY/Fonts", "/etc", "/system", home.upper(), home.lower() + "/library", home + "/mu\u0301sica", "/System/Volumes/Data" + home, "/private", "/tmp", "/Volumes", "/Users/kernice-other", home + "/Library/Keychains"]
        else:
            no += ["/", "/usr/bin/env", "/etc/fstab", "/proc/self/root/usr", "/var/lib", "/usr/../etc", "/dev/null", "/bin/sh", "/nix/store/x", "/swapfile", "/srv", "/home", "/home/kernice-other", "/run/NetworkManager/x", "/tmp", "/mnt/", "/lost+found",
                   os.path.join(home, ".local", "share")]
        self.assertEqual([p for p in no if not shred.forbidden(p)], [])
        yes = [self.write("d/a.txt"), self.at / "d", self.at, os.path.join(home, "Documents", "old.txt"), os.path.join(home, "Kernice-none"), *(["C:\\Users\\Public\\Kernice-none", "C:\\Kernice-none\\Boot\\x"] if WIN else ["/Users/Shared/kernice-none"] if MAC else ["/srv/kernice-none", "/mnt/kernice-none/etc", "/run/media/kernice-none/usb/x"])]
        self.assertEqual([str(p) for p in yes if shred.forbidden(str(p))], [])

    @unittest.skipIf(WIN, "not everybody can make a link there")
    def test_a_link_that_the_system_needs(self):
        """It leads to a file of nobody, but it hangs from a place that is not touched."""
        core.STATE.mkdir(parents=True, exist_ok=True)
        os.symlink(self.write("d/a.txt"), core.STATE / "door")
        self.addCleanup(os.unlink, core.STATE / "door")
        os.symlink(self.at / "d", self.at / "mine")
        self.assertEqual([shred.forbidden(str(p)) for p in (core.STATE / "door", self.at / "mine")], [True, False])

    @unittest.skipUnless(WIN, "names that only Windows cannot stand")
    def test_impossible_names(self):
        base = "\\\\?\\" + str(self.at / "odd")
        deep = base + ("\\" + "x" * 100) * 4
        os.makedirs(deep)
        for n in ("con", "aux.txt", "end.", "space "):
            with open(f"{base}\\{n}", "wb") as f:
                f.write(b"secret")
        with open(deep + "\\far.txt", "wb") as f:
            f.write(b"secret")
        got = shred.look(ctx(), {"paths": [str(self.at / "odd")]})
        self.assertEqual((got["files"], got["no"]), (5, []))
        self.assertEqual(self.destroy(str(self.at / "odd" / "con"))["files"], 1)
        got = self.destroy(self.at / "odd")
        self.assertEqual((got["files"], got["failed"], os.path.lexists(base)), (4, [], False))


if __name__ == "__main__":
    unittest.main()
