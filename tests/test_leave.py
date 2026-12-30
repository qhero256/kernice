# Copyright © 2026 Qhero (https://qhero.net) · No warranty · Additional terms (GPL section 7): LEGAL.md
# SPDX-License-Identifier: GPL-3.0-or-later
"""Installing, undoing and going away: what could stay behind, or go that was not ours. Nothing of the PC is touched."""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import namedtuple
from pathlib import Path
from unittest import mock

TMP = Path(os.path.realpath(tempfile.mkdtemp(prefix="kernice-")))
os.environ["KERNICE_STATE"] = str(TMP / "state")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import core  # noqa: E402
import debloat  # noqa: E402
import disks  # noqa: E402
import net  # noqa: E402
import games  # noqa: E402
import offline  # noqa: E402
import optimize  # noqa: E402
import orphans  # noqa: E402
import remove  # noqa: E402
import setup  # noqa: E402
import shred  # noqa: E402
import tweaks  # noqa: E402
import wall  # noqa: E402

QUIET = core.Ctx(lambda e: None)
WHO = namedtuple("WHO", "pw_name pw_uid pw_gid pw_dir")

LITTER = (core.STATE if core.is_admin() else core.USER) / "litter"


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


class Case(unittest.TestCase):
    def setUp(self):
        self.assertIn(TMP, core.USER.parents, "another test loaded Kernice before: one class at a time (tests/run.sh)")      # never the folders of the person
        shutil.rmtree(core.STATE, ignore_errors=True)
        core.USER.mkdir(parents=True)
        self.d = Path(tempfile.mkdtemp(dir=TMP))


