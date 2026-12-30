# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The small D-Bus: values and bytes on any system; on Linux, against a bus of its own that is born and dies with the test."""
from __future__ import annotations

import os
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))

HERE = hasattr(__import__("socket"), "AF_UNIX") and sys.platform.startswith("linux")
if HERE:
    import bus

DAEMON = shutil.which("dbus-daemon") if HERE else None
ALL = [
    ("y", [255]), ("b", [True]), ("n", [-32768]), ("q", [65535]), ("i", [-5]), ("u", [4294967295]), ("x", [-(1 << 63)]), ("t", [(1 << 64) - 1]), ("d", [0.25]), ("h", [3]),
    ("s", ["ñandú 日本 😀"]), ("s", [""]), ("o", ["/"]), ("o", ["/org/a_b/c1"]), ("g", ["a{sv}(ii)"]), ("g", [""]), ("ay", [b"\0\xff" * 9]), ("as", [["a", "", "bcd"]]),
    ("a{sv}", [{"a": ("s", "x"), "b": ("a(iiay)", [(1, 2, b"abc")])}]), ("(yt(b)ad)", [(1, 2, (False,), [1.5, 2.5])]), ("aax", [[[], [1], [2, 3]]]), ("a{ta{sb}}", [{7: {"k": True}, 8: {}}]),
    ("v", [("v", ("v", ("i", 3)))]), ("yyyyuua(yv)", [108, 1, 0, 1, 0, 9, [(1, ("o", "/a")), (8, ("g", ""))]]), ("ia(iiay)sa{sv}as", [1, [], "z", {}, []]),
]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


@unittest.skipUnless(HERE, "D-Bus is of Linux")
class Bytes(unittest.TestCase):
    def test_there_and_back_in_both_orders(self):
        for end in "<>":
            for sig, args in ALL:
                for before in ("", "y", "yyyyy"):      # the padding depends on where it starts
                    with self.subTest(sig=sig, end=end, before=before):
                        raw = bus.pack(before + sig, [1] * len(before) + args, end)
                        self.assertEqual(bus.unpack(before + sig, raw, end)[len(before):], args)

    def test_known_bytes(self):
        self.assertEqual(bus.pack("su", ["foo", 7]), b"\3\0\0\0foo\0\7\0\0\0")
        self.assertEqual(bus.pack("yv", [1, ("n", 2)], ">"), b"\1\1n\0\0\2")
        self.assertEqual(bus.pack("at", [[]]), bytes(8))                      # the padding of the first element is there although there is none
        self.assertEqual(bus.pack("ax", [[1]]), b"\x08\0\0\0\0\0\0\0\1" + bytes(7))

    def test_signatures(self):
        self.assertEqual(bus.split("a{sv}as(i(yy))v"), ["a{sv}", "as", "(i(yy))", "v"])
        for bad in ("a", "(", "()", "(i", "{sv}", "a{s}", "a{svs}", "a{vs}", "a{(i)s}", "z", ")", "a}", "a" * 65 + "i", "(" * 65 + "i" + ")" * 65):
            with self.subTest(bad), self.assertRaises(ValueError):
                bus.split(bad)

    def test_wrong_values_are_refused(self):
        for sig, args in (("i", ["a"]), ("i", []), ("i", [1, 2]), ("y", [256]), ("u", [-1]), ("s", [5]), ("s", ["a\0b"]), ("o", ["a"]), ("o", ["/a/"]), ("o", ["//"]), ("o", ["/a b"]), ("v", [3]),
                          ("v", [("ii", (1, 2))]), ("(ii)", [(1,)]), ("as", [None]), ("g", ["i" * 256]), ("ay", ["text"])):
            with self.subTest(sig=sig, args=args), self.assertRaises(ValueError):
                bus.pack(sig, args)

    def test_bytes_that_lie(self):
        for sig, raw in (("s", b"\xff\xff\xff\xff"), ("s", b"\3\0\0\0ab"), ("s", b"\1\0\0\0ab"), ("s", b"\1\0\0\0\xff\0"), ("b", b"\2\0\0\0"), ("ay", b"\5\0\0\0ab"), ("ai", b"\5\0\0\0" + bytes(8)),
                         ("v", b"\2ii\0" + bytes(8)), ("v", b"\1z\0"), ("t", b"123"), ("a{sv}", b"\xff\xff\xff\x7f" + bytes(20)), ("v", b"\1v\0" * 200)):
            with self.subTest(sig=sig, raw=raw), self.assertRaises(ValueError):
                bus.unpack(sig, raw)

    def test_noise_never_breaks_it(self):
        dice, good = random.Random(5), bus.pack("ia(iiay)sa{sv}as", [1, [(1, 2, b"x")], "z", {"k": ("as", ["1"])}, ["q"]])
        for _ in range(3000):
            raw = bytearray(good)
            for _ in range(dice.randint(1, 4)):
                raw[dice.randrange(len(raw))] = dice.randrange(256)
            try:
                bus.unpack("ia(iiay)sa{sv}as", bytes(raw[:dice.randint(1, len(raw))]))
            except ValueError:
                pass

    def test_addresses_that_lead_nowhere(self):
        for bad in ("unix:path=/nowhere/at/all", "unix:path=/a%zz", "tcp:host=a", "", "unix:path=/" + "a" * 300):
            with self.subTest(bad), self.assertRaises(OSError):
                bus.Bus(bad, 1)


