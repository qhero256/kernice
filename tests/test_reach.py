# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Taking out, moving and going back, with everything that can go wrong on the way. All in a temporary folder."""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import core  # noqa: E402
import reach  # noqa: E402
import remove  # noqa: E402
import stuck  # noqa: E402

QUIET = core.Ctx(lambda e: None)
DAY = 86400
ROOT = hasattr(os, "geteuid") and os.geteuid() == 0


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def link(at, to):
    if core.WIN:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, stdout=subprocess.DEVNULL)
    else:
        os.symlink(to, at)


def put(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())     # Windows does not change its line endings
    return path


def later(days):
    return mock.patch("time.time", lambda now=time.time() + days * DAY: now)


def fresh(self):
    self.d = Path(tempfile.mkdtemp(dir=TMP))
    self.j = core.journal()
    shutil.rmtree(self.j.path.parent, ignore_errors=True)
    self.j.path.parent.mkdir(parents=True)


class Moving(unittest.TestCase):
    setUp = fresh

    def test_what_is_there_is_never_written_over(self):
        put(self.d / "a", "mine"), put(self.d / "b", "other")
        with self.assertRaises(FileExistsError):
            reach.move(self.d / "a", self.d / "b")
        self.assertEqual([(self.d / n).read_text() for n in "ab"], ["mine", "other"])
        put(self.d / "folder/x")
        (self.d / "empty").mkdir()
        with self.assertRaises(FileExistsError):
            reach.move(self.d / "folder", self.d / "empty")
        self.assertTrue((self.d / "folder/x").exists())

    def test_makes_the_way(self):
        put(self.d / "a/b/c", "mine")
        reach.move(self.d / "a", self.d / "one/two/ñ")
        self.assertEqual(((self.d / "one/two/ñ/b/c").read_text(), (self.d / "a").exists()), ("mine", False))

    def test_a_link_moves_as_a_link(self):
        put(self.d / "real/x", "mine")
        link(self.d / "door", self.d / "real")
        reach.move(self.d / "door", self.d / "other")
        self.assertEqual(((self.d / "real/x").read_text(), (self.d / "other/x").read_text(), os.path.lexists(self.d / "door")), ("mine", "mine", False))

    def test_scrap_takes_everything_but_what_a_link_leads_to(self):
        put(self.d / "real/x", "mine")
        put(self.d / "box/a/b/c", "12345")
        link(self.d / "box/a/door", self.d / "real")
        if not core.WIN:
            os.symlink("/nowhere", self.d / "box/broken")
            os.mkfifo(self.d / "box/pipe")
            os.chmod(self.d / "box/a/b", 0)
        self.assertEqual(reach.scrap(self.d / "box"), 5)
        self.assertEqual((sorted(p.name for p in self.d.iterdir()), (self.d / "real/x").read_text()), (["real"], "mine"))

    def test_scrap_of_a_link_takes_the_link(self):
        put(self.d / "real/x", "mine")
        link(self.d / "door", self.d / "real")
        reach.scrap(self.d / "door")
        self.assertEqual([p.name for p in self.d.iterdir()], ["real"])
        self.assertEqual((self.d / "real/x").read_text(), "mine")

    @unittest.skipIf(core.WIN, "links to folders of others are made in another way there")
    def test_nothing_goes_through_another_disk(self):
        put(self.d / "a/disk/x", "mine")
        put(self.d / "a/y")
        with mock.patch.object(reach, "_mounted", lambda: ["/", str(self.d / "a/disk")]):
            self.assertEqual(reach.doors(self.d / "a"), [str(self.d / "a/disk")])
            with self.assertRaises(core.Refused) as e:
                reach.scrap(self.d / "a")
            self.assertEqual((e.exception.key, (self.d / "a/y").exists()), ("err.mounted", True))
            with later(9):
                reach.wipe(self.d / "a", True, DAY)
        self.assertEqual(((self.d / "a/disk/x").read_text(), (self.d / "a/y").exists()), ("mine", False))

    @unittest.skipIf(core.WIN, "Unix only")
    def test_what_is_in_use_stays(self):
        import fcntl
        put(self.d / "a/used/x")
        fd = os.open(self.d / "a/used", os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH)
            with later(9):
                self.assertEqual(reach.wipe(self.d / "a", True, DAY), 0)
        finally:
            os.close(fd)
        self.assertTrue((self.d / "a/used/x").exists())

    @unittest.skipUnless(ROOT, "it needs to be the administrator")
    def test_the_administrator_does_not_follow_the_links_of_others(self):
        put(self.d / "real/x", "mine")
        (self.d / "his").mkdir()
        os.symlink(self.d / "real", self.d / "his/door")
        os.chown(self.d / "his", 12345, 12345)
        os.lchown(self.d / "his/door", 12345, 12345)
        self.assertEqual(reach.wipe(self.d / "his/door/x"), 0)
        for what in (lambda: reach.move(self.d / "his/door/x", self.d / "y"), lambda: reach.give(self.d / "his/door/x", 12345, 12345)):
            with self.assertRaises(OSError):
                what()
        self.assertEqual(((self.d / "real/x").read_text(), os.stat(self.d / "real/x").st_uid), ("mine", 0))