class Undo(Case):
    def test_twice_and_somebody_in_between(self):
        """Kernice writes, the person adds a line, Kernice writes again: on going back, the line of the person is there."""
        f = self.d / "x.conf"
        core.put_raw(f, "a\nb\nc\n", 0o644)
        core.set_file("t.x", f, "a\nb\nc\nours 1\n")
        core.put_raw(f, "theirs\na\nb\nc\nours 1\n", 0o644)
        core.set_file("t.x", f, "theirs\na\nb\nc\nours 2\n")
        self.assertEqual(core.journal().undo()[1], [])
        self.assertEqual(core.raw(f), "theirs\na\nb\nc\n")

    def test_a_list_left_empty_by_a_cut(self):
        core.set_file("t.x", self.d / "x", "ours\n")
        core.set_file("t.x", self.d / "y", "ours\n")
        book = next(p for p in (core.STATE / "undo.json", core.USER / "undo.json") if p.exists())
        book.write_bytes(b"")
        core.journal().undo()
        self.assertFalse((self.d / "x").exists())

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_what_is_not_there_any_more_needs_no_going_back(self):
        core.journal().add("t.x", "unit", {"at": "gone.service", "enabled": "enabled", "active": True, "user": False}, "boost")
        with mock.patch.object(tweaks, "run", lambda *a, **k: (1, "No files found for gone.service.")), mock.patch.object(tweaks, "ok", lambda *a, **k: False, create=True), \
                mock.patch.object(core, "run", lambda *a, **k: (1, "No files found for gone.service.")), mock.patch.object(core, "ok", lambda *a, **k: False):
            self.assertEqual(core.journal().undo()[1], [])

    @unittest.skipIf(core.WIN, "of Linux and Mac")
    def test_a_link_that_somebody_changed_after(self):
        f, one = self.d / "x.conf", self.d / "one"
        one.write_text("1\n")
        for touched in (False, True):
            f.unlink() if os.path.lexists(f) else None
            f.symlink_to(one)
            core.set_file("t.x", f, "ours\n")
            self.assertFalse(f.is_symlink())
            if touched:
                f.write_text("mine\n")
            failed = core.journal().undo()[1]
            self.assertEqual(([x["why"] for x in failed], f.is_symlink(), f.read_text()), (["err.touched"], False, "mine\n") if touched else ([], True, "1\n"))

    def test_an_order_that_fails_is_not_done(self):
        """It stays written down, unless it was known that it could fail; one of a program that is not there any more does not count."""
        for code, may, left in ((0, False, 0), (1, False, 1), (1, True, 0), (127, False, 0)):
            core.save(core.journal().path, [])
            core.journal().add("t.x", "many", {"at": "x", "back": [["a"], ["b"]], **({"may_fail": True} if may else {})}, "boost")
            asked = []
            with mock.patch.object(core, "settled"), mock.patch.object(core, "run", lambda c, *_a, k=code, **_k: asked.append(c) or (k if c == ["a"] else 0, "no")):
                core.journal().undo()
            self.assertEqual((len(core.journal().rows()), asked), (left, [["a"], ["b"]]))

    def test_a_text_that_is_not_of_today(self):
        """Old files and names that are not UTF-8: they are written, they come back the same, and nothing is left halfway."""
        f, odd = self.d / "list.json", b"caf\xe9".decode("utf-8", "surrogateescape")
        core.save(f, {"at": odd, "n": "ñ"})
        self.assertEqual(core.load(f, {}), {"at": odd, "n": "ñ"})
        core.save(f, odd)
        self.assertEqual(f.read_bytes(), b"caf\xe9")
        with self.assertRaises(TypeError):
            core.save(f, {"x": object()})
        with mock.patch.object(core.os, "replace", side_effect=OSError("full")), self.assertRaises(OSError):
            core.save(f, "new")
        self.assertEqual((os.listdir(self.d), f.read_bytes()), (["list.json"], b"caf\xe9"))

    def test_the_settings_of_a_program_are_not_lost_with_their_list(self):
        box = remove._box() / "abc"
        box.mkdir(parents=True)
        (box / "something").write_text("mine")
        with self.assertRaises(core.Refused) as e:
            orphans._settings_back({"at": "abc"})
        self.assertEqual((e.exception.key, (box / "something").exists()), ("err.lost", True))

    def test_only_one_list_for_the_two_halves(self):
        """Where everybody is the administrator, what was paused by the person is in the list of the system."""
        for side in ("root", "user"):
            core.save(optimize._paused(side), {"ids": [side + "1"]})
        with mock.patch.object(optimize, "paused", lambda: True), mock.patch.object(optimize.auto, "turn", lambda on: {}):
            args = {}
            optimize._something(args)
        self.assertEqual(args["ids"], ["root1", "user1"])

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_a_program_that_was_removed_does_not_ask_for_its_internet(self):
        d = {"at": "snap:zorb:network", "label": "zorb"}
        for there, fails in ((False, False), (True, True)):
            with mock.patch.object(wall, "run", lambda *a, **k: (1, "error")), mock.patch.object(wall, "tool", lambda n: n), mock.patch.object(wall, "ok", lambda *a, t=there, **k: t):
                if fails:
                    self.assertRaises(OSError, wall._open, d)
                else:
                    wall._open(d)