@unittest.skipUnless(DAEMON, "there is no dbus-daemon")
class Alive(unittest.TestCase):
    address = f"unix:abstract=kernice-test-{os.getpid()}"

    @classmethod
    def setUpClass(cls):
        cls.daemon = cls.start(cls.address)
        cls.server, cls.heard, cls.go = bus.Bus(cls.address), [], True
        big = {"Echo": ("v", "v", lambda v: [v]), "Size": ("ay", "u", lambda b: [len(b)]), "Make": ("u", "ay", lambda n: [b"z" * n]), "Two": ("ss", "ss", lambda a, b: [b, a]),
               "Nothing": ("", "", lambda: None), "Break": ("", "", lambda: 1 / 0), "Lie": ("", "i", lambda: ["no"]), "Slow": ("", "", lambda: time.sleep(0.4))}
        cls.server.export("/a/b", "net.kernice.Test", big, {"Now": ("u", lambda: 7), "Name": ("s", "Ñ <&>")}, {"Hey": "si"})
        cls.server.call("RequestName", "su", ["net.kernice.Test", 4])
        cls.server.listen("net.kernice.Test", "Shout", lambda *a: cls.heard.append(a))
        cls.thread = threading.Thread(target=cls.serve, daemon=True)
        cls.thread.start()

    @staticmethod
    def start(address):
        daemon = subprocess.Popen([DAEMON, "--session", "--nofork", "--print-address", f"--address={address}"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        daemon.stdout.readline()
        return daemon

    @staticmethod
    def end(daemon):
        daemon.terminate()
        daemon.wait(5)
        daemon.stdout.close()

    @classmethod
    def serve(cls):
        try:
            while cls.go:
                cls.server.pump(0.2)
        except OSError:
            pass

    @classmethod
    def tearDownClass(cls):
        cls.go = False
        cls.thread.join(3)
        cls.server.sock.close()
        cls.end(cls.daemon)

    def setUp(self):
        self.b = bus.Bus(self.address, 30)      # 20 MB, and maybe in a PC with a lot to do
        self.addCleanup(self.b.sock.close)

    def ask(self, member, sig="", *args, iface="net.kernice.Test", path="/a/b", timeout=5.0):
        return self.b.call(member, sig, args, "net.kernice.Test", path, iface, timeout)

    def test_a_bus_in_a_file_that_goes_away(self):
        """The other kind of address, after two that are of no use; and when the bus ends, it is said."""
        daemon = self.start(f"unix:path={TMP}/bus%20one")
        two = bus.Bus(f"tcp:host=a,port=1;unix:path=/nowhere,guid=1;unix:path={TMP}/bus%20one,guid=2")
        self.assertTrue(two.name.startswith(":"))
        self.assertEqual(two.call("NameHasOwner", "s", [two.name]) + two.call("NameHasOwner", "s", ["net.kernice.Other"]), [True, False])
        self.end(daemon)
        with self.assertRaises(ConnectionError):
            two.call("NameHasOwner", "s", [two.name])
        two.sock.close()

    def test_calls(self):
        self.assertEqual(self.ask("Two", "ss", "a", "ñ"), ["ñ", "a"])
        self.assertEqual(self.ask("Nothing"), [])
        for sig, args in ALL:
            with self.subTest(sig):
                self.assertEqual(self.ask("Echo", "v", (sig, args[0])) if len(args) == 1 else [(sig, args[0])], [(sig, args[0])])

    def test_big_ones(self):
        size = 20 << 20
        self.assertEqual(self.ask("Size", "ay", bytes(size), timeout=20), [size])
        self.assertEqual(len(self.ask("Make", "u", size, timeout=20)[0]), size)

    def test_errors_and_limits(self):
        for member, sig, args, name in (("Break", "", (), "Failed"), ("Lie", "", (), "Failed"), ("Nope", "", (), "UnknownMethod"), ("Two", "s", ("a",), "InvalidArgs")):
            with self.subTest(member), self.assertRaises(bus.BusError) as e:
                self.ask(member, sig, *args)
            self.assertTrue(e.exception.args[0].endswith(name), e.exception)
        with self.assertRaises(bus.BusError) as e:
            self.ask("Slow", timeout=0.1)
        self.assertTrue(e.exception.args[0].endswith("NoReply"))
        self.assertEqual(self.ask("Two", "ss", "1", "2"), ["2", "1"])           # the late answer is not taken for this one
        with self.assertRaises(bus.BusError):
            self.b.call("C", "", (), "net.kernice.Nobody", "/a", "a.b")
        with self.assertRaises(bus.BusError):
            self.ask("Two", "ss", "1", "2", path="/zz")

    def test_properties(self):
        self.assertEqual(self.ask("Get", "ss", "net.kernice.Test", "Now", iface=bus.DBUS + ".Properties"), [("u", 7)])
        self.assertEqual(self.ask("GetAll", "s", "net.kernice.Test", iface=bus.DBUS + ".Properties"), [{"Now": ("u", 7), "Name": ("s", "Ñ <&>")}])
        for member, sig, args in (("Get", "ss", ("net.kernice.Test", "Nope")), ("Set", "ssv", ("net.kernice.Test", "Now", ("u", 1)))):
            with self.subTest(member), self.assertRaises(bus.BusError):
                self.ask(member, sig, *args, iface=bus.DBUS + ".Properties")

    def test_signals_both_ways(self):
        got = []
        self.b.listen("net.kernice.Test", "Hey", lambda s, i: got.append((s, i)), sender="net.kernice.Test")
        self.server.emit("/a/b", "net.kernice.Test", "Hey", "si", ["x", 4])
        self.b.emit("/", "net.kernice.Test", "Shout", "s", ["hello"])
        until = time.monotonic() + 3
        while not (got and self.heard) and time.monotonic() < until:
            self.b.pump(0.1)
        self.assertEqual((got, self.heard), ([("x", 4)], [("hello",)]))

    def test_names_have_one_owner(self):
        self.assertNotEqual(self.b.call("RequestName", "su", ["net.kernice.Test", 4]), [1])
        self.assertEqual(self.b.call("RequestName", "su", ["net.kernice.Second", 4]), [1])

    def test_by_pieces_and_in_the_other_order(self):
        """A message in the other order of bytes, one byte at a time."""
        s = self.b.sock
        body = bus.pack("ss", ["uno", "dos"], ">")
        rows = [(1, ("o", "/a/b")), (2, ("s", "net.kernice.Test")), (3, ("s", "Two")), (6, ("s", "net.kernice.Test")), (8, ("g", "ss"))]
        head = bus.pack("yyyyuua(yv)", [66, 1, 0, 1, len(body), 900, rows], ">")
        for x in head + bytes(-len(head) % 8) + body:
            s.sendall(bytes((x,)))
        self.b.waiting[900] = None
        until = time.monotonic() + 3
        while not self.b.waiting[900] and time.monotonic() < until:
            self.b.pump(0.2)
        self.assertEqual(self.b.waiting.pop(900), ("", ["dos", "uno"]))

    def test_what_arrives_in_pieces(self):
        class Drops:
            def __init__(self, s):
                self.s = s

            def fileno(self):
                return self.s.fileno()

            def recv(self, n):
                return self.s.recv(random.Random(n).choice((1, 3, 7)))

            def __getattr__(self, k):
                return getattr(self.s, k)
        self.b.sock = Drops(self.b.sock)
        self.assertEqual(self.ask("Make", "u", 5000), [b"z" * 5000])

    @unittest.skipUnless(shutil.which("gdbus"), "there is no gdbus")
    def test_others_understand_it(self):
        env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": self.address}
        said = subprocess.run(["gdbus", "introspect", "--session", "--dest", "net.kernice.Test", "--object-path", "/a/b"], env=env, capture_output=True, text=True, timeout=10).stdout
        for x in ("interface net.kernice.Test", "Two(in  s ", "Hey(s ", "readonly u Now", "'Ñ <&>'"):
            self.assertIn(x, said)


if __name__ == "__main__":
    unittest.main()