class Journal(unittest.TestCase):
    setUp = fresh

    def test_a_disk_that_loses_one_does_not_lose_the_way_back(self):
        f = put(self.d / "conf", "old")
        core.set_file("t", f, "new")
        self.j.path.write_text("[{half")
        self.assertEqual(self.j.undo()[1], [])
        self.assertEqual(f.read_text(), "old")

    def test_both_broken_nothing_is_touched(self):
        f = put(self.d / "conf", "old")
        for p in (self.j.path, self.j.twin):
            put(p, "[{half")
        with self.assertRaises(core.Refused):
            core.set_file("t", f, "new")
        self.assertEqual((f.read_text(), self.j.path.read_text(), self.j.all()), ("old", "[{half", []))

    def test_the_note_goes_when_what_went_back_is_on_the_disk(self):
        """A light that goes out in between must find the note there: without it, the change would come back and stay."""
        f, saw = put(self.d / "conf", "old"), []
        core.set_file("t", f, "new")
        with mock.patch.object(core, "settled", lambda near: saw.append((f.read_text(), len(self.j.all()), Path(near)))):
            self.assertEqual(self.j.undo(), (["t"], []))
        self.assertEqual((saw, self.j.all()), ([("old", 1, self.j.path.parent)], []))

    @unittest.skipUnless(core.LINUX, "Linux only")
    def test_only_the_disks_that_matter_are_waited_for(self):
        for admin, places in ((True, ["/etc", str(self.d)]), (False, [str(self.d)])):
            with mock.patch.object(core, "is_admin", lambda admin=admin: admin), mock.patch.object(core, "run", return_value=(0, "")) as ran:
                core.settled(self.d)
            self.assertEqual(ran.call_args[0][0], ["sync", "-f", *places])
        self.assertEqual(core.run(["sync", "-f", str(self.d)], 60)[0], 0)

    @unittest.skipUnless(core.WIN, "Windows only")
    def test_the_registry_is_told_to_go_to_the_disk(self):
        import win
        done, real = [], win.winreg.FlushKey
        with mock.patch.object(win.winreg, "FlushKey", lambda k: done.append(real(k))):
            for admin in {False, core.is_admin()}:
                done.clear()
                with mock.patch.object(core, "is_admin", lambda admin=admin: admin):
                    core.settled(self.d)
                self.assertGreaterEqual(len(done), 2 + admin)       # those of the person; or SYSTEM, SOFTWARE and at least one more

    def test_the_first_change_can_go_back_before_the_second(self):
        f = put(self.d / "conf", "one\ntwo\nthree\n")
        core.set_file("a", f, "ONE\ntwo\nthree\n", "boost")
        core.set_file("b", f, "ONE\ntwo\nTHREE\n", "game")
        self.assertEqual(self.j.undo("boost")[1], [])
        self.assertEqual(f.read_text(), "one\ntwo\nTHREE\n")
        self.assertEqual(self.j.undo("game")[1], [])
        self.assertEqual((f.read_text(), self.j.all()), ("one\ntwo\nthree\n", []))

    def test_with_the_line_endings_of_windows(self):
        f = put(self.d / "conf", "one\r\ntwo\r\n")
        core.set_file("a", f, "ONE\r\ntwo\r\n")
        put(f, "ONE\r\ntwo\r\nmine\r\n")
        self.assertEqual((self.j.undo()[1], f.read_bytes()), ([], b"one\r\ntwo\r\nmine\r\n"))

    def test_what_the_person_wrote_later_stays(self):
        f = put(self.d / "conf", "one\ntwo\nthree\n")
        core.set_file("a", f, "ONE\ntwo\nthree\n")
        put(f, "ONE\ntwo\nthree\nmine\n")
        self.assertEqual(self.j.undo()[1], [])
        self.assertEqual(f.read_text(), "one\ntwo\nthree\nmine\n")
        core.set_file("a", f, "ONE\ntwo\nthree\nmine\n")
        put(f, "other\ntwo\nthree\nmine\n")
        done, failed = self.j.undo()
        self.assertEqual((done, [x["why"] for x in failed], f.read_text()), ([], ["err.touched"], "other\ntwo\nthree\nmine\n"))

    @unittest.skipIf(core.WIN, "Unix only")
    def test_a_link_goes_back_to_be_a_link(self):
        real = put(self.d / "real", "old")
        os.symlink("real", self.d / "conf")
        core.set_file("a", self.d / "conf", "new")
        self.assertEqual((real.read_text(), (self.d / "conf").read_text()), ("old", "new"))
        self.assertEqual(self.j.undo()[1], [])
        self.assertEqual((os.readlink(self.d / "conf"), real.read_text()), ("real", "old"))

    @unittest.skipIf(core.WIN, "Unix only")
    def test_permissions_stay(self):
        f = put(self.d / "conf", "old")
        os.chmod(f, 0o640)
        core.set_file("a", f, "new")
        self.assertEqual(stat.S_IMODE(f.stat().st_mode), 0o640)
        self.j.undo()
        self.assertEqual((stat.S_IMODE(f.stat().st_mode), f.read_text()), (0o640, "old"))

    @unittest.skipIf(ROOT or core.WIN, "the administrator can write everywhere")
    def test_a_value_that_cannot_be_written_is_not_noted(self):
        f = put(self.d / "value", "1")
        os.chmod(f, 0o400)
        self.assertEqual((core.set_sys("a", f, "2"), self.j.all(), f.read_text()), (False, [], "1"))

    def test_a_dead_battery_on_the_board_deletes_nothing(self):
        self.j.add("a", "quarantine", {"at": "x"})
        for days in (-3650, 0, 29):         # the year 2016, now and almost a month
            with later(days):
                self.assertEqual(self.j.ripe("quarantine", 30), [])
        with later(3650):       # the date jumps to 2036: it does not go the first time
            self.assertEqual(self.j.ripe("quarantine", 30), [])
        with later(31):         # and the date is right again
            self.assertEqual(self.j.ripe("quarantine", 30), [])
        with later(32.5):
            self.assertEqual(len(self.j.ripe("quarantine", 30)), 1)

    def test_a_note_with_a_date_that_cannot_be(self):
        self.j.add("a", "quarantine", {"at": "x"})
        core.save(self.j.path, [dict(r, t=1) for r in self.j.rows()])
        self.assertEqual(self.j.ripe("quarantine", 30), [])
        self.assertGreater(self.j.rows()[0]["t"], core.BORN)
        self.assertEqual(len(self.j.ripe("quarantine", 0)), 1)       # when Kernice is removed, all of it


