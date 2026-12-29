# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""What goes wrong with the days: a clock that is lost, a rule written in the future, a value left at every start. Nothing of the PC is touched."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import auto  # noqa: E402
import clock  # noqa: E402
import core  # noqa: E402
import disks  # noqa: E402
import missing  # noqa: E402
import remove  # noqa: E402
import tweaks  # noqa: E402

DAY = 86400
NOW = core.BORN + 100 * DAY


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Hour(unittest.TestCase):
    """The battery of the board runs out: Kernice puts the hour back, and never takes it from who changed it."""

    def setUp(self):
        self.put, self.off, self.now, self.boot, self.up = [], None, NOW, "one", 60
        clock.FILE.parent.mkdir(parents=True, exist_ok=True)
        clock.FILE.unlink(missing_ok=True)
        for what, name, does in ((clock, "put", self.put.append), (clock, "ask", lambda: self.off), (clock, "uptime", lambda: self.up), (disks, "boot_id", lambda: self.boot),
                                 (time, "time", lambda: self.now)):
            p = mock.patch.object(what, name, does)
            p.start()
            self.addCleanup(p.stop)

    def note(self, **data):
        core.save(clock.FILE, {"last": NOW, "boot": "one", "sure": True, **data})

    def test_goes_back_after_a_start(self):
        self.note(gaps=[8 * 3600])
        self.boot, self.now = "two", 1262304000          # 2010: what a board says when it forgets
        self.assertTrue(clock.fix(None, {"auto": True})["lost"])
        self.assertEqual(self.put, [NOW + 8 * 3600 + 60])
        self.assertEqual(core.load(clock.FILE, {})["backs"], [NOW + 8 * 3600 + 60])

    def test_with_internet(self):
        self.note()
        self.boot, self.now, self.off = "two", 1262304000, NOW + 5000 - 1262304000
        self.assertEqual(clock.fix(None, {"auto": True})["how"], "net")
        self.assertEqual(self.put, [NOW + 5000])
        self.assertNotIn("gaps", core.load(clock.FILE, {}))      # how long it was off is not learnt from a clock that was lost

    def test_its_owner_changed_it(self):
        self.note()
        self.now = NOW - 5 * 3600          # another hour with the PC on: it was a person, or the system
        clock.tick()
        self.assertEqual((self.put, core.load(clock.FILE, {})["last"]), ([], self.now))
        self.boot, self.now = "two", self.now + 3600
        self.assertFalse(clock.fix(None, {"auto": True})["lost"])
        self.assertEqual(self.put, [])

    def test_without_anything_to_go_by(self):
        self.now = 1262304000
        with self.assertRaises(core.Refused):
            clock.fix(None, {"auto": True})
        self.assertEqual(self.put, [])

    def test_asking_takes_its_time(self):
        """Twenty seconds until somebody answers: they are not twenty seconds less."""
        self.note()

        def slow():
            self.now += 20
            return 3600
        with mock.patch.object(clock, "ask", slow):
            clock.fix(None, {})
        self.assertEqual(self.put, [NOW + 20 + 3600])

    def test_two_systems_in_the_same_pc(self):
        """Linux leaves in the board the hour of Greenwich and Windows reads it as its own: it goes back every day, and the battery is fine."""
        for zone, by in ((3600, 3600), (7200, 7200), (7200, 3600), (-18000, -18000), (19800, 19800)):
            clock.FILE.unlink(missing_ok=True)
            with mock.patch.object(time, "localtime", lambda _t, zone=zone: types.SimpleNamespace(tm_gmtoff=zone)):
                for n in range(3):
                    self.note(**{**core.load(clock.FILE, {}), "last": NOW + n * 60, "boot": "one"})
                    self.boot, self.now, self.off = "two", NOW + n * 60 + 30 - abs(by), abs(by)
                    clock.fix(None, {"auto": True})
            self.assertEqual((core.load(clock.FILE, {}).get("backs", []), self.put[-1]), ([], self.now + abs(by)))

    def test_a_battery_that_is_really_spent(self):
        for n in range(2):
            self.note(**{**core.load(clock.FILE, {}), "last": NOW + n * DAY, "boot": "one"})
            self.boot, self.now, self.off = "two", 1262304000, NOW + n * DAY + 3600 - 1262304000
            clock.fix(None, {"auto": True})
        self.assertEqual(len(core.load(clock.FILE, {})["backs"]), 2)

    def test_without_internet_a_few_hours_say_nothing(self):
        self.note(gaps=[60])
        self.boot, self.now = "two", NOW - 2 * 3600
        self.assertTrue(clock.fix(None, {"auto": True})["lost"])
        self.assertNotIn("backs", core.load(clock.FILE, {}))


