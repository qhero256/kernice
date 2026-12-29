# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Turning the PC off at a time. Nothing here can turn a real one off: in Linux all is asked to a system of the test's own, and in the
others only locking the screen a day later is programmed, and it is cancelled."""
from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import warnings
from pathlib import Path

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=/nowhere/at/all"      # never the ones of this PC
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import core  # noqa: E402
import later  # noqa: E402
import power  # noqa: E402

QUIET = core.Ctx(lambda e: None)
DAEMON = shutil.which("dbus-daemon") if core.LINUX else None
patch = unittest.mock.patch.object


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def refused(case, key, f, *args):
    with case.assertRaises(core.Refused) as e:
        f(*args)
    case.assertEqual(e.exception.key, key)


class Clock(unittest.TestCase):
    """A PC whose time goes by when the test says so."""

    def setUp(self):
        self.up, self.clock = 1000.0, 1.8e9
        for where, name, f in ((later, "awake", lambda: self.up), (later.time, "time", lambda: self.clock)):
            p = patch(where, name, f)
            p.start()
            self.addCleanup(p.stop)

    def go(self, seconds, asleep=0):
        self.up += seconds
        self.clock += seconds + asleep

    def test_a_while(self):
        left = later.after("30", [])
        self.go(600, asleep=30000)      # the time asleep does not count
        self.assertEqual(left(), 1200)
        self.clock += 1e8               # nor does a change of the clock
        self.assertEqual(left(), 1200)

    def test_an_hour(self):
        clock = time.strftime("%H:%M", time.localtime(self.clock + 7200))
        left = later.at(clock, [])
        self.assertTrue(7140 <= left() <= 7200)
        self.go(3600)
        self.assertTrue(3540 <= left() <= 3600)
        self.clock -= 3600                                   # the clock was fast
        self.assertTrue(7140 <= left() <= 7200)
        self.go(0, asleep=7200 + 300)
        self.assertTrue(-900 < left() < 0)                   # it woke up a little later: there is still time
        self.go(0, asleep=3600)
        self.assertIsNone(left())                            # an hour later, no

    def test_a_clock_that_was_years_ahead(self):
        left = later.at("12:00", [])
        self.clock -= 3 * 365 * 86400
        self.assertTrue(0 < left() <= 90000)

    def test_downloads(self):
        moved = {"eth0": 0, "vpn": 0}
        with patch(later, "traffic", lambda: dict(moved)):
            left = later.net_quiet("2", [])
            self.assertEqual(left(), 120)
            for _ in range(6):
                self.go(20)
                moved.update(eth0=moved["eth0"] + 9_000_000, vpn=moved["vpn"] + 9_000_000)
                self.assertEqual(left(), 120)                # downloading
            for n in range(1, 4):
                self.go(20)
                moved["eth0"] += 40_000                      # the crumbs there always are
                self.assertEqual(left(), 120 - 20 * n)
            self.go(1)
            self.assertEqual(left(), 59)                     # between two looks it only counts
            self.go(20)
            moved.clear()
            self.assertEqual(left(), 120)                    # the connection was cut: nothing has finished
            self.go(20)
            moved["eth0"] = 5
            self.assertEqual(left(), 120)
            self.go(20)
            self.assertEqual(left(), 100)

    def test_nobody_there(self):
        still, film = [0.0], [False]
        with patch(later, "still", lambda: lambda: still[0]), patch(later, "playing", lambda: film[0]):
            left = later.idle("10", [])
            self.assertEqual(left(), 600)
            still[0], film[0] = 545, True
            self.assertEqual(left(), 600)                    # a film: it counts from when it ends
            film[0] = False
            self.go(100)
            still[0] = 645
            self.assertEqual(left(), 500)
            self.go(500)
            still[0] = 1145
            self.assertEqual(left(), 0)
            still[0] = 1
            self.assertEqual(left(), 599)
        with patch(later, "still", lambda: None):
            self.assertIsNone(later.idle("10", []))

    def test_a_program(self):
        p = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.stdin.close(), p.wait()))
        left = later.closes("", [str(p.pid)])
        self.assertGreater(left(), 1e6)
        with patch(power, "pids", lambda name: [os.getpid()]):
            again = later.closes("x", [str(p.pid)])
            p.stdin.close()
            p.wait()
            self.assertGreater(again(), 1e6)                 # it was opened again
        self.assertEqual(left(), 60)
        self.go(25)
        self.assertEqual(left(), 35)
        self.assertEqual(later.watch([p.pid]), [])
        self.assertIsNone(later.closes("", [str(p.pid)]))


class Rules(unittest.TestCase):
    @unittest.skipUnless(hasattr(time, "tzset"), "needs the time zones of the system")
    def test_days_of_23_and_25_hours(self):
        before = os.environ.get("TZ")
        self.addCleanup(lambda: (os.environ.pop("TZ") if before is None else os.environ.update(TZ=before), time.tzset()))
        os.environ["TZ"] = "CET-1CEST,M3.5.0,M10.5.0/3"
        time.tzset()
        at = lambda *x: time.mktime((*x, 0, 0, 0, -1))
        for since, clock, hours in ((at(2026, 3, 28, 23, 0), "08:00", 8), (at(2026, 10, 24, 23, 0), "08:00", 10), (at(2026, 7, 1, 23, 0), "08:00", 9), (at(2026, 12, 31, 23, 0), "00:30", 1.5), (at(2026, 7, 1, 8, 0), "08:00", 24)):
            self.assertEqual(later.due(clock, since, since) - since, hours * 3600, clock)
        self.assertTrue(0 < later.due("02:30", at(2026, 3, 29, 1, 0), at(2026, 3, 29, 1, 0)) - at(2026, 3, 29, 1, 0) <= 7200)      # an hour that does not exist

    def test_what_is_accepted(self):
        with patch(power, "can", lambda: {"what": ["off"], "when": ["at", "in", "closes", "net_quiet"]}):
            self.assertEqual(power._when({"at": "7:05"}), ("at", "07:05", []))
            self.assertEqual(power._when({"in": "90"}), ("in", 90, []))
            self.assertEqual(power._when({"net_quiet": 5}), ("net_quiet", 5, []))
            self.assertEqual(power._when({"closes": os.getpid()}), ("closes", str(os.getpid()), [os.getpid()]))
            for bad in (None, [], {}, "in", {"in": 0}, {"in": 1441}, {"in": True}, {"in": "1;ls"}, {"in": 1.5}, {"in": "٣"}, {"in": "9" * 5000}, {"at": "24:00"}, {"at": "12:60"}, {"at": "1200"}, {"at": None}, {"at": "12:00\n"},
                        {"in": 5, "at": "12:00"}, {"net_quiet": 1}, {"closes": ""}, {"closes": True}, {"closes": 0}, {"closes": ["x"]}, {"closes": 10**12}, {"else": 1}):
                refused(self, "pw.closed" if bad == {"closes": True} else "pw.when", power._when, bad)
            refused(self, "pw.noidle", power._when, {"idle": 10})
            refused(self, "pw.closed", power._when, {"closes": "a program that is not there"})
            refused(self, "pw.cannot", power.power, QUIET, {"what": "restart", "when": {"in": 5}})
            refused(self, "pw.cannot", power.power, QUIET, {"what": ["off"], "when": {"in": 5}})
            refused(self, "pw.cannot", power.now, "restart")
            refused(self, "pw.cannot", power.now, "rm -rf")
        self.assertFalse(power.STATE.exists())

    def test_only_one_holds_a_byte(self):
        TMP.joinpath("h").mkdir(exist_ok=True)
        path = TMP / "h" / "run"
        p = subprocess.Popen([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(core.APP)!r}); import later; later.hold({str(path)!r}, 1 << 30); print(1, flush=True); input()"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait(), p.stdin.close(), p.stdout.close()))
        p.stdout.readline()
        self.assertIsNone(later.hold(path, 1 << 30))
        fd = later.hold(path, 7)
        self.assertIsNotNone(fd)
        os.close(fd)
        p.kill()
        p.wait()
        fd = later.hold(path, 1 << 30)
        self.assertIsNotNone(fd)
        os.close(fd)

    def test_this_pc(self):
        self.assertGreater(later.awake(), 0)
        now = later.traffic()
        self.assertTrue(all(isinstance(v, int) and v >= 0 for v in now.values()))
        quiet = later.still() if not core.LINUX else None
        if quiet:
            self.assertGreaterEqual(quiet(), 0)
            self.assertIn(later.playing(), (True, False))
        self.assertFalse(later._doomed() and not core.WIN)
        self.assertEqual(power.state(), {"on": False})
        self.assertEqual(power.power_cancel(QUIET, {}), {"cancelled": False})


@unittest.skipUnless(core.WIN or core.MAC or DAEMON, "needs dbus-daemon")
class Waiting(unittest.TestCase):
    """The real process that waits, with minutes of one second."""

    def setUp(self):
        warnings.simplefilter("ignore", ResourceWarning)      # who waits is left running on purpose
        self.said, self.closed, self.asked, self.todo, self.idle, self.blocks, self.end = [], [], [], [], [0], [], False
        if DAEMON:
            self.address = f"unix:path={TMP}/{abs(hash(self.id())) % 10 ** 6}"      # the name of a socket has 107 letters at most
            self.daemon = subprocess.Popen([DAEMON, "--session", "--print-address", "--nofork", "--address=" + self.address], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: (self.daemon.kill(), self.daemon.wait(), self.daemon.stdout.close()))
            self.daemon.stdout.readline()
            ready = threading.Event()
            self.thread = threading.Thread(target=self.system, args=[ready])
            self.thread.start()
            self.addCleanup(self.stop)
            ready.wait(10)
            env = unittest.mock.patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=self.address, DBUS_SYSTEM_BUS_ADDRESS=self.address)
            env.start()
            self.addCleanup(env.stop)
        for p in (patch(power, "CODE", power.CODE.replace("sys.exit(", "later.MINUTE, later.LAST, later.TICK = 1, 1, .1; sys.exit(")), patch(later, "MINUTE", 1), patch(power, "_can", {})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(power.cancel)

    def system(self, ready):
        """What a Linux has, made up: who turns it on and off, who shows the notices and who knows whether somebody is there."""
        import bus
        b, login, desk = bus.Bus(self.address), power.LOGIN + ".Manager", "org.cinnamon.Muffin.IdleMonitor"
        b.export("/org/freedesktop/login1", login, {
            **{f"Can{n}": ("", "s", lambda a=a: [a]) for n, a in (("PowerOff", "yes"), ("Reboot", "challenge"), ("Suspend", "yes"), ("Hibernate", "na"))}, "ListInhibitors": ("", "a(ssssuu)", lambda: [self.blocks]),
            **{n: ("b", "", lambda ask, n=n: self.asked.append((n, ask))) for n in ("PowerOff", "Reboot", "Suspend", "Hibernate")}, "LockSession": ("s", "", lambda s: self.asked.append(("LockSession", s)))}, {"BlockInhibited": ("s", "sleep")})
        b.export("/org/freedesktop/Notifications", power.NOTES, {
            "GetCapabilities": ("", "as", lambda: [["body", "actions"]]), "Notify": ("susssasa{sv}i", "u", lambda *a: self.said.append(a) or [len(self.said)]), "CloseNotification": ("u", "", self.closed.append)}, {}, {"ActionInvoked": "us"})
        b.export("/org/cinnamon/Muffin/IdleMonitor/Core", desk, {"GetIdletime": ("", "t", lambda: [self.idle[0]])})
        for name in (power.LOGIN, power.NOTES, desk):
            b.call("RequestName", "su", [name, 4])
        ready.set()
        with contextlib.suppress(ConnectionError):
            while not self.end:
                b.pump(0.05)
                while self.todo:
                    b.emit("/org/freedesktop/Notifications", power.NOTES, "ActionInvoked", "us", self.todo.pop())
        b.sock.close()

    def stop(self):
        self.end = True
        self.thread.join()

    def until(self, test, limit=60):          # it only takes that long when it goes wrong, or on a very busy PC
        end = time.monotonic() + limit
        while not test():
            if time.monotonic() > end:
                self.fail(f"nothing after {limit} s: {power.state()} {core.read(power.STATE)!r} {self.said} {self.asked}")
            time.sleep(0.02)
        return True

    def program(self, what, **when):
        out = power.power(QUIET, {"what": what, "when": when})
        self.assertTrue(out["on"])
        return out

    def test_programmed_and_cancelled(self):
        out = self.program("lock", **{"in": 1440})
        self.assertEqual((out["what"], out["when"], out["last"]), ("lock", {"in": 1440}, False))
        self.assertTrue(1430 <= out["left"] <= 1440)
        first = core.load(power.STATE, {})["token"]
        out = self.program("lock", at="12:00")                  # another one, instead of it
        self.assertTrue(0 < out["left"] <= 90000)
        self.assertTrue(self.until(lambda: not power._alive(first)))
        second = core.load(power.STATE, {})["token"]
        self.assertTrue(power._alive(second))
        self.assertEqual(power.power_cancel(QUIET, {}), {"cancelled": True})
        self.assertEqual(power.state(), {"on": False})
        self.assertTrue(self.until(lambda: not power._alive(second)))
        self.assertEqual(self.asked, [])

    def test_if_it_cannot_stay_it_is_not_said(self):
        with patch(power, "CODE", "print('no')"):
            refused(self, "pw.notalive", power.power, QUIET, {"what": "lock", "when": {"in": 5}})
        self.assertEqual(power.state(), {"on": False})

    @unittest.skipUnless(DAEMON, "needs dbus-daemon")
    def test_it_is_done_with_a_notice_before(self):
        self.assertEqual(power.can(), {"what": ["off", "sleep", "lock"], "when": ["at", "in", "closes", "net_quiet", "idle"]})
        self.program("off", **{"in": 2})
        self.assertTrue(self.until(lambda: self.said))
        self.assertEqual(self.asked, [])
        self.assertTrue(self.until(lambda: power.state().get("last") or self.asked))
        self.assertTrue(self.until(lambda: self.asked))
        self.assertEqual(self.said[0][0], "Kernice")
        self.assertEqual(self.said[0][5][0], "cancel")
        self.assertTrue(self.until(lambda: self.closed))
        time.sleep(0.2)
        self.assertEqual((self.asked, power.state()), ([("PowerOff", False)], {"on": False}))

    @unittest.skipUnless(DAEMON, "needs dbus-daemon")
    def test_the_button_of_the_notice(self):
        self.program("off", **{"in": 1})
        self.assertTrue(self.until(lambda: self.said))
        self.todo += [(77, "cancel"), (1, "cancel")]
        self.assertTrue(self.until(lambda: not power.STATE.exists()))
        time.sleep(1.2)
        self.assertEqual(self.asked, [])

    @unittest.skipUnless(DAEMON, "needs dbus-daemon")
    def test_a_notice_needs_no_program(self):
        """Not every PC has «notify-send». And without anybody to show it, nothing breaks nor waits."""
        import auto
        with patch(auto, "text", lambda key, lang, **a: "Tom & <b>Jerry</b>"), patch(auto, "run", lambda *a, **k: self.fail(a)):
            auto.notify("x", "en")
            self.assertEqual((self.said[0][0], self.said[0][3:7]), ("Kernice", ("Kernice", "Tom & <b>Jerry</b>", [], {})))
            with unittest.mock.patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/nowhere/at/all"):
                self.assertIsNone(auto.notify("x", "en"))

    @unittest.skipUnless(DAEMON, "needs dbus-daemon")
    def test_somebody_comes_back(self):
        self.idle[0] = 1500
        self.program("sleep", idle=2)
        self.assertTrue(self.until(lambda: self.said))
        self.idle[0] = 0
        self.assertTrue(self.until(lambda: self.closed))
        time.sleep(1.2)
        self.assertEqual((self.asked, power.state()["on"], power.state()["last"]), ([], True, False))
        self.idle[0] = 5000
        self.assertTrue(self.until(lambda: self.asked))
        self.assertEqual(self.asked, [("Suspend", False)])

    @unittest.skipUnless(DAEMON, "needs dbus-daemon")
    def test_a_program_in_the_middle_of_something(self):
        self.blocks.append(("shutdown:sleep", "Packages", "Installing", "block", 0, 1))
        self.program("off", **{"in": 1})
        self.assertTrue(self.until(lambda: power.state().get("failed")))
        self.assertEqual((power.state()["failed"]["key"], power.state()["failed"]["a"], self.asked), ("pw.held", {"name": "Packages"}, []))
        self.assertFalse(self.program("off", **{"in": 60}).get("failed"))
        self.assertEqual(power.power_cancel(QUIET, {}), {"cancelled": True})

    @unittest.skipUnless(DAEMON, "needs dbus-daemon")
    def test_if_who_waits_dies_nothing_is_said_to_be_programmed(self):
        self.program("off", **{"in": 600})
        token = core.load(power.STATE, {})["token"]
        for p in Path("/proc").iterdir():
            if p.name.isdigit() and token.encode() in core.read(p / "cmdline").encode().split(b"\0"):
                os.kill(int(p.name), 9)
        self.assertTrue(self.until(lambda: power.state() == {"on": False}))


if __name__ == "__main__":
    unittest.main()