class Kept(unittest.TestCase):
    """What the uninstaller keeps for 30 days."""
    def setUp(self):
        fresh(self)
        fine = mock.patch.object(remove, "may_take", lambda *_a, **_k: True)
        fine.start()
        self.addCleanup(fine.stop)

    def take(self, *paths):
        return remove.quarantine("Zorro", [{"kind": "file", "at": str(p)} for p in paths], "user")

    def test_what_cannot_be_moved_stays_whole(self):
        put(self.d / "a/x", "mine")
        with mock.patch.object(remove, "move", side_effect=OSError(18, "Invalid cross-device link")):
            n, _, failed = self.take(self.d / "a")
        self.assertEqual((n, [f["key"] for f in failed], (self.d / "a/x").read_text(), self.j.all()), (0, ["err.otherdisk"], "mine", []))

    def test_something_in_its_place(self):
        put(self.d / "a/x", "mine")
        put(self.d / "b/x", "mine too")
        self.assertEqual(self.take(self.d / "a", self.d / "b")[0], 2)
        put(self.d / "a/x", "new")
        done, failed = self.j.undo()
        self.assertEqual((done, [f["why"] for f in failed], (self.d / "a/x").read_text(), (self.d / "b/x").read_text()), ([], ["err.there"], "new", "mine too"))
        reach.scrap(self.d / "a")
        self.assertEqual((self.j.undo()[1], (self.d / "a/x").read_text(), (self.d / "b/x").read_text(), list(remove._box().iterdir())), ([], "mine", "mine too", []))

    def test_a_lost_list_deletes_nothing(self):
        put(self.d / "a/x", "mine")
        self.take(self.d / "a")
        box = next(remove._box().iterdir())
        (box / "list.json").write_text("{half")
        self.assertEqual([f["why"] for f in self.j.undo()[1]], ["err.lost"])
        self.assertEqual((len(self.j.all()), sum(1 for p in box.rglob("x") if p.read_text() == "mine")), (1, 1))