class Future(unittest.TestCase):
    """Something written with the clock wrong must not make the rules wait for years."""

    def tick(self, rules, now, mem=None, free=90):
        did, at = [], TMP / "user"
        shutil.rmtree(at, ignore_errors=True)
        at.mkdir(parents=True)
        core.save(at / "auto-state.json", mem or {})
        with mock.patch.object(auto, "_do", lambda r, *_: did.append(r["id"]) or 0), mock.patch.object(auto, "_chores"), mock.patch.object(auto, "_tidy"), mock.patch.object(auto, "root_busy", lambda: False), \
                mock.patch.object(auto.memory, "usage", lambda: {"total": 100, "available": free, "used": 100 - free, "percent": 100 - free}), mock.patch.object(time, "time", lambda: now):
            auto._tick({"on": True, "rules": rules}, "root", at)
        return did, at

    def test_a_date_from_the_future(self):
        rule = {"id": "a", "when": "day", "value": 12, "do": "clean", "on": True}
        far = {"rules": {"a": {"last": NOW + 900 * DAY}}, "hour": NOW + 900 * DAY, "tidy": NOW + 900 * DAY}
        self.assertEqual(self.tick([rule], NOW, far)[0], ["a"])

    def test_nothing_by_date_without_a_date(self):
        rule = {"id": "a", "when": "day", "value": 12, "do": "clean", "on": True}
        self.assertEqual(self.tick([rule], 1262304000, {"rules": {"a": {"last": 1262304000 - 9 * DAY}}})[0], [])

    @unittest.skipUnless(core.LINUX, "the shell part is of Linux")
    def test_a_rule_that_waits_does_not_wake_python(self):
        rules = [{"id": "a", "when": "ram", "value": 15, "do": "squeeze", "on": True}, {"id": "b", "when": "ram", "value": 5, "do": "squeeze", "on": True}]
        did, at = self.tick(rules, NOW, {"rules": {"a": {"last": NOW - 60, "wait": 4 * 3600}}}, free=10)
        self.assertEqual((did, (at / "low").read_text()), ([], "5\n"))
        self.assertLessEqual(int((at / "next").read_text()), NOW + 3600)

    @unittest.skipUnless(core.LINUX, "the shell part is of Linux")
    def test_the_shell_does_not_sleep_for_years(self):
        at = TMP / "shell"
        at.mkdir()
        (at / "look.sh").write_text(auto.LOOK + "echo started\n")
        (at / "boot").write_text(Path("/proc/sys/kernel/random/boot_id").read_text())
        (at / "low").write_text("0\n")
        for wait, expect in ((999, ""), (900 * DAY, "started")):
            (at / "next").write_text(f"{int(time.time()) + wait}\n")
            self.assertEqual(subprocess.run(["sh", str(at / "look.sh"), str(at), "root"], capture_output=True, text=True, check=False).stdout.strip(), expect)

    @unittest.skipIf(core.WIN, "cron")
    def test_cron_with_a_strange_folder(self):
        at = TMP / "it's 100% mine"
        at.mkdir()
        (TMP / "look.sh").write_text('echo "$1|$2"\n')
        line = auto._cron("ana", TMP / "look.sh", str(at), "user")
        order = line.split(" ", 6)[6].strip()
        self.assertNotRegex(order, r"(?<!\\)%")
        self.assertEqual(subprocess.run(["sh", "-c", order.replace("\\%", "%")], capture_output=True, text=True, check=False).stdout, f"{at}|user\n")       # what cron does before giving it to the shell