class Leave(Case):
    def test_the_notes_of_what_did_not_go_back_stay(self):
        self.assertTrue(setup.last_trace())
        self.assertFalse(core.USER.exists())
        core.USER.mkdir(parents=True)
        core.save(core.USER / "undo.json", [{"id": "1", "t": time.time(), "key": "t.x", "kind": "file", "group": "boost", "data": {"at": "/x", "old": "", "new": "x"}}])
        self.assertFalse(setup.last_trace())
        self.assertTrue((core.USER / "undo.json").exists())

    @unittest.skipIf(core.WIN, "of Linux and Mac")
    def test_everybody_who_used_it(self):
        import pwd
        first, folder = (501, "Library/Application Support/Kernice") if core.MAC else (1000, ".local/share/kernice")
        rows = [WHO(n, u, u, str(self.d / n)) for n, u in (("daemon", 2), ("ana", first), ("bob", first + 1), ("nobody", 65534), ("eve", first + 2))]
        for r in rows[:2] + rows[3:4] + rows[4:]:
            Path(r.pw_dir, folder).mkdir(parents=True)
        with mock.patch.object(pwd, "getpwall", lambda: rows[:-1]), mock.patch.object(pwd, "getpwuid", lambda u: next(r for r in rows if r.pw_uid == u)), mock.patch.dict(os.environ, {"SUDO_UID": str(first + 2)}):
            self.assertEqual([p.pw_name for p in setup._people()], ["ana", "eve"])      # eve is only known to the network of the company
        with mock.patch.object(pwd, "getpwall", lambda: rows), mock.patch.dict(os.environ, {"SUDO_UID": "0", "PKEXEC_UID": "x"}):
            self.assertEqual([p.pw_name for p in setup._people()], ["ana", "eve"])

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_a_package_that_was_removed_and_a_copy_by_hand(self):
        for state, kind in (("ii ", "deb"), ("rc ", "files"), ("", "files")):
            with mock.patch.object(setup, "ROOT_DIR", core.INSTALLED), mock.patch.object(setup, "tool", lambda n: n == "dpkg-query"), mock.patch.object(setup, "run", lambda *a, s=state, **k: (0, s)):
                self.assertEqual(setup.how(), kind)

    def test_programs_removed_do_not_come_back(self):
        self.assertTrue({"remove", "stuck", "drivers", "debloat"} <= setup.STAYS)

    def test_an_app_of_the_shop_is_not_opened_on_going_back(self):
        """«Leave my PC as it was» does not open a window of the shop for each one, nor says it did what it did not."""
        d = {"at": "Zorb_1", "name": "Zorb", "full": "Zorb_1_x", "kept": "", "size": 0}
        opened = []
        with mock.patch.object(debloat, "ps", lambda *_a, **_k: (1, "")), mock.patch.object(debloat, "psj", lambda *_a, **_k: [], create=True), mock.patch.object(debloat, "open_url", opened.append, create=True), mock.patch.object(debloat, "SHOP", False):
            with self.assertRaises(core.Refused) as e:
                debloat._back(d)
        self.assertEqual((e.exception.key, opened), ("err.shop", []))


class Starting(Case):
    """What is left for the next start is known until it happens, and only until then."""

    def test_the_check_of_a_disk(self):
        with mock.patch.object(disks, "boot_id", lambda: "1"):
            disks._waits("sda1")
            disks._waits("sda2")
            self.assertEqual((disks.pending(), disks.settled(), disks.after_start()), (["sda1", "sda2"], True, None))
        with mock.patch.object(disks, "boot_id", lambda: "2"), mock.patch.object(disks, "run", lambda *a, **k: (0, "sda1: clean")), mock.patch.object(disks, "WIN", False), \
                mock.patch.object(disks, "cancel", lambda c, a: [(core.STATE / n).unlink(missing_ok=True) for n in ("disk-boot.json", "disk-boot-at.json")]):
            self.assertEqual((disks.pending(), disks.settled(), disks.after_start()["how"]), ([], False, {"sda1": "done", "sda2": "done"}))
            disks.settle()
            self.assertEqual((disks.after_start()["how"], disks.settled(), disks.pending()), ({"sda1": "well", "sda2": "well"}, True, []))

    def test_a_check_that_went_wrong(self):
        core.save(core.STATE / "disk-boot.json", ["sda2"])
        core.save(core.STATE / "disk-boot-at.json", {"t": 1, "boot": "1"})
        for said, units, how, looked in (("", "Result=success\n\nResult=success", "done", "undone"), ("sda2: clean, 11/64 files", "Result=success", "done", "well"),
                                         ("", "Result=success\n\nResult=exit-code", "ill", "ill"), ("sda2: UNEXPECTED INCONSISTENCY; RUN fsck MANUALLY.", "", "ill", "ill")):
            with mock.patch.object(disks, "boot_id", lambda: "2"), mock.patch.object(disks, "run", lambda cmd, *a, **k: (0, units if cmd[0] == "systemctl" else said)), \
                    mock.patch.object(disks, "read", lambda *_a: ""), mock.patch.object(disks, "WIN", False):
                self.assertEqual((said, disks.after_start()["how"]["sda2"], disks.after_start(look=True)["how"]["sda2"]), (said, how, looked))

    def test_the_orders_that_windows_keeps(self):
        done = []
        with mock.patch.object(offline, "WIN", True), mock.patch.object(offline, "run", lambda cmd, *a, **k: done.append([str(c) for c in cmd]) or (0, "")), \
                mock.patch.object(offline, "offers", lambda: [{"name": n} for n in ("memory", "menu", "virus")]), mock.patch.object(disks, "boot_id", lambda: "1"):
            self.assertEqual(offline._want(QUIET, {"names": ["memory", "menu"]}), {"waits": ["memory"]})      # there is only room for one
            self.assertEqual(offline.waits(), [{"name": "memory"}])
            offline.past()
            self.assertEqual(offline.waits(), [{"name": "memory"}])
            offline.cancel(QUIET, {})
            self.assertEqual((offline.waits(), core.journal().all(), len(done)), ([], [], 2))
            self.assertRaises(core.Refused, offline._want, QUIET, {"names": ["virus"]})
            offline._want(QUIET, {"names": ["menu"]})
            with mock.patch.object(disks, "boot_id", lambda: "2"):
                self.assertEqual(offline.waits(), [])
                offline.past()
            self.assertEqual((core.journal().all(), len(done)), ([], 3))        # it already happened: there is no order to take back

    @unittest.skipUnless(core.LINUX, "of Linux")
    def test_a_disk_keeps_its_name(self):
        self.assertEqual(disks.lasting("nothing9"), "/dev/nothing9")