class Stuck(unittest.TestCase):
    setUp = fresh

    def go(self, *paths):
        return stuck.go(QUIET, {"paths": [str(p) for p in paths]})

    @unittest.skipIf(core.WIN and not core.is_admin(), "it needs to be the administrator")
    def test_there_and_back(self):
        put(self.d / "a/x", "mine")
        out = self.go(self.d / "a", self.d / "a")
        self.assertEqual((out["gone"], out["failed"], (self.d / "a").exists()), ([str(self.d / "a")], [], False))
        self.assertEqual(json.loads(self.j.path.read_text())[0]["group"], "stuck")
        put(self.d / "a/x", "new")
        self.assertEqual([f["why"] for f in self.j.undo("stuck")[1]], ["err.there"])
        reach.scrap(self.d / "a")
        self.assertEqual((self.j.undo("stuck")[1], (self.d / "a/x").read_text(), self.j.all()), ([], "mine", []))

    @unittest.skipUnless(core.WIN and core.is_admin(), "only Windows has names that it cannot delete itself")
    def test_the_names_that_windows_does_not_accept(self):
        for name in ("a point.", "two..", "space ", "con", "aux.txt"):
            at = str(self.d / "x")[:-1] + name
            Path(reach.long(at)).write_text("mine")
            self.assertEqual(self.go(at), {"gone": [at], "boot": [], "failed": []})
            self.assertFalse(os.path.lexists(reach.long(at)), name)
            self.assertEqual((self.j.undo("stuck")[1], Path(reach.long(at)).read_text()), ([], "mine"))
            self.go(at)

    @unittest.skipIf(core.MAC and not core.tool("lsof"), "it needs lsof")
    def test_who_has_it(self):
        put(self.d / "a/b/x", "mine")
        code = "import sys; f = open(sys.argv[1]); print(1, flush=True); sys.stdin.read()"
        for _ in range(2 if not core.WIN else 70):      # Windows tells them in lists of a size that has to be guessed
            p = subprocess.Popen([sys.executable, "-I", "-c", code, str(self.d / "a/b/x")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.addCleanup(p.wait, 30)
            self.addCleanup(p.stdout.close)
            self.addCleanup(p.stdin.close)
            self.pids = [*getattr(self, "pids", []), p.pid]
            p.stdout.readline()
        for at in (self.d / "a/b/x", self.d / "a"):
            self.assertLessEqual(set(self.pids), {h["pid"] for h in stuck.holders(str(at))})

    @unittest.skipIf(core.WIN, "links are made in another way there")
    def test_a_folder_that_is_really_another_one(self):
        put(self.d / "real/x", "mine")
        link(self.d / "door", self.d / "real")
        out = self.go(self.d / "door/x")
        self.assertEqual(([f["key"] for f in out["failed"]], (self.d / "real/x").read_text(), self.j.all()), (["err.changed"], "mine", []))

    @unittest.skipIf(core.WIN and not core.is_admin(), "it needs to be the administrator")
    def test_goes_for_good_after_a_month(self):
        put(self.d / "a/x", "12345")
        self.go(self.d / "a")
        self.assertEqual((stuck.old(), len(self.j.all())), (0, 1))
        with later(31):
            self.assertEqual(stuck.old(), 0)
        with later(32.5):
            self.assertEqual((stuck.old(), self.j.all()), (5, []))


if __name__ == "__main__":
    unittest.main()
