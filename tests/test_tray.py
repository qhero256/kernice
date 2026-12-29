# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""The icon next to the clock. In Linux it is started against a bus and a panel of the test's own; nothing appears on the screen."""
from __future__ import annotations

import ctypes
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
APP = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP))
import core  # noqa: E402
import tray  # noqa: E402

DAEMON = shutil.which("dbus-daemon") if core.LINUX else None
SAID = b"used=6000\0total=10000\0boost=1\0auto=0\0can=0\0rtl=0\0notes=/nowhere/a\n/nowhere/b\0tray.mem=Memory: {n} %\0tray.open=Open_it\0tray.boost=B\0tray.free=F\0tray.auto=A\0tray.back=R\0tray.quit=Q\0heat=54\0"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Known(unittest.TestCase):
    def setUp(self):
        before = dict(tray.S)
        self.addCleanup(lambda: (tray.S.clear(), tray.S.update(before)))

    def test_what_is_learnt(self):
        self.assertFalse(tray.learn(b""))
        self.assertTrue(tray.learn(SAID))
        self.assertEqual(tray.title(), "Memory: 60 % · 54 °C")
        tray.S["heat"] = ""
        self.assertEqual(tray.title(), "Memory: 60 %")
        by = {r[0]: r for r in tray.rows()}
        self.assertEqual(by[tray.BOOST][2:], (True, True))
        self.assertEqual(by[tray.AUTO][2:], (False, False))       # not installed: there is nobody to do it
        self.assertEqual([r[0] for r in tray.rows() if r[1] is None], [2, 4, 8])
        self.assertEqual(tray.stamp(), [0, 0])

    def test_what_each_line_starts(self):
        tray.learn(SAID)
        self.assertEqual(tray.order(tray.OPEN)[-1], "open")
        self.assertIsNone(tray.order(tray.BACK))                  # two clicks in a row
        tray.S["opened"] = -99
        self.assertEqual(tray.order(tray.BACK)[-2:], ["open", "back"])
        self.assertEqual([tray.order(n)[4:] for n in (tray.BOOST, tray.FREE, tray.AUTO)], [["do", "boost", "off"], ["do", "free"], ["do", "auto", "on"]])
        tray.S["busy"] = True
        self.assertEqual([tray.order(n) for n in (tray.BOOST, tray.FREE, tray.AUTO, 1, 99, -1)], [None] * 6)
        self.assertFalse(any(r[3] for r in tray.rows() if r[0] in (tray.BOOST, tray.FREE, tray.AUTO)))

    def test_colour_does_not_blink(self):
        tray.learn(SAID)
        real = tray.measure
        for used, boost, want in ((60, 1, tray.BLUE), (60, 0, tray.GREY), (81, 1, tray.AMBER), (78, 1, tray.AMBER), (76, 1, tray.BLUE), (93, 0, tray.RED), (90, 0, tray.RED), (88, 0, tray.AMBER)):
            tray.S["boost"] = boost
            with unittest.mock.patch.object(tray, "MAC", True), unittest.mock.patch.object(tray, "WIN", False):     # there it takes what «look» said
                tray.S.update(used=used, total=100)
                real()
            self.assertEqual(tray.S["colour"], want, (used, boost))

    def test_memory_without_help(self):
        import memory
        tray.S.update(used=0, total=0)
        tray.measure()
        if not core.MAC:
            here = memory.usage()
            self.assertEqual(tray.S["total"], here["total"])
            self.assertLess(abs(tray.S["used"] - here["used"]), 400 << 20)

    def test_the_drawing(self):
        for n in (16, 24, 48):
            raw = tray.draw(n, tray.BLUE)
            self.assertEqual(len(raw), n * n * 4)
            self.assertEqual((raw[3], raw[-1]), (0, 0))                                             # nothing in the corners
            self.assertEqual(tuple(raw[(n // 2 * n + n // 6) * 4:][:4]), (*tray.BLUE, 255))         # the disc
            self.assertGreater(min(raw[(n // 2 * n + int(n * 0.36)) * 4:][:4]), 230)                # the letter
        ico = tray.ico(20)
        self.assertEqual(len(ico), 40 + 20 * 20 * 4 + 4 * 20)

    def test_where_it_starts_from(self):
        on, off = tray.place(True), tray.place(False)
        self.assertEqual({k: v for k, v in on.items() if k != "text"}, {k: v for k, v in off.items() if k != "text"})
        self.assertIsNone(off["text"])
        self.assertIn(repr(str(core.INSTALLED / "app")), on["text"])
        if core.WIN:
            self.assertLess(len(on["text"]), 260)      # Windows does not start anything longer
        elif core.LINUX:
            words = shlex.split(next(r for r in on["text"].splitlines() if r.startswith("Exec="))[5:])
            self.assertEqual(words, tray.light("/usr/bin/python3", core.INSTALLED / "app"))

    def test_wrong_arguments(self):
        self.assertEqual(tray.main(["what"]), 2)
        self.assertEqual(tray.main(["do"]), 2)
        self.assertEqual(tray.do("else"), 2)

    def test_the_process_that_looks(self):
        out = subprocess.run(tray.helper("look"), capture_output=True, timeout=60).stdout
        self.assertTrue(tray.learn(out))
        self.assertGreater(tray.S["total"], tray.S["used"])
        self.assertTrue(all(k in tray.S for k in (*tray.TEXTS, "boost", "auto", "can", "heat")))
        self.assertEqual((tray.S["boost"], tray.S["auto"], tray.S["can"]), (0, 0, 0))

    @unittest.skipUnless(core.WIN, "Windows")
    def test_the_pieces_of_windows(self):
        a = tray._api()
        self.assertEqual(ctypes.sizeof(a.Icon), 976 if ctypes.sizeof(ctypes.c_void_p) == 8 else 956)
        self.assertEqual(ctypes.sizeof(a.Class), 72 if ctypes.sizeof(ctypes.c_void_p) == 8 else 40)
        for n in (16, 20, 24, 32, 48):
            data = tray.ico(n)
            icon = a.CreateIconFromResourceEx(data, len(data), True, 0x30000, n, n, 0)
            self.assertTrue(icon, ctypes.get_last_error())
            self.assertTrue(a.DestroyIcon(icon))

    @unittest.skipUnless(core.WIN, "Windows")
    def test_it_lives_and_ends_in_windows(self):
        p = subprocess.Popen(tray.helper(), stderr=subprocess.PIPE)
        until = time.monotonic() + 20
        while not tray.stop() and p.poll() is None and time.monotonic() < until:
            time.sleep(0.2)
        self.assertEqual((p.wait(15), p.stderr.read()), (0, b""))
        p.stderr.close()

    @unittest.skipUnless(core.MAC, "macOS")
    def test_it_lives_in_a_mac(self):
        p = subprocess.Popen(tray.helper(), stderr=subprocess.PIPE)
        time.sleep(6)
        alive = p.poll() is None
        p.kill()
        self.assertTrue(alive, p.communicate()[1][-500:])


@unittest.skipUnless(DAEMON, "there is no dbus-daemon")
class Panel(unittest.TestCase):
    """The test does what a panel does."""

    def setUp(self):
        import bus
        address = f"unix:abstract=kernice-tray-{os.getpid()}-{time.monotonic_ns()}"
        self.daemon = subprocess.Popen([DAEMON, "--session", "--nofork", "--print-address", f"--address={address}"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: (self.daemon.kill(), self.daemon.wait(), self.daemon.stdout.close()))
        self.daemon.stdout.readline()
        self.env = {**os.environ, "DBUS_SESSION_BUS_ADDRESS": address}
        self.b, self.came, self.changed = bus.Bus(address), [], []
        self.addCleanup(lambda: self.b.sock.close())
        self.b.export("/StatusNotifierWatcher", tray.WATCHER, {"RegisterStatusNotifierItem": ("s", "", self.came.append)})
        self.b.listen(tray.MENU, "ItemsPropertiesUpdated", lambda new, gone: self.changed.append(new))

    def panel(self, there):
        self.b.call("RequestName" if there else "ReleaseName", "su" if there else "s", [tray.WATCHER, 4] if there else [tray.WATCHER])

    def until(self, test, limit=15):
        end = time.monotonic() + limit
        while not test() and time.monotonic() < end:
            self.b.pump(0.1)
        return test()

    def start(self):
        p = subprocess.Popen(tray.helper(), env=self.env, stderr=subprocess.PIPE)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait(), p.stderr.close()))
        return p

    def menu(self, member, sig, *args):
        return self.b.call(member, sig, args, self.came[-1], "/MenuBar", tray.MENU)

    def test_all_of_it(self):
        p = self.start()
        self.until(lambda: self.b.call("NameHasOwner", "s", [tray.NAME])[0])
        self.assertEqual(subprocess.run(tray.helper(), env=self.env, timeout=20).returncode, 0)      # the second one goes away
        self.assertIsNone(p.poll())
        self.panel(True)                                                                              # the panel comes later than the icon
        self.assertTrue(self.until(lambda: self.came), p.poll())
        got = self.b.call("GetAll", "s", [tray.SNI], self.came[0], "/StatusNotifierItem", "org.freedesktop.DBus.Properties")[0]
        self.assertEqual([len(x[2]) for x in got["IconPixmap"][1]], [24 * 24 * 4, 48 * 48 * 4])
        self.assertEqual((got["Menu"], got["Status"], got["ItemIsMenu"]), (("o", "/MenuBar"), ("s", "Active"), ("b", False)))
        _, (root, _, lines) = self.menu("GetLayout", "iias", 0, -1, [])
        self.assertEqual((root, [x[1][0] for x in lines]), (0, list(range(1, 11))))
        self.assertEqual([x[1][0] for x in lines if x[1][1].get("toggle-type")], [tray.BOOST, tray.AUTO])
        self.assertFalse(lines[0][1][1]["enabled"][1])
        self.assertEqual(self.menu("GetGroupProperties", "aias", [tray.QUIT], ["label"])[0], [(tray.QUIT, {"label": lines[-1][1][1]["label"]})])
        self.assertEqual(self.menu("GetProperty", "is", tray.BOOST, "toggle-state"), [("i", 0)])
        self.assertEqual(self.menu("AboutToShow", "i", 0), [False])
        core.save(core.STATE / "undo.json", [{"id": "1", "t": 1, "key": "k", "kind": "sys", "group": "boost", "data": {}}])
        time.sleep(tray.FRESH)
        self.menu("Event", "isvu", 0, "opened", ("s", ""), 0)                                         # the marks arrive with the menu open
        self.assertTrue(self.until(lambda: any(n == tray.BOOST and x["toggle-state"] == ("i", 1) for new in self.changed for n, x in new)))
        self.panel(False)
        self.panel(True)                                                                              # the panel started again
        self.assertTrue(self.until(lambda: len(self.came) == 2))
        self.assertEqual(self.menu("EventGroup", "a(isvu)", [(tray.QUIT, "clicked", ("i", 0), 0)]), [[]])
        self.assertEqual((p.wait(5), p.stderr.read()), (0, b""))

    def test_it_ends_with_the_session_and_when_asked(self):
        p = self.start()
        self.until(lambda: self.b.call("NameHasOwner", "s", [tray.NAME])[0])
        self.assertEqual(subprocess.run(tray.helper("stop"), env=self.env, timeout=20).returncode, 0)
        self.assertEqual(p.wait(5), 0)
        self.assertEqual(subprocess.run(tray.helper("stop"), env=self.env, timeout=20).returncode, 1)
        p = self.start()
        self.until(lambda: self.b.call("NameHasOwner", "s", [tray.NAME])[0])
        self.daemon.terminate()
        self.assertEqual((p.wait(5), p.stderr.read()), (0, b""))


if __name__ == "__main__":
    unittest.main()