class Starting(unittest.TestCase):
    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_values_that_need_zram(self):
        """What is only good with the compressed memory is not set if it did not turn on: the disk would work without end."""
        seen = {}
        for on in (True, False):
            at = TMP / f"boot{on}"
            at.mkdir()
            (at / "swaps").write_text("Filename\n" + "/dev/zram0 partition\n" * on)
            for f in ("a", "b"):
                (at / f).write_text("60\n")
            text = tweaks.SCRIPT.replace("/proc/swaps", str(at / "swaps")) + f"v '{at}/a' '180'\nw '{at}/b' '7'\nexit 0\n"
            self.assertEqual(subprocess.run(["sh", "-c", text], check=False).returncode, 0)
            seen[on] = ((at / "a").read_text().strip(), (at / "b").read_text().strip())
        self.assertEqual(seen, {True: ("180", "7"), False: ("60", "7")})

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_what_is_written_for_each_start(self):
        with mock.patch.object(tweaks, "UNIT", TMP / "none.service"), mock.patch.object(tweaks, "CRON", TMP / "cron/none"), mock.patch.object(tweaks, "run"), mock.patch.object(tweaks, "tool", lambda _n: ""), \
                mock.patch.object(tweaks.os.path, "isdir", lambda p, real=os.path.isdir: real(p) and str(p) != "/run/systemd/system"):
            with self.assertRaises(core.Refused):       # nothing would apply it at the next start
                tweaks._boot(lambda d: d.update(zram=1000))
            self.assertFalse((core.STATE / "boot.json").exists())
            tweaks.CRON.parent.mkdir()
            tweaks._boot(lambda d: d.update(zram=1000, sys={"/proc/sys/vm/swappiness": "180", "/proc/sys/vm/vfs_cache_pressure": "50"}))
            rows = (core.STATE / "boot.sh").read_text().splitlines()[-4:]
            self.assertEqual(rows, ["z 1000", "v '/proc/sys/vm/swappiness' '180'", "w '/proc/sys/vm/vfs_cache_pressure' '50'", "exit 0"])
            tweaks._boot(lambda d: d.clear())
        self.assertFalse((core.STATE / "boot.sh").exists())

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_a_disk_that_is_not_there(self):
        text = "# UUID=dead /old ext4 defaults 0 2\n\x0c\nUUID=dead-beef /mnt/usb\x0bdisk ext4 defaults 0 2\nUUID=dead-beef /data ext4 defaults,nofail 0 2\n/dev/none1 /home ext4 defaults 0 2\ntmpfs /tmp tmpfs defaults 0 0\n"
        with mock.patch.object(missing.os.path, "isdir", lambda _p: True):
            self.assertEqual([(n, text.split("\n")[n].split()[0]) for n, _ in missing._fstab(text)], [(2, "UUID=dead-beef"), (4, "/dev/none1")])

    def test_a_mac_goes_back_to_each_of_its_values(self):
        says = "Battery Power:\n lowpowermode         1\n sleep                1 (sleep prevented by powerd)\nAC Power:\n lowpowermode         0\n displaysleep         10\n"
        did = []

        def run(cmd, *_a, **_k):
            did.append(cmd)
            return 0, says if cmd[1] == "-g" else ""
        with mock.patch.object(tweaks, "run", run), mock.patch.object(core, "run", run):
            self.assertTrue(tweaks.pmset("nap", "mode", [("powermode", "2"), ("lowpowermode", "0")]))
            self.assertEqual(did[1:], [["pmset", "-b", "lowpowermode", "0"]])          # plugged in it was already so
            del did[:]
            core.journal().undo("mode")
        self.assertEqual(did, [["pmset", "-b", "lowpowermode", "1"]])

    def test_a_task_that_does_not_let(self):
        with mock.patch.object(tweaks, "run", lambda *_a, **_k: (0, "<Settings><Enabled>true</Enabled></Settings>")):
            for good, left in ((False, 0), (True, 1)):
                with mock.patch.object(tweaks, "ok", lambda *_a, _g=good, **_k: _g):
                    tweaks.task_off("telemetry", r"\Some\Task", "boost")
                self.assertEqual(sum(r["key"] == "telemetry" for r in core.journal().rows()), left)


class Names(unittest.TestCase):
    """What belongs to a program and what only looks like it."""

    def test_alike(self):
        for a, b, expect in (("Discord", "discord", True), ("Google Chrome", "chrome", True), ("Mi", "Minecraft", False), ("Electron", "Slack", False), ("GIMP 3", "gimp", True)):
            self.assertEqual(remove.alike(a, b), expect, (a, b))

    def test_what_an_installer_brought(self):
        s = os.sep
        old = {f"{s}opt", f"{s}cache", f"many:{s}cache", f"{s}lib", f"{s}lib{s}1"}
        now = {f"{s}opt", f"{s}cache", f"{s}cache{s}a", f"{s}cache{s}b", f"{s}new", f"{s}new{s}x", f"{s}lib", f"{s}lib{s}1", f"{s}lib{s}2"}
        self.assertEqual(remove.arrived(old, now), [f"{s}lib{s}2", f"{s}new"])          # the crowded folder had them already, or not: nothing is said
        crowded = (now - {f"{s}lib{s}1", f"{s}lib{s}2"}) | {f"many:{s}lib"}
        self.assertEqual(remove.arrived(old, crowded), [f"{s}new"])

    def test_personal_things(self):
        for name in ("mail.ost", "cards.anki2", "disk.vdi", "game.sav", "keys.kdbx", "accounts.gnucash"):
            self.assertTrue(remove.precious(_file(name)), name)
        self.assertFalse(remove.precious(_file("cache.tmp")))

    @unittest.skipIf(core.WIN, "mounts")
    def test_a_disk_is_not_a_leftover(self):
        at = Path(_file("x.txt"))
        with mock.patch.object(remove, "bases", lambda _side: [(str(at.parent), 1)]):
            self.assertTrue(remove.may_take(str(at), "user"))
            with mock.patch.object(remove.os.path, "ismount", lambda p: str(p) == str(at)):
                self.assertFalse(remove.may_take(str(at), "user"))


def _file(name):
    p = TMP / "own" / re.sub(r"\W", "_", name) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x")
    return str(p.parent)


if __name__ == "__main__":
    unittest.main()