@unittest.skipUnless(core.LINUX, "the door of systemd")
class Before(Case):
    """The order for the next start in Linux: it never stays, whatever happens, and never steps on one of the system."""
    def setUp(self):
        super().setUp()
        d = self.d
        self.doors = (d / "system-update", d / "etc-system-update")
        for name, value in (("UNIT", d / "k.service"), ("LINK", d / "wants/k.service"), ("DOORS", self.doors), ("can", lambda: True), ("run", lambda *a, **k: (0, ""))):
            p = mock.patch.object(offline, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(core, "INSTALLED", core.ROOT_DIR)
        p.start()
        self.addCleanup(p.stop)
        core.STATE.mkdir(parents=True, exist_ok=True)

    def left(self):
        return [p.name for p in (*self.doors, offline.UNIT, offline.LINK, offline.QUEUE) if os.path.lexists(p)]

    def test_asked_for_and_taken_away(self):
        self.assertTrue(offline.want("packages"))
        self.assertTrue(offline.want("packages"))
        self.assertTrue(offline.want("disk", part="sdb1"))
        self.assertEqual([r["name"] for r in offline.waits()], ["packages", "disk"])
        self.assertEqual((os.readlink(self.doors[0]), len(core.journal().all())), (str(core.STATE), 1))
        self.assertEqual(core.journal().undo()[1], [])
        self.assertEqual((self.left(), core.journal().all()), ([], []))

    def test_in_the_language_of_the_person(self):
        """What the app has chosen, and if not, what the PC speaks; «C» is not a language."""
        said = {"/etc/default/locale": '#  File\nLANG="es_ES.UTF-8"\n', "/etc/locale.conf": "LANG=fr_FR.UTF-8\n"}
        home = self.d / "home/.local/share/kernice"
        with mock.patch.object(core, "who", lambda: (1, 1, self.d / "home")), mock.patch.object(core, "read", lambda f, *_a: said.get(str(f), "")):
            for env, want in (("C.UTF-8", "es"), ("de_DE.UTF-8", "de"), ("", "es")):
                with mock.patch.dict(os.environ, {"LANG": env}):
                    self.assertEqual(offline._language(), want)
            core.save(home / "settings.json", {"lang": "ja"})
            self.assertEqual(offline._language(), "ja")
            shutil.rmtree(home)
            said.clear()
            with mock.patch.dict(os.environ, {"LANG": "C"}):
                self.assertEqual(offline._language(), "en")

    def test_the_door_of_a_sealed_system(self):
        with mock.patch.object(offline, "DOORS", (self.d / "not/there/system-update", self.doors[1])):
            self.assertTrue(offline.want("memory"))
            self.assertTrue(self.doors[1].is_symlink())
            offline.forget()
        self.assertEqual(self.left(), [])

    def test_an_update_of_the_system_is_waiting(self):
        self.doors[0].symlink_to("/var/lib/dnf")
        self.assertFalse(offline.want("memory"))
        offline.forget()
        self.assertEqual(self.left(), ["system-update"])        # it is not ours

    def test_nobody_else_can_write_where_it_starts_from(self):
        with mock.patch.object(core, "INSTALLED", Path("/opt/kernice")):
            self.assertFalse(offline.want("memory"))
        self.assertEqual(self.left(), [])

    def test_the_order_goes_before_anything_else(self):
        """If the light goes in the middle of the first job, the next start is a normal one."""
        offline.want("memory")
        offline.want("packages")
        seen = []

        def do(_ctx, r):
            seen.append((r["name"], self.left()))
            if r["name"] == "memory":
                raise OSError("no")
            return {"n": 1}
        with mock.patch.object(offline, "_do", do), mock.patch.object(core, "is_admin", lambda: True), mock.patch.object(offline.Screen, "paint", lambda *a: None):
            offline.main()
        self.assertEqual(seen, [("memory", []), ("packages", [])])
        self.assertEqual([(j["name"], j["ok"]) for j in core.load(offline.REPORT, {})["jobs"]], [("memory", False), ("packages", True)])

    def test_what_systemd_reads(self):
        offline.want("memory")
        text = offline.UNIT.read_text("utf-8")
        for word in ("DefaultDependencies=no", "FailureAction=reboot", "SuccessAction=reboot", "Type=oneshot", f'"{core.APP}/kernice.py" offline', str(core.STATE), "$$(readlink $$f)"):
            self.assertIn(word, text)
        self.assertFalse([x for x in text.splitlines() if "{" in x or "}" in x])


class Trace(Case):
    """Cleaning the trace of what was deleted: the free space is filled, and nothing of it stays."""

    def fill(self, free, **more):
        sizes, real = [], shred._fresh

        def fresh(folder):
            sizes.append(0)
            return real(folder)
        with mock.patch.object(shred, "_fresh", fresh), mock.patch.object(shred.shutil, "disk_usage", lambda p: mock.Mock(free=free)):
            return shred._over(QUIET, self.d, keep=shred.MB, **more), len(sizes)

    def test_it_fills_and_leaves_nothing(self):
        self.assertEqual(self.fill(21 * shred.MB), ({"how": "over", "size": 20 * shred.MB}, 1))
        self.assertEqual(self.fill(21 * shred.MB, top=8 * shred.MB), ({"how": "over", "size": 20 * shred.MB}, 3))      # where a file cannot be big
        self.assertEqual(os.listdir(self.d), [])

    def test_stopped_halfway(self):
        QUIET.stop.set()
        try:
            self.assertRaises(core.Refused, self.fill, 21 * shred.MB)
        finally:
            QUIET.stop.clear()
        self.assertEqual(os.listdir(self.d), [])

    def test_what_a_cut_left_goes_the_next_time(self):
        (self.d / "x").write_text("x")
        cut = "import os, sys; sys.path.insert(0, sys.argv[1]); import core; end = core.litter(sys.argv[2]); open(sys.argv[2], 'w').write('x'); print(1, flush=True); sys.stdin.read(); os._exit(9)"
        big = self.d / ".kernice-0123456789ab"
        with subprocess.Popen([sys.executable, "-c", cut, str(Path(core.__file__).parent), str(big)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
            p.stdout.readline()
            core.sweep()
            self.assertTrue(big.exists())       # whoever made it is still alive
            p.stdin.close()
            self.assertEqual(p.wait(60), 9)
        core.leftovers()
        self.assertEqual((os.listdir(self.d), list((LITTER).iterdir())), (["x"], []))

    def test_only_what_has_a_name_of_ours(self):
        LITTER.mkdir(parents=True, exist_ok=True)
        (self.d / "photos").write_text("x")
        (LITTER / "1").write_bytes(os.fsencode(self.d / "photos"))
        (LITTER / "2").write_bytes(os.fsencode(self.d / "away/.kernice-0123456789ab"))      # its disk is not plugged in now
        (LITTER / "3").touch()        # its owner has not had time to write
        core.sweep()
        self.assertEqual((os.listdir(self.d), sorted(os.listdir(LITTER))), (["photos"], ["2", "3"]))
        for n in "2", "3":
            os.utime(LITTER / n, (1, 1))
        core.sweep()
        self.assertEqual(os.listdir(LITTER), [])

    def test_at_the_end_nothing_is_left(self):
        end = core.litter(self.d / ".kernice-0123456789ab")
        (self.d / ".kernice-0123456789ab").write_text("x")
        end()
        end()
        self.assertEqual((os.listdir(self.d), os.listdir(LITTER)), ([], []))


class Net(Case):
    def test_without_upload_nothing_is_said_of_calls(self):
        good = net.good_for({"down": 5e7, "up": None, "ms": 20, "jitter": 2, "lost": 0, "busy": 30})
        self.assertTrue(good["hd"])
        self.assertFalse({"calls", "work"} & {k for k, v in good.items() if v is not None})

    def test_if_a_server_does_not_answer_the_other_one_is_asked(self):
        asked, stop = [], threading.Event()

        class Answer:
            def __init__(self, status):
                self.status = status

            def read(self, n):
                stop.set()
                return b"x" * n

        class Line:
            def __init__(self, host, **_k):
                self.host = host

            def request(self, *_a, **_k):
                asked.append(self.host)

            def getresponse(self):
                return Answer(429 if self.host == net.FROM[0][0] else 200)

            def close(self):
                pass
        got = []
        with mock.patch.object(net.http.client, "HTTPSConnection", Line):
            net._down(time.perf_counter() + 60, got, stop)      # it stops by itself: the time is for a busy PC
        self.assertEqual((asked, len(got)), ([net.FROM[0][0], net.FROM[1][0]], 1))


class Play(Case):
    def test_a_game_before_anything_else(self):
        """Kernice was never used here: its folder does not exist yet, and the game starts the same."""
        shutil.rmtree(core.STATE)
        with mock.patch.object(games, "full", lambda: None, create=True), mock.patch.object(games.memory, "usage", side_effect=core.Refused("err.unknown")):
            self.assertEqual(games._mode(QUIET, {"lease": str(self.d / "no")}), {})
        self.assertFalse((core.STATE / "game.on").exists())


@unittest.skipUnless(core.WIN, "only in a real Windows")
class Windows(Case):
    def test_a_service_whose_program_left(self):
        """There is nothing to put back: it is not a failure."""
        import win
        win._service({"at": "KerniceNobody", "old": "auto", "ran": True})

    def test_who_is_who(self):
        import person
        self.assertEqual(person.who(win_sid())[0].lower(), os.environ["USERNAME"].lower())

    def test_nobody_enters_as_somebody_else(self):
        """Only the account of the system: from here Windows says no, and it is an error, not a crash."""
        import person
        with self.assertRaises(OSError):
            person.enter("KerniceNobody", os.environ["COMPUTERNAME"])


def win_sid():
    return core.run(["whoami", "/user", "/fo", "csv", "/nh"], 20)[1].strip().split('"')[-2]


if __name__ == "__main__":
    unittest.main()
