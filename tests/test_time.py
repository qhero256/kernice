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
                                 (time, "time", lambda: self.now), (time, "monotonic", lambda: 0)):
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
        self.assertEqual(core.load(clock.FILE, {})["gaps"], [5000 - 60])
        self.assertEqual(core.load(clock.FILE, {})["dark"], [5000 - 60])      # the last hour was good and this one too: that is how long it was off

    def test_how_long_it_was_off(self):
        """What counts is what the PC was off the other times that the board forgot the hour. A restart says nothing."""
        for note, off in (({"gaps": [20, 25, 30, 9 * 3600]}, 9 * 3600), ({"gaps": [20, 3600, 3600], "dark": [10 * 3600]}, 10 * 3600), ({"gaps": [20]}, 0)):
            self.assertEqual(clock.guess({"last": NOW, **note}, 60, core.BORN), NOW + off + 60)

    def test_the_system_hides_that_the_board_forgot_it(self):
        """Debian and Ubuntu start with the last hour they saw: it looks good, and it is all the night behind."""
        self.note(gaps=[8 * 3600])
        self.boot, self.now, self.up = "two", NOW + 90, 60
        with mock.patch.object(clock, "board", lambda up, _note: 978307200 + up):
            self.assertEqual(clock.fix(None, {"auto": True})["how"], "sum")
            self.assertEqual(self.put, [NOW + 8 * 3600 + 60])
            note = core.load(clock.FILE, {})
            self.assertEqual((note["backs"], note["sure"]), ([NOW + 8 * 3600 + 60], False))
            self.now = self.put[-1] + 3600
            clock.tick()
            self.assertEqual((len(self.put), core.load(clock.FILE, {})["sure"]), (1, False))      # it goes on waiting for somebody who knows
            self.off = 500
            clock.tick()
            self.assertEqual((self.put[-1], core.load(clock.FILE, {})["sure"]), (self.now + 500, True))

    def test_the_board_with_the_hour_of_the_place(self):
        """What the system says is good, though the board says another hour: nothing is touched."""
        for hours, off in ((5, None), (5, 0), (14, None)):
            clock.FILE.unlink(missing_ok=True)
            self.note(gaps=[8 * 3600], boot="one")
            self.boot, self.now, self.up = "two", NOW + 90, 60
            with mock.patch.object(clock, "board", lambda up, _note, hours=hours: NOW - hours * 3600 + up):
                self.off = off
                self.assertFalse(clock.fix(None, {"auto": True})["lost"])
            self.assertEqual((self.put, core.load(clock.FILE, {}).get("backs")), ([], None))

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
        with mock.patch.object(clock, "ask", slow), mock.patch.object(time, "monotonic", lambda: self.now):
            clock.fix(None, {})
        self.assertEqual(self.put, [NOW + 20 + 3600])

    def test_looking_at_the_board_takes_its_time(self):
        """Four seconds until Windows says what the board said: the hour was left four seconds behind (seen in the cloud)."""
        self.note(boot="none")
        self.off = 3600

        def slow(_up, _note):
            self.now += 4
        with mock.patch.object(clock, "board", slow), mock.patch.object(time, "monotonic", lambda: self.now):
            clock.fix(None, {})
        self.assertEqual(self.put, [NOW + 4 + 3600])

    def test_the_system_puts_it_right_meanwhile(self):
        """What was asked before is of the hour before: added to the good one, it would be ten hours ahead."""
        self.note()
        self.boot, self.now, count = "two", NOW - 36000 + 60, [0]

        def ask():
            count[0] += 1
            off = NOW + 60 + count[0] - self.now
            self.now = NOW + 60 + count[0]
            return off
        with mock.patch.object(clock, "ask", ask), mock.patch.object(time, "monotonic", lambda: count[0]):
            clock.fix(None, {"auto": True})
        self.assertEqual((self.put, count), ([], [2]))

    def test_the_last_look_was_half_an_hour_before(self):
        self.note(gaps=[8 * 3600])
        self.boot, self.now, self.up = "two", NOW + 1900 + 60, 60       # it is written down every half an hour, and then the PC was turned off
        with mock.patch.object(clock, "board", lambda up, _note: 978307200 + up):
            clock.fix(None, {"auto": True})
        self.assertEqual(self.put, [NOW + 8 * 3600 + 60])

    def windows(self, *events, slept=5000.0, woke=5002.0):
        """What Windows says of itself: the newest first, as (which, number, seconds from NOW, type or reason)."""
        text = "\n".join(f"<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System><Provider Name='x' Guid='{{0}}'/><EventID>{what}</EventID><Version>1</Version><EventRecordID>{n}</EventRecordID>"
                         f"<TimeCreated SystemTime='{time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(NOW + at))}.9105184Z'/></System><EventData>"
                         + (f"<Data Name='BootType'>{kind}</Data>" if what == 27 else f"<Data Name='NewTime'>2027-01-01T01:52:00.5Z</Data><Data Name='Reason'>{kind}</Data>") + "</EventData></Event>" for what, n, at, kind in events)
        self.asked = []
        for what, name, does in ((clock, "WIN", True), (clock, "LINUX", False), (clock, "run", lambda c, *_a: self.asked.append(c[0]) or (0, text)), (clock, "board", lambda _up, _note: None)):
            p = mock.patch.object(what, name, does)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(sys.modules, win=types.SimpleNamespace(asleep=lambda: (slept, woke)))
        p.start()
        self.addCleanup(p.stop)

    def test_the_fast_startup_with_the_battery_spent(self):
        """Windows is not turned off: it goes on where it was, and the board has no hour to give it. It was nine hours behind (seen in the cloud)."""
        for kind in (1, 2):
            self.put.clear()
            self.note(gaps=[9 * 3600], last=NOW - 1500)
            self.windows((1, 893, 5, 1), (27, 890, 0, kind), (1, 820, -4000, 1), (27, 700, -5000, 0), (1, 699, -5000, 2))
            self.now, self.up = NOW + 60, 5062
            self.assertEqual(clock.tick()["how"], "sum")
            self.assertEqual(self.put, [NOW - 1500 + 9 * 3600 + 60])
            note = core.load(clock.FILE, {})
            self.assertEqual((note["boot"], note["sure"], len(note["backs"])), ("one.890", False, 1))
            self.now, self.up = self.put[-1] + 120, 5182
            clock.tick()
            self.assertEqual((len(self.put), len(self.asked)), (1, 2))       # once it is known, nobody asks Windows again

    def test_the_board_is_right_and_what_was_worked_out_was_not(self):
        """Without internet it said an hour more than it was. Its owner puts it right in the board, and it added another night (seen in the cloud, in Windows 11 and 10)."""
        real = NOW + 9 * 3600
        for back in (3600, 30 * 3600):       # an hour too much, and several nights that were shorter than usual
            for own, times in ((True, 1), (False, 2)):       # what has no clock of its own cannot be right after being off: there the night is missing
                self.put.clear()
                self.note(gaps=[9 * 3600 + back])
                self.boot, self.now, self.up = "two", 978307200, 60
                clock.tick()
                self.assertEqual(self.put, [real + back + 60])
                self.boot, self.now = "three", real + 600
                with mock.patch.object(clock, "has_own", lambda own=own: own), mock.patch.object(clock, "board", lambda up, _note: None):
                    clock.tick()
                note = core.load(clock.FILE, {})
                self.assertEqual((len(self.put), note["sure"], note["from"]), (times, False, NOW))
        self.boot, self.now = "four", 978307200          # and when the board forgets it again, that is still seen
        clock.tick()
        self.assertEqual(len(self.put), 3)
        self.off = 100
        self.now = self.put[-1]
        clock.tick()
        self.assertNotIn("from", core.load(clock.FILE, {}))

    def test_the_fast_startup_with_the_battery_fine(self):
        self.note(gaps=[60])
        self.windows((27, 617, 9 * 3600, 1), (1, 613, 9 * 3600, 2), (27, 570, -500, 0), slept=5000.0, woke=5000.0 + 9 * 3600)
        self.now, self.up, self.off = NOW + 9 * 3600 + 60, 5060 + 9 * 3600, 0
        clock.tick()
        note = core.load(clock.FILE, {})
        self.assertEqual((self.put, note.get("backs"), note["gaps"][-1]), ([], None, 9 * 3600))       # and it learns how long it is off
        self.off = None
        self.note(gaps=[9 * 3600])
        clock.tick()
        self.assertEqual(self.put, [])

    def test_a_pc_that_only_slept(self):
        """It was asleep with the light on: it is no start, and what Windows writes is looked at until it is sure."""
        self.note()
        self.windows((27, 700, -5000, 0), (1, 699, -5000, 2))
        for up, looks in ((5060, 1), (5180, 2), (5400, 3), (5520, 3)):
            self.up, self.now = up, NOW + up - 5000
            self.assertIsNone(clock.tick())
            self.assertEqual(len(self.asked), looks)
        self.assertEqual((self.put, core.load(clock.FILE, {})["boot"]), ([], "one"))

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

    def test_windows_comes_back_from_the_disk(self):
        """With the «fast startup» it is the same start for Windows, but the board may have forgotten the hour: it is looked at at once, not an hour later."""
        looked, mem, pc = [], {"hour": NOW}, {"up": 5000, "woke": 0}
        fake = mock.MagicMock(asleep=lambda: (0, pc["woke"]))
        with mock.patch.dict(sys.modules, win=fake), mock.patch.object(auto, "WIN", True), mock.patch("disks.boot_id", lambda: "7"), mock.patch.object(clock, "uptime", lambda: pc["up"]), \
                mock.patch.object(clock, "tick", lambda: looked.append(pc["up"])), mock.patch.object(auto.memory, "usage", lambda: {"used": 1}), mock.patch.object(core, "leftovers", lambda _f: None):
            for up, woke in (5000, 0), (5120, 0), (41000, 40990), (41120, 40990), (41400, 40990), (41520, 40990), (50000, 49000), (50120, 49000):
                pc.update(up=up, woke=woke)
                auto._chores("root", mem, {}, NOW)
        self.assertEqual(looked, [5000, 41000, 41120, 50000])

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
    def test_as_much_as_the_pc_has_today(self):
        """The compressed memory goes by the memory of each start: kept from a bigger PC, it took 70 MB from one of 256 (measured)."""
        seen = {}
        for kb, disk in ((215000, 0), (1048576, 0), (1048577, 0), (4000000, 0), (6000000, 0), (16000000, 0), (215000, 107499), (215000, 107500), (114687, 1048572), (114688, 1048572), (89000, 0), (2000000, 1048572), (16000000, 16000000)):      # disk: what is kept on it
            at = TMP / f"z{kb}-{disk}"
            (at / "sys/block/zram0").mkdir(parents=True)
            (at / "swaps").write_text("Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n" + (f"/dev/vda2    partition\t{disk // 2}\t\t0\t\t-2\n/swap\\040file    file\t{disk - disk // 2}\t\t0\t\t-3\n" if disk else ""))
            (at / "meminfo").write_text(f"MemTotal:       {kb} kB\nMemFree:          90 kB\n")
            (at / "sys/block/zram0/disksize").write_text("0\n")
            text = "modprobe() { :; }\nmkswap() { :; }\nswapon() { :; }\n" + tweaks.SCRIPT.replace("/proc/", f"{at}/").replace("/sys/", f"{at}/sys/").replace("/run/", f"{at}/") + "z\n"
            subprocess.run(["sh", "-c", text], check=False)
            seen[kb, disk] = (at / "sys/block/zram0/disksize").read_text().strip()
        self.assertEqual(seen, {(215000, 0): "430000K", (1048576, 0): "2097152K", (1048577, 0): "1572865K", (4000000, 0): "6000000K", (6000000, 0): "6000000K", (16000000, 0): "8388608K",
                                (215000, 107499): "430000K", (215000, 107500): "215000K", (114687, 1048572): "0", (114688, 1048572): "114688K", (89000, 0): "178000K", (2000000, 1048572): "2000000K", (16000000, 16000000): "8388608K"})

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_none_with_a_fast_disk_and_little_memory(self):
        """It took the RAM of the big programs: with 384 MB and an SSD, Firefox opened later with Kernice than without it (measured). What runs at each start and the app say the same."""
        ssd, hdd = 'TYPE="part" ROTA="0" TRAN="" NAME="sda3"\nTYPE="disk" ROTA="0" TRAN="sata" NAME="sda"', 'TYPE="part" ROTA="1" TRAN="" NAME="sdb1"\nTYPE="disk" ROTA="1" TRAN="sata" NAME="sdb"'
        nvme, usb, card = ('TYPE="crypt" ROTA="0" TRAN="" NAME="c"\nTYPE="disk" ROTA="0" TRAN="nvme" NAME="nvme0n1"', 'TYPE="disk" ROTA="0" TRAN="usb" NAME="sdc"', 'TYPE="disk" ROTA="0" TRAN="mmc" NAME="mmcblk0"')
        one, two = "/dev/fast partition 1048572 0 -2\n", "/my\\040swap file 1048572 0 -3\n"
        cases = [(380000, one, ssd, "", False), (380000, one, nvme, "", False), (380000, one, hdd, "", True), (380000, one, usb, "", True), (380000, one, card, "", True), (380000, one, "", "", True),      # who knows: as with a slow one
                 (380000, two, "", ssd, False), (380000, two, "", hdd, True), (380000, one + two, ssd, hdd, True), (380000, one + two, ssd, nvme, False), (4000000, one + one, ssd, "", True), (380000, "", ssd, ssd, True)]
        for i, (kb, swaps, disk, file, want) in enumerate(cases):
            at = TMP / f"fast{i}"
            (at / "sys/block/zram0").mkdir(parents=True)
            (at / "swaps").write_text("Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n" + swaps)
            (at / "meminfo").write_text(f"MemTotal:       {kb} kB\nMemFree:          90 kB\n")
            (at / "sys/block/zram0/disksize").write_text("0\n")
            fake = f"modprobe() {{ :; }}\nmkswap() {{ :; }}\nswapon() {{ :; }}\nfindmnt() {{ [ \"$4\" = '/my swap' ] && echo /dev/file; }}\nlsblk() {{ case \"$3\" in /dev/fast) echo '{disk}' ;; /dev/file) echo '{file}' ;; esac; }}\n"
            script = fake + tweaks.SCRIPT.replace("/proc/", f"{at}/").replace("/sys/", f"{at}/sys/").replace("/run/", f"{at}/")
            subprocess.run(["sh", "-c", script + "z\n"], check=False)
            self.assertEqual((at / "sys/block/zram0/disksize").read_text().strip() != "0", want, cases[i])
            with mock.patch.object(tweaks, "read", lambda f, at=at: (at / f.rsplit("/", 1)[1]).read_text() if f in ("/proc/swaps", "/proc/meminfo") else ""), mock.patch.object(tweaks, "SCRIPT", script), \
                    mock.patch.object(tweaks.os.path, "isdir", lambda _f: True):
                self.assertEqual(tweaks.can_zram(), want, cases[i])

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_with_almost_no_memory_and_a_reserve_there_is_none(self):
        """2 programs fitted, instead of the 32 of a PC without Kernice (measured with 128 MB)."""
        head, disk = "Filename Type Size Used Priority\n", "/swapfile file 1048572 0 -2\n"
        for kb, swaps, want in ((89000, head + disk, False), (89000, head, True), (118000, head + disk, True), (4000000, head + disk, True)):
            says = {"/proc/meminfo": f"MemTotal:  {kb} kB\n", "/proc/swaps": swaps}
            with mock.patch.object(tweaks, "read", lambda f, says=says: says.get(f, "")), mock.patch.object(tweaks, "has_zram", lambda: False), mock.patch.object(tweaks, "ok", lambda *_a: True), \
                    mock.patch.object(tweaks, "quick", lambda: False):
                self.assertEqual(tweaks.can_zram(), want, (kb, swaps))

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_the_disk_goes_on_reading_ahead(self):
        """Without it, a slow disk took ten seconds where before it took three (measured). Now, and at each start: there may be another disk by then."""
        head, both = "Filename Type Size Used Priority\n", "/dev/zram0 partition 900000 0 100\n/dev/sda3 partition 500000 0 -2\n"
        for swaps, want in ((head + both, False), (head + both.replace(" 500000", " 499999"), True), (head + both.split("\n")[0] + "\n", True), (head + both.split("\n")[1] + "\n", False)):
            at = TMP / f"ahead{abs(hash(swaps))}"
            at.mkdir()
            (at / "swaps").write_text(swaps)
            (at / "meminfo").write_text("MemTotal:       1000000 kB\nMemFree:          90 kB\n")
            (at / "x").write_text("3\n")
            self.assertEqual(subprocess.run(["sh", "-c", tweaks.SCRIPT.replace("/proc/", f"{at}/") + f"a '{at}/x' '0'\nexit 0\n"], check=False).returncode, 0)
            self.assertEqual((at / "x").read_text(), "0\n" if want else "3\n", swaps)
            put = []
            with mock.patch.object(tweaks, "read", lambda f, at=at: (at / f.rsplit("/", 1)[1]).read_text() if f in ("/proc/swaps", "/proc/meminfo") else ""), mock.patch.object(tweaks, "has_zram", lambda: True), \
                    mock.patch.object(tweaks, "at_boot", lambda _k, path, _v, put=put: put.append(path) or True):
                tweaks.vm()
            self.assertEqual(tweaks.AHEAD in put, "sda3" not in swaps or "499999" in swaps)
            self.assertIn("/proc/sys/vm/watermark_boost_factor", put)

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_large_pages_that_are_off_stay_off(self):
        """Linux turns them off with less than 512 MB. A value kept from when there was more woke them up."""
        at = TMP / "large"
        for was, want in (("[always] madvise never", "madvise"), ("always [madvise] never", None), ("always madvise [never]", None)):
            at.write_text(was + "\n")
            subprocess.run(["sh", "-c", tweaks.SCRIPT + f"t '{at}' 'madvise'\nexit 0\n"], check=True)
            self.assertEqual(at.read_text().strip(), want or was)

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_what_is_written_for_each_start(self):
        with mock.patch.object(tweaks, "UNIT", TMP / "none.service"), mock.patch.object(tweaks, "CRON", TMP / "cron/none"), mock.patch.object(tweaks, "run"), mock.patch.object(tweaks, "tool", lambda _n: ""), \
                mock.patch.object(tweaks.os.path, "isdir", lambda p, real=os.path.isdir: real(p) and str(p) != "/run/systemd/system"):
            with self.assertRaises(core.Refused):       # nothing would apply it at the next start
                tweaks._boot(lambda d: d.update(zram=1000))
            self.assertFalse((core.STATE / "boot.json").exists())
            tweaks.CRON.parent.mkdir()
            tweaks._boot(lambda d: d.update(zram=1000, sys={"/proc/sys/vm/swappiness": "180", "/proc/sys/vm/vfs_cache_pressure": "50", tweaks.AHEAD: "0", tweaks.LARGE: "madvise"}))
            rows = (core.STATE / "boot.sh").read_text().splitlines()[-6:]
            self.assertEqual(rows, ["z", "a '/proc/sys/vm/page-cluster' '0'", "v '/proc/sys/vm/swappiness' '180'", "w '/proc/sys/vm/vfs_cache_pressure' '50'",
                                    "t '/sys/kernel/mm/transparent_hugepage/enabled' 'madvise'", "exit 0"])
            (core.STATE / "boot.sh").write_text("that of the version before\n")
            tweaks.renewed()
            self.assertEqual((core.STATE / "boot.sh").read_text().splitlines()[-6:], rows)
            tweaks._boot(lambda d: d.clear())
            tweaks.renewed()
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
        with mock.patch.object(tweaks, "run", run), mock.patch.object(core, "run", run), mock.patch.object(core, "settled"):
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
